"""A fleet's vehicles, drivers, reusable routes and trips. Every row belongs to one organization."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from orgs.models import REGION_CHOICES, Membership
from orgs.tenancy import TenantModel
from orgs.validators import plain_text
from routing.providers.base import VehicleProfile
from routing.serializers import INTERVALS_KM, VEHICLE_LIMITS


def _limits(field: str) -> list:
    lo, hi = VEHICLE_LIMITS[field]
    return [MinValueValidator(lo), MaxValueValidator(hi)]


class Vehicle(TenantModel):
    class Kind(models.TextChoices):
        RIGID = "rigid", "Rigid truck"
        ARTICULATED = "articulated", "Tractor-trailer"
        TANKER = "tanker", "Tanker"
        LIGHT = "light", "Light commercial"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80, validators=[plain_text])
    registration = models.CharField(max_length=20, validators=[plain_text])  # number plate, stored upper-case
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.RIGID)
    gross_weight_t = models.FloatField(validators=_limits("gross_weight_t"))
    axle_load_t = models.FloatField(null=True, blank=True, validators=_limits("axle_load_t"))
    height_m = models.FloatField(null=True, blank=True, validators=_limits("height_m"))
    width_m = models.FloatField(null=True, blank=True, validators=_limits("width_m"))
    length_m = models.FloatField(null=True, blank=True, validators=_limits("length_m"))
    axle_count = models.PositiveSmallIntegerField(null=True, blank=True, validators=_limits("axle_count"))
    hazmat = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)  # archived vehicles keep their trip history
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "registration"], name="fleet_vehicle_registration_unique")
        ]
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.registration})"

    def profile(self) -> VehicleProfile:
        return VehicleProfile(
            gross_weight_t=self.gross_weight_t,
            axle_load_t=self.axle_load_t,
            height_m=self.height_m,
            width_m=self.width_m,
            length_m=self.length_m,
            axle_count=self.axle_count,
            hazmat=self.hazmat,
        )


phone_validator = RegexValidator(r"^\+[1-9]\d{7,14}$", "Use international format, e.g. +923001234567.")


class Driver(TenantModel):
    """A person who drives for the fleet. Holds personal data: keep it to what dispatch needs."""

    class Language(models.TextChoices):
        URDU = "ur", "Urdu"
        ENGLISH = "en", "English"
        ARABIC = "ar", "Arabic"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, validators=[plain_text])
    phone = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    # Messages to the driver (WhatsApp) go out in this language.
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.URDU)
    # WhatsApp's business policy requires the person's opt-in before any message.
    # Recorded by the dispatcher who collected it, with the time it was given.
    whatsapp_opt_in_at = models.DateTimeField(null=True, blank=True)
    # Optional link to a member's login, so the driver sees their own trips.
    membership = models.OneToOneField(
        Membership, null=True, blank=True, on_delete=models.SET_NULL, related_name="driver_profile"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class RoutePoints(models.Model):
    """Origin and destination as the planner takes them."""

    origin_label = models.CharField(max_length=200, validators=[plain_text])
    origin_lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    origin_lon = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    destination_label = models.CharField(max_length=200, validators=[plain_text])
    destination_lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    destination_lon = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    region = models.CharField(max_length=8, choices=REGION_CHOICES, blank=True, default="")  # "": detect
    interval_km = models.PositiveSmallIntegerField(choices=[(k, f"{k} km") for k in INTERVALS_KM], default=25)
    rest_stops = models.BooleanField(default=True)

    class Meta:
        abstract = True


class TripTemplate(TenantModel, RoutePoints):
    """A route the fleet runs often, ready to plan with a new departure."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, validators=[plain_text])
    vehicle = models.ForeignKey(Vehicle, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="fleet_template_name_unique")]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Trip(TenantModel, RoutePoints):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        IN_PROGRESS = "in_progress", "On the road"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    # Allowed status changes. Finished trips are history: only a cancellation can be undone.
    TRANSITIONS: dict[str, frozenset[str]] = {
        Status.PLANNED: frozenset({Status.IN_PROGRESS, Status.CANCELLED}),
        Status.IN_PROGRESS: frozenset({Status.COMPLETED, Status.CANCELLED}),
        Status.COMPLETED: frozenset(),
        Status.CANCELLED: frozenset({Status.PLANNED}),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=60, blank=True, validators=[plain_text])  # the fleet's own job number
    departure = models.DateTimeField()
    # A vehicle with trips can't be deleted (archive it instead), so history stays whole.
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name="trips")
    driver = models.ForeignKey(Driver, null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PLANNED)

    class Approval(models.TextChoices):
        NONE = "", "Not needed"
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Not approved"

    # Safety sign-off (see fleet.approvals). `approval_level` is the risk level it was asked for.
    approval = models.CharField(max_length=10, choices=Approval.choices, blank=True, default="")
    approval_level = models.PositiveSmallIntegerField(null=True, blank=True)
    approval_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approval_at = models.DateTimeField(null=True, blank=True)
    approval_note = models.CharField(max_length=300, blank=True)
    # The latest server-side plan, condensed (see fleet.services.summarize). Cleared when inputs change.
    summary = models.JSONField(null=True, blank=True)
    planned_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-departure"]
        indexes = [
            models.Index(fields=["organization", "-departure"], name="fleet_trip_org_departure"),
            models.Index(fields=["organization", "status"], name="fleet_trip_org_status"),
        ]

    def __str__(self) -> str:
        return f"{self.origin_label} → {self.destination_label} @ {self.departure:%Y-%m-%d %H:%M}"


class RoadReport(TenantModel):
    """Something a driver saw on the road that the forecast can't know: a closure, a crash, water.

    It stays inside the company: the fleet team sees it on the overview and gets a
    notification. It does not change routing; staff can publish it as a road closure
    for everyone from the admin once it's confirmed.
    """

    class Kind(models.TextChoices):
        CLOSED = "closed", "Road closed"
        ACCIDENT = "accident", "Accident"
        FLOODING = "flooding", "Flooding"
        WEATHER = "weather", "Worse weather than forecast"
        OTHER = "other", "Other"

    LIFETIME_HOURS = 12  # an unresolved report drops off the overview after this

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trip = models.ForeignKey(Trip, null=True, on_delete=models.SET_NULL, related_name="road_reports")
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    note = models.CharField(max_length=300, blank=True, validators=[plain_text])
    # Where the driver was, from the phone. Empty when the phone didn't give a position.
    lat = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lon = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-180), MaxValueValidator(180)])
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "resolved_at", "-created_at"], name="fleet_report_open")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(lat__isnull=True, lon__isnull=True) | models.Q(lat__isnull=False, lon__isnull=False),
                name="fleet_report_position_whole",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} ({self.created_at:%Y-%m-%d %H:%M})"
