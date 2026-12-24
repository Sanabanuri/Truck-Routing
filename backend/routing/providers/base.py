"""Provider interfaces and the data they exchange with the engine.

The planner, heatmap and views talk only to these types. Each external service
(OSRM, Valhalla, Open-Meteo, Photon, ...) implements one interface, and
settings choose which implementation runs, so moving from a free public API
to a self-hosted or commercial one is a configuration change.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar

from ..geo import Coord

# --- Routing ------------------------------------------------------------------


@dataclass
class RawRoute:
    """One drivable route, before weather and risk are applied."""

    coords: list[Coord]
    seg_distance_m: list[float]  # one per consecutive coordinate pair
    seg_duration_s: list[float]
    distance_m: float
    duration_s: float
    roads: list[str] = field(default_factory=list)
    synthetic: bool = False  # built through a via point, not a provider alternative
    provider: str = ""  # name of the routing provider that produced it
    truck_aware: bool = False  # the provider honoured the vehicle's limits


@dataclass(frozen=True)
class VehicleProfile:
    """Truck dimensions for truck-aware routers. Unknown values stay None."""

    gross_weight_t: float | None = None  # total vehicle weight, metric tonnes
    axle_load_t: float | None = None
    height_m: float | None = None
    width_m: float | None = None
    length_m: float | None = None
    axle_count: int | None = None
    hazmat: bool = False

    def cache_key(self) -> str:
        return ",".join(f"{k}={v}" for k, v in asdict(self).items() if v not in (None, False))


# --- Weather ------------------------------------------------------------------

CELL_DEG = 0.1  # forecasts are looked up per 0.1° cell (~11 km)
FLOOD_WINDOW_H = 6  # hours of rain summed for the flood factor

Cell = tuple[float, float]  # (lat, lon), rounded to CELL_DEG


def cell_of(lat: float, lon: float) -> Cell:
    return (round(round(lat / CELL_DEG) * CELL_DEG, 2), round(round(lon / CELL_DEG) * CELL_DEG, 2))


def _num(v) -> float:
    return float(v) if v is not None else 0.0


def _opt(series: list | None, i: int) -> float | None:
    """A reading that may be missing; None means unknown, not zero."""
    if series is None or i >= len(series) or series[i] is None:
        return None
    return float(series[i])


@dataclass
class Hourly:
    """A cell's hourly forecast in the engine's units (metric).

    Every list is indexed by hours since `start`. `dust_ugm3` comes from a
    separate air-quality feed and may be None (feed down) or shorter.
    """

    start: datetime  # UTC, top of the hour, index 0
    wind_kmh: list[float]
    gust_kmh: list[float]
    rain_mm: list[float]  # liquid precipitation in the hour (rain + showers)
    snow_cm: list[float]
    temp_c: list[float | None]
    visibility_m: list[float | None]
    code: list[int]  # WMO weather code
    dust_ugm3: list[float | None] | None = None
    tz: str = "UTC"  # IANA time zone of the cell
    # Dew point, °C: with temperature and wind it tells of radiation fog where a model's own
    # visibility misses it (Punjab winter fog). None when the provider has no dew point.
    dew_point_c: list[float | None] | None = None
    # The same hours from a second, independent weather model, when the provider has one. Comparing
    # the two gives the forecast's confidence: where they disagree, the forecast is less certain.
    second: Hourly | None = None

    def index_at(self, when: datetime) -> int | None:
        """Nearest forecast hour to `when`, or None if outside the forecast."""
        idx = round((when - self.start).total_seconds() / 3600)
        if 0 <= idx < len(self.wind_kmh):
            return idx
        return None

    def at(self, when: datetime) -> dict | None:
        i = self.index_at(when)
        return None if i is None else self.reading(i)

    def reading(self, i: int) -> dict:
        """The forecast for hour `i` (0 <= i < len) in the engine's units."""
        window = self.rain_mm[max(0, i - FLOOD_WINDOW_H + 1) : i + 1]
        return {
            "time": (self.start + timedelta(hours=i)).isoformat().replace("+00:00", "Z"),
            "wind_kmh": _num(self.wind_kmh[i]),
            "gust_kmh": _num(self.gust_kmh[i]),
            "rain_mm_hr": _num(self.rain_mm[i]),
            "snow_cm_hr": _num(self.snow_cm[i]),
            "temp_c": _opt(self.temp_c, i),
            "visibility_m": _opt(self.visibility_m, i),
            "dew_point_c": _opt(self.dew_point_c, i),
            "dust_ugm3": _opt(self.dust_ugm3, i),
            "flood_mm_6h": round(sum(_num(v) for v in window), 1),
            "code": int(self.code[i] or 0),
        }


# --- Interfaces ---------------------------------------------------------------


class Provider(ABC):
    name: ClassVar[str]

    def is_configured(self) -> bool:
        """False when required settings (a URL, a key) are missing; the provider is then skipped."""
        return True


class RoutingProvider(Provider):
    truck_aware: ClassVar[bool] = False  # honours VehicleProfile limits

    @abstractmethod
    def route(
        self,
        points: list[Coord],
        alternatives: int,
        vehicle: VehicleProfile | None = None,
        timeout: float | None = None,
    ) -> list[RawRoute]:
        """Routes through `points` in order, fastest first.

        `alternatives` is the total number of routes wanted; providers return
        fewer when they have none. `timeout` (seconds) caps the request below
        the provider's own default. Raise ProviderError on failure (status 422
        when no route exists).
        """


class WeatherProvider(Provider):
    @abstractmethod
    def get_hourly(self, cells: list[Cell], max_age_s: int | None = None) -> dict[Cell, Hourly]:
        """Hourly forecast for each cell, covering at least the next 7 days.

        `max_age_s` refuses a cached copy older than that: trip monitoring asks for fresh weather so
        a change reaches people within minutes, not a cache lifetime later.
        """


class GeocodingProvider(Provider):
    @abstractmethod
    def search(self, query: str, limit: int = 6) -> list[dict]:
        """Places matching `query`: [{"name", "region", "lat", "lon"}]."""


# --- Places along a route ------------------------------------------------------

STOP_KINDS = ("fuel", "rest_area", "weighbridge")


@dataclass(frozen=True)
class Stop:
    """A place a truck may stop at, from OpenStreetMap."""

    kind: str  # one of STOP_KINDS
    name: str
    lat: float
    lon: float
    truck_ok: bool | None = None  # OSM says trucks (HGV) are served; None = not tagged


@dataclass(frozen=True)
class StopsFound:
    stops: list[Stop]
    complete: bool = True  # False: the source capped its answer, so some stops are missing


class StopsProvider(Provider):
    @abstractmethod
    def near_line(self, line: list[Coord], radius_m: int) -> StopsFound:
        """Fuel stations, rest areas and weighbridges within `radius_m` of the line."""
