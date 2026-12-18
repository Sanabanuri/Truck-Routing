"""Small geometry helpers. Coordinates are (lon, lat) like GeoJSON."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

Coord = tuple[float, float]  # (lon, lat)


def haversine_mi(a: Coord, b: Coord) -> float:
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def interpolate(cum: Sequence[float], values: Sequence[float], x: float) -> float:
    """Linear interpolation of `values` (indexed like the sorted `cum`) at x."""
    if x <= cum[0]:
        return values[0]
    if x >= cum[-1]:
        return values[-1]
    i = bisect_right(cum, x) - 1
    span = cum[i + 1] - cum[i]
    t = 0.0 if span == 0 else (x - cum[i]) / span
    return values[i] + t * (values[i + 1] - values[i])


def point_at(coords: Sequence[Coord], cum_mi: Sequence[float], mile: float) -> Coord:
    lon = interpolate(cum_mi, [c[0] for c in coords], mile)
    lat = interpolate(cum_mi, [c[1] for c in coords], mile)
    return (lon, lat)


def simplify(coords: Sequence[Coord], tolerance_deg: float) -> list[Coord]:
    """Ramer–Douglas–Peucker, iterative so long routes don't hit recursion limits."""
    n = len(coords)
    if n < 3:
        return list(coords)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg * tolerance_deg
    while stack:
        start, end = stack.pop()
        ax, ay = coords[start]
        bx, by = coords[end]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        best_i, best_d = -1, tol2
        for i in range(start + 1, end):
            px, py = coords[i]
            if seg2 == 0:
                d = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                qx, qy = ax + t * dx, ay + t * dy
                d = (px - qx) ** 2 + (py - qy) ** 2
            if d > best_d:
                best_i, best_d = i, d
        if best_i != -1:
            keep[best_i] = True
            stack.append((start, best_i))
            stack.append((best_i, end))
    return [c for c, k in zip(coords, keep) if k]


def bbox(coords: Sequence[Coord]) -> tuple[float, float, float, float]:
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    return (min(lons), min(lats), max(lons), max(lats))


def cumulative_miles(coords: Sequence[Coord]) -> list[float]:
    cum = [0.0]
    for a, b in zip(coords, coords[1:]):
        cum.append(cum[-1] + haversine_mi(a, b))
    return cum


def resample(coords: Sequence[Coord], count: int) -> list[Coord]:
    """`count` points spaced evenly by distance along the line."""
    cum = cumulative_miles(coords)
    total = cum[-1]
    if count < 2 or total == 0:
        return [coords[0]]
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    out = []
    for i in range(count):
        m = total * i / (count - 1)
        out.append((interpolate(cum, lons, m), interpolate(cum, lats, m)))
    return out


def overlap_ratio(a: Sequence[Coord], b: Sequence[Coord], within_mi: float = 2.0) -> float:
    """Share of route `a` that runs within `within_mi` of route `b`.

    Both lines are resampled by distance first: simplified geometry keeps very
    few vertices on straight interstates, so comparing raw vertices would miss
    shared road. Route `b` is bucketed into a coarse grid so each sample of
    `a` only checks nearby points. Used to drop alternates that are really
    the same road.
    """
    if len(a) < 2 or len(b) < 2:
        return 0.0
    a = simplify(a, 0.002)
    b = simplify(b, 0.002)
    b_len = cumulative_miles(b)[-1]
    sample = resample(a, 80)
    b_pts = resample(b, max(2, min(4000, int(b_len / (within_mi / 2)) + 2)))
    cell = within_mi / 69.0  # degrees of latitude; generous for longitude
    buckets: dict[tuple[int, int], list[Coord]] = {}
    for q in b_pts:
        buckets.setdefault((int(q[0] // cell), int(q[1] // cell)), []).append(q)

    def near(p: Coord) -> bool:
        k = max(0.2, math.cos(math.radians(p[1])))
        reach = int(math.ceil(1 / k))  # longitude degrees shrink with latitude
        ci, cj = int(p[0] // cell), int(p[1] // cell)
        for di in range(-reach, reach + 1):
            for dj in (-1, 0, 1):
                for q in buckets.get((ci + di, cj + dj), ()):
                    if haversine_mi(p, q) <= within_mi:
                        return True
        return False

    return sum(1 for p in sample if near(p)) / len(sample)
