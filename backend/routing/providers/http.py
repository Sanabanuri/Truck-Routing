"""Outbound HTTP for providers: one deadline for the whole exchange and a size cap.

`requests` applies its timeout to each socket operation, so a server that
answers slowly, or trickles bytes, can hold a worker long past it. Here the
body is read in chunks against a wall-clock deadline and refused past
`max_bytes` (counted after decompression, so a gzip bomb is caught too).
Redirects are not followed: every provider URL is configured, and a redirect
to an internal address must not be fetched on a user's behalf.

A single blocked read can still overrun the deadline by up to its own timeout
(the deadline itself), so the worst case is about twice `deadline_s`.
"""

from __future__ import annotations

import json as jsonlib
import time
from dataclasses import dataclass
from typing import Any

import requests
from django.conf import settings

CHUNK_BYTES = 64 * 1024
MAX_BYTES = 32 * 1024 * 1024
CONNECT_TIMEOUT_S = 5.0


class DeadlineExceeded(requests.Timeout):
    """The whole exchange took longer than its deadline."""


class ResponseTooLarge(requests.RequestException):
    """The response body is larger than the caller accepts."""


@dataclass(frozen=True, slots=True)
class Reply:
    status_code: int
    content: bytes

    def json(self) -> Any:
        """The body as JSON; raises ValueError when it is not."""
        return jsonlib.loads(self.content)


def _fetch(
    method: str, url: str, deadline_s: float, max_bytes: int, headers: dict | None = None, **kwargs: Any
) -> Reply:
    if deadline_s <= 0:
        raise DeadlineExceeded(f"no time left for {url}")
    end = time.monotonic() + deadline_s
    timeout = (min(CONNECT_TIMEOUT_S, deadline_s), deadline_s)
    headers = {**(headers or {}), "User-Agent": settings.HTTP_USER_AGENT}
    with requests.request(
        method, url, headers=headers, timeout=timeout, stream=True, allow_redirects=False, **kwargs
    ) as resp:
        declared = resp.headers.get("Content-Length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise ResponseTooLarge(f"{url} declared {declared} bytes")
        body = bytearray()
        for chunk in resp.iter_content(CHUNK_BYTES):
            body += chunk
            if len(body) > max_bytes:
                raise ResponseTooLarge(f"{url} sent more than {max_bytes} bytes")
            if time.monotonic() > end:
                raise DeadlineExceeded(f"{url} took longer than {deadline_s:.0f} s")
        return Reply(resp.status_code, bytes(body))


def get(url: str, *, deadline_s: float, params: dict | None = None, max_bytes: int = MAX_BYTES) -> Reply:
    return _fetch("GET", url, deadline_s, max_bytes, params=params)


def post(
    url: str,
    *,
    deadline_s: float,
    json: Any = None,
    data: bytes | None = None,
    headers: dict | None = None,
    max_bytes: int = MAX_BYTES,
) -> Reply:
    """POST a JSON body (`json`) or raw bytes (`data`)."""
    return _fetch("POST", url, deadline_s, max_bytes, headers=headers, json=json, data=data)
