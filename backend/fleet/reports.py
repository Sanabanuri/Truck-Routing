"""Trip reports: a summary over a period, and every trip as CSV for the fleet's own tools."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError

from .models import Trip

MAX_DAYS = 366
DEFAULT_DAYS = 30
MAX_ROWS = 20_000
LEVELS = ("Low", "Moderate", "High", "Severe", "No travel")
# Spreadsheet apps run cells that start with these as formulas (CSV injection).
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def period(params, tz: ZoneInfo, today: date) -> tuple[date, date, datetime, datetime]:
    def day(key: str) -> date | None:
        raw = params.get(key)
        if not raw:
            return None
        value = parse_date(raw) if len(raw) <= 10 else None
        if value is None:
            raise ValidationError({key: "Dates look like 2027-01-31."})
        return value

    end = day("to") or today
    start = day("from") or end - timedelta(days=DEFAULT_DAYS - 1)
    if start > end:
        raise ValidationError({"from": "The start is after the end."})
    if (end - start).days >= MAX_DAYS:
        raise ValidationError({"from": f"Choose at most {MAX_DAYS} days."})
    return start, end, datetime.combine(start, time.min, tz), datetime.combine(end + timedelta(days=1), time.min, tz)


def _route(trip: Trip) -> dict:
    return (trip.summary or {}).get("route") or {}


def summary(trips: QuerySet[Trip]) -> dict:
    status = dict.fromkeys(Trip.Status.values, 0)
    by_max = dict.fromkeys(("low", "moderate", "high", "severe", "no_travel", "unchecked"), 0)
    km = risky_km = 0.0
    approvals = {"approved": 0, "rejected": 0, "pending": 0}
    for trip in trips.only("status", "summary", "approval").iterator(chunk_size=500):
        status[trip.status] += 1
        route = _route(trip)
        level = route.get("max_level")
        by_max[("low", "moderate", "high", "severe", "no_travel")[level] if level is not None else "unchecked"] += 1
        if trip.status != Trip.Status.CANCELLED:
            km += route.get("distance_km") or 0
            kb = route.get("km_by_level") or {}
            risky_km += sum(kb.get(k) or 0 for k in ("high", "severe", "no_travel"))
        if trip.approval in approvals:
            approvals[trip.approval] += 1
    return {
        "trips": sum(status.values()),
        "by_status": status,
        "by_max_level": by_max,
        "distance_km": round(km, 1),
        "risky_km": round(risky_km, 1),
        "approvals": approvals,
    }


def _cell(value) -> str:
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(FORMULA_START) else text


class _Echo:
    def write(self, value: str) -> str:
        return value


HEADER = [
    "Reference", "Status", "Departure", "Time zone", "From", "To", "Vehicle", "Registration", "Driver",
    "Distance (km)", "Duration (h)", "Highest risk", "High km", "Severe km", "No travel km", "Risk ahead",
    "Truck routing", "Approval", "Approved by", "Planned at",
]  # fmt: skip


def csv_rows(trips: QuerySet[Trip], tz: ZoneInfo) -> Iterator[str]:
    writer = csv.writer(_Echo())
    yield "\ufeff"  # BOM: Excel then reads Urdu and Arabic names as UTF-8
    yield writer.writerow(HEADER)
    rows = trips.select_related("vehicle", "driver", "approval_by").order_by("departure")[:MAX_ROWS]
    for t in rows.iterator(chunk_size=500):
        route = _route(t)
        kb = route.get("km_by_level") or {}
        level = route.get("max_level")
        ahead = ((t.summary or {}).get("watch") or {}).get("level")
        yield writer.writerow(
            [
                _cell(v)
                for v in (
                    t.reference,
                    t.get_status_display(),
                    t.departure.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
                    str(tz),
                    t.origin_label,
                    t.destination_label,
                    t.vehicle.name,
                    t.vehicle.registration,
                    t.driver.name if t.driver else "",
                    route.get("distance_km", ""),
                    route.get("duration_hours", ""),
                    LEVELS[level] if level is not None else "",
                    kb.get("high", ""),
                    kb.get("severe", ""),
                    kb.get("no_travel", ""),
                    LEVELS[ahead] if ahead is not None else "",
                    {True: "Yes", False: "No"}.get(route.get("truck_aware"), ""),
                    t.get_approval_display() if t.approval else "",
                    t.approval_by.display_name if t.approval_by else "",
                    t.planned_at.astimezone(tz).strftime("%Y-%m-%d %H:%M") if t.planned_at else "",
                )
            ]
        )
