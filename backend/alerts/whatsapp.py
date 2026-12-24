"""WhatsApp messages through the Meta WhatsApp Cloud API, or the console in development.

Messages a business starts must use a template approved in Meta's WhatsApp
Manager, in the recipient's language. Lanecast uses two, each with four body
parameters: {{1}} the trip, {{2}} the risk level, {{3}} where and when,
{{4}} the hazards. See docs/whatsapp.md for their wording.

`WHATSAPP_PROVIDER`: "" (off), "console" (log a masked line) or "meta".
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings

from routing.providers import http

log = logging.getLogger(__name__)

GRAPH_URL = "https://graph.facebook.com"
DEADLINE_S = 10.0
MAX_BYTES = 64 * 1024
PARAM_MAX = 200  # keep template parameters short; WhatsApp refuses long or multi-line ones


class WhatsAppError(Exception):
    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


def enabled() -> bool:
    return settings.WHATSAPP_PROVIDER in {"console", "meta"}


def mask(phone: str) -> str:
    """+923001234567 → +92••••••4567: enough to tell numbers apart in a log or the UI."""
    return phone[:3] + "•" * max(len(phone) - 7, 0) + phone[-4:] if len(phone) > 7 else "•" * len(phone)


def _clean(text: str) -> str:
    return " ".join(str(text).split())[:PARAM_MAX]


def send_template(to: str, template: str, lang: str, params: list[str]) -> str:
    """Send one template message to an E.164 number; returns the provider's message id."""
    body_params = [{"type": "text", "text": _clean(p)} for p in params]
    if settings.WHATSAPP_PROVIDER == "console":
        log.info("whatsapp %s to %s (%s): %s", template, mask(to), lang, " | ".join(p["text"] for p in body_params))
        return "console"
    if settings.WHATSAPP_PROVIDER != "meta":
        raise WhatsAppError("WhatsApp is not configured", transient=False)

    url = f"{GRAPH_URL}/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to.lstrip("+"),
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": lang},
            "components": [{"type": "body", "parameters": body_params}],
        },
    }
    try:
        reply = http.post(
            url,
            deadline_s=DEADLINE_S,
            json=payload,
            headers={"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"},
            max_bytes=MAX_BYTES,
        )
    except requests.RequestException as exc:  # timeouts, refused connections, oversized replies
        raise WhatsAppError(type(exc).__name__, transient=True) from None
    try:
        data = reply.json()
    except ValueError:
        data = {}
    if reply.status_code == 200:
        messages = data.get("messages") or [{}]
        return str(messages[0].get("id", ""))[:128]
    # Rate limits and server errors pass; a bad number, template or token will not.
    transient = reply.status_code == 429 or reply.status_code >= 500
    code = (data.get("error") or {}).get("code", "")
    raise WhatsAppError(f"HTTP {reply.status_code} {code}".strip(), transient=transient)
