"""Planning a saved trip on the server."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from routing import planner, regions
from routing.serializers import MAX_DAYS_AHEAD

from .models import Trip


def summarize(plan: dict) -> dict:
    """The few facts a trip list needs from a full plan (which is ~100x larger)."""
    rec = plan["recommendation"]
    chosen_id = rec["route_id"] or (rec["ranking"][0] if rec["ranking"] else None)
    route = next((r for r in plan["routes"] if r["id"] == chosen_id), None)
    best = plan.get("best_departure")
    out = {"status": rec["status"], "headline": rec["headline"], "region": plan["region"]["code"], "route": None}
    if route is not None:
        out["route"] = {
            "name": route["name"],
            "roads": route["roads"],
            "distance_km": route["distance_km"],
            "duration_hours": route["duration_hours"],
            "arrival": route["arrival"],
            "origin_tz": route["origin_tz"],
            "max_level": route["summary"]["max_level"],
            "km_by_level": route["summary"]["km_by_level"],
            "truck_aware": route["truck_aware"],
        }
    out["best_departure"] = (
        {"departure": best["departure"], "improves_on_now": best["improves_on_now"]} if best else None
    )
    return out


def _check_window(departure) -> None:
    now = timezone.now()
    if departure < now - timedelta(hours=1):
        raise ValidationError({"departure": "This trip's departure has passed. Set a new departure to plan it."})
    if departure > now + timedelta(days=MAX_DAYS_AHEAD):
        raise ValidationError(
            {"departure": f"Forecasts reach {MAX_DAYS_AHEAD} days ahead. Plan this trip closer to its departure."}
        )


def request_for(trip: Trip) -> planner.TripRequest:
    origin = (trip.origin_lon, trip.origin_lat)
    return planner.TripRequest(
        origin=origin,
        destination=(trip.destination_lon, trip.destination_lat),
        departure=trip.departure,
        vehicle=trip.vehicle.profile(),
        interval_km=float(trip.interval_km),
        profile=regions.get(trip.region) if trip.region else regions.detect(origin),
        rest_stops=trip.rest_stops,
    )


def plan_trip(trip: Trip) -> dict:
    """Run the planner for a saved trip and store its summary. Raises ProviderError."""
    if trip.status not in {Trip.Status.PLANNED, Trip.Status.IN_PROGRESS}:
        raise ValidationError({"detail": "Only planned trips and trips on the road can be planned."})
    _check_window(trip.departure)
    result = planner.plan(request_for(trip))
    trip.summary = summarize(result)
    trip.planned_at = timezone.now()
    trip.save(update_fields=["summary", "planned_at", "updated_at"])
    return result
