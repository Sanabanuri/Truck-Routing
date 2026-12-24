"""Startup checks for the account and email setup."""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Warning, register

_DEV_BACKENDS = ("console.EmailBackend", "locmem.EmailBackend", "dummy.EmailBackend", "filebased.EmailBackend")


@register()
def email_settings(app_configs, **kwargs):
    if settings.APP_ENV != "production":
        return []
    problems = []
    if settings.EMAIL_BACKEND.endswith(_DEV_BACKENDS):
        problems.append(
            Warning(
                "Production is not sending real email: verification and reset codes will never arrive.",
                hint="Set EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend and the EMAIL_HOST_* variables.",
                id="accounts.W001",
            )
        )
    if not settings.FRONTEND_URL.startswith("https://"):
        problems.append(
            Warning(
                "FRONTEND_URL is not https: links in invitation email would be sent over plain HTTP.",
                hint="Set FRONTEND_URL to the app's public https origin.",
                id="accounts.W002",
            )
        )
    return problems
