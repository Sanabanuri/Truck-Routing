"""Place search via Photon (OpenStreetMap data, no API key).

The public komoot server is for light use; self-host Photon (PHOTON_URL) for production.
"""

from __future__ import annotations

import requests
from django.conf import settings
from django.core.cache import cache

from . import ProviderError, http
from .base import GeocodingProvider

TIMEOUT_S = 8
MAX_BYTES = 1024 * 1024  # a handful of place suggestions


def _label(p: dict) -> tuple[str, str]:
    name = p.get("name") or p.get("street") or ""
    if p.get("housenumber") and p.get("street"):
        name = f"{p['housenumber']} {p['street']}"
    region = ", ".join(
        x for x in (p.get("city") if p.get("city") != name else None, p.get("state"), p.get("countrycode")) if x
    )
    return name, region


def _search(query: str, limit: int = 6) -> list[dict]:
    query = query.strip()
    key = f"geo:photon:{query.lower()}:{limit}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    # No location bias: biasing toward the US centre ranked small-town
    # streets above major cities ("denv" -> "Denver Street, Nebraska").
    params = {"q": query, "limit": limit, "lang": "en"}
    try:
        resp = http.get(settings.PHOTON_URL, params=params, deadline_s=TIMEOUT_S, max_bytes=MAX_BYTES)
    except requests.RequestException as exc:
        raise ProviderError("Place search is unavailable right now.") from exc
    if resp.status_code != 200:
        raise ProviderError("Place search is unavailable right now.")
    try:
        features = resp.json().get("features", [])
    except (ValueError, AttributeError) as exc:
        raise ProviderError("Place search returned an unreadable answer.") from exc
    results = []
    seen = set()
    for f in features:
        try:
            lon, lat = f["geometry"]["coordinates"]
            name, region = _label(f["properties"])
        except (KeyError, TypeError, ValueError):
            continue  # one malformed feature must not hide the rest
        if not name or (name, region) in seen:
            continue
        seen.add((name, region))
        results.append({"name": name, "region": region, "lat": lat, "lon": lon})
    cache.set(key, results, 60 * 60 * 24)
    return results


class PhotonGeocoder(GeocodingProvider):
    name = "photon"

    def is_configured(self) -> bool:
        return bool(settings.PHOTON_URL)

    def search(self, query: str, limit: int = 6) -> list[dict]:
        return _search(query, limit)
