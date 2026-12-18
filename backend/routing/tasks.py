"""Background tasks (Celery). Phase 3 adds the hourly trip re-check here."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="routing.ping")
def ping() -> str:
    """Round-trip check that a worker is consuming the queue: `ping.delay().get(timeout=5)`."""
    return "pong"
