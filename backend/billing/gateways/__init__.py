"""The payment gateways this deployment offers, by code (BILLING_GATEWAYS)."""

from __future__ import annotations

from django.conf import settings

from .bank_transfer import BankTransfer
from .base import Checkout, Event, Gateway, GatewayError
from .sandbox import Sandbox

_ALL: dict[str, Gateway] = {g.code: g for g in (BankTransfer(), Sandbox())}

__all__ = ["Checkout", "Event", "Gateway", "GatewayError", "available", "get"]


def available() -> list[Gateway]:
    return [_ALL[code] for code in settings.BILLING_GATEWAYS if code in _ALL]


def get(code: str) -> Gateway | None:
    return next((g for g in available() if g.code == code), None)
