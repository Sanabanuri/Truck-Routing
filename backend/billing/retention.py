"""How long we keep what grows without end. Companies' own records (trips, vehicles, invoices) stay."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone


def purge(*, dry_run: bool = False) -> dict[str, int]:
    # Retention spans several apps; they are imported when a purge runs.
    from alerts.models import Alert
    from audit.models import AuditEvent

    from .models import PaymentEvent

    now = timezone.now()

    def before(name: str):
        return now - timedelta(days=settings.RETENTION_DAYS[name])

    targets = {
        "alerts": Alert.objects.filter(created_at__lt=before("alerts")),  # notifications and deliveries go too
        "activity": AuditEvent.objects.filter(created_at__lt=before("activity")),
        "payment_events": PaymentEvent.objects.filter(received_at__lt=before("payment_events")),
    }
    out = {}
    for name, qs in targets.items():
        out[name] = qs.count() if dry_run else qs.delete()[1].get(qs.model._meta.label, 0)
    return out
