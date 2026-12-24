"""Browser push notifications: Web Push (RFC 8030) with VAPID (RFC 8292) and aes128gcm (RFC 8291).

A browser that turns notifications on hands us a subscription: a push-service
URL and two public keys. To notify it we encrypt the message to those keys,
so the push service (Google, Mozilla, Apple, Microsoft) carries it without
being able to read it, and sign a short-lived VAPID token that proves the
message comes from this server.

The URL comes from the browser, so it is checked against the known push
services before it is stored and again before it is called: otherwise anyone
signed in could make the server send requests to an address of their choice.

`WEBPUSH_VAPID_PRIVATE_KEY` (make one with `manage.py webpush_keys`) turns
push on; without it the feature is off and nothing is sent.
"""

from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlsplit

import http_ece
import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from django.conf import settings

from routing.providers import http

DEADLINE_S = 10.0
MAX_REPLY_BYTES = 16 * 1024
# Push services take up to 4 KB of encrypted payload; stay well under it.
MAX_PAYLOAD_BYTES = 3000
TOKEN_LIFETIME_S = 12 * 60 * 60  # VAPID allows at most 24 h
TTL_S = 6 * 60 * 60  # an alert older than this is stale: drop it rather than deliver it late

# The push services that browsers hand out today. Exact hosts, or any subdomain of a suffix.
PUSH_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"})
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")

P256DH_BYTES = 65  # an uncompressed P-256 point
AUTH_BYTES = 16


class PushError(Exception):
    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


class Gone(PushError):
    """The subscription no longer exists: the user turned notifications off or the browser dropped it."""

    def __init__(self, message: str) -> None:
        super().__init__(message, transient=False)


@dataclass(frozen=True, slots=True)
class Target:
    endpoint: str
    p256dh: str
    auth: str


def b64url_decode(value: str) -> bytes:
    value = value.strip()
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def allowed_endpoint(url: str) -> bool:
    """Whether a URL is a real push service: https, default port, no credentials, a known host."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and port in (None, 443)
        and parts.username is None
        and parts.password is None
        and bool(parts.path)
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES))
    )


def valid_keys(p256dh: str, auth: str) -> bool:
    try:
        point, secret = b64url_decode(p256dh), b64url_decode(auth)
    except (ValueError, TypeError):
        return False
    if len(point) != P256DH_BYTES or point[0] != 0x04 or len(secret) != AUTH_BYTES:
        return False
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError:
        return False
    return True


@lru_cache(maxsize=4)
def _private_key(raw: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(b64url_decode(raw), "big"), ec.SECP256R1())


def private_key() -> ec.EllipticCurvePrivateKey | None:
    raw = settings.WEBPUSH_VAPID_PRIVATE_KEY
    if not raw:
        return None
    try:
        return _private_key(raw)
    except (ValueError, TypeError):
        return None


def enabled() -> bool:
    return private_key() is not None


def _public(key: ec.EllipticCurvePrivateKey) -> str:
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64url(point)


def public_key() -> str:
    """The VAPID public key a browser needs to subscribe ("applicationServerKey"), or "" when push is off."""
    key = private_key()
    return _public(key) if key is not None else ""


def public_from(private: str) -> str:
    return _public(_private_key(private))


def new_private_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return b64url(key.private_numbers().private_value.to_bytes(32, "big"))


def contact() -> str:
    """Who the push services can reach about this sender: a mailto: or https: URL."""
    if settings.WEBPUSH_CONTACT:
        return settings.WEBPUSH_CONTACT
    if settings.FRONTEND_URL.startswith("https://"):
        return settings.FRONTEND_URL
    return "mailto:push@localhost"


def vapid_token(endpoint: str, *, now: float | None = None) -> str:
    """A VAPID JWT (ES256) for the endpoint's push service."""
    key = private_key()
    if key is None:
        raise PushError("push is not configured", transient=False)
    parts = urlsplit(endpoint)
    claims = {
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int((now or time.time()) + TOKEN_LIFETIME_S),
        "sub": contact(),
    }
    header = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64url(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header}.{body}".encode()
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    return f"{header}.{body}.{b64url(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def encrypt(payload: bytes, target: Target) -> bytes:
    """Encrypt a message to one browser (aes128gcm). A fresh key and salt every time."""
    return http_ece.encrypt(
        payload,
        salt=os.urandom(16),
        private_key=ec.generate_private_key(ec.SECP256R1()),
        dh=b64url_decode(target.p256dh),
        auth_secret=b64url_decode(target.auth),
        version="aes128gcm",
    )


def send(target: Target, message: dict, *, urgency: str = "normal", ttl: int = TTL_S, topic: str = "") -> None:
    """Deliver one message. Raises Gone when the subscription is dead, PushError otherwise.

    `topic`: a newer message with the same topic replaces an older one still waiting at the push service.
    """
    if not allowed_endpoint(target.endpoint):
        raise PushError("not a push service", transient=False)
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise PushError("message too large", transient=False)
    headers = {
        "Authorization": f"vapid t={vapid_token(target.endpoint)}, k={public_key()}",
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(ttl),
        "Urgency": urgency,
    }
    if topic := "".join(c for c in topic if c.isalnum() or c in "-_")[:32]:
        headers["Topic"] = topic
    try:
        reply = http.post(
            target.endpoint,
            deadline_s=DEADLINE_S,
            data=encrypt(payload, target),
            headers=headers,
            max_bytes=MAX_REPLY_BYTES,
        )
    except requests.RequestException as exc:
        raise PushError(type(exc).__name__, transient=True) from None
    if reply.status_code in (200, 201, 202):
        return
    if reply.status_code in (404, 410):
        raise Gone(f"HTTP {reply.status_code}")
    transient = reply.status_code == 429 or reply.status_code >= 500
    raise PushError(f"HTTP {reply.status_code}", transient=transient)
