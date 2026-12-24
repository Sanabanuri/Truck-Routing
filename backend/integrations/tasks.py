"""Delivering webhook events in the background, with retries for receivers that are down."""

from __future__ import annotations

import logging

from celery import shared_task
from django.db.models import F
from django.utils import timezone

from . import delivery
from .models import Webhook

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 6  # about an hour in all: 1, 2, 4, 8, 16 then 32 minutes apart


def _record(pk, status: str, *, ok: bool) -> None:
    now = timezone.now()
    if ok:
        Webhook.objects.filter(pk=pk).update(last_delivery_at=now, last_status=status, failures=0)
        return
    Webhook.objects.filter(pk=pk).update(last_delivery_at=now, last_status=status[:40], failures=F("failures") + 1)
    Webhook.objects.filter(pk=pk, failures__gte=Webhook.MAX_FAILURES).update(is_active=False)


@shared_task(name="integrations.deliver", bind=True, max_retries=MAX_ATTEMPTS - 1)
def deliver(self, webhook_id: str, event: str, data: dict) -> str:
    hook = Webhook.objects.filter(pk=webhook_id, is_active=True).first()
    if hook is None:
        return "skipped"
    try:
        result = delivery.post(hook.url, hook.secret, event, data)
    except delivery.Refused as exc:
        _record(hook.pk, f"refused: {exc}", ok=False)
        log.info("webhook %s refused: %s", hook.pk, exc)
        return "refused"
    except delivery.Failed as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(countdown=60 * 2**self.request.retries) from None
        _record(hook.pk, f"failed: {exc}", ok=False)
        return "failed"
    _record(hook.pk, str(result.status), ok=True)
    return "sent"
