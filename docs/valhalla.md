# Self-hosted truck routing (Valhalla)

Lanecast routes trucks with [Valhalla](https://github.com/valhalla/valhalla) on
OpenStreetMap data, so weight, axle-load, height and hazmat restrictions are
respected. The public OSRM server remains the fallback (car profile). Why:
[ADR-0001](adr/0001-self-hosted-valhalla-osm-routing.md).

## Run it

```bash
cp .env.example .env
docker compose --profile routing up --build
```

The first start downloads the Pakistan extract (about 160 MB) and builds
routing tiles into `infra/valhalla/custom_files/` (git-ignored). Expect
roughly 20–40 minutes and several GB of RAM for the build; later starts reuse
the tiles and take seconds. Follow progress with `docker compose logs -f valhalla`.

When the log shows the service is listening on port 8002, point the backend at it
and restart the app containers:

```bash
# .env
VALHALLA_URL=http://valhalla:8002
docker compose --profile routing up -d app worker
```

Outside Docker (`manage.py runserver`), use `VALHALLA_URL=http://localhost:8002`.

## Check a real route

```bash
cd backend
python manage.py route_check --only valhalla                 # Karachi -> Lahore, 40 t
python manage.py route_check --only valhalla --height 4.5    # taller truck
python manage.py route_check --from 25.2048,55.2708 --to 24.4539,54.3773   # Dubai -> Abu Dhabi (needs GCC tiles)
```

`/api/health` lists the active routing providers in order.

## Add the GCC

Put both extracts in `VALHALLA_TILE_URLS` (space-separated) and force one rebuild:

```bash
VALHALLA_TILE_URLS="https://download.geofabrik.de/asia/pakistan-latest.osm.pbf https://download.geofabrik.de/asia/gcc-states-latest.osm.pbf"
docker compose --profile routing run --rm -e force_rebuild=True valhalla
```

## Operations notes

- The image is pinned (`ghcr.io/valhalla/valhalla-scripted:3.9.3`); upgrade on purpose with `VALHALLA_IMAGE`.
- OSM data changes daily. Rebuild tiles weekly or monthly with `force_rebuild=True`.
- Truck restrictions are only as good as OSM tagging in each country. Phase 4 adds admin-entered restrictions.
- OSM data is ODbL-licensed: keep the map attribution visible in the UI.
