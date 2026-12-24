"""Platform-wide road data and risk calibration, managed by Lanecast staff in the admin (not per company)."""

from __future__ import annotations

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from . import calibration, regions
from .borders import Crossing
from .closures import MAX_RADIUS_KM, Closure
from .time_windows import ALL_DAYS, TimeWindow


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


def _valid_tz(value: str) -> None:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError("Unknown time zone. Use a name like Asia/Karachi.") from None


class TruckTimeWindow(models.Model):
    """Hours a city keeps heavy trucks out. Entered by staff from the city's own notification."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, help_text='e.g. "Karachi: heavy vehicles off city roads by day".')
    lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lon = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    radius_km = models.FloatField(
        default=15.0,
        validators=[MinValueValidator(1), MaxValueValidator(60)],
        help_text="Routes passing within this distance of the point are inside the city.",
    )
    timezone = models.CharField(max_length=40, default="Asia/Karachi", validators=[_valid_tz])
    starts = models.TimeField(help_text="Local time the ban starts, e.g. 06:00.")
    ends = models.TimeField(help_text="Local time it ends. Earlier than the start: it runs past midnight.")
    days = models.CharField(
        max_length=7,
        default=ALL_DAYS,
        validators=[RegexValidator(r"^[01]{7}$", "Seven 0s and 1s, Monday first, e.g. 1111110 for not on Sunday.")],
        help_text="Days the ban starts on: seven 0s and 1s, Monday first.",
    )
    min_weight_t = models.FloatField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Applies to trucks this heavy and up.",
    )
    note = models.CharField(max_length=300, blank=True, help_text="Shown to fleets, e.g. which roads stay open.")
    source = models.CharField(max_length=200, help_text="The notification or page this comes from, and its date.")
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.starts is not None and self.starts == self.ends:
            raise ValidationError({"ends": "The end must differ from the start."})
        if self.days == "0000000":
            raise ValidationError({"days": "Pick at least one day."})

    def as_window(self) -> TimeWindow:
        return TimeWindow(
            id=str(self.id),
            name=self.name,
            lon=self.lon,
            lat=self.lat,
            radius_km=self.radius_km,
            tz=self.timezone,
            start=self.starts,
            end=self.ends,
            days=self.days,
            min_weight_t=self.min_weight_t,
            note=self.note,
        )


class BorderCrossing(models.Model):
    """A border crossing and the wait trucks can expect there. Entered by staff, with the source of the estimate."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, help_text='e.g. "Torkham (PK–AF)".')
    lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lon = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    radius_km = models.FloatField(
        default=3.0,
        validators=[MinValueValidator(0.5), MaxValueValidator(20)],
        help_text="Routes passing within this distance of the point cross here.",
    )
    timezone = models.CharField(max_length=40, default="Asia/Karachi", validators=[_valid_tz])
    usual_wait_min = models.PositiveIntegerField(
        validators=[MaxValueValidator(4320)], help_text="Typical wait for a truck, in minutes."
    )
    busy_wait_min = models.PositiveIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(4320)], help_text="Wait in the busy hours, in minutes."
    )
    busy_starts = models.TimeField(null=True, blank=True, help_text="Local time the busy hours start.")
    busy_ends = models.TimeField(null=True, blank=True, help_text="Local time they end; earlier = past midnight.")
    busy_days = models.CharField(
        max_length=7,
        default=ALL_DAYS,
        validators=[RegexValidator(r"^[01]{7}$", "Seven 0s and 1s, Monday first.")],
        help_text="Days the busy hours start on: seven 0s and 1s, Monday first.",
    )
    note = models.CharField(max_length=300, blank=True, help_text="Shown to fleets, e.g. documents or opening hours.")
    source = models.CharField(
        max_length=200, help_text="Where the estimate comes from (customs notice, pilot fleets), with its date."
    )
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        busy = (self.busy_wait_min, self.busy_starts, self.busy_ends)
        if any(v is not None for v in busy) and any(v is None for v in busy):
            raise ValidationError("Fill all of the busy wait, start and end, or none of them.")
        if self.busy_starts is not None and self.busy_starts == self.busy_ends:
            raise ValidationError({"busy_ends": "The end must differ from the start."})
        if self.busy_days == "0000000":
            raise ValidationError({"busy_days": "Pick at least one day."})

    def as_crossing(self) -> Crossing:
        return Crossing(
            id=str(self.id),
            name=self.name,
            lon=self.lon,
            lat=self.lat,
            radius_km=self.radius_km,
            tz=self.timezone,
            usual_min=self.usual_wait_min,
            busy_min=self.busy_wait_min,
            busy_start=self.busy_starts,
            busy_end=self.busy_ends,
            busy_days=self.busy_days,
            note=self.note,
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
