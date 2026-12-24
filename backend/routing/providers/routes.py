"""Three route options between two places, from the configured routing providers.

Providers are tried in ROUTING_PROVIDERS order (Valhalla first when
configured, then OSRM). The first that answers supplies all routes, so the
options are comparable.

Providers often return only one or two alternatives. The product promises
three, so when we are short we build more ourselves: route through a "via"
point pushed to the left or right of the straight line between origin and
destination, then keep the result only if it is a genuinely different road
and not an absurd detour.
"""

from __future__ import annotations

import logging
import math
import time

from django.core.cache import cache

from ..geo import Coord, overlap_ratio
from . import ProviderError
from .base import RawRoute, RoutingProvider, VehicleProfile
from .registry import routing_providers

log = logging.getLogger(__name__)

WANTED_ROUTES = 3
MAX_DETOUR_RATIO = 1.6  # vs the fastest route's duration
MAX_SHARED_ROAD = 0.8  # alternates sharing more than this are "the same route"
# Time allowed for building extra routes through via points. A public server
# that answers slowly must not hold the user (or a gunicorn worker) for
# minutes: past the budget we return the routes we already have.
VIA_BUDGET_S = 12.0
MIN_VIA_TIMEOUT_S = 2.0
CACHE_TTL_S = 60 * 30


def fetch_routes(
    origin: Coord,
    dest: Coord,
    vehicle: VehicleProfile | None = None,
    providers: list[RoutingProvider] | None = None,
) -> list[RawRoute]:
    """Routes from the first provider that answers. `providers` defaults to the configured chain."""
    if providers is None:
        providers = routing_providers()
    if not providers:
        raise ProviderError("No routing service is configured.", 503)
    last_error: ProviderError | None = None
    for provider in providers:
        try:
            return _routes_from(provider, origin, dest, vehicle)
        except ProviderError as exc:
            log.warning("routing provider %s failed: %s", provider.name, exc)
            last_error = exc
    assert last_error is not None
    raise last_error


def _routes_from(
    provider: RoutingProvider, origin: Coord, dest: Coord, vehicle: VehicleProfile | None
) -> list[RawRoute]:
    vkey = vehicle.cache_key() if vehicle else "-"
    key = f"route:v2:{provider.name}:{origin[0]:.4f},{origin[1]:.4f}:{dest[0]:.4f},{dest[1]:.4f}:{vkey}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    routes = provider.route([origin, dest], WANTED_ROUTES, vehicle)
    if not routes:
        raise ProviderError("The routing service returned no routes.", 502)
    routes = _distinct(routes, routes[0].duration_s)

    if len(routes) < WANTED_ROUTES:
        fastest = min(r.duration_s for r in routes)
        deadline = time.monotonic() + VIA_BUDGET_S
        for via in _via_candidates(origin, dest):
            remaining = deadline - time.monotonic()
            if len(routes) >= WANTED_ROUTES or remaining < MIN_VIA_TIMEOUT_S:
                break
            try:
                found = provider.route([origin, via, dest], 1, vehicle, timeout=remaining)
            except ProviderError:
                continue  # via point in a lake, no road nearby, slow answer, etc.
            if not found:
                continue
            candidate = found[0]
            candidate.synthetic = True
            if candidate.duration_s > fastest * MAX_DETOUR_RATIO:
                continue
            if all(overlap_ratio(candidate.coords, r.coords) < MAX_SHARED_ROAD for r in routes):
                routes.append(candidate)

    for r in routes:
        r.provider = provider.name
        r.truck_aware = provider.truck_aware and vehicle is not None
    routes.sort(key=lambda r: r.duration_s)
    cache.set(key, routes, CACHE_TTL_S)
    return routes


def _via_candidates(origin: Coord, dest: Coord) -> list[Coord]:
    """Points left/right of the straight line, in the order we try them."""
    lon1, lat1 = origin
    lon2, lat2 = dest
    # Work in a local equirectangular frame so "perpendicular" is honest.
    k = math.cos(math.radians((lat1 + lat2) / 2))
    dx, dy = (lon2 - lon1) * k, lat2 - lat1
    length = math.hypot(dx, dy) or 1e-9
    nx, ny = -dy / length, dx / length
    out = []
    for frac, offset in ((0.5, 0.18), (0.5, 0.30), (0.4, 0.12), (0.6, 0.12)):
        for side in (1, -1):
            mx, my = dx * frac, dy * frac
            px = mx + side * nx * length * offset
            py = my + side * ny * length * offset
            out.append((lon1 + px / k, lat1 + py))
    return out


def _distinct(routes: list[RawRoute], fastest_s: float) -> list[RawRoute]:
    kept: list[RawRoute] = []
    for r in routes:
        if r.duration_s > fastest_s * MAX_DETOUR_RATIO:
            continue
        if all(overlap_ratio(r.coords, k.coords) < MAX_SHARED_ROAD for k in kept):
            kept.append(r)
    return kept
