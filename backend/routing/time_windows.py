"""City truck time windows: hours when heavy trucks may not be inside a city.

Cities in the markets Lanecast serves keep heavy trucks out at busy hours
(Karachi, Lahore, Dubai, Riyadh and others), and the rules change with local
notifications. Staff keep them in the admin (`TruckTimeWindow`), each with its
source. The planner gets plain `TimeWindow` values in the `TripRequest` and
reports when a route would be inside one while it is in force. Ranking is not
changed: a ban is a reason to leave at another time, and the departure options
already show the times that avoid it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .geo import Coord

SEARCH_MARGIN_DEG = 1.0  # cities sit at or near a trip's ends, or on the way
MAX_PER_PLAN = 50
STEP = timedelta(minutes=5)  # how finely a pass through a city is checked
MAX_PASS = timedelta(hours=12)
ALL_DAYS = "1111111"  # Monday to Sunday


def in_window(when: datetime, tz: str, start: time, end: time, days: str = ALL_DAYS) -> bool:
    """Whether `when` falls in a daily local-time window that starts on the given weekdays."""
    local = when.astimezone(ZoneInfo(tz))
    t, day = local.time(), local.weekday()
    if start < end:
        return days[day] == "1" and start <= t < end
    # Past midnight: the evening part starts today, the early part started yesterday.
    return (days[day] == "1" and t >= start) or (days[(day - 1) % 7] == "1" and t < end)


@dataclass(frozen=True)
class TimeWindow:
    id: str
    name: str
    lon: float
    lat: float
    radius_km: float
    tz: str
    start: time
    end: time  # earlier than start: the window runs past midnight
    days: str = ALL_DAYS  # "1" for each weekday (Monday first) the window starts on
    min_weight_t: float = 0.0
    note: str = ""

    def applies_to(self, gross_t: float) -> bool:
        return gross_t >= self.min_weight_t

    def in_force(self, when: datetime) -> bool:
        return in_window(when, self.tz, self.start, self.end, self.days)

    def first_in_force(self, enter: datetime, leave: datetime) -> datetime | None:
        """The first moment between entering and leaving the city that the window is in force."""
        leave = min(leave, enter + MAX_PASS)
        when = enter
        while when < leave:
            if self.in_force(when):
                return when
            when += STEP
        return leave if self.in_force(leave) else None

    def public(self, km: float, at: datetime) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "km": round(km, 1),
            "at": at.isoformat().replace("+00:00", "Z"),
            "tz": self.tz,
            "hours": f"{self.start:%H:%M}–{self.end:%H:%M}",
            "every_day": self.days == ALL_DAYS,
            "min_weight_t": self.min_weight_t,
            "note": self.note,
        }


def for_trip(a: Coord, b: Coord) -> tuple[TimeWindow, ...]:
    """Windows in force around a trip's ends or between them."""
    from .models import TruckTimeWindow  # the planner and its tests never touch the database

    lo_lon, hi_lon = min(a[0], b[0]) - SEARCH_MARGIN_DEG, max(a[0], b[0]) + SEARCH_MARGIN_DEG
    lo_lat, hi_lat = min(a[1], b[1]) - SEARCH_MARGIN_DEG, max(a[1], b[1]) + SEARCH_MARGIN_DEG
    rows = TruckTimeWindow.objects.filter(
        is_active=True, lon__gte=lo_lon, lon__lte=hi_lon, lat__gte=lo_lat, lat__lte=hi_lat
    )[:MAX_PER_PLAN]
    return tuple(row.as_window() for row in rows)
