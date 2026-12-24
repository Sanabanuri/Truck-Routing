# Lanecast: Weather-Aware Truck Routing

Lanecast is a React and Django app for truck fleets in Pakistan and the Gulf. It compares up to three routes between two places and recommends the safest one. Each route is judged on the weather the truck will actually drive through (wind, rain, fog, heat, dust, flooding), the truck's weight, and the travel time.

- **Live app:** _add the hosted URL here_
- **Walkthrough (Loom):** _add the link here_

## What it does

1. You enter an origin, a destination, a departure time and the truck (gross weight, height, axles, hazardous cargo). You also pick how often to check the weather: every 10, 25 or 50 km.
2. The backend picks a **risk profile** (Pakistan, UAE, Saudi Arabia or International) from the origin, or uses the one you chose.
3. It gets up to three route options. With Valhalla running these are truck routes for that vehicle; otherwise car routes, clearly marked.
4. Along each route it places a checkpoint at every interval and works out when the truck reaches it, including the profile's rest breaks. It reads the forecast **for that hour** at that checkpoint, in the checkpoint's own time zone.
5. Each checkpoint is scored with the profile's thresholds. The scores are added up as kilometres at each risk level.
6. The routes are ranked: no No Travel kilometres, then fewest Severe km, then fewest High km, then lowest average risk, then shortest time. The app says why the top route won and why each other route lost.
7. The same routes are re-scored for departures over the next 48 h, and the app suggests the safest time to leave.
8. The map shows the routes, every checkpoint (weather on hover), rest stops, a tag per route and a weather heatmap over the corridor. A 0–48 h slider drives the heatmap and moves a truck marker along the route.
9. Saved trips are **watched**: trips on the road or leaving within 12 h are re-planned every 10 minutes on fresh weather, so a change reaches people within 15 minutes; trips leaving in 12–48 h are re-planned hourly ([ADR-0009](docs/adr/0009-plan-completion.md)). When the risk on the road ahead changes, the team gets an alert in the app, by email and as a browser notification on the devices where they turned them on, and the driver on WhatsApp and their phone ([ADR-0004](docs/adr/0004-trip-monitoring-and-alerts.md), [ADR-0007](docs/adr/0007-push-calibration-staging.md)).
10. Drivers have their own screen (`/driver`, installable on a phone): their trips, the risk ahead in plain words, and big Start / Arrived buttons. It still shows the last trip list without signal.
11. Operations ([ADR-0005](docs/adr/0005-operations.md)):
    - **Overview**: today's counts, the risk ahead across the fleet, and a map with one dot per active trip, placed where its worst weather is, plus road closures.
    - **Road closures**: staff enter closures, restrictions and incidents in the admin. A route that reaches a closure while it is in force ranks last, whatever the weather; the others are listed on the route card.
    - **Safety approval**: a company can require an owner or safety officer to sign off trips facing High (or Severe) risk. The trip can't start until then; a refusal needs a reason.
    - **Activity log**: who changed what (trips, vehicles, drivers, routes, team, settings), read-only, with phone numbers and emails noted as "changed" but never copied.
    - **Reports**: trips, distance and distance at High risk or worse over a period, and a CSV of every trip.
12. Plans and billing ([ADR-0006](docs/adr/0006-plans-and-billing.md)):
    - **Plans**: Free, Starter and Business are priced per active truck a month in the company's currency (PKR, AED or SAR). Enterprise is agreed directly. New companies get a 14-day Business trial.
    - **Limits and features**: each plan limits active vehicles, people and trip plans a month, and switches features on (alerts and monitoring, driver app, WhatsApp, safety approval, reports, activity log). The server enforces them with HTTP 402, and the app explains them in the reader's language.
    - **Billing page** (owners): the plan, usage meters, plans side by side, checkout and invoices. Payment is by bank transfer (staff mark it paid in the admin) or, in development, a sandbox card whose signed webhook runs the real settlement code.
    - **Getting started**: a checklist on the overview for a new company: add a vehicle and a driver, plan a trip, invite the team.
    - **Your data**: owners download everything the company has stored as JSON. Old alerts, activity and gateway messages are purged daily (`RETENTION_*`).
