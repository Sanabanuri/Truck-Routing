"""Startup checks for outgoing alerts."""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Warning, register


@register()
def whatsapp_settings(app_configs, **kwargs):
    provider = settings.WHATSAPP_PROVIDER
    if provider not in {"", "console", "meta"}:
        return [
            Error(f"Unknown WHATSAPP_PROVIDER {provider!r}.", hint='Use "", "console" or "meta".', id="alerts.E001")
        ]
    if provider == "meta" and not (settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID):
        return [
            Error(
                "WHATSAPP_PROVIDER is meta but the access token or phone number id is missing.",
                hint="Set WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID from Meta's WhatsApp Manager.",
                id="alerts.E002",
            )
        ]
    if provider == "console" and settings.APP_ENV == "production":
        return [
            Warning(
                "WhatsApp alerts are only written to the log in production.",
                hint='Set WHATSAPP_PROVIDER=meta to send them, or "" to turn them off.',
                id="alerts.W001",
            )
        ]
    return []
