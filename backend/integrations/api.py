"""The public API, /api/v1/: a company's own systems read, create and plan trips with an API key.

Authentication is the key alone (no cookies, so no CSRF). Every query is scoped to
the key's company; an id from another company answers 404 like one that doesn't
exist. Read keys may only read.
"""

from __future__ import annotations

from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from audit.services import record
from billing import services as billing
from billing.plans import Feature, Limit
from fleet import services
from fleet.models import Trip, Vehicle
from fleet.serializers import TripSerializer, VehicleSerializer
from fleet.views import _day_bound
from routing.providers import ProviderError
from routing.views import provider_error_response

from .keys import ApiKeyAuthentication
from .models import ApiKey


class ApiThrottle(UserRateThrottle):
    scope = "api"  # per key: the principal's pk is the key's


class ApiPlanThrottle(UserRateThrottle):
    scope = "plan"


class KeyAccess(permissions.BasePermission):
    message = "This API key can only read. Make a key with write access to change trips."

    def has_permission(self, request, view) -> bool:
        key = request.auth
        if not isinstance(key, ApiKey):
            return False
        billing.require(key.organization, Feature.API)  # a lapsed plan stops the API, with a clear answer
        return request.method in permissions.SAFE_METHODS or key.access == ApiKey.Access.WRITE


class Base:
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [KeyAccess]
    throttle_classes = [ApiThrottle]

    @property
    def key(self) -> ApiKey:
        return self.request.auth

    @property
    def org(self):
        return self.key.organization

    def get_serializer_context(self):
        return {"request": self.request, "org": self.org}


class TripList(Base, generics.ListCreateAPIView):
    """GET ?status=planned,in_progress&from=2027-01-01&to=2027-01-31; POST creates a trip (write keys)."""

    serializer_class = TripSerializer

    def get_queryset(self):
        qs = Trip.objects.filter(organization=self.org).select_related(
            "vehicle", "driver", "created_by", "approval_by", "organization"
        )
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
        return qs.order_by("-departure")

    def perform_create(self, serializer) -> None:
        trip = serializer.save(organization=self.org)
        record(
            self.org, "trip.created", target=trip, label=str(trip), changes={"via": ["", f"API key {self.key.name}"]}
        )


class TripDetail(Base, generics.RetrieveAPIView):
    serializer_class = TripSerializer

    def get_queryset(self):
        return Trip.objects.filter(organization=self.org).select_related("vehicle", "driver", "organization")


class TripPlan(Base, APIView):
    """POST: plan the trip on the latest forecast. Returns the trip and the full plan."""

    def get_throttles(self):
        return [*super().get_throttles(), ApiPlanThrottle()]

    def post(self, request, pk):
        trip = generics.get_object_or_404(Trip.objects.filter(organization=self.org).select_related("vehicle"), pk=pk)
        if self.key.access != ApiKey.Access.WRITE:
            raise PermissionDenied(KeyAccess.message)
        billing.check(self.org, Limit.TRIP_PLANS)
        try:
            result = services.plan_trip(trip)
        except ProviderError as exc:
            return provider_error_response(exc)
        billing.count(self.org, Limit.TRIP_PLANS)
        return Response(
            {"trip": TripSerializer(trip, context=self.get_serializer_context()).data, "plan": result},
            status=status.HTTP_200_OK,
        )


class VehicleList(Base, generics.ListAPIView):
    serializer_class = VehicleSerializer

    def get_queryset(self):
        return Vehicle.objects.filter(organization=self.org, is_active=True).order_by("name")
