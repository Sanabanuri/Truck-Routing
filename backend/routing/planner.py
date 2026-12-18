"""Plan a trip: routes -> timed checkpoints -> weather -> risk -> recommendation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from . import eta
from .geo import METERS_PER_MILE, Coord, interpolate, simplify
from .providers import routes as route_service
from .providers import weather
from .providers.base import RawRoute
from .recommend import recommend
from .risk import Risk, assess

TRACK_STEP_MI = 5.0
DISPLAY_TOLERANCE_DEG = 0.0006  # ~60 m; invisible at highway zooms
CORRIDOR_TOLERANCE_DEG = 0.05
ROUTE_NAMES = "ABCDE"
LEVELS = list(Risk)


@dataclass(frozen=True)
class TripRequest:
    origin: Coord
    destination: Coord
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: float
    hos: bool = True


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


class _Timeline:
    """Distance <-> driving time <-> clock time along one route."""

    def __init__(self, raw: RawRoute, departure: datetime, hos: bool):
        self.raw = raw
        self.departure = departure
        self.hos = hos
        self.cum_mi = [0.0]
        self.cum_drive_s = [0.0]
        for d, t in zip(raw.seg_distance_m, raw.seg_duration_s):
            self.cum_mi.append(self.cum_mi[-1] + d / METERS_PER_MILE)
            self.cum_drive_s.append(self.cum_drive_s[-1] + eta.capped_duration_s(d, t))
        self.total_mi = self.cum_mi[-1]
        self.total_drive_s = self.cum_drive_s[-1]
        self.lons = [c[0] for c in raw.coords]
        self.lats = [c[1] for c in raw.coords]

    def drive_s_at(self, mile: float) -> float:
        return interpolate(self.cum_mi, self.cum_drive_s, mile)

    def mile_at_drive(self, drive_s: float) -> float:
        return interpolate(self.cum_drive_s, self.cum_mi, drive_s)

    def clock_at(self, mile: float) -> datetime:
        return self.departure + timedelta(seconds=eta.elapsed_s(self.drive_s_at(mile), self.hos))

    def point(self, mile: float) -> Coord:
        return (interpolate(self.cum_mi, self.lons, mile), interpolate(self.cum_mi, self.lats, mile))

    def slice(self, a: float, b: float) -> list[Coord]:
        coords = [self.point(a)]
        coords.extend(c for c, m in zip(self.raw.coords, self.cum_mi) if a < m < b)
        coords.append(self.point(b))
        return coords

    def stops(self) -> list[dict]:
        if not self.hos:
            return []
        out = []
        shift = 0
        while True:
            for kind, at_s, dur_s in (
                ("break", shift * eta.SHIFT_DRIVING_S + eta.BREAK_AFTER_DRIVING_S, eta.BREAK_S),
                ("rest", (shift + 1) * eta.SHIFT_DRIVING_S, eta.RESET_S),
            ):
                if at_s >= self.total_drive_s:
                    return out
                mile = self.mile_at_drive(at_s)
                arrive = self.departure + timedelta(seconds=eta.elapsed_s(at_s, True))
                lon, lat = self.point(mile)
                out.append(
                    {
                        "kind": kind,
                        "mile": round(mile, 1),
                        "lon": lon,
                        "lat": lat,
                        "arrive": _iso(arrive),
                        "depart": _iso(arrive + timedelta(seconds=dur_s)),
                        "hours": dur_s / 3600,
                    }
                )
            shift += 1

    def track(self, stops: list[dict]) -> list[list[float]]:
        """[hours_from_departure, lon, lat] samples, used to place the truck on the slider."""
        miles = []
        m = 0.0
        while m < self.total_mi:
            miles.append(m)
            m += TRACK_STEP_MI
        miles.append(self.total_mi)
        rows = []
        for mi in miles:
            lon, lat = self.point(mi)
            rows.append([(self.clock_at(mi) - self.departure).total_seconds() / 3600, lon, lat])
        for s in stops:
            for t in (s["arrive"], s["depart"]):
                hours = (datetime.fromisoformat(t.replace("Z", "+00:00")) - self.departure).total_seconds() / 3600
                rows.append([hours, s["lon"], s["lat"]])
        rows.sort(key=lambda r: r[0])
        return [[round(h, 3), round(lon, 5), round(lat, 5)] for h, lon, lat in rows]


def _checkpoint_miles(total: float, interval: float) -> list[float]:
    miles = []
    m = 0.0
    while m < total - 1e-6:
        miles.append(m)
        m += interval
    miles.append(total)
    return miles


def _owned_ranges(miles: list[float]) -> list[tuple[float, float]]:
    """Each checkpoint speaks for the road halfway to its neighbours."""
    out = []
    for i, m in enumerate(miles):
        a = 0.0 if i == 0 else (miles[i - 1] + m) / 2
        b = miles[-1] if i == len(miles) - 1 else (m + miles[i + 1]) / 2
        out.append((a, b))
    return out


def _build_route(index: int, raw: RawRoute, req: TripRequest, forecasts: dict, light: bool = False) -> dict:
    """Score one route. `light` skips map geometry (used for departure what-ifs)."""
    tl = _Timeline(raw, req.departure, req.hos)
    miles = _checkpoint_miles(tl.total_mi, req.interval_mi)
    ranges = _owned_ranges(miles)

    checkpoints = []
    by_level = {lvl.key: 0.0 for lvl in LEVELS}
    unknown_mi = 0.0
    weighted = 0.0
    for i, (mile, (a, b)) in enumerate(zip(miles, ranges)):
        lon, lat = tl.point(mile)
        when = tl.clock_at(mile)
        hourly = forecasts.get(weather.cell_of(lat, lon))
        wx = hourly.at(when) if hourly else None
        risk = None
        if wx is not None:
            asmt = assess(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], req.load_lb)
            risk = {
                "level": int(asmt.level),
                "key": asmt.level.key,
                "label": asmt.level.label,
                "wind": int(asmt.wind),
                "rain": int(asmt.rain),
                "snow": int(asmt.snow),
                "drivers": list(asmt.drivers),
                "load_adjusted": asmt.load_adjusted,
            }
            wx["summary"] = weather.WEATHER_CODES.get(wx["code"], "—")
            by_level[asmt.level.key] += b - a
            weighted += int(asmt.level) * (b - a)
        else:
            unknown_mi += b - a
        checkpoints.append(
            {
                "index": i,
                "mile": round(mile, 1),
                "lon": round(lon, 5),
                "lat": round(lat, 5),
                "eta": _iso(when),
                "hours_from_departure": round((when - req.departure).total_seconds() / 3600, 2),
                "weather": wx,
                "risk": risk,
                "owns": [round(a, 2), round(b, 2)],
            }
        )

    summary = {
        "miles_by_level": {k: round(v, 1) for k, v in by_level.items()},
        "avg_risk": round(weighted / (tl.total_mi - unknown_mi), 3) if tl.total_mi - unknown_mi > 0 else None,
        "max_level": max((cp["risk"]["level"] for cp in checkpoints if cp["risk"]), default=None),
        "unknown_mi": round(unknown_mi, 1),
        "checkpoint_count": len(checkpoints),
    }
    arrival = tl.clock_at(tl.total_mi)
    duration_hours = round((arrival - req.departure).total_seconds() / 3600, 2)
    if light:
        return {
            "id": f"route-{index}",
            "name": f"Route {ROUTE_NAMES[index]}",
            "duration_hours": duration_hours,
            "arrival": _iso(arrival),
            "summary": summary,
        }

    # Colour the line by checkpoint risk, merging neighbours of equal level.
    segments = []
    for cp in checkpoints:
        level = cp["risk"]["level"] if cp["risk"] else -1
        a, b = cp["owns"]
        if segments and segments[-1]["level"] == level:
            segments[-1]["to"] = b
        else:
            segments.append({"level": level, "from": a, "to": b})
    seg_features = [
        {
            "type": "Feature",
            "properties": {"level": s["level"], "from_mi": round(s["from"], 1), "to_mi": round(s["to"], 1)},
            "geometry": {
                "type": "LineString",
                "coordinates": simplify(tl.slice(s["from"], s["to"]), DISPLAY_TOLERANCE_DEG),
            },
        }
        for s in segments
        if s["to"] > s["from"]
    ]

    stops = tl.stops()
    return {
        "id": f"route-{index}",
        "name": f"Route {ROUTE_NAMES[index]}",
        "roads": raw.roads[:3],
        "synthetic": raw.synthetic,
        "provider": raw.provider,
        "distance_mi": round(tl.total_mi, 1),
        "driving_hours": round(tl.total_drive_s / 3600, 2),
        "duration_hours": duration_hours,
        "departure": _iso(req.departure),
        "arrival": _iso(arrival),
        "geometry": [[round(x, 5), round(y, 5)] for x, y in simplify(raw.coords, DISPLAY_TOLERANCE_DEG)],
        "corridor": [[round(x, 3), round(y, 3)] for x, y in simplify(raw.coords, CORRIDOR_TOLERANCE_DEG)],
        "segments": {"type": "FeatureCollection", "features": seg_features},
        "checkpoints": checkpoints,
        "stops": stops,
        "track": tl.track(stops),
        "summary": summary,
    }


DEPARTURE_OFFSETS_H = (0, 3, 6, 12, 24)


def departure_options(raws: list, req: TripRequest, forecasts: dict) -> list[dict]:
    """Re-score the same routes for later departures ("when should I leave?").

    Checkpoints sit at the same places whatever the departure time, so the
    forecasts already fetched cover every option: no extra API calls.
    """
    options = []
    for offset in DEPARTURE_OFFSETS_H:
        shifted = replace(req, departure=req.departure + timedelta(hours=offset))
        routes = [_build_route(i, raw, shifted, forecasts, light=True) for i, raw in enumerate(raws)]
        rec = recommend(routes)
        best = next(r for r in routes if r["id"] == (rec["route_id"] or rec["ranking"][0]))
        options.append(
            {
                "offset_hours": offset,
                "departure": _iso(shifted.departure),
                "route_id": best["id"],
                "route_name": best["name"],
                "safe": rec["status"] == "ok",
                "arrival": best["arrival"],
                "duration_hours": best["duration_hours"],
                "max_level": best["summary"]["max_level"],
                "miles_by_level": best["summary"]["miles_by_level"],
                "complete": best["summary"]["unknown_mi"] == 0,
            }
        )
    return options


def plan(req: TripRequest) -> dict:
    raws = route_service.fetch_routes(req.origin, req.destination)

    # One forecast lookup for every checkpoint on every route.
    cells = []
    for raw in raws:
        tl = _Timeline(raw, req.departure, req.hos)
        for mile in _checkpoint_miles(tl.total_mi, req.interval_mi):
            lon, lat = tl.point(mile)
            cells.append(weather.cell_of(lat, lon))
    forecasts = weather.get_hourly(cells)

    routes = [_build_route(i, raw, req, forecasts) for i, raw in enumerate(raws)]

    return {
        "request": {
            "origin": list(req.origin),
            "destination": list(req.destination),
            "departure": _iso(req.departure),
            "load_lb": req.load_lb,
            "interval_mi": req.interval_mi,
            "hos": req.hos,
        },
        "routes": routes,
        "recommendation": recommend(routes),
        "departure_options": departure_options(raws, req, forecasts),
    }
