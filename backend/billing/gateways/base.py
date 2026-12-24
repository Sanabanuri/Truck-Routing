"""What every payment gateway provides. Real gateways (Safepay, PayFast, Stripe, Tap) plug in here."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from billing.models import Invoice


class GatewayError(Exception):
    """The message isn't from the gateway (bad signature, stale, malformed). Answered with 400."""


@dataclass(frozen=True)
class Checkout:
    kind: str  # "redirect" (send the browser to url), "instructions" (bank transfer), "sandbox"
    url: str = ""
    instructions: str = ""


@dataclass(frozen=True)
class Event:
    id: str  # the gateway's own id: a replay carries the same one
    kind: str  # "payment.succeeded", "payment.failed", ...
    invoice_number: str
    amount: int  # minor units
    currency: str
    reference: str = ""  # the gateway's payment id, kept on the invoice
    payload: dict[str, Any] = field(default_factory=dict)


class Gateway(Protocol):
    code: str
    name: str

    def checkout(self, invoice: Invoice, return_url: str) -> Checkout: ...

    def parse_webhook(self, body: bytes, headers) -> Event:
        """Verify and read a webhook. Raise GatewayError for anything not provably from the gateway."""
        ...
