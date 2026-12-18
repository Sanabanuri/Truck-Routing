"""Place search for the API: the configured GeocodingProvider (settings.GEOCODING_PROVIDER)."""

from __future__ import annotations

from .registry import geocoding_provider


def search(query: str, limit: int = 6) -> list[dict]:
    return geocoding_provider().search(query, limit)
