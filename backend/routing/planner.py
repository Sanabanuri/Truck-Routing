"""Plan a trip: routes -> timed checkpoints -> weather -> risk -> recommendation.

Everything is metric. A route's geometry and checkpoint positions don't
depend on the departure time, so they are computed once (`_Route`) and
re-timed cheaply for every departure the planner considers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from . import confidence, eta
from .borders import Crossing
from .closures import Closure
from .eta import RestPolicy
from .geo import METERS_PER_KM, Coord, inside, interpolate, nearest_on_line, simplify
from .providers import routes as route_service
from .providers import weather
from .providers.base import Hourly, RawRoute, VehicleProfile
from .recommend import rank_key, recommend
from .regions import RiskProfile
from .risk import FACTORS, Assessment, Risk, assess
from .time_windows import TimeWindow

TRACK_STEP_KM = 8.0
DISPLAY_TOLERANCE_DEG = 0.0006  # ~60 m; invisible at highway zooms
CORRIDOR_TOLERANCE_DEG = 0.05
ROUTE_NAMES = "ABCDE"
LEVELS = list(Risk)
DEPARTURE_OFFSETS_H = (0, 3, 6, 12, 24)
BEST_DEPARTURE_SCAN_H = 48


@dataclass(frozen=True)
class TripRequest:
    origin: Coord
    destination: Coord
    departure: datetime  # timezone-aware
    vehicle: VehicleProfile  # gross_weight_t is required by the API
    interval_km: float
    profile: RiskProfile
    rest_stops: bool = True
    closures: tuple[Closure, ...] = ()  # in force around the trip; see closures.active_near
    time_windows: tuple[TimeWindow, ...] = ()  # city truck bans around the trip; see time_windows.for_trip
    borders: tuple[Crossing, ...] = ()  # border crossings around the trip; see borders.for_trip
    weather_max_age_s: int | None = None  # monitoring re-checks want fresh weather, not a cached copy

    @property
    def gross_t(self) -> float:
        return self.vehicle.gross_weight_t or 0.0

    @property
    def policy(self) -> RestPolicy | None:
        return self.profile.rest if self.rest_stops else None


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _checkpoint_kms(total: float, interval: float) -> list[float]:
    kms = []
    k = 0.0
    while k < total - 1e-6:
        kms.append(k)
        k += interval
    kms.append(total)
    return kms


def _owned_ranges(kms: list[float]) -> list[tuple[float, float]]:
    """Each checkpoint speaks for the road halfway to its neighbours."""
    out = []
    for i, k in enumerate(kms):
        a = 0.0 if i == 0 else (kms[i - 1] + k) / 2
        b = kms[-1] if i == len(kms) - 1 else (k + kms[i + 1]) / 2
        out.append((a, b))
    return out


@dataclass(frozen=True)
class _Point:
    km: float
    lon: float
    lat: float
    drive_s: float
    owns: tuple[float, float]
    cell: weather.Cell


class _Route:
    """Distance <-> driving time along one route, plus its fixed checkpoints."""

    def __init__(self, raw: RawRoute, req: TripRequest):
        self.raw = raw
        self.policy = req.policy
        max_kmh = req.profile.truck_max_kmh
        self.cum_km = [0.0]
        self.cum_drive_s = [0.0]
        for d, t in zip(raw.seg_distance_m, raw.seg_duration_s):
            self.cum_km.append(self.cum_km[-1] + d / METERS_PER_KM)
            self.cum_drive_s.append(self.cum_drive_s[-1] + eta.capped_duration_s(d, t, max_kmh))
        self.total_km = self.cum_km[-1]
        self.total_drive_s = self.cum_drive_s[-1]
        self.lons = [c[0] for c in raw.coords]
        self.lats = [c[1] for c in raw.coords]
        # Closures this route passes through, with where (km). Timing is checked per departure.
        self.closure_hits: list[tuple[Closure, float]] = []
        for c in req.closures:
            dist, km = nearest_on_line((c.lon, c.lat), raw.coords, self.cum_km)
            if dist <= c.radius_km:
                self.closure_hits.append((c, km))
        self.closure_hits.sort(key=lambda hit: hit[1])
        # City truck bans this route passes through: where it enters and leaves each city (km).
        self.window_hits: list[tuple[TimeWindow, float, float]] = []
        for w in req.time_windows:
            if w.applies_to(req.gross_t) and (span := inside(raw.coords, self.cum_km, (w.lon, w.lat), w.radius_km)):
                self.window_hits.append((w, *span))
        self.window_hits.sort(key=lambda hit: hit[1])
        # Border crossings on this route, with the driving time to each; the wait depends on the hour.
        self.border_hits: list[tuple[Crossing, float]] = []
        for b in req.borders:
            dist, km = nearest_on_line((b.lon, b.lat), raw.coords, self.cum_km)
            if dist <= b.radius_km:
                self.border_hits.append((b, km))
        self.border_hits.sort(key=lambda hit: hit[1])
        self._waits: dict[datetime, list[tuple[float, float]]] = {}
        kms = _checkpoint_kms(self.total_km, req.interval_km)
        self.points = []
        for km, owns in zip(kms, _owned_ranges(kms)):
            lon, lat = self.point(km)
            self.points.append(_Point(km, lon, lat, self.drive_s_at(km), owns, weather.cell_of(lat, lon)))

    def drive_s_at(self, km: float) -> float:
        return interpolate(self.cum_km, self.cum_drive_s, km)

    def km_at_drive(self, drive_s: float) -> float:
        return interpolate(self.cum_drive_s, self.cum_km, drive_s)

    def point(self, km: float) -> Coord:
        return (interpolate(self.cum_km, self.lons, km), interpolate(self.cum_km, self.lats, km))

    def _base(self, departure: datetime, drive_s: float) -> datetime:
        return departure + timedelta(seconds=eta.elapsed_s(drive_s, self.policy))

    def border_waits(self, departure: datetime) -> list[tuple[float, float]]:
        """(driving seconds to the crossing, wait in seconds) per crossing, for this departure."""
        if not self.border_hits:
            return []
        if (hit := self._waits.get(departure)) is not None:
            return hit
        out, waited = [], 0.0
        for crossing, km in self.border_hits:
            at_s = self.drive_s_at(km)
            arrive = self._base(departure, at_s) + timedelta(seconds=waited)
            wait = crossing.wait_min(arrive) * 60.0
            out.append((at_s, wait))
            waited += wait
        self._waits[departure] = out
        return out

    def clock(self, departure: datetime, drive_s: float) -> datetime:
        """Wall-clock time after `drive_s` of driving: rest breaks, plus border waits already behind the truck."""
        waited = sum(w for at_s, w in self.border_waits(departure) if at_s < drive_s)
        return self._base(departure, drive_s) + timedelta(seconds=waited)

    def slice(self, a: float, b: float) -> list[Coord]:
        coords = [self.point(a)]
        coords.extend(c for c, k in zip(self.raw.coords, self.cum_km) if a < k < b)
        coords.append(self.point(b))
        return coords

    def stops(self, departure: datetime) -> list[dict]:
        p = self.policy
        if p is None:
            return []
        out = []
        shift = 0
        while True:
            for kind, at_s, dur_s in (
                ("break", shift * p.shift_s + p.break_after_s, p.break_s),
                ("rest", (shift + 1) * p.shift_s, p.rest_s),
            ):
                if at_s >= self.total_drive_s:
                    return out
                km = self.km_at_drive(at_s)
                arrive = self.clock(departure, at_s)
                lon, lat = self.point(km)
                out.append(
                    {
                        "kind": kind,
                        "km": round(km, 1),
                        "lon": round(lon, 5),
                        "lat": round(lat, 5),
                        "arrive": _iso(arrive),
                        "depart": _iso(arrive + timedelta(seconds=dur_s)),
                        "hours": dur_s / 3600,
                    }
                )
            shift += 1

    def track(self, departure: datetime, stops: list[dict]) -> list[list[float]]:
        """[hours_from_departure, lon, lat] samples, used to place the truck on the slider."""
        kms = []
        k = 0.0
        while k < self.total_km:
            kms.append(k)
            k += TRACK_STEP_KM
        kms.append(self.total_km)
        rows = []
        for km in kms:
            lon, lat = self.point(km)
            rows.append([(self.clock(departure, self.drive_s_at(km)) - departure).total_seconds() / 3600, lon, lat])
        for s in stops:
            for t in (s["arrive"], s["depart"]):
                hours = (datetime.fromisoformat(t.replace("Z", "+00:00")) - departure).total_seconds() / 3600
                rows.append([hours, s["lon"], s["lat"]])
        rows.sort(key=lambda r: r[0])
        return [[round(h, 3), round(lon, 5), round(lat, 5)] for h, lon, lat in rows]


class _Conditions:
    """Forecast readings and their risk for one request, memoised by (cell, hour).

    Routes share cells and the departure scan revisits the same hours many
    times, so each (cell, hour) is read and assessed once.
    """

    def __init__(self, forecasts: dict[weather.Cell, Hourly], req: TripRequest):
        self.forecasts = forecasts
        self.req = req
        self._memo: dict[tuple[weather.Cell, int], tuple[dict, Assessment]] = {}
        self._second: dict[tuple[weather.Cell, int], Risk | None] = {}
        self.now = datetime.now(UTC)

    def tz(self, cell: weather.Cell) -> str:
        hourly = self.forecasts.get(cell)
        return hourly.tz if hourly is not None else self.req.profile.timezone

    def at(self, cell: weather.Cell, when: datetime) -> tuple[dict, Assessment] | None:
        hourly = self.forecasts.get(cell)
        i = hourly.index_at(when) if hourly is not None else None
        if i is None:
            return None
        hit = self._memo.get((cell, i))
        if hit is None:
            wx = hourly.reading(i)
            wx["summary"] = weather.WEATHER_CODES.get(wx["code"], "—")
            hit = (wx, assess(wx, self.req.gross_t, self.req.profile))
            self._memo[(cell, i)] = hit
        return hit

    def confidence(self, cell: weather.Cell, when: datetime, main: Risk) -> str | None:
        """How sure the forecast at this cell and hour is (see confidence.py); None without a second model."""
        hourly = self.forecasts.get(cell)
        second = hourly.second if hourly is not None else None
        i = second.index_at(when) if second is not None else None
        if i is None:
            return None
        if (cell, i) not in self._second:
            self._second[(cell, i)] = assess(second.reading(i), self.req.gross_t, self.req.profile).level
        lead_h = max(0.0, (when - self.now).total_seconds() / 3600)
        return confidence.at_checkpoint(main, self._second[(cell, i)], lead_h)


def _score(route: _Route, cond: _Conditions, departure: datetime, detail: bool) -> tuple[list[dict], dict]:
    """Route summary for one departure, plus per-checkpoint detail when `detail` is set."""
    by_level = {lvl.key: 0.0 for lvl in LEVELS}
    hazard_km = {name: 0.0 for name in FACTORS}
    unknown_km = 0.0
    weighted = 0.0
    max_level: int | None = None
    sure_km = {name: 0.0 for name in confidence.LEVELS}
    checkpoints = []
    for i, pt in enumerate(route.points):
        when = route.clock(departure, pt.drive_s)
        found = cond.at(pt.cell, when)
        length = pt.owns[1] - pt.owns[0]
        if found is not None:
            wx, asmt = found
            level = int(asmt.level)
            by_level[asmt.level.key] += length
            weighted += level * length
            max_level = level if max_level is None else max(max_level, level)
            for name, lvl in asmt.factors.items():
                if lvl >= Risk.HIGH:
                    hazard_km[name] += length
            sure = cond.confidence(pt.cell, when, asmt.level)
            if sure is not None:
                sure_km[sure] += length
        else:
            wx, asmt, sure = None, None, None
            unknown_km += length
        if detail:
            checkpoints.append(
                {
                    "index": i,
                    "km": round(pt.km, 1),
                    "lon": round(pt.lon, 5),
                    "lat": round(pt.lat, 5),
                    "eta": _iso(when),
                    "tz": cond.tz(pt.cell),
                    "hours_from_departure": round((when - departure).total_seconds() / 3600, 2),
                    "weather": wx,
                    "risk": asmt.as_dict() if asmt is not None else None,
                    "confidence": sure,
                    "owns": [round(pt.owns[0], 2), round(pt.owns[1], 2)],
                }
            )
    known_km = route.total_km - unknown_km
    # A closure counts if it is in force when the truck gets there.
    closures = [
        c.public(km) for c, km in route.closure_hits if c.active_at(route.clock(departure, route.drive_s_at(km)))
    ]
    # A city ban counts if it is in force at any moment the truck is inside the city.
    windows = []
    for w, enter_km, leave_km in route.window_hits:
        enter = route.clock(departure, route.drive_s_at(enter_km))
        if (at := w.first_in_force(enter, route.clock(departure, route.drive_s_at(leave_km)))) is not None:
            windows.append(w.public(enter_km, at))
    borders = []
    waited = 0.0
    for (crossing, km), (at_s, wait_s) in zip(route.border_hits, route.border_waits(departure)):
        borders.append(crossing.public(km, route._base(departure, at_s) + timedelta(seconds=waited)))
        waited += wait_s
    summary = {
        "km_by_level": {k: round(v, 1) for k, v in by_level.items()},
        "hazard_km": {k: round(v, 1) for k, v in hazard_km.items() if v > 0},
        "avg_risk": round(weighted / known_km, 3) if known_km > 1e-9 else None,
        "max_level": max_level,
        "unknown_km": round(unknown_km, 1),
        "checkpoint_count": len(route.points),
        "closures": closures,
        "closed": any(c["kind"] == "closed" for c in closures),
        "time_windows": windows,
        "borders": borders,
        "border_wait_min": round(waited / 60),
        "confidence": confidence.for_route(sure_km),
    }
    return checkpoints, summary


def _light(index: int, route: _Route, cond: _Conditions, departure: datetime) -> dict:
    """Just what ranking needs: used for departure what-ifs."""
    _, summary = _score(route, cond, departure, detail=False)
    arrival = route.clock(departure, route.total_drive_s)
    return {
        "id": f"route-{index}",
        "name": f"Route {ROUTE_NAMES[index]}",
        "duration_hours": round((arrival - departure).total_seconds() / 3600, 2),
        "arrival": _iso(arrival),
        "summary": summary,
    }


def _full(index: int, route: _Route, cond: _Conditions) -> dict:
    departure = cond.req.departure
    checkpoints, summary = _score(route, cond, departure, detail=True)
    arrival = route.clock(departure, route.total_drive_s)

    # Colour the line by checkpoint risk, merging neighbours of equal level.
    segments: list[dict] = []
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
            "properties": {"level": s["level"], "from_km": round(s["from"], 1), "to_km": round(s["to"], 1)},
            "geometry": {
                "type": "LineString",
                "coordinates": simplify(route.slice(s["from"], s["to"]), DISPLAY_TOLERANCE_DEG),
            },
        }
        for s in segments
        if s["to"] > s["from"]
    ]

    stops = route.stops(departure)
    for stop in stops:
        nearest = min(checkpoints, key=lambda cp: abs(cp["km"] - stop["km"]))
        stop["tz"] = nearest["tz"]
    raw = route.raw
    return {
        "id": f"route-{index}",
        "name": f"Route {ROUTE_NAMES[index]}",
        "roads": raw.roads[:3],
        "synthetic": raw.synthetic,
        "provider": raw.provider,
        "truck_aware": raw.truck_aware,
        "distance_km": round(route.total_km, 1),
        "driving_hours": round(route.total_drive_s / 3600, 2),
        "duration_hours": round((arrival - departure).total_seconds() / 3600, 2),
        "departure": _iso(departure),
        "arrival": _iso(arrival),
        "origin_tz": checkpoints[0]["tz"],
        "destination_tz": checkpoints[-1]["tz"],
        "geometry": [[round(x, 5), round(y, 5)] for x, y in simplify(raw.coords, DISPLAY_TOLERANCE_DEG)],
        "corridor": [[round(x, 3), round(y, 3)] for x, y in simplify(raw.coords, CORRIDOR_TOLERANCE_DEG)],
        "segments": {"type": "FeatureCollection", "features": seg_features},
        "checkpoints": checkpoints,
        "stops": stops,
        "track": route.track(departure, stops),
        "summary": summary,
    }


def _option(routes: list[_Route], cond: _Conditions, offset: int) -> dict:
    """The best route if the truck leaves `offset` hours after the requested time."""
    departure = cond.req.departure + timedelta(hours=offset)
    scored = [_light(i, r, cond, departure) for i, r in enumerate(routes)]
    rec = recommend(scored)
    best = next(r for r in scored if r["id"] == (rec["route_id"] or rec["ranking"][0]))
    return {
        "offset_hours": offset,
        "departure": _iso(departure),
        "route_id": best["id"],
        "route_name": best["name"],
        "safe": rec["status"] == "ok",
        "arrival": best["arrival"],
        "duration_hours": best["duration_hours"],
        "max_level": best["summary"]["max_level"],
        "km_by_level": best["summary"]["km_by_level"],
        "avg_risk": best["summary"]["avg_risk"],
        "complete": best["summary"]["unknown_km"] == 0,
        "_rank": rank_key({"summary": best["summary"], "duration_hours": best["duration_hours"]})[:5],
    }


def _public(option: dict) -> dict:
    return {k: v for k, v in option.items() if not k.startswith("_")}


def departures(routes: list[_Route], cond: _Conditions) -> tuple[list[dict], dict | None]:
    """Fixed what-if departures, and the safest departure in the next 48 hours.

    Checkpoints sit at the same places whatever the departure time, so the
    forecasts already fetched cover every option: no extra API calls. The
    best departure is the safest fully-forecast hour; ties go to the earliest.
    """
    hours = sorted({*range(BEST_DEPARTURE_SCAN_H + 1), *DEPARTURE_OFFSETS_H})
    scan = {h: _option(routes, cond, h) for h in hours}
    options = [_public(scan[h]) for h in DEPARTURE_OFFSETS_H]

    complete = [o for o in scan.values() if o["complete"]]
    if not complete:
        return options, None
    best = min(complete, key=lambda o: (o["_rank"], o["offset_hours"]))
    now = scan[0]
    return options, {**_public(best), "improves_on_now": best["offset_hours"] > 0 and best["_rank"] < now["_rank"]}


def plan(req: TripRequest) -> dict:
    raws = route_service.fetch_routes(req.origin, req.destination, req.vehicle)
    routes = [_Route(raw, req) for raw in raws]

    # One forecast lookup for every checkpoint on every route.
    cond = _Conditions(weather.get_hourly([pt.cell for r in routes for pt in r.points], req.weather_max_age_s), req)

    full = [_full(i, r, cond) for i, r in enumerate(routes)]
    options, best_departure = departures(routes, cond)
    return {
        "request": {
            "origin": list(req.origin),
            "destination": list(req.destination),
            "departure": _iso(req.departure),
            "vehicle": {k: v for k, v in asdict(req.vehicle).items() if v is not None},
            "interval_km": req.interval_km,
            "rest_stops": req.rest_stops,
            "region": req.profile.code,
        },
        "region": req.profile.as_dict(),
        "routes": full,
        "recommendation": recommend(full),
        "departure_options": options,
        "best_departure": best_departure,
    }
