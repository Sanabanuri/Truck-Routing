"""Raising webhook events. Call `emit()` inside the transaction that made the change; sending waits for commit."""

from __future__ import annotations

from django.db import transaction

from billing import services as billing
from billing.plans import Feature
from fleet.models import RoadReport, Trip
from routing.risk import Risk

from .models import Webhook


def _iso(dt) -> str | None:
    return dt.isoformat().replace("+00:00", "Z") if dt else None


def trip_data(trip: Trip) -> dict:
    watch = (trip.summary or {}).get("watch") or {}
    level = watch.get("level")
    return {
        "id": str(trip.id),
        "reference": trip.reference,
        "status": trip.status,
        "origin": {"label": trip.origin_label, "lat": trip.origin_lat, "lon": trip.origin_lon},
        "destination": {"label": trip.destination_label, "lat": trip.destination_lat, "lon": trip.destination_lon},
        "departure": _iso(trip.departure),
        "vehicle": trip.vehicle.registration if trip.vehicle_id else None,
        "risk_ahead": Risk(level).name.lower() if level is not None else None,
    }


def report_data(report: RoadReport) -> dict:
    return {
        "id": str(report.id),
        "kind": report.kind,
        "note": report.note,
        "lat": report.lat,
        "lon": report.lon,
        "created_at": _iso(report.created_at),
        "trip": trip_data(report.trip) if report.trip else None,
    }


def emit(org_id, event: str, data: dict) -> int:
    """Queue `event` for the company's active webhooks that asked for it. Returns how many."""
    hooks = [h for h in Webhook.objects.filter(organization_id=org_id, is_active=True).select_related("organization")]
    hooks = [h.pk for h in hooks if event in h.events and billing.enabled(h.organization, Feature.API)]
    if not hooks:
        return 0
    from .tasks import deliver

    for pk in hooks:
        transaction.on_commit(lambda pk=str(pk): deliver.delay(pk, event, data))
    return len(hooks)
