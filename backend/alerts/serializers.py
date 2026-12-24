from __future__ import annotations

from rest_framework import serializers

from .models import Alert, AlertPreference, Notification


class AlertSerializer(serializers.ModelSerializer):
    trip = serializers.SerializerMethodField()

    class Meta:
        model = Alert
        fields = ["id", "kind", "severity", "level_from", "level_to", "watch", "created_at", "trip"]
        read_only_fields = fields

    def get_trip(self, alert: Alert) -> dict:
        t = alert.trip
        return {
            "id": str(t.pk),
            "origin": t.origin_label,
            "destination": t.destination_label,
            "reference": t.reference,
            "departure": t.departure,
            "status": t.status,
        }


class NotificationSerializer(serializers.ModelSerializer):
    alert = AlertSerializer(read_only=True)

    class Meta:
        model = Notification
        fields = ["id", "alert", "read_at", "created_at"]
        read_only_fields = fields


class AlertPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = AlertPreference
        fields = ["email", "email_level"]
