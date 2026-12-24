"""A pretend card gateway for development and tests, shaped like the real ones.

Its webhooks are signed like Stripe's: header `Lanecast-Signature: t=<unix>,v1=<hex hmac-sha256>` over
`<t>.<body>` with BILLING_SANDBOX_SECRET. Turned off in production by a system check.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time

from django.conf import settings

from .base import Checkout, Event, GatewayError

HEADER = "Lanecast-Signature"
TOLERANCE_S = 300  # older messages are refused, so a captured one can't be replayed later


def sign(body: bytes, *, at: int | None = None, secret: str | None = None) -> str:
    at = int(time.time()) if at is None else at
    key = (secret or settings.BILLING_SANDBOX_SECRET).encode()
    digest = hmac.new(key, f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={at},v1={digest}"


class Sandbox:
    code = "sandbox"
    name = "Test card (sandbox)"

    def checkout(self, invoice, return_url: str) -> Checkout:
        return Checkout(kind="sandbox")

    def parse_webhook(self, body: bytes, headers) -> Event:
        header = headers.get(HEADER, "")
        parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
        try:
            at = int(parts["t"])
            given = parts["v1"]
        except (KeyError, ValueError):
            raise GatewayError("Missing or malformed signature.") from None
        if abs(time.time() - at) > TOLERANCE_S:
            raise GatewayError("Signature too old.")
        expected = sign(body, at=at).split("v1=", 1)[1]
        if not hmac.compare_digest(expected, given):
            raise GatewayError("Bad signature.")
        try:
            data = json.loads(body)
            return Event(
                id=str(data["id"])[:120],
                kind=str(data["type"])[:40],
                invoice_number=str(data["invoice"])[:24],
                amount=int(data["amount"]),
                currency=str(data["currency"])[:3],
                reference=str(data.get("payment", ""))[:120],
                payload=data,
            )
        except (ValueError, KeyError, TypeError):
            raise GatewayError("Malformed event.") from None
