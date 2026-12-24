"""Fleet CRUD. Every queryset is scoped to the caller's organization by OrgScopedViewSet."""

from __future__ import annotations

import uuid
from datetime import datetime, time

from django.db import transaction
from django.db.models import ProtectedError, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from orgs.roles import Perm
from orgs.tenancy import OrgScopedViewSet
from routing.providers import ProviderError
from routing.views import PlanThrottle, provider_error_response

from . import services
from .models import Driver, Trip, TripTemplate, Vehicle
from .serializers import DriverSerializer, TripSerializer, TripTemplateSerializer, VehicleSerializer

MAX_SEARCH = 100


def _active_filter(qs, request):
    active = request.query_params.get("active")
    if active in {"true", "1"}:
        return qs.filter(is_active=True)
    if active in {"false", "0"}:
        return qs.filter(is_active=False)
    return qs


class VehicleViewSet(OrgScopedViewSet):
    model = Vehicle
    serializer_class = VehicleSerializer
    read_perm = Perm.VEHICLES_VIEW
    write_perm = Perm.FLEET_MANAGE
    pagination_class = None  # bounded by fleet size; pickers need the whole list

    def get_queryset(self):
        return _active_filter(super().get_queryset(), self.request)

    def perform_destroy(self, instance: Vehicle) -> None:
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError(
                {"detail": "This vehicle has trips on record. Archive it instead, so the history stays."}
            ) from None


class DriverViewSet(OrgScopedViewSet):
    model = Driver
    serializer_class = DriverSerializer
    read_perm = Perm.DRIVERS_VIEW
    write_perm = Perm.FLEET_MANAGE
    pagination_class = None

    def get_queryset(self):
        return _active_filter(super().get_queryset().select_related("membership__user"), self.request)


class TripTemplateViewSet(OrgScopedViewSet):
    model = TripTemplate
    serializer_class = TripTemplateSerializer
    read_perm = Perm.TRIPS_VIEW_ALL
    write_perm = Perm.TRIPS_MANAGE
    pagination_class = None

    def get_queryset(self):
        return super().get_queryset().select_related("vehicle")

    def perform_create(self, serializer) -> None:
        serializer.save(organization=self.org, created_by=self.request.user)


def _day_bound(raw: str | None, *, end: bool) -> datetime | None:
    if not raw:
        return None
    day = parse_date(raw) if len(raw) <= 10 else None
    if day is None:
        raise ValidationError({"detail": "Dates look like 2027-01-31."})
    return timezone.make_aware(datetime.combine(day, time.max if end else time.min), timezone.get_current_timezone())


class TripViewSet(OrgScopedViewSet):
    model = Trip
    serializer_class = TripSerializer
    read_perm = (Perm.TRIPS_VIEW_ALL, Perm.TRIPS_VIEW_OWN)
    write_perm = Perm.TRIPS_MANAGE

    def get_queryset(self):
        qs = super().get_queryset().select_related("vehicle", "driver", "created_by")
        if not self.membership.has(Perm.TRIPS_VIEW_ALL):
            # A driver sees only the trips assigned to their own driver profile.
            qs = qs.filter(driver__membership=self.membership)
        if self.action != "list":
            return qs
        p = self.request.query_params
        statuses = [s for s in p.get("status", "").split(",") if s]
        if statuses:
            if not set(statuses) <= set(Trip.Status.values):
                raise ValidationError({"status": f"Use one or more of: {', '.join(Trip.Status.values)}."})
            qs = qs.filter(status__in=statuses)
        if start := _day_bound(p.get("from"), end=False):
            qs = qs.filter(departure__gte=start)
        if end := _day_bound(p.get("to"), end=True):
            qs = qs.filter(departure__lte=end)
        for field in ("vehicle", "driver"):
            if value := p.get(field):
                qs = qs.filter(**{f"{field}_id": self._uuid(value, field)})
        if q := " ".join(p.get("q", "").split())[:MAX_SEARCH]:
            qs = qs.filter(Q(reference__icontains=q) | Q(origin_label__icontains=q) | Q(destination_label__icontains=q))
        return qs

    @staticmethod
    def _uuid(value: str, field: str) -> uuid.UUID:
        try:
            return uuid.UUID(value)
        except ValueError:
            raise ValidationError({field: "Not a valid id."}) from None

    def perform_create(self, serializer) -> None:
        serializer.save(organization=self.org, created_by=self.request.user)

    def required_perm(self, request):
        if self.action == "progress":
            return (Perm.TRIPS_MANAGE, Perm.TRIPS_DRIVE)
        if self.action == "alerts":
            return self.read_perm
        return super().required_perm(request)

    def get_throttles(self):
        if self.action == "plan":
            return [PlanThrottle()]
        return super().get_throttles()

    @action(detail=True, methods=["post"])
    def plan(self, request, org_id, pk=None):
        """Plan the saved trip on the server; stores a summary and returns the full plan."""
        trip = self.get_object()
        try:
            result = services.plan_trip(trip)
        except ProviderError as exc:
            return provider_error_response(exc)
        return Response({"trip": self.get_serializer(trip).data, "plan": result})

    # The two steps a driver takes from the road. Anything else stays with dispatch.
    PROGRESS = {Trip.Status.IN_PROGRESS: Trip.Status.PLANNED, Trip.Status.COMPLETED: Trip.Status.IN_PROGRESS}

    @action(detail=True, methods=["post"])
    def progress(self, request, org_id, pk=None):
        """Start or finish a trip: {"status": "in_progress" | "completed"}."""
        target = request.data.get("status") if isinstance(request.data, dict) else None
        if target not in self.PROGRESS:
            raise ValidationError({"status": "Use in_progress or completed."})
        with transaction.atomic():
            trip = self.get_queryset().select_for_update(of=("self",)).get(pk=self.get_object().pk)
            if trip.status != self.PROGRESS[target]:
                raise ValidationError(
                    {
                        "status": f"A trip that is {trip.get_status_display().lower()} can't become "
                        f"{Trip.Status(target).label.lower()}."
                    }
                )
            trip.status = target
            trip.save(update_fields=["status", "updated_at"])
            if target == Trip.Status.IN_PROGRESS:
                from alerts.tasks import recheck_trip  # watch the road ahead from the real start

                trip_id = str(trip.pk)
                transaction.on_commit(lambda: recheck_trip.delay(trip_id))
        return Response(self.get_serializer(trip).data)

    @action(detail=True, methods=["get"], pagination_class=None)
    def alerts(self, request, org_id, pk=None):
        """This trip's alert history, newest first."""
        from alerts.serializers import AlertSerializer

        trip = self.get_object()
        alerts = trip.alerts.select_related("trip")[:50]
        return Response(AlertSerializer(alerts, many=True).data)

    def destroy(self, request, *args, **kwargs):
        trip = self.get_object()
        if trip.status in {Trip.Status.IN_PROGRESS, Trip.Status.COMPLETED}:
            return Response(
                {"detail": "Trips on the road or completed are history and can't be deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        trip.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
