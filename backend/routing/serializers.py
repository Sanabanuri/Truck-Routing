from datetime import UTC, timedelta

from django.utils import timezone as dj_tz
from rest_framework import serializers

MAX_DAYS_AHEAD = 5


class PointSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    label = serializers.CharField(required=False, allow_blank=True, max_length=200)


class PlanSerializer(serializers.Serializer):
    origin = PointSerializer()
    destination = PointSerializer()
    departure = serializers.DateTimeField()
    load_lb = serializers.FloatField(min_value=0, max_value=200_000)
    interval_mi = serializers.ChoiceField(choices=[10, 25, 50])
    hos = serializers.BooleanField(default=True)

    def validate_departure(self, value):
        if value.tzinfo is None:
            raise serializers.ValidationError("Include a timezone offset.")
        now = dj_tz.now()
        if value < now - timedelta(hours=1):
            raise serializers.ValidationError("Departure can't be in the past.")
        if value > now + timedelta(days=MAX_DAYS_AHEAD):
            raise serializers.ValidationError(f"Forecasts are only reliable up to {MAX_DAYS_AHEAD} days ahead.")
        return value.astimezone(UTC)

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if abs(o["lat"] - d["lat"]) < 1e-3 and abs(o["lon"] - d["lon"]) < 1e-3:
            raise serializers.ValidationError("Origin and destination are the same place.")
        return attrs


class HeatmapSerializer(serializers.Serializer):
    corridors = serializers.ListField(
        child=serializers.ListField(
            child=serializers.ListField(child=serializers.FloatField(), min_length=2, max_length=2),
            min_length=2,
            max_length=2000,
        ),
        min_length=1,
        max_length=5,
    )
    departure = serializers.DateTimeField()
    load_lb = serializers.FloatField(min_value=0, max_value=200_000)

    def validate_departure(self, value):
        return value.astimezone(UTC)
