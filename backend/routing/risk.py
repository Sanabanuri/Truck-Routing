"""Weather risk rules from the assessment brief.

Every threshold lives here so the classification can be read (and tested)
against the brief's table in one place.

Boundary convention: the brief's bands share their edges (rain 0.10–0.25 and
0.25–0.50 both contain 0.25). We treat each band as lower-bound inclusive,
so a value that sits exactly on an edge belongs to the *more severe* band.
The top band in the brief is strict ("> 1.00 in/hr", "> 3.0 in/hr"), so the
value 1.00 itself stays Severe while anything above it is No Travel. Wind's
top band is inclusive ("≥ 55 mph").
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return {
            Risk.LOW: "Low",
            Risk.MODERATE: "Moderate",
            Risk.HIGH: "High",
            Risk.SEVERE: "Severe",
            Risk.NO_TRAVEL: "No Travel",
        }[self]

    @property
    def key(self) -> str:
        return self.name.lower()


# Lower edges of Moderate, High, Severe. A value at or above edge[i] is at
# least level i + 1.
WIND_EDGES_MPH = (25.0, 35.0, 45.0)
WIND_NO_TRAVEL_MPH = 55.0  # inclusive: >= 55 mph

RAIN_EDGES_IN_HR = (0.10, 0.25, 0.50)
RAIN_NO_TRAVEL_IN_HR = 1.00  # strict: > 1.00 in/hr

SNOW_EDGES_IN_HR = (0.5, 1.0, 2.0)
SNOW_NO_TRAVEL_IN_HR = 3.0  # strict: > 3.0 in/hr

# Load rules (pounds).
NO_TRAVEL_LOAD_45_54_LB = 30_000  # 45–54 mph + load > 30,000 lb -> No Travel
SEVERE_LOAD_35_44_LB = 40_000  # 35–44 mph + load > 40,000 lb -> Severe


def _banded(value: float, edges: tuple[float, float, float], top: float, top_inclusive: bool) -> Risk:
    if (value >= top) if top_inclusive else (value > top):
        return Risk.NO_TRAVEL
    level = Risk.LOW
    for i, edge in enumerate(edges):
        if value >= edge:
            level = Risk(i + 1)
    return level


def wind_risk(wind_mph: float, load_lb: float) -> Risk:
    """Wind band, then the brief's load rules on top of it."""
    base = _banded(wind_mph, WIND_EDGES_MPH, WIND_NO_TRAVEL_MPH, top_inclusive=True)
    if base == Risk.SEVERE and load_lb > NO_TRAVEL_LOAD_45_54_LB:
        return Risk.NO_TRAVEL
    if base == Risk.HIGH and load_lb > SEVERE_LOAD_35_44_LB:
        return Risk.SEVERE
    return base


def rain_risk(rain_in_hr: float) -> Risk:
    return _banded(rain_in_hr, RAIN_EDGES_IN_HR, RAIN_NO_TRAVEL_IN_HR, top_inclusive=False)


def snow_risk(snow_in_hr: float) -> Risk:
    return _banded(snow_in_hr, SNOW_EDGES_IN_HR, SNOW_NO_TRAVEL_IN_HR, top_inclusive=False)


@dataclass(frozen=True)
class Assessment:
    level: Risk
    wind: Risk
    rain: Risk
    snow: Risk
    # Which condition(s) set the overall level, e.g. ["wind"].
    drivers: tuple[str, ...]
    load_adjusted: bool


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
    """A checkpoint's risk is the worst of its wind, rain and snow levels."""
    w = wind_risk(wind_mph, load_lb)
    r = rain_risk(rain_in_hr)
    s = snow_risk(snow_in_hr)
    level = max(w, r, s)
    drivers = tuple(name for name, lvl in (("wind", w), ("rain", r), ("snow", s)) if lvl == level and level > Risk.LOW)
    load_adjusted = w != _banded(wind_mph, WIND_EDGES_MPH, WIND_NO_TRAVEL_MPH, top_inclusive=True)
    return Assessment(level=level, wind=w, rain=r, snow=s, drivers=drivers, load_adjusted=load_adjusted)


def _continuous(value: float, edges: tuple[float, ...], top: float) -> float:
    """Map a reading onto 0..4 smoothly (level + position inside its band).

    Used only to shade the heatmap so intensity grows gradually instead of
    jumping between five flat colours. It never changes a classification.
    """
    bounds = (0.0, *edges, top)
    if value >= top:
        return 4.0
    for i in range(len(bounds) - 1):
        lo, hi = bounds[i], bounds[i + 1]
        if value < hi:
            return i + (value - lo) / (hi - lo)
    return 4.0


def intensity(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> float:
    """0..4 heatmap intensity consistent with `assess` (never below its level)."""
    level = assess(wind_mph, rain_in_hr, snow_in_hr, load_lb).level
    smooth = max(
        _continuous(wind_mph, WIND_EDGES_MPH, WIND_NO_TRAVEL_MPH),
        _continuous(rain_in_hr, RAIN_EDGES_IN_HR, RAIN_NO_TRAVEL_IN_HR),
        _continuous(snow_in_hr, SNOW_EDGES_IN_HR, SNOW_NO_TRAVEL_IN_HR),
    )
    # Load rules can raise the level above the raw reading; keep the shade
    # inside the classified band so map colour and checkpoint badge agree.
    return round(min(max(smooth, float(level)), float(level) + 0.99), 2)
