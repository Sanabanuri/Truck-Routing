"""Fuel stations, rest areas and weighbridges along a route, from OpenStreetMap via Overpass.

The public Overpass servers are free and shared (fair use: a few thousand queries a day), so
answers are cached per simplified line for a week, and the query is bounded: one line of at
most MAX_POINTS points, a server-side timeout, and a cap on the elements returned. Self-host
Overpass (OVERPASS_URL) before heavy use.
"""

from __future__ import annotations

import hashlib
import time

import requests
from django.conf import settings
from django.core.cache import cache

from ..geo import Coord
from . import ProviderError, http
from .base import Stop, StopsFound, StopsProvider

DEADLINE_S = 30
MAX_BYTES = 8 * 1024 * 1024
MAX_POINTS = 200
MAX_ELEMENTS = 4000  # a full answer is ~1 MB; reaching the cap marks the result incomplete
# The public server's fair use is per client address, ours: all visitors together send at most this
# many queries a minute (cached answers don't count).
SITE_QUERIES_PER_MIN = 20
CACHE_S = 7 * 24 * 3600

_UNAVAILABLE = "Stops along the route are unavailable right now."


def _query(line: list[Coord], radius_m: int) -> str:
    # Overpass reads "around" with several points as a polyline (lat,lon pairs).
    path = ",".join(f"{lat:.5f},{lon:.5f}" for lon, lat in line)
    around = f"(around:{int(radius_m)},{path})"
    return (
        f"[out:json][timeout:{DEADLINE_S - 5}];"
        f'(nwr{around}["amenity"="fuel"];'
        f'nwr{around}["highway"~"^(rest_area|services)$"];'
        f'nwr{around}["amenity"="weighbridge"];);'
        f"out center {MAX_ELEMENTS};"
    )


def _kind(tags: dict) -> str | None:
    if tags.get("amenity") == "fuel":
        return "fuel"
    if tags.get("highway") in ("rest_area", "services"):
        return "rest_area"
    if tags.get("amenity") == "weighbridge":
        return "weighbridge"
    return None


def _truck_ok(tags: dict) -> bool | None:
    for key in ("hgv", "fuel:HGV_diesel", "fuel:diesel"):
        v = tags.get(key)
        if v in ("yes", "designated"):
            return True
        if v == "no" and key == "hgv":
            return False
    return None


def parse(payload: dict) -> StopsFound:
    """Stops in an Overpass answer. Raises ValueError for a server-side error (timeout, memory)."""
    remark = str(payload.get("remark") or "")
    if "error" in remark.lower():
        raise ValueError(remark[:200])  # a cut-short answer would read as "no fuel here"
    elements = payload.get("elements", [])
    out: list[Stop] = []
    seen: set[tuple] = set()
    for el in elements:
        try:
            tags = el.get("tags") or {}
            kind = _kind(tags)
            if kind is None:
                continue
            lat = el["lat"] if "lat" in el else el["center"]["lat"]
            lon = el["lon"] if "lon" in el else el["center"]["lon"]
            lat, lon = float(lat), float(lon)
        except (KeyError, TypeError, ValueError):
            continue  # one odd element must not hide the rest
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        name = str(tags.get("name:en") or tags.get("name") or tags.get("brand") or "")[:80]
        key = (kind, round(lat, 4), round(lon, 4))
        if key in seen:
            continue
        seen.add(key)
        out.append(Stop(kind=kind, name=name, lat=lat, lon=lon, truck_ok=_truck_ok(tags)))
    return StopsFound(out, complete=len(elements) < MAX_ELEMENTS)


def _site_budget() -> bool:
    """Take one of this minute's upstream queries; False when they are used up."""
    key = f"stops:overpass:budget:{int(time.time() // 60)}"
    cache.add(key, 0, 120)
    try:
        return cache.incr(key) <= SITE_QUERIES_PER_MIN
    except ValueError:  # expired between add and incr
        return True


class OverpassStops(StopsProvider):
    name = "overpass"

    def is_configured(self) -> bool:
        return bool(settings.OVERPASS_URL)

    def near_line(self, line: list[Coord], radius_m: int) -> StopsFound:
        if len(line) < 2 or len(line) > MAX_POINTS:
            raise ValueError("line must have 2..MAX_POINTS points")
        query = _query(line, radius_m)
        key = "stops:overpass:" + hashlib.sha256(query.encode()).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return StopsFound([Stop(**s) for s in cached["stops"]], cached["complete"])
        if not _site_budget():
            raise ProviderError(_UNAVAILABLE, 503)
        try:
            resp = http.post(
                settings.OVERPASS_URL,
                data=f"data={requests.utils.quote(query)}".encode(),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                deadline_s=DEADLINE_S,
                max_bytes=MAX_BYTES,
            )
        except requests.RequestException as exc:
            raise ProviderError(_UNAVAILABLE) from exc
        if resp.status_code != 200:
            raise ProviderError(_UNAVAILABLE, 503 if resp.status_code in (429, 504) else 502)
        try:
            found = parse(resp.json())
        except (ValueError, AttributeError) as exc:
            raise ProviderError(_UNAVAILABLE) from exc
        cache.set(key, {"stops": [s.__dict__ for s in found.stops], "complete": found.complete}, CACHE_S)
        return found
