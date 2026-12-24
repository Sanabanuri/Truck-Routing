"""Startup checks for the account and email setup."""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Warning, register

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


@register()
def admin_settings(app_configs, **kwargs):
    problems = []
    if settings.ADMIN_URL.startswith(("api/", "assets/")) or settings.ADMIN_URL == "/":
        problems.append(
            Error(
                "ADMIN_URL collides with the API or the app's files.",
                hint='Use a path of its own, e.g. "ops-7f3k2/".',
                id="accounts.E001",
            )
        )
    # Any non-debug deployment, even one that forgot APP_ENV=production.
    if not settings.DEBUG and settings.APP_ENV != "test":
        if not settings.ADMIN_REQUIRE_MFA:
            problems.append(
                Warning(
                    "The staff admin is open without two-step verification.",
                    hint="Remove ADMIN_REQUIRE_MFA=false in production.",
                    id="accounts.W003",
                )
            )
        if settings.ADMIN_URL == "admin/":
            problems.append(
                Warning(
                    "The staff admin is at the well-known /admin/ path, where bots look first.",
                    hint='Set ADMIN_URL to an unlisted path, e.g. "ops-7f3k2/".',
                    id="accounts.W004",
                )
            )
    return problems
