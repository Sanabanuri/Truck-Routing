"""Small builders shared by the tests (no network, no database)."""

from __future__ import annotations

from datetime import datetime

from routing.providers.base import Hourly, RawRoute

KM = 1000.0


def calm(**over) -> dict:
    """One hour of calm weather in the engine's `Hourly.at()` shape."""
    wx = {
        "wind_kmh": 10.0,
        "gust_kmh": 15.0,
        "rain_mm_hr": 0.0,
        "snow_cm_hr": 0.0,
        "temp_c": 25.0,
        "visibility_m": 20_000.0,
        "dust_ugm3": 20.0,
        "flood_mm_6h": 0.0,
        "code": 0,
    }
    wx.update(over)
    return wx


def hourly(start: datetime, hours: int = 200, tz: str = "UTC", **series) -> Hourly:
    """A forecast of `hours` hours; any series can be overridden with a list or a constant."""

    def s(name, default):
        v = series.get(name, default)
        return list(v) if isinstance(v, list) else [v] * hours

    return Hourly(
        start=start,
        wind_kmh=s("wind_kmh", 10.0),
        gust_kmh=s("gust_kmh", 15.0),
        rain_mm=s("rain_mm", 0.0),
        snow_cm=s("snow_cm", 0.0),
        temp_c=s("temp_c", 25.0),
        visibility_m=s("visibility_m", 20_000.0),
        code=s("code", 0),
        dust_ugm3=s("dust_ugm3", 20.0),
        tz=tz,
    )


def straight_route(km: float, kmh: float, lat: float = 30.0, lon0: float = 70.0) -> RawRoute:
    """A due-east line split into 1 km segments, driven at `kmh`."""
    import math

    deg_per_km = 1 / (111.2 * math.cos(math.radians(lat)))
    n = int(km)
    coords = [(lon0 + i * deg_per_km, lat) for i in range(n + 1)]
    return RawRoute(
        coords=coords,
        seg_distance_m=[KM] * n,
        seg_duration_s=[3600 / kmh] * n,
        distance_m=KM * n,
        duration_s=3600 / kmh * n,
        roads=["M-2"],
    )
