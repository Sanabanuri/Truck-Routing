"""Startup checks for provider configuration (run by `manage.py check` and at server start)."""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Warning, register

from .providers.registry import GEOCODING, ROUTING, STOPS, WEATHER

PUBLIC_OPEN_METEO = "https://api.open-meteo.com/"


@register()
def provider_settings(app_configs, **kwargs):
    problems = []
    unknown = [n for n in settings.ROUTING_PROVIDERS if n not in ROUTING]
    if unknown:
        problems.append(
            Error(
                f"Unknown routing provider(s) in ROUTING_PROVIDERS: {', '.join(unknown)}",
                hint=f"Known providers: {', '.join(ROUTING)}",
                id="routing.E001",
            )
        )
    if not settings.ROUTING_PROVIDERS:
        problems.append(Error("ROUTING_PROVIDERS is empty.", hint="For example: valhalla,osrm", id="routing.E002"))
    if settings.WEATHER_PROVIDER not in WEATHER:
        problems.append(
            Error(
                f"Unknown WEATHER_PROVIDER: {settings.WEATHER_PROVIDER!r}",
                hint=f"Known providers: {', '.join(WEATHER)}",
                id="routing.E003",
            )
        )
    if settings.GEOCODING_PROVIDER not in GEOCODING:
        problems.append(
            Error(
                f"Unknown GEOCODING_PROVIDER: {settings.GEOCODING_PROVIDER!r}",
                hint=f"Known providers: {', '.join(GEOCODING)}",
                id="routing.E004",
            )
        )
    if settings.STOPS_PROVIDER not in STOPS:
        problems.append(
            Error(
                f"Unknown STOPS_PROVIDER: {settings.STOPS_PROVIDER!r}",
                hint=f"Known providers: {', '.join(STOPS)}",
                id="routing.E006",
            )
        )
    if settings.APP_ENV not in settings.APP_ENVS:
        # A typo ("prod", "Production") would quietly switch off the rules that only production applies.
        problems.append(
            Error(
                f"Unknown APP_ENV {settings.APP_ENV!r}.",
                hint=f"Use one of: {', '.join(settings.APP_ENVS)}.",
                id="lanecast.E001",
            )
        )
    stubbed = "stub" in (*settings.ROUTING_PROVIDERS, settings.WEATHER_PROVIDER, settings.STOPS_PROVIDER)
    if stubbed and not settings.DEBUG and settings.APP_ENV not in {"test", "loadtest"}:
        problems.append(
            Error(
                "The stub routing or weather provider is on: plans would show made-up roads and weather.",
                hint="It is for load tests only. Use valhalla/osrm and open-meteo.",
                id="routing.E005",
            )
        )
    if (
        settings.APP_ENV == "production"
        and settings.OPEN_METEO_URL.startswith(PUBLIC_OPEN_METEO)
        and not settings.OPEN_METEO_API_KEY
    ):
        problems.append(
            Warning(
                "Open-Meteo's free public API is licensed for non-commercial use only.",
                hint="Set OPEN_METEO_URL and OPEN_METEO_API_KEY to a commercial or self-hosted endpoint.",
                id="routing.W001",
            )
        )
    return problems
