"""allauth hooks for a headless, email-only setup."""

from __future__ import annotations

from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request) -> bool:
        # SIGNUP_OPEN=false closes self-service signup (invited users still need it: see orgs.invitations).
        return settings.SIGNUP_OPEN

    def send_mail(self, template_prefix: str, email: str, context: dict) -> None:
        context.setdefault("product", "Lanecast")
        super().send_mail(template_prefix, email, context)
