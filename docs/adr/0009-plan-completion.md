# ADR-0009: Stops, border waits, forecast confidence, fog, replay and the 15-minute alert gate

- Status: Accepted (supersedes the hourly cadence of ADR-0004)
- Date: 2026-12-24

## Context

The plan's last items: fuel stations, rest areas and weighbridges along the route; border crossing
waits; a forecast confidence level from two weather models; an "advisory only" notice; a replay of
ten documented events (the Phase 1 gate); frontend component and end-to-end tests; and two gates not
yet measured, an alert within 15 minutes of a trip's risk changing (Phase 3) and p95 under 8 s for
100 parallel plans on PostgreSQL (Phase 5).

## Decision

1. **Stops from OpenStreetMap.** `POST /api/stops` takes the chosen route's line and asks Overpass for
   fuel (`amenity=fuel`), rest areas (`highway=rest_area|services`) and weighbridges within 1.5 km. The
   request line (at most 5,000 points and 5,000 km) is sampled to 1,000 points in one pass before any
   simplifying, and to 200 for the query. The answer is capped at 8 MB and 4,000 elements; a capped
   answer is marked incomplete and no fuel gap is claimed. An Overpass error remark is an error, never a
   cached "nothing here". All visitors together send at most 20 uncached queries a minute, so nobody can
   get the server's address blocked. Results are cached for 7 days per corridor. Fuel is thinned to one per 5 km, preferring
   stations tagged for trucks; the longest stretch without fuel counts every station found. Anonymous,
   like the planner, and throttled per client (`THROTTLE_STOPS`).
2. **Border waits are staff data.** `BorderCrossing` holds a usual wait and an optional busy-hours wait
   (hours and days in the crossing's own zone) and a required source. The planner finds crossings on a
   route, takes the wait for the hour the truck arrives (after any earlier wait), and adds it to every
   time after the crossing, so the weather is read for the hour the truck really gets there. No
   crossing ships with the code: guessed waits would mislead.
3. **Confidence from two models.** Open-Meteo returns `best_match` and a second model
   (`OPEN_METEO_SECOND_MODEL`, default `gfs_seamless`) in one request. Each checkpoint is scored with
   both: same level and within 72 h is high; one level apart, or 72–120 h ahead, medium; two levels
   apart or beyond 120 h, low. A route is low when a fifth of its scored distance is low, medium when a
   fifth is medium or low. The main model alone still decides the risk; confidence only qualifies it.
   Where the second model doesn't cover a place, confidence is left out rather than guessed.
4. **Fog from humidity.** The replay showed the model's visibility at its 24 km ceiling on the night
   NHMP closed the M-2 for fog (24 Dec 2024), while the air sat 0.2–0.8 °C above its dew point in light
   wind. Air within 1 °C of the dew point, wind up to 10 km/h and no rain now counts as at least
   Moderate visibility risk; a lower visibility figure from the model still wins.
5. **Advisory only.** The planner, driver screen, alert and digest emails and the PDF say the risk is
   advice from forecasts, and that the driver, the company and official warnings decide.
6. **Replay as a test.** Ten events with dates and sources, recorded once from Open-Meteo's historical
   forecast API and air-quality archive (`routing/tests/replay/`), parsed by the live provider's code
   and scored per region. An event the free data can't show may be marked `known_miss` with the reason,
   so the scorecard stays honest; none is today.
7. **Fifteen minutes.** Beat runs every 5 minutes. Trips on the road or leaving within 12 h are due
   every 10 minutes and re-planned with weather no older than 4 minutes (the cache keeps the fetch
   time). A change is therefore seen within one interval plus one stale fetch: under 15 minutes,
   checked end to end in `alerts/tests/test_latency.py`. Trips 12–48 h out stay hourly.
8. **Frontend tests.** Vitest with Testing Library for components (`npm test`), Playwright for flows
   (`npm run e2e`) against Django and Vite on their own ports with stub providers and a seeded owner.

## Consequences

- Near trips cost six times the weather calls of before. Cells are shared between trips in the same
  beat; one worker keeps the gate for about 300 near trips (30 re-checks a minute). Beyond that: more
  workers and a paid or self-hosted weather service.
- Overpass's public server is busy at times; the card offers a retry. Production should self-host it.
- The fog rule can flag mist that never thickens. It raises Moderate only, which advises caution and
  doesn't reorder routes on its own against High or worse.
- The load-test gate is still to be measured on PostgreSQL (see README, Quality checks).

## Alternatives considered

- **Re-check every trip every 10 minutes.** Simplest, but a two-day-out forecast isn't acted on within
  minutes, and it would use the free weather tier six times faster for no benefit.
- **Ensemble spread for confidence.** Better statistics, but Open-Meteo's ensemble API is a separate,
  heavier call; two deterministic models in the request already made give a usable first signal.
- **Fuel from a commercial POI API.** Better coverage, but paid; OpenStreetMap is free and improving.
