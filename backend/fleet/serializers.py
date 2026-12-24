from __future__ import annotations

import re
from copy import copy
from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from orgs.models import REGION_CHOICES, Membership
from orgs.tenancy import OrgRelatedField
from orgs.validators import plain_text
from routing.serializers import AwareDateTimeField, PointSerializer

from . import approvals
from .models import Driver, RoadReport, Trip, TripTemplate, Vehicle, phone_validator

HISTORY_WINDOW = timedelta(days=366)


def _squash(value: str) -> str:
    return " ".join(value.split())


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = [
            "id",
            "name",
            "registration",
            "kind",
            "gross_weight_t",
            "axle_load_t",
            "height_m",
            "width_m",
            "length_m",
            "axle_count",
            "hazmat",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        return _squash(value)

    def validate_registration(self, value: str) -> str:
        value = _squash(value).upper()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        taken = Vehicle.objects.filter(organization=self.context["org"], registration=value)
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise serializers.ValidationError("Another vehicle in your fleet has this registration.")
        return value


class DriverSerializer(serializers.ModelSerializer):
    # Spaces, dashes and brackets are dropped before the E.164 check.
    phone = serializers.CharField(max_length=24, allow_blank=True, required=False)
    membership = OrgRelatedField(queryset=Membership.objects.select_related("user"), allow_null=True, required=False)
    member_email = serializers.SerializerMethodField()
    # Write true when the driver agreed to WhatsApp messages; the time is recorded on the server.
    whatsapp_opt_in = serializers.BooleanField(required=False, write_only=True)

    class Meta:
        model = Driver
        fields = [
            "id",
            "name",
            "phone",
            "language",
            "whatsapp_opt_in",
            "whatsapp_opt_in_at",
            "membership",
            "member_email",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "member_email", "whatsapp_opt_in_at", "created_at", "updated_at"]

    def get_member_email(self, d: Driver) -> str | None:
        return d.membership.user.email if d.membership_id else None

    def validate_name(self, value: str) -> str:
        value = _squash(value)
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_phone(self, value: str) -> str:
        value = re.sub(r"[\s\-().]", "", value)
        if value:
            phone_validator(value)
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        opt_in = attrs.pop("whatsapp_opt_in", None)
        phone = attrs.get("phone", self.instance.phone if self.instance else "")
        if opt_in and not phone:
            raise serializers.ValidationError({"whatsapp_opt_in": "Add the driver's phone number first."})
        if opt_in is False or not phone:
            attrs["whatsapp_opt_in_at"] = None
        elif opt_in and not (self.instance and self.instance.whatsapp_opt_in_at):
            attrs["whatsapp_opt_in_at"] = timezone.now()
        # A new number needs its own consent.
        if self.instance and "phone" in attrs and attrs["phone"] != self.instance.phone and not opt_in:
            attrs["whatsapp_opt_in_at"] = None
        return attrs

    def validate_membership(self, value: Membership | None) -> Membership | None:
        if value is None:
            return None
        linked = Driver.objects.filter(membership=value)
        if self.instance is not None:
            linked = linked.exclude(pk=self.instance.pk)
        if linked.exists():
            raise serializers.ValidationError("This member is already linked to another driver.")
        return value


class _RouteFields(serializers.ModelSerializer):
    """origin/destination as {lat, lon, label}, matching the planner's API."""

    origin = PointSerializer(write_only=True)
    destination = PointSerializer(write_only=True)
    # null or "" means "detect from the origin", as in the planner.
    region = serializers.ChoiceField(choices=REGION_CHOICES, allow_blank=True, allow_null=True, required=False)

    def validate_region(self, value: str | None) -> str:
        return value or ""

    POINT_FIELDS = ("origin", "destination")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for p in self.POINT_FIELDS:
            data[p] = {
                "lat": getattr(instance, f"{p}_lat"),
                "lon": getattr(instance, f"{p}_lon"),
                "label": getattr(instance, f"{p}_label"),
            }
        return data

    def validate(self, attrs):
        attrs = super().validate(attrs)
        for p in self.POINT_FIELDS:
            point = attrs.pop(p, None)
            if point is not None:
                label = _squash(point.get("label") or "") or f"{point['lat']:.4f}, {point['lon']:.4f}"
                attrs.update({f"{p}_lat": point["lat"], f"{p}_lon": point["lon"], f"{p}_label": label})
        o = (
            attrs.get("origin_lat", getattr(self.instance, "origin_lat", None)),
            attrs.get("origin_lon", getattr(self.instance, "origin_lon", None)),
        )
        d = (
            attrs.get("destination_lat", getattr(self.instance, "destination_lat", None)),
            attrs.get("destination_lon", getattr(self.instance, "destination_lon", None)),
        )
        if None not in o and None not in d and abs(o[0] - d[0]) < 1e-3 and abs(o[1] - d[1]) < 1e-3:
            raise serializers.ValidationError({"destination": "Origin and destination are the same place."})
        return attrs

    @staticmethod
    def _active(value, what: str):
        if value is not None and not value.is_active:
            raise serializers.ValidationError(f"This {what} is archived. Restore it or choose another.")
        return value


class TripTemplateSerializer(_RouteFields):
    vehicle = OrgRelatedField(queryset=Vehicle.objects.all(), allow_null=True, required=False)
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)

    class Meta:
        model = TripTemplate
        fields = [
            "id",
            "name",
            "origin",
            "destination",
            "vehicle",
            "vehicle_name",
            "region",
            "interval_km",
            "rest_stops",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "vehicle_name", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = _squash(value)
        taken = TripTemplate.objects.filter(organization=self.context["org"], name=value)
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise serializers.ValidationError("You already have a saved route with this name.")
        return value

    def validate_vehicle(self, value):
        if self.instance is None or value != self.instance.vehicle:
            return self._active(value, "vehicle")
        return value


# Changing any of these invalidates the stored plan summary.
PLAN_INPUTS = frozenset(
    {
        "origin_lat",
        "origin_lon",
        "origin_label",
        "destination_lat",
        "destination_lon",
        "destination_label",
        "departure",
        "vehicle",
        "region",
        "interval_km",
        "rest_stops",
    }
)


class TripSerializer(_RouteFields):
    departure = AwareDateTimeField()
    vehicle = OrgRelatedField(queryset=Vehicle.objects.all())
    driver = OrgRelatedField(queryset=Driver.objects.all(), allow_null=True, required=False)
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)
    vehicle_registration = serializers.CharField(source="vehicle.registration", read_only=True)
    driver_name = serializers.CharField(source="driver.name", read_only=True, default=None)
    created_by_name = serializers.SerializerMethodField()
    approval_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Trip
        fields = [
            "id",
            "reference",
            "origin",
            "destination",
            "departure",
            "vehicle",
            "vehicle_name",
            "vehicle_registration",
            "driver",
            "driver_name",
            "region",
            "interval_km",
            "rest_stops",
            "status",
            "summary",
            "planned_at",
            "approval",
            "approval_level",
            "approval_by_name",
            "approval_at",
            "approval_note",
            "created_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "vehicle_name",
            "vehicle_registration",
            "driver_name",
            "summary",
            "planned_at",
            "approval",
            "approval_level",
            "approval_by_name",
            "approval_at",
            "approval_note",
            "created_by_name",
            "created_at",
            "updated_at",
        ]

    def get_approval_by_name(self, trip: Trip) -> str | None:
        return trip.approval_by.display_name if trip.approval_by else None

    def get_created_by_name(self, trip: Trip) -> str | None:
        return trip.created_by.display_name if trip.created_by else None

    def validate_reference(self, value: str) -> str:
        return _squash(value)

    def validate_departure(self, value):
        now = timezone.now()
        if not (now - HISTORY_WINDOW <= value <= now + HISTORY_WINDOW):
            raise serializers.ValidationError("Use a date within a year of today.")
        return value

    def validate_vehicle(self, value):
        if self.instance is None or value != self.instance.vehicle:
            return self._active(value, "vehicle")
        return value

    def validate_driver(self, value):
        if self.instance is None or value != self.instance.driver:
            return self._active(value, "driver")
        return value

    def validate_status(self, value: str) -> str:
        if self.instance is None:
            if value != Trip.Status.PLANNED:
                raise serializers.ValidationError("New trips start as planned.")
        elif value != self.instance.status and value not in Trip.TRANSITIONS[self.instance.status]:
            raise serializers.ValidationError(
                f"A trip that is {self.instance.get_status_display().lower()} can't become "
                f"{Trip.Status(value).label.lower()}."
            )
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        inst = self.instance
        if inst is not None:
            changed = {k for k, v in attrs.items() if k in PLAN_INPUTS and getattr(inst, k) != v}
            if changed and inst.status != Trip.Status.PLANNED:
                raise serializers.ValidationError(
                    {"detail": "Only planned trips can change route, time or vehicle. Cancel and copy it instead."}
                )
            if changed:
                # A new route or time is a new trip as far as risk goes: plan it, and sign it off, again.
                attrs["summary"], attrs["planned_at"] = None, None
                attrs.update(approval="", approval_level=None, approval_by=None, approval_at=None, approval_note="")
            if attrs.get("status") == Trip.Status.IN_PROGRESS and inst.status != Trip.Status.IN_PROGRESS:
                probe = copy(inst)
                for key in ("summary", "approval"):
                    if key in attrs:
                        setattr(probe, key, attrs[key])
                if why := approvals.start_blocker(probe):
                    raise serializers.ValidationError({"status": why})
        return attrs


class ApprovalSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="", validators=[plain_text])

    def validate_note(self, value: str) -> str:
        return _squash(value)

    def validate(self, attrs):
        # A refusal without a reason leaves dispatch guessing what to change.
        if attrs["decision"] == "reject" and not attrs.get("note"):
            raise serializers.ValidationError({"note": "Say why the trip isn't approved."})
        return attrs


class RoadReportCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoadReport
        fields = ["kind", "note", "lat", "lon"]

    def validate(self, attrs):
        if (attrs.get("lat") is None) != (attrs.get("lon") is None):
            raise serializers.ValidationError({"lat": "Send both lat and lon, or neither."})
        return attrs


class RoadReportSerializer(serializers.ModelSerializer):
    trip = serializers.SerializerMethodField()
    reported_by = serializers.SerializerMethodField()
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = RoadReport
        fields = ["id", "kind", "kind_label", "note", "lat", "lon", "created_at", "resolved_at", "trip", "reported_by"]
        read_only_fields = fields

    def get_trip(self, obj: RoadReport) -> dict | None:
        t = obj.trip
        if t is None:
            return None
        return {"id": str(t.id), "reference": t.reference, "origin": t.origin_label, "destination": t.destination_label}

    def get_reported_by(self, obj: RoadReport) -> str:
        return obj.reported_by.display_name if obj.reported_by else ""
