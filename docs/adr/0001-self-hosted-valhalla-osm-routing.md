# ADR-0001: Self-hosted Valhalla as the default router, behind provider interfaces

- **Status:** Accepted
- **Date:** 2026-12-18
- **Phase:** 0 (Foundation)

## Context

Lanecast plans truck trips, first in Pakistan, then in the GCC. It routed with
the public OSRM demo server, which has three problems for a commercial truck product:

1. **Car profile.** OSRM's public server ignores truck weight, axle-load,
   height and hazmat restrictions, so a "safest route" can be one a loaded
   truck may not legally drive.
2. **Not for production.** The demo server is for light, non-commercial use
   and rate-limits heavy callers. The same holds for the public Photon server.
   Open-Meteo's public endpoint is free for non-commercial use only.
3. **Tight coupling.** The planner imported the OSRM and Open-Meteo modules
   directly, so changing a service meant changing the engine.

We want to develop on free services now and move to self-hosted or commercial
ones before a paid launch without touching the planner.

## Decision

1. **Provider interfaces.** `backend/routing/providers/base.py` defines
   `RoutingProvider`, `WeatherProvider` and `GeocodingProvider` and the data
   they return (`RawRoute`, `Hourly`). The planner and heatmap use only these
   types, through `providers/routes.py`, `providers/weather.py` and
   `providers/geocode.py`.
2. **Settings choose the implementation.** `ROUTING_PROVIDERS` is an ordered
   list; providers without configuration are skipped and a failing provider
   falls back to the next. `WEATHER_PROVIDER` and `GEOCODING_PROVIDER` name one
   provider each. A Django system check rejects unknown names at startup.
3. **Valhalla is the default router.** It is first in `ROUTING_PROVIDERS` and
   used whenever `VALHALLA_URL` is set. It runs in Docker (compose profile
   `routing`) on Geofabrik OSM extracts with `costing=truck`. OSRM stays as the
   fallback; every route reports which provider produced it.
4. **The "three routes" logic is shared.** Alternative routes and the via-point
   detours that fill the third option work the same for every router.

## Consequences

**Positive**

- Truck-aware routes (weight, axle load, height, width, length, hazmat) with no per-request bill.
- Moving to a commercial or self-hosted provider is a settings change, covered by provider tests.
- Fallback keeps planning available while Valhalla is down or a region has no tiles yet.

**Negative / risks**

- We run Valhalla: tile builds (tens of minutes, several GB of RAM), data refreshes, monitoring.
- A fallback route from OSRM is not truck-aware. The `provider` field on each
  route makes this visible; Phase 1 shows it in the UI.
- Truck restriction coverage depends on OSM tagging, which is uneven in
  Pakistan. Mitigation: admin-entered restrictions (Phase 4) and upstream OSM fixes.
- OSM data is ODbL-licensed: the map attribution must stay visible.

## Alternatives considered

| Option | Why not chosen |
| --- | --- |
| Keep the public OSRM server | Car profile; not allowed for production load |
| Google Routes API | No truck restrictions for the region; billed per request in USD |
| OpenRouteService hosted (`driving-hgv`) | Truck-aware, but a daily quota; production volume needs a paid plan. A good future provider behind the same interface |
| Self-hosted OSRM with a truck profile | One build per vehicle class; limits are not per request |
| Self-hosted GraphHopper | Good truck support, but per-request vehicle limits are less flexible than Valhalla's costing options in the open-source edition |

## Follow-ups

- Phase 1: send a `VehicleProfile` from the trip form; show the route's provider; bias place search to Pakistan and the GCC.
- Before a paid launch: Open-Meteo commercial plan or self-hosted Open-Meteo (`OPEN_METEO_URL`, `OPEN_METEO_API_KEY`); self-hosted Photon.
