"""Stand-in routing and weather for load tests: plausible answers, a set delay, no network.

A load test must measure our own server, not hammer the free public services we rely on. These providers
answer like OSRM and Open-Meteo do (a few routes; seven days of hourly forecast), after STUB_LATENCY_MS,
so the planner, risk engine, cache and database do their real work. A system check refuses them outside
development and tests.
"""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime, timedelta

from django.conf import settings

from ..geo import Coord, haversine_km
from .base import (
    Cell,
    Hourly,
    RawRoute,
    RoutingProvider,
    Stop,
    StopsFound,
    StopsProvider,
    VehicleProfile,
    WeatherProvider,
)

STEP_KM = 2.0
KMH = 60.0
HOURS = 7 * 24


def _pause() -> None:
    if settings.STUB_LATENCY_MS > 0:
        time.sleep(settings.STUB_LATENCY_MS / 1000)


def _line(a: Coord, b: Coord, bend: float) -> list[Coord]:
    """From a to b, bowed sideways by `bend` (a fraction of the length) so alternatives differ."""
    n = max(2, int(haversine_km(a, b) / STEP_KM))
    dx, dy = b[0] - a[0], b[1] - a[1]
    out = []
    for i in range(n + 1):
        t = i / n
        off = bend * math.sin(math.pi * t)
        out.append((a[0] + dx * t - dy * off, a[1] + dy * t + dx * off))
    return out


class StubRouter(RoutingProvider):
    name = "stub"

    def route(
        self, points: list[Coord], alternatives: int, vehicle: VehicleProfile | None = None, timeout=None
    ) -> list[RawRoute]:
        _pause()
        routes = []
        for k, bend in enumerate((0.0, 0.06, -0.09)[: max(1, alternatives)]):
            coords: list[Coord] = []
            for a, b in zip(points, points[1:]):
                leg = _line(a, b, bend)
                coords.extend(leg if not coords else leg[1:])
            seg_d = [haversine_km(p, q) * 1000 for p, q in zip(coords, coords[1:])]
            seg_t = [d / (KMH / 3.6) for d in seg_d]
            routes.append(
                RawRoute(
                    coords=coords,
                    seg_distance_m=seg_d,
                    seg_duration_s=seg_t,
                    distance_m=sum(seg_d),
                    duration_s=sum(seg_t),
                    roads=[f"S-{k + 1}"],
                    provider=self.name,
                )
            )
        return routes


class StubWeather(WeatherProvider):
    name = "stub"

    def get_hourly(self, cells: list[Cell], max_age_s: int | None = None) -> dict[Cell, Hourly]:
        _pause()
        start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
        out = {}
        for lat, lon in cells:
            # Weather that varies by place and hour, so the risk engine sees real spread.
            wave = [math.sin((h + lat * 7 + lon * 3) / 9) for h in range(HOURS)]
            out[(lat, lon)] = Hourly(
                start=start,
                wind_kmh=[18 + 22 * max(0.0, w) for w in wave],
                gust_kmh=[28 + 35 * max(0.0, w) for w in wave],
                rain_mm=[max(0.0, 6 * w - 3) for w in wave],
                snow_cm=[0.0] * HOURS,
                temp_c=[30 + 8 * w for w in wave],
                visibility_m=[20_000 - 18_500 * max(0.0, w - 0.4) for w in wave],
                code=[61 if w > 0.6 else 0 for w in wave],
                dust_ugm3=[40 + 300 * max(0.0, w - 0.5) for w in wave],
                tz="UTC",
            )
        return out


class StubStops(StopsProvider):
    """A fuel station every ~60 km and a rest area every ~200 km, on the line itself."""

    name = "stub"

    def near_line(self, line: list[Coord], radius_m: int) -> StopsFound:
        _pause()
        out, run = [], 0.0
        for a, b in zip(line, line[1:]):
            run += haversine_km(a, b)
            if run >= 60:
                out.append(Stop(kind="fuel", name="Stub fuel", lat=b[1], lon=b[0], truck_ok=True))
                if len(out) % 3 == 0:
                    out.append(Stop(kind="rest_area", name="Stub rest area", lat=b[1], lon=b[0]))
                run = 0.0
        return StopsFound(out)
