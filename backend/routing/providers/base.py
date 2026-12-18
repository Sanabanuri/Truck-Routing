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

CELL_DEG = 0.1  # forecasts are looked up per 0.1° cell (~7 mi / 11 km)

Cell = tuple[float, float]  # (lat, lon), rounded to CELL_DEG


def cell_of(lat: float, lon: float) -> Cell:
    return (round(round(lat / CELL_DEG) * CELL_DEG, 2), round(round(lon / CELL_DEG) * CELL_DEG, 2))


def _num(v) -> float:
    return float(v) if v is not None else 0.0


@dataclass
class Hourly:
    """A cell's hourly forecast in the engine's units (mph, inches per hour)."""

    start: datetime  # UTC, top of the hour, index 0
    wind_mph: list[float]
    gust_mph: list[float]
    rain_in: list[float]
    snow_in: list[float]
    code: list[int]  # WMO weather code

    def index_at(self, when: datetime) -> int | None:
        """Nearest forecast hour to `when`, or None if outside the forecast."""
        idx = round((when - self.start).total_seconds() / 3600)
        if 0 <= idx < len(self.wind_mph):
            return idx
        return None

    def at(self, when: datetime) -> dict | None:
        i = self.index_at(when)
        if i is None:
            return None
        return {
            "time": (self.start + timedelta(hours=i)).isoformat().replace("+00:00", "Z"),
            "wind_mph": _num(self.wind_mph[i]),
            "gust_mph": _num(self.gust_mph[i]),
            "rain_in_hr": _num(self.rain_in[i]),
            "snow_in_hr": _num(self.snow_in[i]),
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
    def route(self, points: list[Coord], alternatives: int, vehicle: VehicleProfile | None = None) -> list[RawRoute]:
        """Routes through `points` in order, fastest first.

        `alternatives` is the total number of routes wanted; providers return
        fewer when they have none. Raise ProviderError on failure (status 422
        when no route exists).
        """


class WeatherProvider(Provider):
    @abstractmethod
    def get_hourly(self, cells: list[Cell]) -> dict[Cell, Hourly]:
        """Hourly forecast for each cell, covering at least the next 7 days."""


class GeocodingProvider(Provider):
    @abstractmethod
    def search(self, query: str, limit: int = 6) -> list[dict]:
        """Places matching `query`: [{"name", "region", "lat", "lon"}]."""
