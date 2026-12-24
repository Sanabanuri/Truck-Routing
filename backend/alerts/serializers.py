from __future__ import annotations

from rest_framework import serializers

from . import push
from .models import Alert, AlertPreference, Notification, PushSubscription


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
        fields = ["email", "email_level", "push", "digest"]


class PushKeysSerializer(serializers.Serializer):
    p256dh = serializers.CharField(max_length=100)
    auth = serializers.CharField(max_length=32)


class PushSubscribeSerializer(serializers.Serializer):
    """What `PushManager.subscribe()` returns in the browser, plus the app's language."""

    endpoint = serializers.CharField(max_length=1024)
    keys = PushKeysSerializer()
    language = serializers.ChoiceField(choices=PushSubscription.Language.choices, default="en")

    def validate_endpoint(self, value: str) -> str:
        if not push.allowed_endpoint(value):
            raise serializers.ValidationError("This isn't a browser push address.")
        return value

    def validate_keys(self, value: dict) -> dict:
        if not push.valid_keys(value["p256dh"], value["auth"]):
            raise serializers.ValidationError("These keys aren't valid.")
        return value


class PushSubscriptionSerializer(serializers.ModelSerializer):
    """A device as its owner sees it. The endpoint is a secret, so it isn't sent back."""

    class Meta:
        model = PushSubscription
        fields = ["id", "device", "language", "created_at", "last_sent_at"]
        read_only_fields = fields
