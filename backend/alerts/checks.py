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


@register()
def webpush_settings(app_configs, **kwargs):
    from . import push

    errors = []
    if settings.WEBPUSH_VAPID_PRIVATE_KEY and not push.enabled():
        errors.append(
            Error(
                "WEBPUSH_VAPID_PRIVATE_KEY is not a valid P-256 private key.",
                hint="Make one with `python manage.py webpush_keys`.",
                id="alerts.E003",
            )
        )
    contact = settings.WEBPUSH_CONTACT
    if contact and not contact.startswith(("mailto:", "https://")):
        errors.append(
            Error(
                "WEBPUSH_CONTACT must be a mailto: or https: URL.", hint="e.g. mailto:ops@example.com", id="alerts.E004"
            )
        )
    return errors
