"""Owners manage their company's API keys and webhooks here (session sign-in, never an API key)."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from audit.services import record
from billing import services as billing
from billing.plans import Feature
from orgs.roles import Perm
from orgs.tenancy import OrgScopedViewSet

from . import delivery, keys
from .models import ApiKey, Webhook
from .serializers import MAX_KEYS, MAX_WEBHOOKS, ApiKeySerializer, WebhookSerializer


class IntegrationThrottle(UserRateThrottle):
    scope = "integrations"  # making keys and test pings


class ApiKeyViewSet(OrgScopedViewSet):
    """GET lists keys (never the keys themselves); POST makes one and returns it once; DELETE revokes."""

    model = ApiKey
    serializer_class = ApiKeySerializer
    pagination_class = None
    http_method_names = ["get", "post", "delete", "head", "options"]
    read_perm = Perm.ORG_MANAGE
    write_perm = Perm.ORG_MANAGE

    def get_throttles(self):
        return [IntegrationThrottle()] if self.action == "create" else super().get_throttles()

    def get_queryset(self):
        return super().get_queryset().select_related("created_by")

    def create(self, request, *args, **kwargs):
        billing.require(self.org, Feature.API)
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            if ApiKey.objects.filter(organization=self.org, revoked_at__isnull=True).count() >= MAX_KEYS:
                raise ValidationError({"detail": f"A company can have {MAX_KEYS} keys. Revoke one you no longer use."})
            raw, prefix = keys.new_key()
            key = s.save(organization=self.org, prefix=prefix, digest=keys.digest(raw), created_by=request.user)
            record(self.org, "api_key.created", target=key, label=key.name, request=request)
        return Response({**self.get_serializer(key).data, "key": raw}, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        key = self.get_object()
        if key.revoked_at is None:
            key.revoked_at = timezone.now()
            key.save(update_fields=["revoked_at"])
            record(self.org, "api_key.revoked", target=key, label=key.name, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WebhookViewSet(OrgScopedViewSet):
    """Webhooks. The signing secret is returned on create and on rotate only."""

    model = Webhook
    serializer_class = WebhookSerializer
    pagination_class = None
    read_perm = Perm.ORG_MANAGE
    write_perm = Perm.ORG_MANAGE

    def get_throttles(self):
        if self.action in ("create", "test", "rotate"):
            return [IntegrationThrottle()]
        return super().get_throttles()

    def create(self, request, *args, **kwargs):
        billing.require(self.org, Feature.API)
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        if Webhook.objects.filter(organization=self.org).count() >= MAX_WEBHOOKS:
            raise ValidationError({"detail": f"A company can have {MAX_WEBHOOKS} webhooks."})
        hook = s.save(organization=self.org, secret=delivery.new_secret(), created_by=request.user)
        record(self.org, "webhook.created", target=hook, label=hook.url, request=request)
        return Response({**self.get_serializer(hook).data, "secret": hook.secret}, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer) -> None:
        extra = {"failures": 0} if serializer.validated_data.get("is_active") else {}
        hook = serializer.save(**extra)
        record(self.org, "webhook.updated", target=hook, label=hook.url, request=self.request)

    def perform_destroy(self, instance: Webhook) -> None:
        record(self.org, "webhook.deleted", target=instance, label=instance.url, request=self.request)
        instance.delete()

    @action(detail=True, methods=["post"])
    def rotate(self, request, org_id, pk=None):
        hook = self.get_object()
        hook.secret = delivery.new_secret()
        hook.save(update_fields=["secret"])
        record(self.org, "webhook.rotated", target=hook, label=hook.url, request=request)
        return Response({**self.get_serializer(hook).data, "secret": hook.secret})

    @action(detail=True, methods=["post"])
    def test(self, request, org_id, pk=None):
        """Send a `ping` now and say what the receiver answered."""
        billing.require(self.org, Feature.API)
        hook = self.get_object()
        try:
            result = delivery.post(hook.url, hook.secret, "ping", {"organization": str(self.org.pk)})
        except (delivery.Refused, delivery.Failed) as exc:
            return Response({"ok": False, "status": str(exc)})
        return Response({"ok": True, "status": str(result.status)})
