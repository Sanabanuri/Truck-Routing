"""Truck routing through a self-hosted Valhalla server (OpenStreetMap data).

Valhalla's `truck` costing honours weight, axle-load, height, width, length
and hazmat restrictions tagged in OSM. It runs in Docker (compose profile
`routing`); see docs/valhalla.md and docs/adr/0001.

The engine needs time and distance per geometry segment. Valhalla reports
them per maneuver, so each maneuver's time and length are spread over its
shape segments in proportion to their length.
"""

from __future__ import annotations

import requests
from django.conf import settings

from ..geo import METERS_PER_MILE, Coord, haversine_mi
from . import ProviderError
from .base import RawRoute, RoutingProvider, VehicleProfile

TIMEOUT_S = 30
# Valhalla error codes that mean "no route between these points" rather than a server fault.
# 170/171: no road near a location; 440-443: no path found.
NO_ROUTE_CODES = {170, 171, 440, 441, 442, 443}
MAIN_ROAD_SHARE = 0.08  # a road must carry 8% of the distance to be named


def decode_polyline(encoded: str, precision: int = 6) -> list[Coord]:
    """Decode a Google-style encoded polyline into (lon, lat) pairs. Valhalla uses precision 6."""
    coords: list[Coord] = []
    index = lat = lon = 0
    factor = 10**precision
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            result = shift = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        coords.append((lon / factor, lat / factor))
    return coords


def costing_options(vehicle: VehicleProfile | None) -> dict:
    if vehicle is None:
        return {}
    opts = {
        "weight": vehicle.gross_weight_t,
        "axle_load": vehicle.axle_load_t,
        "height": vehicle.height_m,
        "width": vehicle.width_m,
        "length": vehicle.length_m,
        "axle_count": vehicle.axle_count,
        "hazmat": vehicle.hazmat or None,
    }
    return {k: v for k, v in opts.items() if v is not None}


def build_request(points: list[Coord], alternatives: int, vehicle: VehicleProfile | None, costing: str) -> dict:
    locations = []
    for i, (lon, lat) in enumerate(points):
        # Ends stop; via points are passed through without splitting the trip into legs.
        kind = "break" if i in (0, len(points) - 1) else "through"
        locations.append({"lat": lat, "lon": lon, "type": kind})
    body: dict = {
        "locations": locations,
        "costing": costing,
        "units": "kilometers",
        "directions_type": "maneuvers",
    }
    opts = costing_options(vehicle)
    if opts:
        body["costing_options"] = {costing: opts}
    if len(points) == 2 and alternatives > 1:
        body["alternates"] = alternatives - 1
    return body


def _segment_lengths_m(coords: list[Coord]) -> list[float]:
    return [haversine_mi(a, b) * METERS_PER_MILE for a, b in zip(coords, coords[1:])]


def parse_trip(trip: dict) -> RawRoute:
    coords: list[Coord] = []
    seg_d: list[float] = []
    seg_t: list[float] = []
    road_m: dict[str, float] = {}

    for leg in trip["legs"]:
        shape = decode_polyline(leg["shape"])
        geo_m = _segment_lengths_m(shape)
        leg_d = [0.0] * len(geo_m)
        leg_t = [0.0] * len(geo_m)
        for m in leg.get("maneuvers", []):
            b, e = m["begin_shape_index"], m["end_shape_index"]
            length_m = float(m.get("length", 0.0)) * 1000  # units=kilometers
            time_s = float(m.get("time", 0.0))
            if e <= b:
                continue  # arrival/departure markers have no extent
            span = geo_m[b:e]
            total = sum(span)
            for i, g in enumerate(span):
                share = g / total if total > 0 else 1 / len(span)
                leg_d[b + i] += length_m * share
                leg_t[b + i] += time_s * share
            names = m.get("street_names") or []
            if names:
                road_m[names[0]] = road_m.get(names[0], 0.0) + length_m

        if coords:
            if shape and shape[0] != coords[-1]:
                # Legs normally share their boundary point; bridge any gap so counts stay aligned.
                seg_d.append(haversine_mi(coords[-1], shape[0]) * METERS_PER_MILE)
                seg_t.append(0.0)
                coords.append(shape[0])
            coords.extend(shape[1:])
        else:
            coords.extend(shape)
        seg_d.extend(leg_d)
        seg_t.extend(leg_t)

    distance_m = float(trip["summary"]["length"]) * 1000
    roads = [r for r, d in sorted(road_m.items(), key=lambda x: -x[1]) if d >= MAIN_ROAD_SHARE * distance_m]
    return RawRoute(
        coords=coords,
        seg_distance_m=seg_d,
        seg_duration_s=seg_t,
        distance_m=distance_m,
        duration_s=float(trip["summary"]["time"]),
        roads=roads,
        provider=ValhallaRouter.name,
    )


def parse_response(data: dict) -> list[RawRoute]:
    trips = [data["trip"]] + [alt["trip"] for alt in data.get("alternates", [])]
    return [parse_trip(t) for t in trips]


def _error(resp: requests.Response) -> ProviderError:
    try:
        body = resp.json()
    except ValueError:
        body = {}
    code = body.get("error_code")
    if code in NO_ROUTE_CODES:
        return ProviderError("No truck route connects these two places.", 422)
    detail = body.get("error") or f"HTTP {resp.status_code}"
    return ProviderError(f"The truck routing service could not plan this trip ({detail}).", 502)


class ValhallaRouter(RoutingProvider):
    name = "valhalla"
    truck_aware = True

    def is_configured(self) -> bool:
        return bool(settings.VALHALLA_URL)

    def route(self, points: list[Coord], alternatives: int, vehicle: VehicleProfile | None = None) -> list[RawRoute]:
        body = build_request(points, alternatives, vehicle, settings.VALHALLA_COSTING)
        url = f"{settings.VALHALLA_URL.rstrip('/')}/route"
        try:
            resp = requests.post(url, json=body, timeout=TIMEOUT_S, headers={"User-Agent": settings.HTTP_USER_AGENT})
        except requests.RequestException as exc:
            raise ProviderError("The truck routing service did not respond.", 502) from exc
        if resp.status_code != 200:
            raise _error(resp)
        try:
            return parse_response(resp.json())
        except (ValueError, KeyError, IndexError) as exc:
            raise ProviderError("The truck routing service returned an unreadable response.", 502) from exc
