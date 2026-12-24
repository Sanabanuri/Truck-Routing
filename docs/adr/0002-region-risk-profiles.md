# ADR-0002: Region risk profiles and a metric engine

- **Status:** Accepted
- **Date:** 2026-12-24
- **Phase:** 1 (Engine)

## Context

The engine came from a US brief: wind, rain and snow bands in mph and inches,
load rules in pounds, a 65 mph cap and FMCSA rest breaks, all as module
constants. Lanecast launches in Pakistan, then the UAE and Saudi Arabia, where:

1. The hazards that stop trucks are different. Winter fog closes the Punjab
   motorways for days, summer heat passes 45 °C in Sindh and 50 °C in the
   Gulf, dust storms cut visibility across Saudi Arabia and the UAE, and
   monsoon cloudbursts flood roads in hours. None of these were scored.
2. The same rainfall means different things. 10 mm/h is ordinary in a
   Lahore monsoon and dangerous in Dubai, whose roads drain poorly.
3. Drivers, regulators and fleets work in km, tonnes and local time, and
   rest rules follow the EU 561 pattern rather than FMCSA.

## Decision

1. **Metric everywhere.** The engine, API and UI use km, km/h, tonnes, mm/h,
   cm/h, metres of visibility, °C and µg/m³. Conversion happens only where a
   provider reports other units.
2. **Risk profiles as data.** `regions.py` defines a `RiskProfile` per market
   (PK, AE, SA) plus International. A profile holds a `Bands` value per factor
   (wind, gust, rain, snow, visibility, heat, dust, flood), load rules, the
   truck speed cap and a `RestPolicy`. `risk.py` scores a reading against a
   profile and has no thresholds of its own.
3. **Profile choice.** The origin picks the profile (coarse country outlines,
   ray casting); the trip form can override it. The API returns the profile it
   used, so the UI shows the exact thresholds a plan was scored against.
4. **New factors from free data.** Open-Meteo forecast (visibility,
   temperature, showers, weather code) and Open-Meteo air quality (CAMS
   surface dust). Flooding is rain summed over the 6 h before arrival. Dust is
   best effort: an outage leaves it empty instead of failing the plan.
5. **Local time.** Each checkpoint carries the IANA time zone of its forecast
   cell, and the UI shows times in it.
6. **Structured explanations.** The recommendation returns reason codes and
   numbers, not English sentences, so each language phrases them itself.

## Consequences

**Positive**

- Fog, heat, dust and flooding now change the recommendation, which is the
  product's reason to exist in these markets.
- Tuning a threshold for one market is a one-line, reviewed change with tests;
  adding a market is a new profile.
- Plans explain themselves in Urdu and Arabic with the right numbers.

**Negative / risks**

- The thresholds are a first calibration from public advisories (motorway
  police fog closures, national heat-health warnings, WHO and CAMS dust
  levels). They must be validated against pilot fleet incidents.
- CAMS dust is a model at about 40 km resolution; local haboobs can be missed.
  Visibility still catches dust that the model reports through fog or haze.
- Border towns can get the neighbour's profile; the form override covers it.
- Weather requests carry more variables, so payloads are larger; the cache
  key version (`wx:v2`) changed, so caches start cold after deploy.

## Alternatives considered

| Option | Why not chosen |
| --- | --- |
| Keep US units and convert in the UI | Thresholds would be odd numbers in every market; rounding hides intent |
| One global threshold set | 10 mm/h is routine in Lahore and dangerous in Dubai |
| Thresholds in the database, editable by admins | Right for later (Phase 4), but needs audit and validation first; code review is the control for now |
| Paid weather API with visibility and dust | Not needed for development; the provider interface keeps the door open |

## Follow-ups

- Calibrate with pilot data; record changes in this folder.
- Phase 4: admin-managed overrides with an audit log.
- Consider per-corridor profiles (e.g. the M-2 fog belt) once pilot data shows a need.
