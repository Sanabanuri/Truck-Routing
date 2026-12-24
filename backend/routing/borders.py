"""Border crossings: how long a truck can expect to wait, by the hour it arrives.

There is no free live feed of queue lengths at Torkham, Chaman, Wagah, Al Ghuwaifat, Al Batha
or the other crossings trucks use, so staff keep an estimate per crossing in the admin
(`BorderCrossing`): the usual wait, and a longer one for the busy hours, each with its source.
The planner adds the wait at the hour the truck gets there, so every time after the border
(checkpoints, rest stops, arrival) moves with it, and a route or departure that meets the
busy hours ranks as the slower one it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

from .geo import Coord
from .time_windows import ALL_DAYS, in_window

SEARCH_MARGIN_DEG = 1.0
MAX_PER_PLAN = 20


@dataclass(frozen=True)
class Crossing:
    id: str
    name: str
    lon: float
    lat: float
    radius_km: float
    tz: str
    usual_min: int
    busy_min: int | None = None  # None: no busy hours entered
    busy_start: time | None = None
    busy_end: time | None = None
    busy_days: str = ALL_DAYS
    note: str = ""

    def busy(self, when: datetime) -> bool:
        if self.busy_min is None or self.busy_start is None or self.busy_end is None:
            return False
        return in_window(when, self.tz, self.busy_start, self.busy_end, self.busy_days)

    def wait_min(self, when: datetime) -> int:
        return self.busy_min if self.busy(when) and self.busy_min is not None else self.usual_min

    def public(self, km: float, at: datetime) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "km": round(km, 1),
            "at": at.isoformat().replace("+00:00", "Z"),
            "tz": self.tz,
            "wait_min": self.wait_min(at),
            "busy": self.busy(at),
            "usual_min": self.usual_min,
            "note": self.note,
        }


def for_trip(a: Coord, b: Coord) -> tuple[Crossing, ...]:
    """Crossings around a trip's ends or between them."""
    from .models import BorderCrossing  # the planner and its tests never touch the database

    lo_lon, hi_lon = min(a[0], b[0]) - SEARCH_MARGIN_DEG, max(a[0], b[0]) + SEARCH_MARGIN_DEG
    lo_lat, hi_lat = min(a[1], b[1]) - SEARCH_MARGIN_DEG, max(a[1], b[1]) + SEARCH_MARGIN_DEG
    rows = BorderCrossing.objects.filter(
        is_active=True, lon__gte=lo_lon, lon__lte=hi_lon, lat__gte=lo_lat, lat__lte=hi_lat
    )[:MAX_PER_PLAN]
    return tuple(row.as_crossing() for row in rows)
