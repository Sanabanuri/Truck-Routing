"""Weather risk classification.

A checkpoint is scored on seven factors, each against the thresholds of the
trip's region (regions.py), and takes the worst of them:

    wind        sustained wind and gusts, km/h (plus the light-vehicle rule)
    rain        liquid precipitation, mm/h
    snow        snowfall, cm/h
    visibility  metres (fog, haze, smog); lower is worse
    heat        air temperature, °C (tyres, brakes, engine, driver)
    dust        surface dust concentration, µg/m³ (sand and dust storms)
    flood       rain over the last 6 hours, mm (flash and urban flooding)

Boundary convention: each band is inclusive at its lower edge (in the
direction of severity), so a reading exactly on an edge belongs to the more
severe band. The No Travel edge is strict unless `top_inclusive` is set.
A missing reading never raises risk: the factor counts as Low.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .regions import RiskProfile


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


FACTORS = ("wind", "rain", "snow", "visibility", "heat", "dust", "flood")


@dataclass(frozen=True)
class Bands:
    """Lower edges of Moderate, High and Severe, plus an optional No Travel edge."""

    moderate: float
    high: float
    severe: float
    no_travel: float | None = None  # None: this factor alone never stops travel
    top_inclusive: bool = False
    descending: bool = False  # True when lower readings are worse (visibility)
    # Reading where heatmap shading starts. Default: 0, or twice the Moderate
    # edge for descending factors. Heat sets it so a normal day stays unshaded.
    floor: float | None = None

    def __post_init__(self):
        edges = [self.moderate, self.high, self.severe]
        if self.no_travel is not None:
            edges.append(self.no_travel)
        ordered = sorted(edges, reverse=self.descending)
        if edges != ordered or len(set(edges)) != len(edges):
            direction = "decreasing" if self.descending else "increasing"
            raise ValueError(f"band edges must be strictly {direction}: {edges}")
        if self.floor is not None and self._signed(self.floor) >= self._signed(self.moderate):
            raise ValueError("floor must be less severe than the Moderate edge")

    def _signed(self, value: float) -> float:
        return -value if self.descending else value

    def level(self, value: float | None) -> Risk:
        if value is None:
            return Risk.LOW
        v = self._signed(value)
        if self.no_travel is not None:
            top = self._signed(self.no_travel)
            if (v >= top) if self.top_inclusive else (v > top):
                return Risk.NO_TRAVEL
        for level, edge in ((Risk.SEVERE, self.severe), (Risk.HIGH, self.high), (Risk.MODERATE, self.moderate)):
            if v >= self._signed(edge):
                return level
        return Risk.LOW

    def continuous(self, value: float | None) -> float:
        """Smooth 0..4 position used only to shade the heatmap; never changes a level.

        The Low band starts at `floor`. A factor without a No Travel edge
        tops out below 4.
        """
        if value is None:
            return 0.0
        v = self._signed(value)
        if self.floor is not None:
            floor = self._signed(self.floor)
        else:
            floor = self._signed(self.moderate * 2) if self.descending else 0.0
        top_edge = self.no_travel if self.no_travel is not None else self.severe + (self.severe - self.high)
        bounds = [floor, *(self._signed(e) for e in (self.moderate, self.high, self.severe, top_edge))]
        if v <= bounds[0]:
            return 0.0
        for i in range(4):
            lo, hi = bounds[i], bounds[i + 1]
            if v < hi:
                return i + (v - lo) / (hi - lo)
        return 4.0 if self.no_travel is not None else 3.99

    def as_dict(self) -> dict:
        return {
            "moderate": self.moderate,
            "high": self.high,
            "severe": self.severe,
            "no_travel": self.no_travel,
            "top_inclusive": self.top_inclusive,
            "descending": self.descending,
        }


@dataclass(frozen=True)
class LoadRule:
    """Raise the wind level one step for vehicles in a weight range.

    Light, high-sided trucks (empty trailers, small rigids) are the ones that
    blow over in crosswinds, so the shipped profiles raise their wind level.
    """

    at: Risk  # applies when the wind factor is exactly this level
    raise_to: Risk
    max_gross_t: float | None = None  # applies at or below this weight
    min_gross_t: float | None = None  # applies above this weight

    def applies(self, wind: Risk, gross_t: float) -> bool:
        if wind != self.at:
            return False
        if self.max_gross_t is not None and gross_t > self.max_gross_t:
            return False
        if self.min_gross_t is not None and gross_t <= self.min_gross_t:
            return False
        return True

    def as_dict(self) -> dict:
        return {
            "at": self.at.key,
            "raise_to": self.raise_to.key,
            "max_gross_t": self.max_gross_t,
            "min_gross_t": self.min_gross_t,
        }


# Fog codes (WMO 45, 48) count as at least Moderate visibility risk when the
# model gives no visibility figure.
FOG_CODES = frozenset({45, 48})

# Radiation fog: near-saturated air (temperature within 1 °C of the dew point), light wind and
# no rain. Models often keep their visibility at its clear-sky ceiling on such nights (the
# replay of the 24 Dec 2024 M-2 closure showed 24 km), so these conditions count as at least
# Moderate visibility risk unless the model itself reports fog under 1 km.
FOG_SPREAD_C = 1.0
FOG_MAX_WIND_KMH = 10.0


def fog_likely(wx: Mapping) -> bool:
    temp, dew = wx.get("temp_c"), wx.get("dew_point_c")
    if temp is None or dew is None:
        return False
    return (
        temp - dew <= FOG_SPREAD_C
        and (wx.get("wind_kmh") or 0.0) <= FOG_MAX_WIND_KMH
        and not (wx.get("rain_mm_hr") or 0.0) > 0
    )


@dataclass(frozen=True)
class Assessment:
    level: Risk
    factors: Mapping[str, Risk]
    drivers: tuple[str, ...]  # factor(s) that set the overall level
    load_adjusted: bool

    def as_dict(self) -> dict:
        return {
            "level": int(self.level),
            "key": self.level.key,
            "label": self.level.label,
            "factors": {name: int(lvl) for name, lvl in self.factors.items()},
            "drivers": list(self.drivers),
            "load_adjusted": self.load_adjusted,
        }


def _wind_base(wx: Mapping, profile: RiskProfile) -> Risk:
    return max(profile.wind.level(wx.get("wind_kmh")), profile.gust.level(wx.get("gust_kmh")))


def _factor_levels(wx: Mapping, profile: RiskProfile) -> dict[str, Risk]:
    visibility = profile.visibility.level(wx.get("visibility_m"))
    if (wx.get("visibility_m") is None and wx.get("code") in FOG_CODES) or fog_likely(wx):
        visibility = max(visibility, Risk.MODERATE)
    return {
        "wind": _wind_base(wx, profile),
        "rain": profile.rain.level(wx.get("rain_mm_hr")),
        "snow": profile.snow.level(wx.get("snow_cm_hr")),
        "visibility": visibility,
        "heat": profile.heat.level(wx.get("temp_c")),
        "dust": profile.dust.level(wx.get("dust_ugm3")),
        "flood": profile.flood.level(wx.get("flood_mm_6h")),
    }


def assess(wx: Mapping, gross_t: float, profile: RiskProfile) -> Assessment:
    """Score one hour of weather at one place for a truck of `gross_t` tonnes."""
    factors = _factor_levels(wx, profile)
    base_wind = factors["wind"]
    for rule in profile.load_rules:
        if rule.applies(base_wind, gross_t):
            factors["wind"] = max(base_wind, rule.raise_to)
            break
    level = max(factors.values())
    drivers = tuple(name for name in FACTORS if factors[name] == level and level > Risk.LOW)
    return Assessment(level=level, factors=factors, drivers=drivers, load_adjusted=factors["wind"] != base_wind)


def intensity(wx: Mapping, gross_t: float, profile: RiskProfile) -> float:
    """0..4 heatmap shade consistent with `assess` (always inside its level's band)."""
    level = assess(wx, gross_t, profile).level
    smooth = max(
        profile.wind.continuous(wx.get("wind_kmh")),
        profile.gust.continuous(wx.get("gust_kmh")),
        profile.rain.continuous(wx.get("rain_mm_hr")),
        profile.snow.continuous(wx.get("snow_cm_hr")),
        profile.visibility.continuous(wx.get("visibility_m")),
        profile.heat.continuous(wx.get("temp_c")),
        profile.dust.continuous(wx.get("dust_ugm3")),
        profile.flood.continuous(wx.get("flood_mm_6h")),
    )
    # Rules (load, fog code) can move the level away from the raw readings;
    # keep the shade inside the classified band so map and badge agree.
    return round(min(max(smooth, float(level)), float(level) + 0.99), 2)
