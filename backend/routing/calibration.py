"""Staff-tuned risk thresholds, layered over the defaults in regions.py.

The defaults are a first calibration from public guidance. Pilot fleets will
show where they are too strict or too loose, and that tuning shouldn't wait for
a deploy. Staff change a region's edges in the admin (`RegionCalibration`); a
plan made after that uses them. Every value is checked before it is saved: it
must be a number inside a plausible range for its factor, and a factor's edges
must still rise (or fall, for visibility) from Moderate to No travel.

Overrides are read once a minute at most (the cache below), and dropped from
the cache whenever one is saved or deleted.
"""

from __future__ import annotations

import dataclasses
import logging
import math

from django.core.cache import cache

from .regions import RiskProfile

log = logging.getLogger(__name__)

CACHE_KEY = "routing:calibrations:v1"
CACHE_S = 60

EDGES = ("moderate", "high", "severe", "no_travel")
EDGE_LABELS = {"moderate": "Moderate", "high": "High", "severe": "Severe", "no_travel": "No travel"}

# Factor: (label with unit, lowest and highest value an edge may take). Ranges keep a typo
# (an extra zero, a value in the wrong unit) from quietly turning a whole region green or red.
FACTORS: dict[str, tuple[str, float, float]] = {
    "wind": ("Sustained wind, km/h", 5, 200),
    "gust": ("Gusts, km/h", 5, 250),
    "rain": ("Rain, mm/h", 0.1, 300),
    "snow": ("Snow, cm/h", 0.1, 50),
    "visibility": ("Visibility, m (lower is worse)", 10, 20000),
    "heat": ("Heat, °C", 20, 65),
    "dust": ("Dust, µg/m³", 10, 10000),
    "flood": ("Rain in the last 6 h, mm", 1, 1000),
}
TRUCK_KMH = (30, 130)


def apply(profile: RiskProfile, thresholds: dict, truck_max_kmh: float | None = None) -> RiskProfile:
    """The profile with these edges changed. Raises ValueError, in words staff can act on, if any is wrong."""
    if not isinstance(thresholds, dict):
        raise ValueError("Thresholds must be a mapping of factor to edges.")
    changes: dict = {}
    for factor, edges in thresholds.items():
        if factor not in FACTORS:
            raise ValueError(f"Unknown factor {factor!r}.")
        if not isinstance(edges, dict):
            raise ValueError(f"{factor}: edges must be a mapping.")
        label, low, high = FACTORS[factor]
        for edge, value in edges.items():
            if edge not in EDGES:
                raise ValueError(f"{factor}: unknown edge {edge!r}.")
            if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
                raise ValueError(f"{label}: {EDGE_LABELS[edge]} must be a number.")
            if not low <= value <= high:
                raise ValueError(f"{label}: {EDGE_LABELS[edge]} must be between {low:g} and {high:g}.")
        try:
            changes[factor] = dataclasses.replace(getattr(profile, factor), **{k: float(v) for k, v in edges.items()})
        except ValueError:
            order = "fall" if getattr(profile, factor).descending else "rise"
            raise ValueError(f"{label}: the edges must {order} from Moderate to No travel.") from None
    if truck_max_kmh is not None:
        if not TRUCK_KMH[0] <= truck_max_kmh <= TRUCK_KMH[1]:
            raise ValueError(f"Truck speed must be between {TRUCK_KMH[0]} and {TRUCK_KMH[1]} km/h.")
        changes["truck_max_kmh"] = float(truck_max_kmh)
    return dataclasses.replace(profile, **changes) if changes else profile


def _overrides() -> dict[str, tuple[dict, float | None]]:
    data = cache.get(CACHE_KEY)
    if data is None:
        from .models import RegionCalibration

        data = {c.region: (c.thresholds, c.truck_max_kmh) for c in RegionCalibration.objects.all()}
        cache.set(CACHE_KEY, data, CACHE_S)
    return data


def resolve(profile: RiskProfile) -> RiskProfile:
    """The profile planning should use: the defaults with any staff calibration applied."""
    override = _overrides().get(profile.code)
    if not override:
        return profile
    try:
        return apply(profile, *override)
    except ValueError:  # saved values are validated; this only guards against a hand-edited row
        log.exception("ignoring an invalid calibration for region %s", profile.code)
        return profile


def invalidate() -> None:
    cache.delete(CACHE_KEY)
