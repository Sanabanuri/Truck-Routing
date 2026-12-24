"""Who did what in a company, kept as plain facts that outlive the rows they describe."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from orgs.tenancy import TenantModel


class AuditEvent(TenantModel):
    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField(default=timezone.now)
    # The person, and their email at the time: the account may be deleted later.
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    actor_label = models.CharField(max_length=254, blank=True)
    action = models.CharField(max_length=48)  # "<target type>.<verb>", e.g. "trip.approved"
    target_type = models.CharField(max_length=32)
    target_id = models.CharField(max_length=64, blank=True)
    target_label = models.CharField(max_length=200, blank=True)
    # {field: [before, after]}; personal fields only say that they changed.
    changes = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["organization", "-created_at"], name="audit_event_org_created")]

    def __str__(self) -> str:
        return f"{self.actor_label or 'system'}: {self.action} {self.target_label}".strip()
