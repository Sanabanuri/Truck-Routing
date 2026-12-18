"""Hourly forecasts from Open-Meteo.

The public endpoint needs no key but is for non-commercial use only. Before a
paid launch, set OPEN_METEO_URL + OPEN_METEO_API_KEY to the commercial
endpoint or a self-hosted instance (the open-source server takes the same
requests).

Points are snapped to a 0.1° cell (~7 mi), which is finer than the 10-mile
checkpoint spacing, so nearby checkpoints and heatmap cells share one lookup.
Each cell's 8-day hourly forecast is cached for 30 minutes.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import requests
from django.conf import settings
from django.core.cache import cache

from . import ProviderError
from .base import Cell, Hourly, WeatherProvider

BATCH = 100  # locations per request; keeps the URL comfortably short
FORECAST_DAYS = 8
CACHE_TTL_S = 60 * 30
TIMEOUT_S = 25
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,snowfall,weather_code"


def _window() -> tuple[str, str]:
    today = datetime.now(UTC).date()
    return today.isoformat(), (today + timedelta(days=FORECAST_DAYS - 1)).isoformat()


def _key(cell: Cell, start: str) -> str:
    return f"wx:open-meteo:{cell[0]:.2f},{cell[1]:.2f}:{start}"


def _fetch_batch(cells: list[Cell], start: str, end: str) -> dict[Cell, Hourly]:
    params = {
        "latitude": ",".join(f"{c[0]:.2f}" for c in cells),
        "longitude": ",".join(f"{c[1]:.2f}" for c in cells),
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",  # also makes snowfall inches
        "timezone": "GMT",
        "start_date": start,
        "end_date": end,
    }
    if settings.OPEN_METEO_API_KEY:
        params["apikey"] = settings.OPEN_METEO_API_KEY
    try:
        resp = requests.get(
            settings.OPEN_METEO_URL,
            params=params,
            timeout=TIMEOUT_S,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )
    except requests.RequestException as exc:
        raise ProviderError("The weather service did not respond. Please try again.") from exc
    if resp.status_code == 429:
        raise ProviderError("The weather service's free tier is busy. Wait a minute and retry.", 503)
    if resp.status_code != 200:
        raise ProviderError("The weather service could not return a forecast.")
    payload = resp.json()
    if isinstance(payload, dict):
        payload = [payload]
    out: dict[Cell, Hourly] = {}
    for cell, item in zip(cells, payload):
        h = item["hourly"]
        out[cell] = Hourly(
            start=datetime.fromisoformat(h["time"][0]).replace(tzinfo=UTC),
            wind_mph=h["wind_speed_10m"],
            gust_mph=h["wind_gusts_10m"],
            rain_in=h["rain"],
            snow_in=h["snowfall"],
            code=h["weather_code"],
        )
    return out


def _get_hourly(cells: list[Cell]) -> dict[Cell, Hourly]:
    """Forecast for every cell, from cache where possible."""
    start, end = _window()
    unique = list(dict.fromkeys(cells))
    found = cache.get_many([_key(c, start) for c in unique])
    result: dict[Cell, Hourly] = {}
    missing: list[Cell] = []
    for c in unique:
        hit = found.get(_key(c, start))
        if hit is None:
            missing.append(c)
        else:
            result[c] = hit
    batches = [missing[i : i + BATCH] for i in range(0, len(missing), BATCH)]
    if batches:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for fetched in pool.map(lambda b: _fetch_batch(b, start, end), batches):
                result.update(fetched)
                cache.set_many({_key(c, start): v for c, v in fetched.items()}, CACHE_TTL_S)
    return result


class OpenMeteoWeather(WeatherProvider):
    name = "open-meteo"

    def is_configured(self) -> bool:
        return bool(settings.OPEN_METEO_URL)

    def get_hourly(self, cells: list[Cell]) -> dict[Cell, Hourly]:
        return _get_hourly(cells)
