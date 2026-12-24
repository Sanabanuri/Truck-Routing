"""Bank transfer: the company pays the invoice by transfer; staff mark it paid in the admin."""

from __future__ import annotations

from django.conf import settings

from .base import Checkout, Event, GatewayError


class BankTransfer:
    code = "bank_transfer"
    name = "Bank transfer"

    def checkout(self, invoice, return_url: str) -> Checkout:
        details = settings.BILLING_BANK_DETAILS or "Ask us for our bank details."
        return Checkout(kind="instructions", instructions=details)

    def parse_webhook(self, body: bytes, headers) -> Event:
        raise GatewayError("Bank transfers have no webhook.")
