"""The fleet's day at a glance: what's moving, what needs a decision, where the weather is."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from orgs.models import Organization

from .models import RoadReport, Trip

AHEAD = timedelta(hours=48)  # planned trips this close count as active, as for monitoring
JUST_LEFT = timedelta(hours=1)
MAX_ACTIVE = 500  # what one screen can show; a bigger fleet filters the trip list instead
LIST_SIZE = 6
LEVEL_KEYS = ("low", "moderate", "high", "severe", "no_travel")


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError({"tz": "Unknown time zone."}) from None


def _level(trip: Trip) -> int | None:
    return ((trip.summary or {}).get("watch") or {}).get("level")


def _pin(trip: Trip) -> dict:
    watch = (trip.summary or {}).get("watch") or {}
    return {
        "id": str(trip.id),
        "reference": trip.reference,
        "status": trip.status,
        "level": watch.get("level"),
        "origin": [trip.origin_lon, trip.origin_lat],
        "destination": [trip.destination_lon, trip.destination_lat],
        "origin_label": trip.origin_label,
        "destination_label": trip.destination_label,
        "watch": [watch["lon"], watch["lat"]] if watch.get("lon") is not None else None,
        "departure": trip.departure,
    }


def open_reports(qs):
    """Reports not yet resolved and recent enough to still be true."""
    since = timezone.now() - timedelta(hours=RoadReport.LIFETIME_HOURS)
    return qs.filter(resolved_at__isnull=True, created_at__gte=since)


def build(org: Organization, tz: ZoneInfo, *, now: datetime | None = None) -> dict:
    now = now or timezone.now()
    today = now.astimezone(tz).date()
    day_start = datetime.combine(today, time.min, tz)
    day_end = day_start + timedelta(days=1)

    trips = Trip.objects.filter(organization=org)
    active = list(
        trips.filter(
            Q(status=Trip.Status.IN_PROGRESS)
            | Q(status=Trip.Status.PLANNED, departure__gte=now - JUST_LEFT, departure__lte=now + AHEAD)
        )
        .select_related("vehicle", "driver", "approval_by", "created_by")
        .order_by("departure")[:MAX_ACTIVE]
    )

    by_level = dict.fromkeys(LEVEL_KEYS, 0)
    unchecked = 0
    for trip in active:
        level = _level(trip)
        if level is None:
            unchecked += 1
        else:
            by_level[LEVEL_KEYS[level]] += 1

    attention = sorted(
        (t for t in active if (_level(t) or 0) >= 2),
        key=lambda t: (-(_level(t) or 0), t.departure),
    )
    pending = trips.filter(status=Trip.Status.PLANNED, approval=Trip.Approval.PENDING)
    return {
        "now": now,
        "today": today.isoformat(),
        "counts": {
            "on_road": sum(t.status == Trip.Status.IN_PROGRESS for t in active),
            "leaving_today": trips.filter(
                status=Trip.Status.PLANNED, departure__gte=day_start, departure__lt=day_end
            ).count(),
            "attention": len(attention),
            "awaiting_approval": pending.count(),
            "finished_today": trips.filter(
                status=Trip.Status.COMPLETED, updated_at__gte=day_start, updated_at__lt=day_end
            ).count(),
        },
        "risk_ahead": {**by_level, "unchecked": unchecked},
        "attention": attention[:LIST_SIZE],
        "next_departures": [t for t in active if t.status == Trip.Status.PLANNED and t.departure >= now][:LIST_SIZE],
        "approvals": list(pending.select_related("vehicle", "driver").order_by("departure")[:LIST_SIZE]),
        "map": [_pin(t) for t in active],
        "road_reports": list(
            open_reports(RoadReport.objects.filter(organization=org)).select_related("trip", "reported_by")[
                : LIST_SIZE * 2
            ]
        ),
        "truncated": len(active) == MAX_ACTIVE,
        "setup": setup(org),
    }


def setup(org: Organization) -> dict[str, bool]:
    """The first steps of a new company, for the getting-started checklist (done once each is true)."""
    from orgs.models import Invitation, Membership

    from .models import Driver, Vehicle

    return {
        "vehicle": Vehicle.objects.filter(organization=org).exists(),
        "driver": Driver.objects.filter(organization=org).exists(),
        "trip": Trip.objects.filter(organization=org, summary__isnull=False).exists(),
        "team": Membership.objects.filter(organization=org).count() > 1
        or Invitation.objects.filter(organization=org).exists(),
    }
