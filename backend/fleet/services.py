"""Planning a saved trip on the server."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError

from routing import borders, calibration, closures, planner, regions, time_windows
from routing.risk import Risk
from routing.serializers import MAX_DAYS_AHEAD

from . import approvals
from .models import Trip

# Forecasts are fetched from a day back (open_meteo.PAST_DAYS), so a trip on the
# road can be re-planned from its real departure for most of a day.
ON_ROAD_LOOKBACK = timedelta(hours=23)


def _chosen_route(plan: dict) -> dict | None:
    rec = plan["recommendation"]
    chosen_id = rec["route_id"] or (rec["ranking"][0] if rec["ranking"] else None)
    return next((r for r in plan["routes"] if r["id"] == chosen_id), None)


def watch(route: dict | None, now: datetime) -> dict | None:
    """The worst conditions still ahead of the truck on its route.

    Stretches the truck has already driven past no longer matter, so only
    checkpoints it reaches from `now` on count. Of those at the worst level,
    the first one is reported: it is where the driver meets the trouble.
    """
    if route is None:
        return None
    checkpoints = route.get("checkpoints")
    if checkpoints is None:  # a condensed plan: only the whole-route figure is known
        level = route.get("summary", {}).get("max_level")
        return None if level is None else {"level": level, "km": None, "eta": None, "tz": None, "factors": []}
    ahead = [
        cp for cp in checkpoints if cp.get("risk") and (eta := parse_datetime(cp["eta"])) is not None and eta >= now
    ]
    if not ahead:
        return None
    worst = max(ahead, key=lambda cp: (cp["risk"]["level"], -cp["km"]))
    factors = sorted(
        (name for name, lvl in worst["risk"]["factors"].items() if lvl >= Risk.MODERATE),
        key=lambda name: -worst["risk"]["factors"][name],
    )
    return {
        "level": worst["risk"]["level"],
        "km": worst["km"],
        "lat": worst.get("lat"),
        "lon": worst.get("lon"),
        "eta": worst["eta"],
        "tz": worst["tz"],
        "factors": factors[:3],
    }


def summarize(plan: dict, now: datetime | None = None) -> dict:
    """The few facts a trip list needs from a full plan (which is ~100x larger)."""
    rec = plan["recommendation"]
    route = _chosen_route(plan)
    best = plan.get("best_departure")
    out = {
        "status": rec["status"],
        "headline": rec["headline"],
        "region": plan["region"]["code"],
        "route": None,
        "watch": watch(route, now or timezone.now()),
    }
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
            "closures": route["summary"].get("closures", []),
            "time_windows": route["summary"].get("time_windows", []),
            "borders": route["summary"].get("borders", []),
        }
    out["best_departure"] = (
        {"departure": best["departure"], "improves_on_now": best["improves_on_now"]} if best else None
    )
    return out


def _check_window(trip: Trip) -> None:
    now = timezone.now()
    departure = trip.departure
    lookback = ON_ROAD_LOOKBACK if trip.status == Trip.Status.IN_PROGRESS else timedelta(hours=1)
    if departure < now - lookback:
        if trip.status == Trip.Status.IN_PROGRESS:
            raise ValidationError({"detail": "This trip left more than a day ago, beyond the forecasts kept."})
        raise ValidationError({"departure": "This trip's departure has passed. Set a new departure to plan it."})
    if departure > now + timedelta(days=MAX_DAYS_AHEAD):
        raise ValidationError(
            {"departure": f"Forecasts reach {MAX_DAYS_AHEAD} days ahead. Plan this trip closer to its departure."}
        )


def request_for(trip: Trip, weather_max_age_s: int | None = None) -> planner.TripRequest:
    origin = (trip.origin_lon, trip.origin_lat)
    return planner.TripRequest(
        origin=origin,
        destination=(trip.destination_lon, trip.destination_lat),
        departure=trip.departure,
        vehicle=trip.vehicle.profile(),
        interval_km=float(trip.interval_km),
        profile=calibration.resolve(regions.get(trip.region) if trip.region else regions.detect(origin)),
        rest_stops=trip.rest_stops,
        closures=closures.for_trip(origin, (trip.destination_lon, trip.destination_lat), trip.departure),
        time_windows=time_windows.for_trip(origin, (trip.destination_lon, trip.destination_lat)),
        borders=borders.for_trip(origin, (trip.destination_lon, trip.destination_lat)),
        weather_max_age_s=weather_max_age_s,
    )


def plan_trip(trip: Trip, *, weather_max_age_s: int | None = None) -> dict:
    """Run the planner for a saved trip, store its summary and raise any alert. Raises ProviderError."""
    if trip.status not in {Trip.Status.PLANNED, Trip.Status.IN_PROGRESS}:
        raise ValidationError({"detail": "Only planned trips and trips on the road can be planned."})
    _check_window(trip)
    result = planner.plan(request_for(trip, weather_max_age_s))
    previous = trip.summary
    trip.summary = summarize(result)
    trip.planned_at = timezone.now()
    approvals.after_plan(trip)
    trip.save(update_fields=["summary", "planned_at", *approvals.FIELDS, "updated_at"])

    from alerts.services import evaluate  # alerts builds on fleet, not the other way round
    from billing import services as billing
    from billing.plans import Feature

    if billing.enabled(trip.organization, Feature.ALERTS):
        evaluate(trip, previous)
    return result
