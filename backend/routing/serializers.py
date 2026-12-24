from datetime import UTC, timedelta

from django.utils import timezone as dj_tz
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from . import regions
from .providers.base import VehicleProfile

MAX_DAYS_AHEAD = 5
INTERVALS_KM = (10, 25, 50)
REGION_CHOICES = sorted(regions.PROFILES)


class AwareDateTimeField(serializers.DateTimeField):
    """ISO 8601 date-time that must carry its own offset.

    DRF would silently read a naive value in the server's time zone, which
    puts the truck on the road hours early or late for a user elsewhere.
    """

    def to_internal_value(self, value):
        if isinstance(value, str):
            try:
                parsed = parse_datetime(value.strip())
            except ValueError:
                parsed = None
            if parsed is not None and parsed.tzinfo is None:
                raise serializers.ValidationError("Include a timezone offset.")
        return super().to_internal_value(value)


def _future_departure(value):
    now = dj_tz.now()
    if value < now - timedelta(hours=1):
        raise serializers.ValidationError("Departure can't be in the past.")
    if value > now + timedelta(days=MAX_DAYS_AHEAD):
        raise serializers.ValidationError(f"Forecasts are only reliable up to {MAX_DAYS_AHEAD} days ahead.")
    return value.astimezone(UTC)


class PointSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    label = serializers.CharField(required=False, allow_blank=True, max_length=200)


# Generous physical bounds for a road vehicle, not legal limits. Shared with fleet.Vehicle.
VEHICLE_LIMITS: dict[str, tuple[float, float]] = {
    "gross_weight_t": (1, 100),
    "axle_load_t": (1, 25),
    "height_m": (1.5, 5.5),
    "width_m": (1.2, 4.0),
    "length_m": (3, 35),
    "axle_count": (2, 12),
}


def _bounded(field: str, **kwargs):
    lo, hi = VEHICLE_LIMITS[field]
    if field == "axle_count":
        return serializers.IntegerField(min_value=int(lo), max_value=int(hi), **kwargs)
    return serializers.FloatField(min_value=lo, max_value=hi, **kwargs)


class VehicleSerializer(serializers.Serializer):
    """Truck dimensions for one plan."""

    gross_weight_t = _bounded("gross_weight_t")
    axle_load_t = _bounded("axle_load_t", required=False)
    height_m = _bounded("height_m", required=False)
    width_m = _bounded("width_m", required=False)
    length_m = _bounded("length_m", required=False)
    axle_count = _bounded("axle_count", required=False)
    hazmat = serializers.BooleanField(default=False)

    def to_internal_value(self, data) -> VehicleProfile:
        return VehicleProfile(**super().to_internal_value(data))


class PlanSerializer(serializers.Serializer):
    origin = PointSerializer()
    destination = PointSerializer()
    departure = AwareDateTimeField()
    vehicle = VehicleSerializer()
    interval_km = serializers.ChoiceField(choices=INTERVALS_KM)
    rest_stops = serializers.BooleanField(default=True)
    # Omitted: detected from the origin.
    region = serializers.ChoiceField(choices=REGION_CHOICES, required=False, allow_null=True)

    def validate_departure(self, value):
        return _future_departure(value)

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if abs(o["lat"] - d["lat"]) < 1e-3 and abs(o["lon"] - d["lon"]) < 1e-3:
            raise serializers.ValidationError("Origin and destination are the same place.")
        return attrs


class CoordinateField(serializers.ListField):
    """[lon, lat] with range checks."""

    child = serializers.FloatField()

    def __init__(self, **kwargs):
        super().__init__(min_length=2, max_length=2, **kwargs)

    def to_internal_value(self, data):
        lon, lat = super().to_internal_value(data)
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise serializers.ValidationError("Coordinates must be [lon, lat] within range.")
        return (lon, lat)


class HeatmapSerializer(serializers.Serializer):
    corridors = serializers.ListField(
        child=serializers.ListField(child=CoordinateField(), min_length=2, max_length=2000),
        min_length=1,
        max_length=5,
    )
    departure = AwareDateTimeField()
    gross_weight_t = serializers.FloatField(min_value=1, max_value=100)
    region = serializers.ChoiceField(choices=REGION_CHOICES, required=False, allow_null=True)

    def validate_departure(self, value):
        return _future_departure(value)


class StopsSerializer(serializers.Serializer):
    line = serializers.ListField(child=CoordinateField(), min_length=2, max_length=5000)


class LocationQuerySerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
