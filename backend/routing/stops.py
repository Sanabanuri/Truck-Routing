"""Stops along a route: fuel stations, rest areas and weighbridges, placed by km.

Asked for one route at a time, after the plan (the planner never waits on it). Anyone may ask,
so the work is bounded before anything else: the line is first sampled down to SAMPLE_POINTS
in one linear pass, then simplified to at most MAX_POINTS points for the provider. Each stop is
placed on the sampled line and its km scaled to the route's real length.

Busy roads have a fuel station every few hundred metres, so fuel is thinned to one per
FUEL_EVERY_KM (preferring one tagged for trucks); every rest area and weighbridge is kept.
"""

from __future__ import annotations

import hashlib
import json

from django.core.cache import cache

from .geo import Coord, cumulative_km, haversine_km, nearest_on_line, simplify
from .providers.overpass import MAX_POINTS
from .providers.registry import stops_provider

RADIUS_M = 1500  # further from the road than this is a detour, not a stop
FUEL_EVERY_KM = 5.0
PLACE_TOLERANCE_DEG = 0.0003  # ~30 m: close enough to place a stop, far fewer points to search
SAMPLE_POINTS = 1000  # simplify is quadratic at worst: never feed it more than this
MAX_ROUTE_KM = 5000.0


def _sample(line: list[Coord]) -> list[Coord]:
    """Every k-th point, keeping both ends: linear, and fine for placing stops 1.5 km off a road."""
    if len(line) <= SAMPLE_POINTS:
        return line
    step = (len(line) - 1) / (SAMPLE_POINTS - 1)
    return [line[round(i * step)] for i in range(SAMPLE_POINTS)]


def _thin_line(line: list[Coord], limit: int) -> list[Coord]:
    tolerance = 0.002  # ~200 m
    out = simplify(line, tolerance)
    while len(out) > limit:
        tolerance *= 1.6
        out = simplify(line, tolerance)
    return out


def _thin_fuel(placed: list[dict]) -> list[dict]:
    out: list[dict] = []
    bucket: dict | None = None
    for p in placed:
        if p["kind"] != "fuel":
            out.append(p)
            continue
        if bucket is not None and p["km"] - bucket["km"] < FUEL_EVERY_KM:
            if p["truck_ok"] and not bucket["truck_ok"]:
                out[out.index(bucket)] = p
                bucket = p
            continue
        out.append(p)
        bucket = p
    return out


CACHE_S = 24 * 3600


def along(line: list[Coord]) -> dict:
    """Raises ValueError for a route too long to be one trip."""
    total_km = sum(haversine_km(a, b) for a, b in zip(line, line[1:]))
    if total_km > MAX_ROUTE_KM:
        raise ValueError(f"A route longer than {MAX_ROUTE_KM:.0f} km is not one trip.")
    sampled = _sample(line)
    key = "stops:along:" + hashlib.sha256(json.dumps([[round(x, 4) for x in p] for p in sampled]).encode()).hexdigest()
    if (hit := cache.get(key)) is not None:
        return hit
    result = _place(sampled, _thin_line(sampled, MAX_POINTS), total_km)
    cache.set(key, result, CACHE_S)
    return result


def _place(line: list[Coord], query_line: list[Coord], total_km: float) -> dict:
    fine = simplify(line, PLACE_TOLERANCE_DEG)
    fine_cum = cumulative_km(fine)
    scale = total_km / fine_cum[-1] if fine_cum[-1] > 0 else 1.0
    placed = []
    found = stops_provider().near_line(query_line, RADIUS_M)
    for s in found.stops:
        off_km, km = nearest_on_line((s.lon, s.lat), fine, fine_cum)
        if off_km * 1000 > RADIUS_M * 1.2:  # near the simplified query line, not the road itself
            continue
        placed.append({**s.__dict__, "km": round(km * scale, 1), "off_road_km": round(off_km, 2)})
    placed.sort(key=lambda p: p["km"])
    # The gap from every station found, before thinning hides some of them.
    marks = [0.0, *(p["km"] for p in placed if p["kind"] == "fuel"), total_km]
    gap = round(max(b - a for a, b in zip(marks, marks[1:])), 1)
    placed = _thin_fuel(placed)
    return {
        "stops": placed,
        "counts": {k: sum(1 for p in placed if p["kind"] == k) for k in ("fuel", "rest_area", "weighbridge")},
        # Unknown when the source capped its answer: missing stations would make up a long gap.
        "longest_without_fuel_km": gap if found.complete else None,
        "complete": found.complete,
        "route_km": round(total_km, 1),
    }
