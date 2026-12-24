"""API keys: making them, and recognising them on a request.

A key looks like `lc_3f9a1c2b7d4e_<43 random characters>`. The part up to the
second underscore is its prefix, stored as is so people can tell keys apart; the
whole key is stored only as a SHA-256 digest. A key carries 256 bits of
randomness, so a plain digest (no salt, no slow hash) is enough: there is
nothing to guess.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from .models import ApiKey

PREFIX = "lc_"
MAX_LEN = 100
TOUCH_EVERY = timedelta(minutes=5)  # last_used_at is a hint, not a log: don't write on every call


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_key() -> tuple[str, str]:
    """A fresh key and its prefix. Store the prefix and the digest; show the key once."""
    prefix = f"{PREFIX}{secrets.token_hex(6)}"
    return f"{prefix}_{secrets.token_urlsafe(32)}", prefix


@dataclass(frozen=True)
class KeyPrincipal:
    """Stands in for request.user on API calls, so throttles and permissions have something to look at."""

    key: ApiKey
    is_authenticated: bool = True
    is_active: bool = True
    is_staff: bool = False
    is_superuser: bool = False

    @property
    def pk(self) -> str:
        return f"apikey:{self.key.pk}"

    id = pk


class ApiKeyAuthentication(BaseAuthentication):
    """`Authorization: Bearer lc_…`. Used only by /api/v1/, never alongside session cookies."""

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != b"bearer":
            return None
        if len(parts) != 2:
            raise AuthenticationFailed("Send the key as: Authorization: Bearer <key>.")
        try:
            raw = parts[1].decode("ascii")
        except UnicodeDecodeError:
            raise AuthenticationFailed("Invalid API key.") from None
        if not raw.startswith(PREFIX) or len(raw) > MAX_LEN:
            raise AuthenticationFailed("Invalid API key.")
        key = ApiKey.objects.select_related("organization").filter(digest=digest(raw), revoked_at__isnull=True).first()
        if key is None:
            raise AuthenticationFailed("Invalid API key.")
        now = timezone.now()
        if key.last_used_at is None or now - key.last_used_at > TOUCH_EVERY:
            ApiKey.objects.filter(pk=key.pk).update(last_used_at=now)
        return KeyPrincipal(key), key

    def authenticate_header(self, request) -> str:
        return 'Bearer realm="lanecast"'
