"""Recording activity. Call `record()` after the change has been saved.

Events are written in the same transaction as the change, so a rolled-back change
leaves no event behind, and a recorded event always describes something that happened.
"""

from __future__ import annotations

import ipaddress
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import models
from rest_framework.throttling import BaseThrottle

from orgs.models import Organization

from .models import AuditEvent

# Personal data: the log notes that it changed, never the values.
PRIVATE_FIELDS = frozenset({"phone", "email", "whatsapp_opt_in_at"})
MAX_VALUE_LEN = 120


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat().replace("+00:00", "Z")
    if isinstance(value, models.Model):
        return str(value)[:MAX_VALUE_LEN]
    if isinstance(value, uuid.UUID):
        return str(value)
    return str(value)[:MAX_VALUE_LEN]


def snapshot(instance: models.Model, fields: tuple[str, ...]) -> dict[str, Any]:
    return {f: _plain(getattr(instance, f)) for f in fields}


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list]:
    out: dict[str, list] = {}
    for field, old in before.items():
        new = after.get(field)
        if old != new:
            out[field] = ["", "changed"] if field in PRIVATE_FIELDS else [old, new]
    return out


def client_ip(request) -> str | None:
    """The caller's address, read the same way throttling reads it (TRUSTED_PROXY_COUNT)."""
    if request is None:
        return None
    ident = BaseThrottle().get_ident(request)
    try:
        return str(ipaddress.ip_address(ident))
    except ValueError:
        return None


def record(
    org: Organization,
    action: str,
    *,
    actor=None,
    target: models.Model | None = None,
    label: str = "",
    changes: dict | None = None,
    request=None,
) -> AuditEvent:
    if actor is None and request is not None and request.user.is_authenticated:
        actor = request.user
    target_type, _, _ = action.partition(".")
    return AuditEvent.objects.create(
        organization=org,
        actor=actor,
        actor_label=getattr(actor, "email", "") or "",
        action=action,
        target_type=target_type,
        target_id=str(target.pk) if target is not None and target.pk is not None else "",
        target_label=(label or (str(target) if target is not None else ""))[:200],
        changes=changes or {},
        ip=client_ip(request),
    )
