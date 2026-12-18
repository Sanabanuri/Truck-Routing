# Lanecast: Weather-Aware Truck Routing

Lanecast is a React and Django app for truck drivers. It compares three routes between two places and recommends the safest one. Each route is judged on the weather the truck will actually drive through, the truck's load weight, and the travel time.

- **Live app:** _add the hosted URL here_
- **Walkthrough (Loom):** _add the link here_

## What it does

1. You enter an origin, a destination, a departure time and the load weight. You also pick how often to check the weather: every 10, 25 or 50 miles.
2. The backend gets three route options from a routing service.
3. Along each route it places a checkpoint at every interval. It works out when the truck will reach each checkpoint, including rest stops. It then reads the forecast **for that hour** at that checkpoint.
4. Each checkpoint is scored with the risk rules from the brief, including the load rules. The scores are added up as miles at each risk level.
5. The routes are ranked by: fewest Severe miles, then fewest High miles, then lowest average risk, then shortest time. The app says why the top route won and why each other route lost.
6. The map shows:
   - all three routes, with the selected one coloured by risk;
   - every checkpoint, with ETA and weather on hover;
   - rest stops;
   - a summary tag on each route;
   - a weather heatmap over the trip corridor. A 0–48 h slider controls the heatmap and moves a truck marker along the route.

## Risk rules (`backend/routing/risk.py`)

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | < 25 mph | 25–34 | 35–44 | 45–54 | ≥ 55 |
| Rain | < 0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | > 1.00 |
| Snow | < 0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | > 3.0 |

Load rules are applied on top of the wind level:
- ≥ 55 mph is No Travel for any load.
- 45–54 mph with a load over 30,000 lb is No Travel.
- 35–44 mph with a load over 40,000 lb is Severe.

### How I filled the gaps in the brief

| Question the brief leaves open | Choice | Why |
|---|---|---|
| Bands share an edge (rain 0.25 is in both Moderate and High) | The edge value goes to the **more severe** band. The top bands keep the brief's strict `>`, so rain at exactly 1.00 is Severe. | When in doubt, err toward safety. |
| How to turn wind, rain and snow into one level | Take the **worst** of the three. The UI names which one set the level. | One bad condition is enough to make a road dangerous. |
| How a checkpoint becomes miles | A checkpoint covers the road **halfway to each neighbour**. | Every mile is counted exactly once, whatever the interval. |
| "No Travel" isn't in the recommendation order | Any No Travel mile **rules a route out**. If every route has some, nothing is recommended and the app suggests a later departure. | Recommending a No Travel route would contradict the rule. |
| Wind: sustained or gust? | Sustained 10 m wind is used for scoring. Gusts are shown in the checkpoint popup. | The bands match sustained-wind advisories. |
| Arrival time at a checkpoint | The routing service's time, capped at **65 mph**, plus **FMCSA rest stops**: a 30 min break after 8 h of driving and a 10 h reset after 11 h. Rest stops can be turned off. | Without rest stops, a 1,500-mile trip "arrives" a night early and gets the wrong hour's weather. |
| Forecast hour | Nearest forecast hour to the ETA. | Open-Meteo's hourly values are hourly totals and readings. |

## Architecture

```
frontend/  React 19 + TypeScript + Vite + Tailwind CSS v4 + MapLibre GL; i18next (English, Urdu, Arabic)
backend/   Django 5.2 LTS + Django REST Framework
  config/settings/   base, dev, test, prod (prod refuses unsafe configuration)
  routing/
    risk.py         the rules above, plus a smooth 0–4 value for the heatmap
    eta.py          65 mph cap and hours-of-service clock
    geo.py          haversine, interpolation, line simplification, route overlap
    planner.py      routes -> timed checkpoints -> weather -> risk -> per-route summary
    recommend.py    ranking and the "why not" sentence for each other route
    heatmap.py      corridor grid, hourly intensity for 0–48 h
    providers/      interfaces (base.py) and implementations, chosen by settings:
                    valhalla.py + osrm.py (routing), open_meteo.py (weather), photon.py (places)
    tasks.py        Celery tasks
```

**API**
- `GET /api/health` returns status, version, database, cache and active providers (503 when a dependency is down).
- `GET /api/geocode?q=` returns place suggestions.
- `POST /api/plan` takes `{origin, destination, departure, load_lb, interval_mi, hos}` and returns the routes, checkpoints, stops, summaries and recommendation. Each route names the `provider` that produced it.
- `POST /api/heatmap` takes `{corridors, departure, load_lb}` and returns a grid with 49 hourly values per cell.

The heatmap is a separate request, so the routes show up as soon as they are ready.

### Third-party services

Every service sits behind a provider interface (`backend/routing/providers/base.py`), so moving
from a free tier to a self-hosted or commercial one is a settings change. See
[ADR-0001](docs/adr/0001-self-hosted-valhalla-osm-routing.md).

