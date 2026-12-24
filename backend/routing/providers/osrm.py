"""Routing through an OSRM server (the public demo server by default).

OSRM routes with a car profile: it ignores truck weight and height limits,
so it is the fallback behind truck-aware Valhalla (see docs/adr/0001).
"""

from __future__ import annotations

import requests
from django.conf import settings

from ..geo import Coord, haversine_km
from . import ProviderError, http
from .base import RawRoute, RoutingProvider, VehicleProfile

# The public demo server can take 20+ s for a long route with full geometry.
TIMEOUT_S = 30


def _get(path: str, params: dict, timeout: float = TIMEOUT_S) -> dict:
    url = f"{settings.OSRM_BASE_URL.rstrip('/')}/{path}"
    try:
        resp = http.get(url, params=params, deadline_s=timeout)
    except requests.RequestException as exc:
        raise ProviderError("The routing service did not respond. Please try again.") from exc
    if resp.status_code == 429:
        raise ProviderError("The routing service is rate limiting us. Wait a few seconds and retry.", 503)
    try:
        data = resp.json()
    except ValueError as exc:
        raise ProviderError("The routing service returned an unreadable response.") from exc
    if data.get("code") == "NoRoute":
        raise ProviderError("No drivable route connects these two places.", 422)
    if data.get("code") != "Ok":
        raise ProviderError(data.get("message") or "The routing service could not plan this trip.")
    return data


def _parse(route: dict) -> RawRoute:
    coords = [tuple(c) for c in route["geometry"]["coordinates"]]
    seg_d: list[float] = []
    seg_t: list[float] = []
    refs: dict[str, float] = {}
    for leg in route["legs"]:
        ann = leg["annotation"]
        seg_d.extend(ann["distance"])
        seg_t.extend(ann["duration"])
        for ref, dist in leg.get("_refs", {}).items():
            refs[ref] = refs.get(ref, 0.0) + dist
    # Main highways by distance driven on them, e.g. ["I 40", "US 287"].
    roads = [r for r, d in sorted(refs.items(), key=lambda x: -x[1]) if d >= 0.08 * route["distance"]]
    if not roads:
        roads = [n for leg in route["legs"] for n in (leg.get("summary") or "").split(", ") if n][:2]
    if len(coords) - 1 != len(seg_d):
        # Multi-leg routes can repeat the via coordinate at the leg boundary.
        # If the counts still disagree, spread the totals over the geometry
        # by length so time and distance stay exact for the whole route.
        deduped = [coords[0]]
        for c in coords[1:]:
            if c != deduped[-1]:
                deduped.append(c)
        coords = deduped
        if len(coords) - 1 != len(seg_d):
            seg_d, seg_t = _respread(coords, route["distance"], route["duration"])
    return RawRoute(
        coords=coords,
        seg_distance_m=seg_d,
        seg_duration_s=seg_t,
        distance_m=route["distance"],
        duration_s=route["duration"],
        roads=roads,
        provider=OsrmRouter.name,
    )


def _respread(coords: list[Coord], distance_m: float, duration_s: float) -> tuple[list[float], list[float]]:
    lengths = [haversine_km(a, b) for a, b in zip(coords, coords[1:])]
    total = sum(lengths) or 1.0
    return ([distance_m * x / total for x in lengths], [duration_s * x / total for x in lengths])


def _route_params(alternatives: int | bool) -> dict:
    return {
        "alternatives": str(alternatives).lower(),
        "overview": "full",
        "geometries": "geojson",
        "annotations": "distance,duration",
        "steps": "true",  # needed for leg.summary (main road names)
        "continue_straight": "true",
    }


def _fetch(points: list[Coord], alternatives: int | bool, timeout: float = TIMEOUT_S) -> list[dict]:
    path = "route/v1/driving/" + ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in points)
    params = _route_params(alternatives)
    data = _get(path, params, timeout)
    for r in data["routes"]:
        for leg in r["legs"]:
            # Steps are large; keep only miles driven per highway number.
            refs: dict[str, float] = {}
            for step in leg.pop("steps", []):
                ref = (step.get("ref") or "").split(";")[0].strip()
                if ref:
                    refs[ref] = refs.get(ref, 0.0) + step.get("distance", 0.0)
            leg["_refs"] = refs
    return data["routes"]


class OsrmRouter(RoutingProvider):
    name = "osrm"
    truck_aware = False

    def is_configured(self) -> bool:
        return bool(settings.OSRM_BASE_URL)

    def route(
        self,
        points: list[Coord],
        alternatives: int,
        vehicle: VehicleProfile | None = None,
        timeout: float | None = None,
    ) -> list[RawRoute]:
        # OSRM only offers alternatives between two points; `vehicle` is ignored (car profile).
        alt: int | bool = alternatives if len(points) == 2 and alternatives > 1 else False
        return [_parse(r) for r in _fetch(points, alt, min(timeout or TIMEOUT_S, TIMEOUT_S))]
