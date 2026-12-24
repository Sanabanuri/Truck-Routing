"""Which provider implementation runs, chosen by settings.

Names are validated at startup by a Django system check (routing/checks.py),
so a typo in ROUTING_PROVIDERS fails `manage.py check` instead of silently
falling back.
"""

from __future__ import annotations

from django.conf import settings

from . import ProviderError
from .base import GeocodingProvider, RoutingProvider, StopsProvider, WeatherProvider
from .open_meteo import OpenMeteoWeather
from .osrm import OsrmRouter
from .overpass import OverpassStops
from .photon import PhotonGeocoder
from .stub import StubRouter, StubStops, StubWeather
from .valhalla import ValhallaRouter

ROUTING: dict[str, type[RoutingProvider]] = {cls.name: cls for cls in (ValhallaRouter, OsrmRouter, StubRouter)}
WEATHER: dict[str, type[WeatherProvider]] = {cls.name: cls for cls in (OpenMeteoWeather, StubWeather)}
GEOCODING: dict[str, type[GeocodingProvider]] = {cls.name: cls for cls in (PhotonGeocoder,)}
STOPS: dict[str, type[StopsProvider]] = {cls.name: cls for cls in (OverpassStops, StubStops)}


def routing_providers() -> list[RoutingProvider]:
    """Configured routing providers, in the order they are tried."""
    out = []
    for name in settings.ROUTING_PROVIDERS:
        cls = ROUTING.get(name)
        if cls is None:
            continue
        provider = cls()
        if provider.is_configured():
            out.append(provider)
    return out


def weather_provider() -> WeatherProvider:
    cls = WEATHER.get(settings.WEATHER_PROVIDER)
    provider = cls() if cls else None
    if provider is None or not provider.is_configured():
        raise ProviderError("No weather service is configured.", 503)
    return provider


def geocoding_provider() -> GeocodingProvider:
    cls = GEOCODING.get(settings.GEOCODING_PROVIDER)
    provider = cls() if cls else None
    if provider is None or not provider.is_configured():
        raise ProviderError("Place search is not configured.", 503)
    return provider


def stops_provider() -> StopsProvider:
    cls = STOPS.get(settings.STOPS_PROVIDER)
    provider = cls() if cls else None
    if provider is None or not provider.is_configured():
        raise ProviderError("Stops along the route are not configured.", 503)
    return provider
