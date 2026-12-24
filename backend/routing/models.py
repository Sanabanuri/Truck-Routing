"""Platform-wide road data and risk calibration, managed by Lanecast staff in the admin (not per company)."""

from __future__ import annotations

import uuid
from datetime import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from . import calibration, regions
from .closures import MAX_RADIUS_KM, Closure


class RoadClosureQuerySet(models.QuerySet):
    def in_force_between(self, start: datetime, end: datetime):
        return self.filter(Q(ends_at__isnull=True) | Q(ends_at__gt=start), is_active=True, starts_at__lt=end)


class RoadClosure(models.Model):
    class Kind(models.TextChoices):
        CLOSED = "closed", "Road closed"
        RESTRICTED = "restricted", "Restriction"
        INCIDENT = "incident", "Incident"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.CLOSED)
    name = models.CharField(max_length=120, help_text='Short and specific, e.g. "M-2 closed at Kallar Kahar (fog)".')
    road = models.CharField(max_length=40, blank=True, help_text='Road number if known, e.g. "M-2" or "E11".')
    note = models.CharField(max_length=300, blank=True, help_text="Shown to fleets. Say what to do, if anything.")
    lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lon = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    radius_km = models.FloatField(
        default=2.0,
        validators=[MinValueValidator(0.1), MaxValueValidator(MAX_RADIUS_KM)],
        help_text="Routes passing within this distance of the point are affected.",
    )
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True, help_text="Empty: until someone ends it.")
    source = models.CharField(max_length=120, blank=True, help_text="Where this came from, e.g. NHMP on X.")
    is_active = models.BooleanField(default=True, help_text="Untick to withdraw it without deleting the record.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = RoadClosureQuerySet.as_manager()

    class Meta:
        ordering = ["-starts_at"]
        indexes = [models.Index(fields=["is_active", "starts_at"], name="routing_closure_active")]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__isnull=True) | Q(ends_at__gt=models.F("starts_at")),
                name="routing_closure_ends_after_start",
            )
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.ends_at and self.starts_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "The end must be after the start."})

    def as_closure(self) -> Closure:
        return Closure(
            id=str(self.id),
            kind=self.kind,
            name=self.name,
            road=self.road,
            note=self.note,
            lon=self.lon,
            lat=self.lat,
            radius_km=self.radius_km,
            starts_at=self.starts_at,
            ends_at=self.ends_at,
        )


class RegionCalibration(models.Model):
    """Staff-tuned risk thresholds for one region, over the defaults in regions.py.

    `thresholds` holds only what differs, e.g. {"visibility": {"high": 400}}. The admin
    records who changed what (Django's admin history), and `reason` says why.
    """

    region = models.CharField(
        max_length=8, unique=True, choices=[(code, p.name) for code, p in regions.PROFILES.items()]
    )
    thresholds = models.JSONField(default=dict, blank=True)
    truck_max_kmh = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(calibration.TRUCK_KMH[0]), MaxValueValidator(calibration.TRUCK_KMH[1])],
        help_text="Empty: the region's default.",
    )
    reason = models.CharField(
        max_length=300, help_text='Why the change, e.g. "Pilot: NHMP closes M-2 below 300 m, not 200 m."'
    )
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["region"]
        verbose_name = "region calibration"

    def __str__(self) -> str:
        return f"Calibration for {regions.get(self.region).name}"

    def clean(self) -> None:
        try:
            calibration.apply(regions.get(self.region), self.thresholds, self.truck_max_kmh)
        except ValueError as exc:
            raise ValidationError(str(exc)) from None


@receiver([post_save, post_delete], sender=RegionCalibration)
def _calibration_changed(**kwargs) -> None:
    # Signals, not save()/delete(): the admin's bulk delete skips the model's own methods.
    transaction.on_commit(calibration.invalidate)
