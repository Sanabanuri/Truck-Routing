"""Road closures and restrictions the planner must respect.

Closures are entered by platform admins (Django admin): a point on the road, a radius,
and a time window. The planner only sees plain `Closure` values handed to it in the
`TripRequest`, so it stays free of database access; `active_near()` loads them.

- `closed`: the road is shut. A route through it while it is shut is ranked last,
  whatever the weather.
- `restricted` / `incident`: shown on the route as a warning; ranking is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .geo import Coord

KINDS = ("closed", "restricted", "incident")
MAX_RADIUS_KM = 50.0
# Routes bow away from the straight line; look this far (degrees) around the trip's
# end points for closures that could touch one of them.
SEARCH_MARGIN_DEG = 3.0
MAX_PER_PLAN = 200


@dataclass(frozen=True)
class Closure:
    id: str
    kind: str
    name: str
    road: str
    note: str
    lon: float
    lat: float
    radius_km: float
    starts_at: datetime
    ends_at: datetime | None

    def active_at(self, when: datetime) -> bool:
        return self.starts_at <= when and (self.ends_at is None or when < self.ends_at)

    def public(self, km: float) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "road": self.road,
            "note": self.note,
            "km": round(km, 1),
            "until": self.ends_at.isoformat().replace("+00:00", "Z") if self.ends_at else None,
        }


# A plan looks at departures up to 48 h later, each taking up to a few days on the road.
PLAN_WINDOW = timedelta(days=5)
UPCOMING = timedelta(days=2)  # what the map shows


def for_trip(a: Coord, b: Coord, departure: datetime) -> tuple[Closure, ...]:
    return active_near(a, b, departure, departure + PLAN_WINDOW)


def active_near(a: Coord, b: Coord, start: datetime, end: datetime) -> tuple[Closure, ...]:
    """Closures that are, or will be, in force between `start` and `end` around a trip."""
    from .models import RoadClosure  # the planner and its tests never touch the database

    lo_lon, hi_lon = min(a[0], b[0]) - SEARCH_MARGIN_DEG, max(a[0], b[0]) + SEARCH_MARGIN_DEG
    lo_lat, hi_lat = min(a[1], b[1]) - SEARCH_MARGIN_DEG, max(a[1], b[1]) + SEARCH_MARGIN_DEG
    rows = RoadClosure.objects.in_force_between(start, end).filter(
        lon__gte=lo_lon, lon__lte=hi_lon, lat__gte=lo_lat, lat__lte=hi_lat
    )[:MAX_PER_PLAN]
    return tuple(row.as_closure() for row in rows)
