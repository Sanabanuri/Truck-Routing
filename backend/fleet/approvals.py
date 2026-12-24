"""Safety sign-off for risky trips.

A company can ask that trips whose risk ahead reaches High (or Severe) be approved by
a safety officer or owner before they start. The rules:

- Each plan of a trip that hasn't left re-decides whether approval is needed.
- An approval holds while the risk stays at or below the level it was given for; if
  the risk rises above it, the trip waits for approval again. A refusal holds the same
  way, so re-planning without changing anything doesn't clear it.
- When approval is on, a trip must have a current plan to start: changing its route,
  time or vehicle clears the plan and the sign-off with it.
"""

from __future__ import annotations

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Trip

A = Trip.Approval
FIELDS = ["approval", "approval_level", "approval_by", "approval_at", "approval_note"]


def risk_ahead(trip: Trip) -> int | None:
    watch = (trip.summary or {}).get("watch") or {}
    return watch.get("level")


def reset(trip: Trip) -> None:
    trip.approval, trip.approval_level, trip.approval_by, trip.approval_at, trip.approval_note = (
        "",
        None,
        None,
        None,
        "",
    )


def threshold(org) -> int:
    """The level that needs a sign-off, or 0: off, or not on the company's plan."""
    from billing import services as billing
    from billing.plans import Feature

    return org.approval_from if org.approval_from and billing.enabled(org, Feature.APPROVALS) else 0


def after_plan(trip: Trip) -> None:
    """Update the trip's approval state from its fresh summary (the caller saves FIELDS)."""
    if trip.status != Trip.Status.PLANNED:
        return
    threshold_ = threshold(trip.organization)
    level = risk_ahead(trip)
    if not threshold_ or level is None or level < threshold_:
        if trip.approval == A.PENDING:
            reset(trip)  # no longer needed; a decision already taken stays on record
        return
    decided = trip.approval in {A.APPROVED, A.REJECTED}
    if decided and trip.approval_level is not None and level <= trip.approval_level:
        return
    reset(trip)
    trip.approval, trip.approval_level = A.PENDING, level


def start_blocker(trip: Trip) -> str | None:
    """Why this trip may not start yet, or None."""
    if not threshold(trip.organization):
        return None
    if trip.summary is None:
        return "Plan this trip before it starts: your company checks the risk of every trip."
    if trip.approval == A.PENDING:
        return "This trip is waiting for a safety approval."
    if trip.approval == A.REJECTED:
        return "This trip was not approved. Change its time or route and plan it again."
    return None


def decide(trip: Trip, user, *, approve: bool, note: str) -> None:
    if trip.status != Trip.Status.PLANNED:
        raise ValidationError({"detail": "Only trips that haven't left can be approved."})
    if trip.approval == A.NONE:
        raise ValidationError({"detail": "This trip doesn't need an approval."})
    trip.approval = A.APPROVED if approve else A.REJECTED
    trip.approval_by, trip.approval_at, trip.approval_note = user, timezone.now(), note
    if trip.approval_level is None:
        trip.approval_level = risk_ahead(trip)
    trip.save(update_fields=[*FIELDS, "updated_at"])
