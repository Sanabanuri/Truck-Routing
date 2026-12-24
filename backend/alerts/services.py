"""Deciding when a trip's new plan is worth an alert, and who hears about it."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fleet.models import Trip
from fleet.services import ON_ROAD_LOOKBACK
from orgs.models import Membership
from orgs.roles import ALERT_ROLES
from routing.risk import Risk

from .models import Alert, Notification

log = logging.getLogger(__name__)

# Trips on the road or leaving within NEAR are re-checked every NEAR_EVERY with weather no older than
# FRESH_WEATHER_S, so a change in their forecast reaches people within 15 minutes (beat every 5 min:
# at most one 10-minute interval plus one stale fetch; see ADR-0004). Trips further out are re-checked
# hourly: a forecast two days ahead isn't acted on within minutes, and the free weather tier is shared.
RECHECK_EVERY = timedelta(hours=1)
NEAR = timedelta(hours=12)
NEAR_EVERY = timedelta(minutes=10)
FRESH_WEATHER_S = 4 * 60
BEAT = timedelta(minutes=5)
# Planned trips are watched from two days out: beyond that a forecast shifts too much to act on.
WATCH_AHEAD = timedelta(hours=48)
# A level that flips back and forth between checks alerts once, not every hour.
REPEAT_QUIET = timedelta(hours=3)


def level_of(summary: dict | None) -> int | None:
    """The worst risk still ahead in a stored trip summary."""
    if not summary:
        return None
    watch = summary.get("watch")
    if watch is not None:
        return watch.get("level")
    if "watch" in summary:  # planned with Phase 3: nothing left ahead
        return None
    route = summary.get("route")  # stored before Phase 3: the whole route's worst
    return route.get("max_level") if route else None


def _decide(old: int, new: int) -> tuple[str, str] | None:
    if new > old and new >= Risk.MODERATE:
        severity = (
            Alert.Severity.CRITICAL
            if new >= Risk.SEVERE
            else Alert.Severity.WARNING
            if new >= Risk.HIGH
            else Alert.Severity.INFO
        )
        return Alert.Kind.RISK_ROSE, severity
    if old >= Risk.HIGH and new < Risk.HIGH:
        return Alert.Kind.RISK_EASED, Alert.Severity.INFO
    return None


def recipients(trip: Trip) -> list[int]:
    """User ids that hear about this trip: the fleet's dispatch and safety people, and its driver."""
    members = Q(organization_id=trip.organization_id, role__in=ALERT_ROLES, user__is_active=True)
    if trip.driver_id and trip.driver.membership_id:
        members |= Q(pk=trip.driver.membership_id, user__is_active=True)
    return list(Membership.objects.filter(members).values_list("user_id", flat=True).distinct())


def evaluate(trip: Trip, previous: dict | None) -> Alert | None:
    """Compare a trip's fresh summary with the one before it; raise an alert when the risk ahead changed enough.

    A first plan raises nothing: whoever planned it is looking at the result.
    """
    old, new = level_of(previous), level_of(trip.summary)
    if old is None or new is None:
        return None
    decided = _decide(old, new)
    if decided is None:
        return None
    kind, severity = decided
    recent = Alert.objects.filter(
        trip=trip, kind=kind, level_to=new, created_at__gte=timezone.now() - REPEAT_QUIET
    ).exists()
    if recent:
        return None

    with transaction.atomic():
        alert = Alert.objects.create(
            organization_id=trip.organization_id,
            trip=trip,
            kind=kind,
            severity=severity,
            level_from=old,
            level_to=new,
            watch=trip.summary.get("watch") or {},
        )
        Notification.objects.bulk_create(
            [Notification(alert=alert, user_id=uid) for uid in recipients(trip)], ignore_conflicts=True
        )
        from .tasks import deliver_alert

        alert_id = str(alert.pk)
        transaction.on_commit(lambda: deliver_alert.delay(alert_id))
        from integrations import events

        events.emit(
            trip.organization_id,
            "trip.risk_changed",
            {"trip": events.trip_data(trip), "from": Risk(old).name.lower(), "to": Risk(new).name.lower()},
        )
    log.info("alert %s on trip %s: %s %s→%s", alert.pk, trip.pk, kind, old, new)
    return alert


def due_trips(now=None) -> QuerySet[Trip]:
    """Trips whose weather should be checked again now."""
    now = now or timezone.now()
    upcoming = Q(status=Trip.Status.PLANNED, departure__gte=now - timedelta(hours=1), departure__lte=now + WATCH_AHEAD)
    on_road = Q(status=Trip.Status.IN_PROGRESS, departure__gte=now - ON_ROAD_LOOKBACK)
    near = Q(status=Trip.Status.IN_PROGRESS) | Q(departure__lte=now + NEAR)
    # A minute's slack so a beat that runs a little early never skips a trip by one whole interval.
    slack = timedelta(minutes=1)
    stale = (
        Q(planned_at__isnull=True)
        | (near & Q(planned_at__lt=now - NEAR_EVERY + slack))
        | Q(planned_at__lt=now - RECHECK_EVERY + slack)
    )
    return Trip.objects.filter(upcoming | on_road).filter(stale).order_by("departure")


def recheck_interval(trip: Trip, now=None) -> timedelta:
    now = now or timezone.now()
    near = trip.status == Trip.Status.IN_PROGRESS or trip.departure <= now + NEAR
    return NEAR_EVERY if near else RECHECK_EVERY
