"""Error tracking. Sentry is enabled only when SENTRY_DSN is set."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def init_sentry(dsn: str, *, environment: str, release: str, traces_sample_rate: float = 0.0) -> bool:
    if not dsn:
        return False
    import sentry_sdk

    # Django, Celery and logging integrations are enabled automatically.
    sentry_sdk.init(dsn=dsn, environment=environment, release=release, traces_sample_rate=traces_sample_rate)
    log.info("Sentry enabled (environment=%s, release=%s)", environment, release)
    return True
