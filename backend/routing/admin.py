from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.utils import timezone

from . import calibration, regions
from .models import BorderCrossing, RegionCalibration, RoadClosure, TruckTimeWindow


@admin.register(RoadClosure)
class RoadClosureAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "road", "starts_at", "ends_at", "in_force", "is_active"]
    list_filter = ["kind", "is_active"]
    search_fields = ["name", "road", "note", "source"]
    ordering = ["-starts_at"]
    fieldsets = [
        (None, {"fields": ["kind", "name", "road", "note", "source"]}),
        ("Where", {"fields": ["lat", "lon", "radius_km"], "description": "A point on the road, in decimal degrees."}),
        ("When", {"fields": ["starts_at", "ends_at", "is_active"]}),
        ("Record", {"fields": ["created_by", "created_at", "updated_at"]}),
    ]
    readonly_fields = ["created_by", "created_at", "updated_at"]
    actions = ["end_now"]

    @admin.display(boolean=True, description="In force now")
    def in_force(self, closure: RoadClosure) -> bool:
        now = timezone.now()
        return closure.is_active and closure.starts_at <= now and (closure.ends_at is None or now < closure.ends_at)

    @admin.action(description="End the selected closures now")
    def end_now(self, request, queryset) -> None:
        now = timezone.now()
        ended = queryset.filter(starts_at__lt=now).update(ends_at=now, updated_at=now)
        queryset.filter(starts_at__gte=now).update(is_active=False, updated_at=now)
        self.message_user(request, f"Ended {ended} closure(s).")

    def save_model(self, request, obj: RoadClosure, form, change) -> None:
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


def _defaults(factor: str, edge: str) -> str:
    """ "Defaults: PK 500 · AE 500 · SA 500 · INTL 500" for one edge, so staff see what they change."""
    parts = []
    for code, profile in regions.PROFILES.items():
        value = getattr(getattr(profile, factor), edge)
        parts.append(f"{code.upper()} {'none' if value is None else f'{value:g}'}")
    return "Default: " + " · ".join(parts)


class _CalibrationFormBase(forms.ModelForm):
    """One number field per factor and edge; only the ones filled in are stored."""

    class Meta:
        model = RegionCalibration
        fields = ["region", "truck_max_kmh", "reason"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for factor, edges in (self.instance.thresholds or {}).items():
            for edge, value in edges.items():
                name = f"{factor}__{edge}"
                if name in self.fields:
                    self.initial.setdefault(name, value)

    def clean(self):
        data = super().clean()
        thresholds: dict[str, dict[str, float]] = {}
        for factor in calibration.FACTORS:
            for edge in calibration.EDGES:
                value = data.get(f"{factor}__{edge}")
                if value is not None:
                    thresholds.setdefault(factor, {})[edge] = value
        region = data.get("region")
        if region:
            try:
                calibration.apply(regions.get(region), thresholds, data.get("truck_max_kmh"))
            except ValueError as exc:
                raise ValidationError(str(exc)) from None
        self.instance.thresholds = thresholds
        return data


RegionCalibrationForm = type(
    "RegionCalibrationForm",
    (_CalibrationFormBase,),
    {
        f"{factor}__{edge}": forms.FloatField(
            required=False, label=calibration.EDGE_LABELS[edge], help_text=_defaults(factor, edge)
        )
        for factor in calibration.FACTORS
        for edge in calibration.EDGES
    },
)


@admin.register(RegionCalibration)
class RegionCalibrationAdmin(admin.ModelAdmin):
    """Tune a region's risk thresholds without a deploy. Empty fields keep the default."""

    form = RegionCalibrationForm
    list_display = ["region", "changed", "truck_max_kmh", "reason", "updated_by", "updated_at"]
    readonly_fields = ["updated_by", "updated_at"]
    fieldsets = [
        (
            None,
            {
                "fields": ["region", "reason"],
                "description": "Plans made after you save use these values. Leave a field empty to keep the "
                "default shown under it. Delete the calibration to go back to the defaults.",
            },
        ),
        *[
            (label, {"fields": [tuple(f"{factor}__{edge}" for edge in calibration.EDGES)]})
            for factor, (label, _low, _high) in calibration.FACTORS.items()
        ],
        ("Speed", {"fields": ["truck_max_kmh"]}),
        ("Record", {"fields": ["updated_by", "updated_at"]}),
    ]

    @admin.display(description="Changed")
    def changed(self, obj: RegionCalibration) -> str:
        return ", ".join(sorted(obj.thresholds)) or "—"

    def save_model(self, request, obj: RegionCalibration, form, change) -> None:
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(TruckTimeWindow)
class TruckTimeWindowAdmin(admin.ModelAdmin):
    """City truck bans. Enter each from the city's own notification, and say which in Source."""

    list_display = ["name", "starts", "ends", "days", "min_weight_t", "is_active", "updated_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "note", "source"]
    fieldsets = [
        (None, {"fields": ["name", "note", "source", "is_active"]}),
        ("Where", {"fields": [("lat", "lon", "radius_km")]}),
        ("When", {"fields": [("starts", "ends", "timezone"), "days", "min_weight_t"]}),
    ]


@admin.register(BorderCrossing)
class BorderCrossingAdmin(admin.ModelAdmin):
    """Border crossings and the wait trucks can expect. Say where each estimate comes from in Source."""

    list_display = ["name", "usual_wait_min", "busy_wait_min", "busy_starts", "busy_ends", "is_active", "updated_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "note", "source"]
    fieldsets = [
        (None, {"fields": ["name", "note", "source", "is_active"]}),
        ("Where", {"fields": [("lat", "lon", "radius_km"), "timezone"]}),
        ("Wait", {"fields": ["usual_wait_min", ("busy_wait_min", "busy_starts", "busy_ends"), "busy_days"]}),
    ]
