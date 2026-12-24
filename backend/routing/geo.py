"""Small geometry helpers. Coordinates are (lon, lat) like GeoJSON."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence

EARTH_RADIUS_KM = 6371.0088
METERS_PER_KM = 1000.0
KM_PER_DEG_LAT = 111.2

Coord = tuple[float, float]  # (lon, lat)


def haversine_km(a: Coord, b: Coord) -> float:
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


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


def haversine_m(a: Coord, b: Coord) -> float:
    return haversine_km(a, b) * METERS_PER_KM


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


def cumulative_km(coords: Sequence[Coord]) -> list[float]:
    cum = [0.0]
    for a, b in zip(coords, coords[1:]):
        cum.append(cum[-1] + haversine_km(a, b))
    return cum


def resample(coords: Sequence[Coord], count: int) -> list[Coord]:
    """`count` points spaced evenly by distance along the line."""
    cum = cumulative_km(coords)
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


def overlap_ratio(a: Sequence[Coord], b: Sequence[Coord], within_km: float = 3.2) -> float:
    """Share of route `a` that runs within `within_km` of route `b`.

    Both lines are resampled by distance first: simplified geometry keeps very
    few vertices on straight motorways, so comparing raw vertices would miss
    shared road. Route `b` is bucketed into a coarse grid so each sample of
    `a` only checks nearby points. Used to drop alternates that are really
    the same road.
    """
    if len(a) < 2 or len(b) < 2:
        return 0.0
    a = simplify(a, 0.002)
    b = simplify(b, 0.002)
    b_len = cumulative_km(b)[-1]
    sample = resample(a, 80)
    b_pts = resample(b, max(2, min(4000, int(b_len / (within_km / 2)) + 2)))
    cell = within_km / KM_PER_DEG_LAT  # degrees of latitude; generous for longitude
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
                    if haversine_km(p, q) <= within_km:
                        return True
        return False

    return sum(1 for p in sample if near(p)) / len(sample)


def nearest_on_line(p: Coord, coords: Sequence[Coord], cum_km: Sequence[float]) -> tuple[float, float]:
    """Distance (km) from `p` to the polyline, and how far along it (km) the nearest point is.

    Each segment is projected onto a flat plane around `p` (equirectangular), which is
    accurate to well under 1% at the few-kilometre distances a closure radius spans.
    """
    kx = KM_PER_DEG_LAT * math.cos(math.radians(p[1]))
    best_d, best_km = math.inf, 0.0
    for i in range(len(coords) - 1):
        ax, ay = (coords[i][0] - p[0]) * kx, (coords[i][1] - p[1]) * KM_PER_DEG_LAT
        bx, by = (coords[i + 1][0] - p[0]) * kx, (coords[i + 1][1] - p[1]) * KM_PER_DEG_LAT
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        t = 0.0 if span == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / span))
        d = math.hypot(ax + t * dx, ay + t * dy)
        if d < best_d:
            best_d, best_km = d, cum_km[i] + t * (cum_km[i + 1] - cum_km[i])
    if len(coords) == 1:
        best_d = math.hypot((coords[0][0] - p[0]) * kx, (coords[0][1] - p[1]) * KM_PER_DEG_LAT)
    return best_d, best_km


def inside(
    coords: Sequence[Coord], cum_km: Sequence[float], centre: Coord, radius_km: float
) -> tuple[float, float] | None:
    """The km where a line first comes within `radius_km` of a point, and the km it last is; None if never."""
    kx = KM_PER_DEG_LAT * math.cos(math.radians(centre[1]))
    first = last = None
    for (lon, lat), k in zip(coords, cum_km):
        if math.hypot((lon - centre[0]) * kx, (lat - centre[1]) * KM_PER_DEG_LAT) <= radius_km:
            first = k if first is None else first
            last = k
    return None if first is None else (first, last)
