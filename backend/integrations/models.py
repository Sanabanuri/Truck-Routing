"""Ways a company's own systems talk to Lanecast: API keys in, webhooks out."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from orgs.tenancy import TenantModel
from orgs.validators import plain_text


class ApiKey(TenantModel):
    """A secret a company's system sends as `Authorization: Bearer lc_…`.

    Only a SHA-256 of the key is stored; the key itself is shown once, when it is made.
    The prefix (the part before the secret) identifies it in lists and logs.
    """

    class Access(models.TextChoices):
        READ = "read", "Read trips and vehicles"
        WRITE = "write", "Read, create and plan trips"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60, validators=[plain_text])
    access = models.CharField(max_length=8, choices=Access.choices, default=Access.READ)
    prefix = models.CharField(max_length=16, unique=True)
    digest = models.CharField(max_length=64, unique=True)  # hex SHA-256 of the whole key
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}…)"


class Webhook(TenantModel):
    """An https address Lanecast POSTs signed events to."""

    class Event(models.TextChoices):
        RISK_CHANGED = "trip.risk_changed", "The risk on a trip's road ahead changed"
        STARTED = "trip.started", "A trip started"
        COMPLETED = "trip.completed", "A trip finished"
        ROAD_REPORT = "road_report.created", "A driver reported something on the road"

    MAX_FAILURES = 15  # in a row; then it is switched off and the owners see why

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    url = models.URLField(max_length=500)
    events = models.JSONField(default=list)
    secret = models.CharField(max_length=64)  # signs each delivery; shown to owners, never sent
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_delivery_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=40, blank=True)  # "200", "timeout", "refused: private address"…
    failures = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return self.url
