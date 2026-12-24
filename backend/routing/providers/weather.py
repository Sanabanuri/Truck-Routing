"""Weather for the engine: the configured WeatherProvider plus shared types.

The planner and heatmap import this module only. Which service answers is
chosen by settings.WEATHER_PROVIDER (see registry.py).
"""

from __future__ import annotations

from .base import CELL_DEG, Cell, Hourly, cell_of
from .registry import weather_provider

__all__ = ["CELL_DEG", "WEATHER_CODES", "Cell", "Hourly", "cell_of", "get_hourly"]


def get_hourly(cells: list[Cell], max_age_s: int | None = None) -> dict[Cell, Hourly]:
    """Forecast for every cell, from the configured provider (no copy older than `max_age_s`)."""
    return weather_provider().get_hourly(cells, max_age_s)


# WMO weather interpretation codes (used by Open-Meteo and most forecast APIs).
WEATHER_CODES = {
    0: "Clear",
    1: "Mostly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Freezing fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Rain showers",
    81: "Rain showers",
    82: "Violent showers",
    85: "Snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm, hail",
    99: "Thunderstorm, hail",
}