| Need | Default | Notes |
|---|---|---|
| Routing | **Valhalla**, self-hosted (`VALHALLA_URL`), then the public **OSRM** server | Valhalla's `truck` costing respects weight, height, axle and hazmat limits ([docs/valhalla.md](docs/valhalla.md)). OSRM is a car profile, used when Valhalla is off or fails. Providers often return only 1–2 alternatives; to offer three, the app routes through a point pushed left or right of the straight line and keeps it only if it is a real alternative: under 80% shared road and under 1.6× the fastest time. |
| Weather | Open-Meteo | Hourly wind, gusts, rain and snowfall in mph and in/hr. Points snap to a 0.1° cell (~7 mi). Up to 100 locations per request, each cell cached for 30 min. **The public endpoint is for non-commercial use only**: set `OPEN_METEO_URL` and `OPEN_METEO_API_KEY` before a paid launch. |
| Places | Photon (OpenStreetMap) | Search-as-you-type through the backend. Self-host for production (`PHOTON_URL`). |
| Map tiles | OpenFreeMap | Vector tiles, no key. |

### Why the map stays smooth

- MapLibre draws everything on the GPU, including the heatmap.
- The slider never makes a network call. The heatmap holds all 49 hours per cell. Moving the slider only changes one paint expression, which blends the two forecast hours on either side. That gives a smooth glide instead of hourly jumps.
- Play mode uses `requestAnimationFrame`.
- The side panel is memoised, so moving the slider doesn't re-render the route cards or checkpoint list.
- Route lines are simplified on the server (Douglas–Peucker). Responses are gzipped by Django.

## Run locally

Requirements: Python 3.12+ and Node 20+ (Docker optional).

```bash
# backend (port 8010 is what the Vite proxy expects)
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py runserver 127.0.0.1:8010

# frontend (new terminal); proxies /api to 127.0.0.1:8010
cd frontend
npm install
npm run dev        # http://localhost:5173  (?lang=ur or ?lang=ar for right-to-left)
```

With no configuration the backend uses free public APIs, a local SQLite file and an in-process
cache, and runs Celery tasks inline. Every setting is documented in
[backend/.env.example](backend/.env.example).

### Full stack in Docker

```bash
cp .env.example .env
docker compose up --build                     # http://localhost:8000: app, Celery worker, PostgreSQL + PostGIS, Redis
docker compose --profile routing up --build   # also self-hosted Valhalla truck routing (docs/valhalla.md)
```

### Settings

`DJANGO_SETTINGS_MODULE` picks the environment:

| Module | Used for | Default for |
|---|---|---|
| `config.settings.dev` | local development | `manage.py` |
| `config.settings.test` | tests and CI | `manage.py test` |
| `config.settings.prod` | staging and production | gunicorn (WSGI) and Celery |

`prod` always runs with `DEBUG` off and refuses to start without a strong `DJANGO_SECRET_KEY` (32+
characters) and `DJANGO_ALLOWED_HOSTS`.

### Quality checks

```bash
cd backend
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/coverage run manage.py test routing && .venv/bin/coverage report
.venv/bin/python manage.py route_check          # live: Karachi -> Lahore, 40 t, through the configured routers

cd frontend
npm run lint && npm run build                   # build runs the TypeScript compiler first
```

GitHub Actions runs the same checks on every pull request, plus tests on PostgreSQL + PostGIS,
`check --deploy` against production settings, `npm audit` and a Docker image smoke test.

## Languages

The UI supports English, Urdu (`ur`) and Arabic (`ar`); Urdu and Arabic switch the page to
right-to-left. Pick a language in the header or open the app with `?lang=ur`. Translations live in
`frontend/src/i18n/locales/` as TypeScript, so a missing key fails the build. The app shell is
translated; the trip form, route cards and checkpoint list follow in Phase 1. Use logical Tailwind
classes (`ms-`, `pe-`, `start-`) for new UI so it mirrors correctly.

## Deploy

The `Dockerfile` builds the React app and serves it from Django with WhiteNoise, so the site and the
API are on one URL and no CORS setup is needed. The image runs as a non-root user and has a health check.

- **Render:** push the repo, then New → Blueprint → choose the repo. `render.yaml` sets up everything.
- **Any Docker host:**
  ```bash
  docker build -t lanecast .
  docker run -p 8000:8000 -e APP_ENV=production -e DJANGO_ALLOWED_HOSTS=your.domain -e DJANGO_SECRET_KEY=... lanecast
  ```

Optional: `SENTRY_DSN` (backend) and `VITE_SENTRY_DSN` (frontend build argument) enable error tracking.

## Known limits

- **Truck routing needs Valhalla running.** Without `VALHALLA_URL` the app falls back to OSRM's car
  profile, which ignores bridge heights, hazmat and weight limits. Each route reports its `provider`.
- **Free-tier limits.** OSRM's demo server, Photon's public server and Open-Meteo's free tier have
  rate limits, and Open-Meteo's free tier is non-commercial. Very long trips at 10-mile spacing send
  several hundred weather lookups.
- **US rules and units.** Risk bands, load rules (lb), the 65 mph cap and FMCSA rest breaks follow
  the original US brief. Region profiles for Pakistan and the GCC (km, tonnes, fog, heat, dust) are Phase 1.
- **Departure window.** Departure can be at most 5 days ahead, so the forecast covers the whole trip and the 48 h slider.
- **Time zone.** Times are shown in the browser's time zone, not the local time zone at each checkpoint.

## Project docs

- [docs/adr/](docs/adr/): architecture decisions
- [docs/valhalla.md](docs/valhalla.md): running self-hosted truck routing
- [.github/pull_request_template.md](.github/pull_request_template.md): PR checklist
