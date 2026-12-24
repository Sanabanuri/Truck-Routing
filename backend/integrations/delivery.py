"""Sending webhook events: signed, to public https addresses only, with a hard time limit.

Safety rules, because the address comes from a customer:
- https only, default or common ports, no credentials in the URL;
- the host must resolve to public addresses only, checked at send time, and the
  connection goes to the address that was checked (no second DNS lookup an
  attacker could answer differently: DNS rebinding);
- the certificate must be valid for the host; redirects are not followed;
- 10 s to answer, and at most 16 KB of the answer is read.

Each delivery carries `Lanecast-Signature: t=<unix time>,v1=<hex>`, an
HMAC-SHA256 of "<t>.<body>" with the webhook's secret, so the receiver can tell
it came from Lanecast and isn't a replay.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

import certifi
import urllib3

ALLOWED_PORTS = {443, 8443}
CONNECT_S = 5
READ_S = 10
MAX_REPLY_BYTES = 16 * 1024
MAX_BODY_BYTES = 64 * 1024
USER_AGENT = "Lanecast-Webhooks/1.0"


class Refused(Exception):
    """The address may not be used. Not worth a retry."""


class Failed(Exception):
    """The receiver didn't take it (time-out, 5xx, connection error). Worth a retry."""


def new_secret() -> str:
    return f"whsec_{secrets.token_urlsafe(32)}"


def check_url(url: str) -> tuple[str, int, str]:
    """(host, port, path?query) for an address that passes the static rules, else Refused."""
    try:
        parts = urlsplit(url)
        port = parts.port or 443
    except ValueError:
        raise Refused("not a valid address") from None
    if parts.scheme != "https":
        raise Refused("must use https")
    if parts.username or parts.password:
        raise Refused("no user name or password in the address")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host or "." not in host:
        raise Refused("needs a full host name")
    if port not in ALLOWED_PORTS:
        raise Refused(f"port must be one of {sorted(ALLOWED_PORTS)}")
    try:
        ipaddress.ip_address(host)
        raise Refused("use a host name, not an IP address")
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        raise Refused("private address")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return host, port, path


def public_address(host: str, port: int) -> str:
    """One public IP the host resolves to. Refused if any of its addresses is not public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise Failed("host not found") from None
    ips = {info[4][0] for info in infos}
    if not ips:
        raise Failed("host not found")
    for ip in ips:
        if not ipaddress.ip_address(ip.split("%")[0]).is_global:
            raise Refused("private address")
    return sorted(ips)[0]


def sign(secret: str, body: bytes, at: int) -> str:
    mac = hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={at},v1={mac}"


@dataclass(frozen=True)
class Result:
    status: int


def post(url: str, secret: str, event: str, payload: dict) -> Result:
    host, port, path = check_url(url)
    ip = public_address(host, port)
    delivery = str(uuid.uuid4())
    body = json.dumps(
        {"id": delivery, "type": event, "created_at": int(time.time()), "data": payload},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    if len(body) > MAX_BODY_BYTES:
        raise Refused("event too large")
    at = int(time.time())
    headers = {
        "Host": host if port == 443 else f"{host}:{port}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Lanecast-Event": event,
        "Lanecast-Delivery": delivery,
        "Lanecast-Signature": sign(secret, body, at),
    }
    pool = urllib3.HTTPSConnectionPool(
        ip,
        port=port,
        server_hostname=host,
        assert_hostname=host,
        cert_reqs="CERT_REQUIRED",
        ca_certs=certifi.where(),
        timeout=urllib3.Timeout(connect=CONNECT_S, read=READ_S),
        retries=False,
        maxsize=1,
    )
    try:
        reply = pool.urlopen("POST", path, body=body, headers=headers, redirect=False, preload_content=False)
        try:
            reply.read(MAX_REPLY_BYTES)
        finally:
            reply.release_conn()
    except urllib3.exceptions.TimeoutError:
        raise Failed("timeout") from None
    except urllib3.exceptions.SSLError:
        raise Refused("certificate not valid for the host") from None
    except urllib3.exceptions.HTTPError as exc:
        raise Failed(f"connection failed: {type(exc).__name__}") from None
    finally:
        pool.close()
    if 200 <= reply.status < 300:
        return Result(reply.status)
    if reply.status in (408, 429) or reply.status >= 500:
        raise Failed(str(reply.status))
    raise Refused(str(reply.status))
