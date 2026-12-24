"""Hourly forecasts from Open-Meteo, plus its CAMS dust forecast.

The public endpoints need no key but are for non-commercial use only. Before a
paid launch, set OPEN_METEO_URL / OPEN_METEO_AIR_URL + OPEN_METEO_API_KEY to
the commercial endpoints or a self-hosted instance (the open-source server
takes the same requests).

Points are snapped to a 0.1° cell (~11 km), finer than the 10 km checkpoint
spacing, so nearby checkpoints and heatmap cells share one lookup. Each
cell's hourly forecast is cached for 30 minutes.

Times are requested as Unix seconds (always UTC) with `timezone=auto`, which
also tells us each cell's IANA time zone for local ETAs. The window starts a
day back so the current hour is covered in every time zone, and the flood
factor has the previous hours' rain.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import requests
from django.conf import settings
from django.core.cache import cache

from . import ProviderError, http
from .base import Cell, Hourly, WeatherProvider

log = logging.getLogger(__name__)

BATCH = 100  # locations per request; keeps the URL comfortably short
PAST_DAYS = 1
FORECAST_DAYS = 8
DUST_FORECAST_DAYS = 7  # the air-quality API's limit
CACHE_TTL_S = 60 * 30
CACHE_VERSION = "v5"
TIMEOUT_S = 25
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m,dew_point_2m,visibility,weather_code"


def _window() -> tuple[str, str]:
    today = datetime.now(UTC).date()
    start = today - timedelta(days=PAST_DAYS)
    return start.isoformat(), (today + timedelta(days=FORECAST_DAYS - 1)).isoformat()


def _key(cell: Cell, start: str) -> str:
    return f"wx:{CACHE_VERSION}:open-meteo:{cell[0]:.2f},{cell[1]:.2f}:{start}"


def _get(url: str, params: dict, what: str) -> list[dict]:
    if settings.OPEN_METEO_API_KEY:
        params = {**params, "apikey": settings.OPEN_METEO_API_KEY}
    try:
        resp = http.get(url, params=params, deadline_s=TIMEOUT_S)
    except requests.RequestException as exc:
        raise ProviderError(f"The {what} service did not respond. Please try again.") from exc
    if resp.status_code == 429:
        raise ProviderError(f"The {what} service's free tier is busy. Wait a minute and retry.", 503)
    if resp.status_code != 200:
        # Open-Meteo explains refusals as {"error": true, "reason": "..."}; keep it for the logs only.
        try:
            reason = str(resp.json().get("reason", ""))[:200]
        except (ValueError, AttributeError):
            reason = ""
        log.warning("%s service answered HTTP %s: %s", what, resp.status_code, reason)
        raise ProviderError(f"The {what} service could not return a forecast.")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise ProviderError(f"The {what} service sent an unreadable answer.") from exc
    return [payload] if isinstance(payload, dict) else payload


def _coords(cells: list[Cell]) -> dict:
    return {
        "latitude": ",".join(f"{c[0]:.2f}" for c in cells),
        "longitude": ",".join(f"{c[1]:.2f}" for c in cells),
    }


def _liquid(rain: list, showers: list) -> list[float]:
    return [(r or 0.0) + (s or 0.0) for r, s in zip(rain, showers)]


def _series(h: dict, name: str, model: str | None) -> list:
    return h[f"{name}_{model}"] if model else h[name]


def _hourly(h: dict, tz: str, model: str | None) -> Hourly:
    return Hourly(
        start=datetime.fromtimestamp(int(h["time"][0]), UTC),
        wind_kmh=_series(h, "wind_speed_10m", model),
        gust_kmh=_series(h, "wind_gusts_10m", model),
        rain_mm=_liquid(_series(h, "rain", model), _series(h, "showers", model)),
        snow_cm=_series(h, "snowfall", model),
        temp_c=_series(h, "temperature_2m", model),
        visibility_m=_series(h, "visibility", model),
        code=_series(h, "weather_code", model),
        dew_point_c=h.get(f"dew_point_2m_{model}" if model else "dew_point_2m"),
        tz=tz,
    )


def _covered(hourly: Hourly) -> bool:
    """A model that doesn't cover a place answers nulls; don't compare against that."""
    return any(v is not None for v in hourly.wind_kmh)


def _fetch_weather(cells: list[Cell], start: str, end: str) -> dict[Cell, Hourly]:
    second = settings.OPEN_METEO_SECOND_MODEL
    params = {
        **_coords(cells),
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",  # snowfall then comes in cm
        "temperature_unit": "celsius",
        "timezone": "auto",
        "timeformat": "unixtime",
        "start_date": start,
        "end_date": end,
    }
    if second:
        params["models"] = f"best_match,{second}"
    payload = _get(settings.OPEN_METEO_URL, params, "weather")
    if len(payload) != len(cells):
        raise ProviderError("The weather service returned the wrong number of places.")
    out: dict[Cell, Hourly] = {}
    try:
        for cell, item in zip(cells, payload):
            h = item["hourly"]
            tz = str(item.get("timezone") or "UTC")
            hourly = _hourly(h, tz, "best_match" if second else None)
            if second:
                alt = _hourly(h, tz, second)
                hourly.second = alt if _covered(alt) else None
            out[cell] = hourly
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ProviderError("The weather service sent an unexpected answer.") from exc
    return out


def _fetch_dust(cells: list[Cell]) -> dict[Cell, dict[int, float | None]]:
    """Dust by Unix hour for each cell. Best effort: an outage only loses the dust factor."""
    if not settings.OPEN_METEO_AIR_URL:
        return {}
    params = {
        **_coords(cells),
        "hourly": "dust",
        "timezone": "GMT",
        "timeformat": "unixtime",
        "past_days": PAST_DAYS,
        "forecast_days": DUST_FORECAST_DAYS,
    }
    try:
        payload = _get(settings.OPEN_METEO_AIR_URL, params, "air-quality")
        if len(payload) != len(cells):
            raise ProviderError("wrong number of places")
        return {cell: dict(zip(item["hourly"]["time"], item["hourly"]["dust"])) for cell, item in zip(cells, payload)}
    except (ProviderError, KeyError, TypeError, ValueError) as exc:
        log.warning("dust forecast unavailable, scoring dust as unknown: %s", exc)
        return {}


def _fetch_batch(cells: list[Cell], start: str, end: str) -> dict[Cell, Hourly]:
    out = _fetch_weather(cells, start, end)
    dust = _fetch_dust(cells)
    for cell, hourly in out.items():
        by_hour = dust.get(cell)
        if by_hour:
            t0 = int(hourly.start.timestamp())
            hourly.dust_ugm3 = [by_hour.get(t0 + i * 3600) for i in range(len(hourly.wind_kmh))]
            if hourly.second is not None:
                hourly.second.dust_ugm3 = hourly.dust_ugm3  # one dust model (CAMS) for both
    return out


def _get_hourly(cells: list[Cell], max_age_s: int | None = None) -> dict[Cell, Hourly]:
    """Forecast for every cell, from cache where possible (and no older than `max_age_s`)."""
    start, end = _window()
    unique = list(dict.fromkeys(cells))
    found = cache.get_many([_key(c, start) for c in unique])
    oldest = None if max_age_s is None else time.time() - max_age_s
    result: dict[Cell, Hourly] = {}
    missing: list[Cell] = []
    for c in unique:
        hit = found.get(_key(c, start))  # (fetched at, forecast)
        if hit is None or (oldest is not None and hit[0] < oldest):
            missing.append(c)
        else:
            result[c] = hit[1]
    batches = [missing[i : i + BATCH] for i in range(0, len(missing), BATCH)]
    if batches:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for fetched in pool.map(lambda b: _fetch_batch(b, start, end), batches):
                result.update(fetched)
                now = time.time()
                cache.set_many({_key(c, start): (now, v) for c, v in fetched.items()}, CACHE_TTL_S)
    return result


class OpenMeteoWeather(WeatherProvider):
    name = "open-meteo"

    def is_configured(self) -> bool:
        return bool(settings.OPEN_METEO_URL)

    def get_hourly(self, cells: list[Cell], max_age_s: int | None = None) -> dict[Cell, Hourly]:
        return _get_hourly(cells, max_age_s)
