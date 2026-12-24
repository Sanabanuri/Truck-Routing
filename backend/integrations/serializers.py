from __future__ import annotations

from rest_framework import serializers

from . import delivery
from .models import ApiKey, Webhook

EVENTS = [e.value for e in Webhook.Event]
MAX_KEYS = 20
MAX_WEBHOOKS = 10


class ApiKeySerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ApiKey
        fields = ["id", "name", "access", "prefix", "created_at", "created_by_name", "last_used_at", "revoked_at"]
        read_only_fields = ["id", "prefix", "created_at", "created_by_name", "last_used_at", "revoked_at"]

    def get_created_by_name(self, obj: ApiKey) -> str:
        return obj.created_by.display_name if obj.created_by else ""


class WebhookSerializer(serializers.ModelSerializer):
    events = serializers.ListField(child=serializers.ChoiceField(choices=EVENTS), min_length=1, max_length=len(EVENTS))

    class Meta:
        model = Webhook
        fields = ["id", "url", "events", "is_active", "created_at", "last_delivery_at", "last_status", "failures"]
        read_only_fields = ["id", "created_at", "last_delivery_at", "last_status", "failures"]

    def validate_url(self, value: str) -> str:
        try:
            host, port, _ = delivery.check_url(value)
            delivery.public_address(host, port)
        except delivery.Refused as exc:
            raise serializers.ValidationError(f"This address can't be used: {exc}.") from None
        except delivery.Failed:
            raise serializers.ValidationError("We couldn't find this host. Check the address.") from None
        return value

    def validate_events(self, value: list[str]) -> list[str]:
        return sorted(set(value))