13. More for fleets ([ADR-0008](docs/adr/0008-should-features.md)):
    - **Morning digest**: at `DIGEST_HOUR` (default 5) local time, owners, dispatchers and safety officers get one email (and a notification) with the weather on every trip leaving or on the road in the next 24 h, worst first. Sent once a day per company; each person can turn it off.
    - **Driver reports**: a driver on the road reports a closed road, accident, flooding or bad weather, with the phone's position if shared. The fleet team is alerted and sees it on the overview; staff can publish a report as a 12 h road closure from the admin.
    - **City truck bans**: staff enter official time windows (centre, radius, hours, days, minimum weight, and a required source). A route that would be inside one while it is in force gets a notice on its card with the time it would be there.
    - **PDF report**: the report period as a printable A4 PDF next to the CSV (Latin script; other names print as "?").
    - **API and webhooks** (Business plan): owners make read or write API keys and webhooks under Settings. See [API and webhooks](#api-and-webhooks).
    - **Help** (`/help`): short answers in English, Urdu and Arabic, with search.
14. Along the road and how sure ([ADR-0009](docs/adr/0009-plan-completion.md)):
    - **Stops along the way**: fuel stations, rest areas and weighbridges on the chosen route, from OpenStreetMap (Overpass), on the map and in an "Along the way" card with the longest stretch without fuel.
    - **Border crossings**: staff enter each crossing's usual and busy-hours wait, with a source. A route that crosses one gets the wait for the hour the truck arrives added to every time after it.
    - **Forecast confidence**: each checkpoint is scored with a second, independent weather model too (`OPEN_METEO_SECOND_MODEL`, default GFS). Where the two disagree, or the hour is days away, the route card says the forecast is less certain and the checkpoint says the models disagree.
    - **Fog from humidity**: air within 1 °C of its dew point, light wind and no rain counts as at least Moderate fog risk. The replay of the 24 Dec 2024 M-2 closure showed the model's own visibility at its 24 km ceiling that night.
    - **Advisory only**: the planner, driver screen, emails and PDF say that the driver and company decide, and that official closures and warnings come first.

## Risk profiles (`backend/routing/regions.py`, `backend/routing/risk.py`)

Every value is metric. A checkpoint takes the **worst** of its factors, and the UI names the factor that set the level.

| Factor | Unit | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (sustained) | km/h | 40 | 56 | 72 | ≥ 89 |
| Gusts | km/h | 60 | 75 | 90 | ≥ 110 |
| Visibility (fog, dust) | m, lower is worse | < 1,000 | < 500 | < 200 | < 50 |
| Snow | cm/h | 1 | 2.5 | 5 | > 7.5 |
| Rain (incl. showers) | mm/h | PK 4 · GCC 2 · Intl 2.5 | PK 8 · GCC 5 · Intl 6.4 | PK 16 · GCC 10 · Intl 12.7 | PK 35 · GCC 20 · Intl 25.4 |
| Heat | °C | PK 42 · GCC 46 · Intl 40 | PK 45 · GCC 49 · Intl 44 | PK 48 · GCC 52 · Intl 48 | — |
| Dust (surface, CAMS) | µg/m³ | PK 250 · GCC 200 | PK 600 · GCC 500 | PK 1,200 · GCC 1,000 | PK 2,500 · GCC 2,000 |
| Flooding (rain over the last 6 h) | mm | PK 30 · GCC 15 · Intl 25 | PK 60 · GCC 30 · Intl 50 | PK 90 · GCC 50 · Intl 75 | PK 130 · GCC 80 · Intl 100 |

A value at an edge goes to the more severe band; wind and gust No Travel edges are inclusive.

Each profile also sets the trip clock:

| Profile | Speed cap | Rest breaks |
|---|---|---|
| Pakistan, UAE, Saudi Arabia | 80 km/h | 45 min after 4.5 h driving, 11 h rest after 9 h (EU 561/2006 pattern) |
| International | 105 km/h | 30 min after 8 h, 10 h after 11 h (US FMCSA) |

**Light vehicles.** At 12 t gross or less, wind-driven High becomes Severe and Severe becomes No Travel: empty and light trucks tip over in crosswinds.

These thresholds are a first calibration from published advisories (see [ADR-0002](docs/adr/0002-region-risk-profiles.md)). They live in one file and will be tuned with pilot fleets.

### Choices where the data leaves room

| Question | Choice | Why |
|---|---|---|
| How to combine factors into one level | Take the **worst** factor. | One bad condition is enough to make a road dangerous. |
| Fog with no visibility reading | A WMO fog code (45, 48) counts as at least Moderate. | Models often miss the exact visibility in fog. |
| Flooding | Rain summed over the 6 h before the truck arrives. | Water on the road lags the rain that caused it. |
| How a checkpoint becomes kilometres | A checkpoint covers the road **halfway to each neighbour**. | Every kilometre is counted exactly once, whatever the interval. |
| No Travel in the ranking | Any No Travel kilometre **rules a route out**. If every route has some, nothing is recommended and the app points to the departure options. | Recommending a No Travel route would contradict the rule. |
| Missing readings (e.g. dust during an outage) | Count as Low, and the route reports unforecast kilometres. | A gap in one feed should not block planning; it is shown, not hidden. |
| Forecast hour | Nearest forecast hour to the ETA. | Open-Meteo's values are hourly. |

## Architecture

```
frontend/  React 19 + TypeScript + Vite + Tailwind CSS v4 + MapLibre GL; i18next (English, Urdu, Arabic)
backend/   Django 5.2 LTS + Django REST Framework
  config/settings/   base, dev, test, prod (prod refuses unsafe configuration)
  routing/
    regions.py      risk profiles (PK, AE, SA, International) and region detection from the origin
    risk.py         scoring: bands, the worst factor, load rules, a smooth 0–4 value for the heatmap
    eta.py          speed cap and rest-break clock (EU 561 and FMCSA patterns)
    geo.py          haversine, interpolation, line simplification, route overlap (km)
    planner.py      routes -> timed checkpoints -> weather -> risk -> summaries -> departure options
    recommend.py    ranking and the reason each other route lost (structured, translated in the UI)
    heatmap.py      corridor grid, hourly intensity for 0–48 h
    providers/      interfaces (base.py) and implementations, chosen by settings:
                    valhalla.py + osrm.py (routing), open_meteo.py (weather + dust), photon.py (places);
                    http.py gives every outbound call one deadline, a size cap and no redirects
    tasks.py        Celery tasks
  accounts/         User (email login), allauth adapter, TOTP QR endpoint, email templates
  orgs/             companies, roles and permissions, members, invitations; tenancy.py holds the
                    org-scoped base views and fields every tenant API uses
  fleet/            vehicles, drivers, saved routes (templates), trips; services.py plans a trip
                    and records the risk still ahead ("watch")
  alerts/           alerts, per-person notifications, deliveries (email, WhatsApp), alert settings;
                    services.py decides when a change is worth an alert, tasks.py re-checks trips
                    hourly (Celery beat) and sends messages with retries; whatsapp.py is the Cloud API client
  audit/            the append-only activity log: services.record(), AuditedMixin for viewsets
  routing/closures.py, models.py   road closures (admin-entered) and how the planner reads them
  fleet/approvals.py, overview.py, reports.py   safety sign-off rules, the overview, reports and CSV
  accounts/admin_site.py           the staff admin: staff only, two-step verification required
```

**API**
- `GET /api/health` returns status, version, database, cache and active providers (503 when a dependency is down).
- `GET /api/geocode?q=` returns place suggestions.
- `GET /api/regions` returns every risk profile; with `?lat=&lon=` it also returns the detected one.
- `POST /api/plan` takes `{origin, destination, departure, vehicle: {gross_weight_t, height_m, axle_count, hazmat, ...}, interval_km, rest_stops, region?}`. It returns the routes (with `truck_aware` and `provider`), checkpoints with local time zones, stops, summaries, the recommendation, departure options and the best departure.
- `POST /api/heatmap` takes `{corridors, departure, gross_weight_t, region?}` and returns a grid with 49 hourly values per cell.

The heatmap is a separate request, so the routes show up as soon as they are ready.

**Accounts and fleet API** (session cookie + CSRF header; see [ADR-0003](docs/adr/0003-accounts-and-tenancy.md))
- `/api/auth/browser/v1/...`: sign-up, sign-in, email code, password reset by code, two-step verification (django-allauth, headless).
- `GET/PATCH /api/me`: the signed-in person and their memberships (role and permissions per company). `GET /api/me/totp-qr.svg`: QR code for 2FA setup.
- `GET/POST /api/orgs`, `PATCH /api/orgs/<id>`, `POST /api/orgs/<id>/delete` (with the exact name), `POST /api/orgs/<id>/leave`.
- `/api/orgs/<id>/members`, `/invitations` (+ `/resend`), `POST /api/invitations/preview`, `POST /api/invitations/accept`.
- `/api/orgs/<id>/vehicles`, `/drivers`, `/templates`, `/trips` (filters: `status`, `from`, `to`, `vehicle`, `driver`, `q`; paginated), `POST /trips/<id>/plan`.
- `POST /api/orgs/<id>/trips/<trip>/progress` `{status: in_progress | completed}`: start or finish a trip (dispatchers, and the trip's own driver). `GET /trips/<trip>/alerts`: that trip's alert history.
- `POST /api/orgs/<id>/trips/<trip>/approval` `{decision: approve | reject, note}`: the safety sign-off (owners and safety officers; a refusal needs a note). `GET /trips?approval=pending` lists what waits.
- `GET /api/orgs/<id>/overview?tz=`: counts, risk ahead, lists and map pins for the trips on the road or leaving within 48 h.
- `GET /api/orgs/<id>/activity` (`?type=trip|vehicle|driver|route|member|invitation|company`, `?target=`; paginated): the activity log (owners and safety officers).
- `GET /api/orgs/<id>/reports/summary` and `/reports/trips.csv` (`?from=YYYY-MM-DD&to=&tz=`, at most 366 days): trips by departure date. Cells that a spreadsheet would run as a formula are escaped.
- `GET /api/orgs/<id>/billing`: plan, state, usage, plans with prices in the company's currency, payment methods and invoices (owners). `POST /billing/checkout` `{plan, gateway}` makes an invoice and returns how to pay it; `POST /billing/cancel` stops renewal; `POST /billing/invoices/<number>/sandbox-pay` pays with the development sandbox.
- `POST /api/billing/webhooks/<gateway>`: payment notifications, verified by the gateway's signature (no session, no CSRF), applied once per event id.
- `GET /api/orgs/<id>/export`: everything the company has stored, as one JSON file (owners; logged and throttled).
- A request the plan doesn't allow gets `402` with `{"code": "plan_limit", "limit" | "feature", "plan"}`.
- `GET /api/closures`: road closures in force now or in the next two days (public, for the maps).
- `GET /api/orgs/<id>/alerts` (`?unread=1`; paginated), `GET /alerts/unread-count`, `POST /alerts/<n>/read`, `POST /alerts/read-all`: the caller's own notifications. `GET/PATCH /api/orgs/<id>/alert-settings`: whether, and from which level, alerts also come by email, and whether they come as browser notifications.
- `GET /api/push/config`: whether this server sends browser notifications, and its public (VAPID) key. `GET/POST /api/push/subscriptions`: the caller's devices; a browser subscribes, or refreshes its keys, with what `PushManager.subscribe()` returns. `DELETE /push/subscriptions/<id>` removes one; `POST /push/subscriptions/<id>/test` sends it a sample. Only known push services (Google, Mozilla, Apple, Microsoft) are accepted as addresses, so the server can't be pointed elsewhere.

Every company-scoped URL checks the caller's membership first: someone outside the company gets 404,
not 403, so ids of other companies' data reveal nothing.

| Role | Can do |
|---|---|
| Owner | everything, including company settings, members, deletion, safety approval, the activity log, billing and the data export |
| Dispatcher | manage vehicles, drivers, saved routes and trips; see everything except the activity log |
| Safety officer | read everything, the activity log included; approve or refuse high-risk trips |
| Viewer | read trips, the fleet and reports; change nothing |
| Driver | see the vehicles and only the trips assigned to them; start and finish those trips |

Requests are throttled per client: 300/min overall (600/min for a signed-in user), 20/min for plans, 90/min for place search, 30 invitations/hour (`THROTTLE_*`). Sign-in attempts are limited by allauth. Behind a proxy, set `TRUSTED_PROXY_COUNT` so the client address is read correctly; it is 0 by default, so a forged `X-Forwarded-For` header is ignored.

### Third-party services

Every service sits behind a provider interface (`backend/routing/providers/base.py`), so moving
from a free tier to a self-hosted or commercial one is a settings change. See
[ADR-0001](docs/adr/0001-self-hosted-valhalla-osm-routing.md).

| Need | Default | Notes |
|---|---|---|
| Routing | **Valhalla**, self-hosted (`VALHALLA_URL`), then the public **OSRM** server | Valhalla's `truck` costing respects weight, height, axle and hazmat limits ([docs/valhalla.md](docs/valhalla.md)). OSRM is a car profile, used when Valhalla is off or fails. Providers often return only 1–2 alternatives; to offer three, the app routes through a point pushed left or right of the straight line and keeps it only if it is a real alternative: under 80% shared road and under 1.6× the fastest time. These extra lookups stop after 12 s. |
| Weather | Open-Meteo forecast + air quality | Hourly wind, gusts, rain, showers, snowfall, temperature, dew point, visibility and weather code from the best model plus a second one for confidence, and CAMS surface dust (best effort: an outage leaves dust empty, never fails the plan). Points snap to a 0.1° cell (~11 km). Up to 100 locations per request, each cell cached for 30 min (monitoring re-checks refuse copies older than 4 min). **The public endpoint is for non-commercial use only**: set `OPEN_METEO_URL` and `OPEN_METEO_API_KEY` before a paid launch. |
| Places | Photon (OpenStreetMap) | Search-as-you-type through the backend. Self-host for production (`PHOTON_URL`). |
| Map tiles | OpenFreeMap | Vector tiles, no key. Arabic and Urdu labels are shaped by the bundled MapLibre RTL text plugin, loaded only when needed. |
| Stops | OpenStreetMap via Overpass (`OVERPASS_URL`) | Fuel, rest areas and weighbridges within 1.5 km of the route, cached 7 days per corridor. The server sends at most 20 uncached queries a minute in all, and an answer cut short by Overpass is never cached; a capped list says so instead of showing a fuel gap. The public server is shared and sometimes busy: the card offers a retry. Self-host or use a commercial Overpass for production. |
| Driver messages | WhatsApp Cloud API (Meta) | Off unless `WHATSAPP_PROVIDER=meta`; development logs a masked line instead. Paid per message. Setup and template wording: [docs/whatsapp.md](docs/whatsapp.md). |

## Run locally

Requirements: Python 3.12+ and Node 20+ (Docker optional).

```bash
# backend (port 8010 is what the Vite proxy expects)
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 127.0.0.1:8010

# frontend (new terminal); proxies /api to 127.0.0.1:8010
cd frontend
npm install
npm run dev        # http://localhost:5173  (?lang=ur or ?lang=ar for right-to-left)
```

With no configuration the backend uses free public APIs, a local SQLite file and an in-process
cache, and runs Celery tasks inline. Emails (verification codes, password reset, invitations) are
printed to the backend's console instead of being sent: copy the code from there when you sign up. Every setting is documented in
[backend/.env.example](backend/.env.example).

### Full stack in Docker

```bash
cp .env.example .env
docker compose up --build                     # http://localhost:8000: app, Celery worker and beat, PostgreSQL + PostGIS, Redis
docker compose --profile routing up --build   # also self-hosted Valhalla truck routing (docs/valhalla.md)
```

The app container applies database migrations before it starts (`MIGRATE_ON_START=0` turns this
off when a release step runs them). Emails appear in `docker compose logs app`.

### Settings

`DJANGO_SETTINGS_MODULE` picks the environment:

| Module | Used for | Default for |
|---|---|---|
| `config.settings.dev` | local development | `manage.py` |
| `config.settings.test` | tests and CI | `manage.py test` |
| `config.settings.prod` | staging and production | gunicorn (WSGI) and Celery |

`prod` always runs with `DEBUG` off and refuses to start without a strong `DJANGO_SECRET_KEY` (32+
characters) and `DJANGO_ALLOWED_HOSTS`.

**Staff admin** (road closures, companies, users; the activity log and message deliveries read-only).
It lives at `ADMIN_URL` (default `admin/`; use an unlisted path in production, e.g. `ops-7f3k2/`, or
`check --deploy` warns). Only active staff accounts get in, and with `ADMIN_REQUIRE_MFA` (on except in
dev) only once two-step verification is set up. Sign-in happens on the app's own login page, so the
same throttling and 2FA apply; there is no separate admin password form. Make the first staff account
with `python manage.py createsuperuser`, then turn on 2FA for it under Account.

**Plans and billing.** `BILLING_GATEWAYS` lists the payment methods offered (`bank_transfer`; `sandbox`
in development only, refused elsewhere by `billing.E001`). Set `BILLING_BANK_DETAILS` to the account
transfers go to. `BILLING_TRIAL_DAYS` (14) and `BILLING_GRACE_DAYS` (7) set the trial and how long a late
payment keeps the plan. `FEATURES_OFF=whatsapp,reports` switches a feature off for every company. Per
company, staff use the admin: plan, trial end and feature overrides under Subscriptions, and "Mark as
paid" for bank transfers under Invoices.

**Browser notifications.** Set `WEBPUSH_VAPID_PRIVATE_KEY` (make one with
`python manage.py webpush_keys`) and `WEBPUSH_CONTACT` (`mailto:` or `https:`). Keep the key stable:
a new one makes every browser turn notifications on again. Development makes its own key in
`backend/data/`. On iPhone and iPad, notifications need the app added to the Home Screen (iOS 16.4+).

**Risk calibration.** Staff tune a region's thresholds in the admin under *Region calibrations*: one
field per factor and level, the default shown under each, and a reason for every change. Plans made
after saving use the new values; deleting the calibration returns to the defaults in
`routing/regions.py`. Values outside a plausible range, or that break the order from Moderate to
No travel, are refused.

### Quality checks

```bash
cd backend
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/coverage run manage.py test && .venv/bin/coverage report   # includes the tenant isolation tests
.venv/bin/python manage.py route_check          # live: Karachi -> Lahore, 40 t, through the configured routers
.venv/bin/pip-audit -r requirements.txt         # known vulnerabilities in the backend's dependencies

cd frontend
npm run lint && npm test && npm run build       # component tests (Vitest); build runs the TypeScript compiler first
npm run e2e                                     # end-to-end flows (Playwright) against Django + Vite with stub providers
```

**Historical replay.** `routing/tests/test_replay.py` scores ten documented events (M-2 fog and smog,
the 2024 Sindh heatwave, the UAE floods of April 2024, a UAE fog red alert, a Riyadh dust storm,
Jeddah's January 2025 floods, and two calm control days) with the forecasts archived for those days.
All eight hazards are caught and both controls stay Low. Re-record with
`.venv/bin/python -m routing.tests.replay.record` (network).

GitHub Actions runs the same checks on every pull request, plus tests on PostgreSQL + PostGIS,
`check --deploy` against production settings, `pip-audit`, `npm audit`, the Playwright flows and a
Docker image smoke test. `alerts/tests/test_latency.py` checks the 15-minute alert gate end to end.

**Load test.** It measures this app under many plans at once without loading the free public services.
Start a server with the stub providers, then send the plans:

```bash
cd backend
APP_ENV=loadtest DJANGO_DEBUG=false ROUTING_PROVIDERS=stub WEATHER_PROVIDER=stub THROTTLE_PLAN=100000/min \
  .venv/bin/gunicorn config.wsgi --bind 127.0.0.1:8020 --workers 4 --threads 4
APP_ENV=loadtest .venv/bin/python manage.py loadtest_plans --url http://127.0.0.1:8020 --count 100
```

The command creates a throwaway company, signs in as its owner, sends every plan at once, prints
p50, p95 and max, and deletes the company. Both processes must use the same database.

Measured on a 12-core laptop with stub latency at 300 ms:

| Setup | Result | p95 |
|---|---|---|
| SQLite, 2 workers × 4 threads | 100/100 | 13.7 s |
| SQLite in WAL mode, 4 workers × 4 threads | 100/100 | 9.6 s |

A plan costs about 0.24 s of CPU. With SQLite, throughput stops at its single writer. The release
gate (p95 under 8 s) is meant for PostgreSQL: run the same test against `docker compose`.

## Languages

The UI supports English, Urdu (`ur`) and Arabic (`ar`); Urdu and Arabic switch the page to
right-to-left. Pick a language in the header or open the app with `?lang=ur`. Translations live in
`frontend/src/i18n/locales/` as TypeScript, so a missing key fails the build. The app shell is
translated end to end, including map popups and the reasons a route lost; numbers stay in Latin
digits, which is what drivers in all three markets read on road signs. Use logical Tailwind classes
(`ms-`, `pe-`, `start-`) for new UI so it mirrors correctly.

## Deploy

The `Dockerfile` builds the React app and serves it from Django with WhiteNoise, so the site and the
API are on one URL and no CORS setup is needed. The image runs as a non-root user and has a health check.

- **Render:** push the repo, then New → Blueprint → choose the repo. `render.yaml` sets up the app and a
  free PostgreSQL database (Render deletes free databases after 30 days). Fill in `FRONTEND_URL` and
  the SMTP settings so verification and invitation emails reach people. Staging is a second blueprint,
  `deploy/render-staging.yaml`: `main` deploys to staging and the `production` branch to production,
  each only after CI passes. See [docs/staging.md](docs/staging.md) for setup, releases and rollback.
- **Any Docker host:**
  ```bash
  docker build -t lanecast .
  docker run -p 8000:8000 -e APP_ENV=production -e DJANGO_ALLOWED_HOSTS=your.domain -e DJANGO_SECRET_KEY=... lanecast
  ```

In production the session and CSRF cookies use the `__Host-` prefix (HTTPS only, this host only).
Set `EMAIL_BACKEND` to SMTP and `FRONTEND_URL` to the https address: `check --deploy` warns otherwise.

Optional: `SENTRY_DSN` (backend) and `VITE_SENTRY_DSN` (frontend build argument) enable error tracking.

## API and webhooks

Keys are made under **Settings → API and webhooks** and shown once; only their SHA-256 is stored. Send one
as `Authorization: Bearer lc_…`. A key reads only its own company; another company's ids answer 404.

| Method | Path | Key |
|---|---|---|
| GET | `/api/v1/trips?status=planned,in_progress&from=YYYY-MM-DD&to=YYYY-MM-DD` | read |
| POST | `/api/v1/trips` (same body as the app's trip form) | write |
| GET | `/api/v1/trips/<id>` | read |
| POST | `/api/v1/trips/<id>/plan`: plan on the latest forecast; counts towards the plan's monthly trip plans | write |
| GET | `/api/v1/vehicles` | read |

Limits: `THROTTLE_API` per key (default 120/min), plus the planning limit on `/plan`. A company that leaves
the Business plan gets HTTP 402.

Webhooks POST JSON `{"id", "type", "created", "data"}` for `trip.risk_changed`, `trip.started`,
`trip.completed` and `road_report.created`. Each carries `Lanecast-Signature: t=<unix>,v1=<hex>`, where
`v1` is HMAC-SHA256 of `"<t>." + body` with the webhook's signing secret: compare in constant time and
reject anything older than five minutes. Addresses must be https on port 443 or 8443 and resolve only to
public IPs; the connection is pinned to the checked IP (no DNS rebinding) and never follows redirects.
Failures are retried with backoff for about an hour; after 15 failures in a row a webhook is switched off.

## Known limits

- **Truck routing needs Valhalla running.** Without `VALHALLA_URL` the app falls back to OSRM's car
  profile, which ignores bridge heights, hazmat and weight limits. Each route reports `truck_aware`
  and the UI marks car routes.
- **Free-tier limits.** OSRM's demo server, Photon's public server and Open-Meteo's free tier have
  rate limits and can be slow (OSRM can take 20–30 s for a 1,000 km route), and Open-Meteo's free
  tier is non-commercial. Long trips at 10 km spacing send several hundred weather lookups.
- **First calibration.** The risk thresholds come from published advisories, not yet from pilot
  data. Region detection uses coarse country outlines; towns right on a border may get the
  neighbouring profile (choose it in the form).
- **Accounts.** The sign-in email can't be changed yet, and there is no social or SSO login.
- **Monitoring needs a scheduler.** The re-check runs from Celery beat every 5 minutes (the `beat` service
  in Docker). Where there is none, such as Render's free plan, schedule `python manage.py recheck_trips`
  every 5 minutes; without either, trips are re-checked only when someone presses Re-check. One worker
  re-checks up to 30 trips a minute (`rate_limit`), so about 300 trips near departure keep the 15-minute
  gate; beyond that, add workers and a paid weather tier. Each re-check near departure fetches every
  cell of the trip again (two models), so on Open-Meteo's free tier (10,000 calls a day) a handful of
  long trips on the road can use the day's quota in hours. Use an API key (`OPEN_METEO_API_KEY`) or a
  self-hosted Open-Meteo before watching a real fleet.
- **Fog and smog.** The fog rule reads humidity, so it can't see fog the forecast grid misses (narrow
  valleys) and may flag mist that never thickens. Smog is scored only through the model's visibility.
- **Alerts.** Alert and digest emails are in English only (WhatsApp and browser notifications follow
  the reader's language).
- **Operations.** The safety officer isn't notified when a trip starts waiting for approval (they see it
  on the overview). Border waits ship empty, like truck bans: staff enter each crossing with its source.
  Stops depend on OpenStreetMap's coverage, which is thin on some Pakistani highways.
- **Truck bans ship empty.** No city rules are bundled: staff enter each from an official notice, with
  its source. The PDF report prints Latin script only.
- **Billing.** No card gateway is integrated yet. Safepay, PayFast, JazzCash or Easypaisa, and Tap
  or PayTabs in the Gulf, each need a merchant account; each adds one class in `billing/gateways/`. Trucks
  are billed at checkout, so trucks added mid-period aren't charged until the next payment; build a
  true-up before self-serve card payments. No tax (GST/VAT) calculation, PDF invoices or automatic
  renewal yet: renewing is a new checkout. Terms of service and a privacy policy are
  still to be written, and there has been no external penetration test.
- **Departure window.** Departure can be at most 5 days ahead, so the forecast covers the whole trip and the 48 h slider.

## Project docs

- [docs/adr/](docs/adr/): architecture decisions
- [docs/valhalla.md](docs/valhalla.md): running self-hosted truck routing
- [docs/whatsapp.md](docs/whatsapp.md): WhatsApp alerts for drivers
- [docs/staging.md](docs/staging.md): staging, releases and rollback
- [.github/pull_request_template.md](.github/pull_request_template.md): PR checklist
