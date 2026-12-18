"""Plan a real truck route through the configured routing providers and print it.

python manage.py route_check                       # Karachi -> Lahore, 40 t
python manage.py route_check --only valhalla --height 4.2
python manage.py route_check --from 25.2048,55.2708 --to 24.4539,54.3773   # Dubai -> Abu Dhabi
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from routing.geo import METERS_PER_MILE
from routing.providers import ProviderError, routes
from routing.providers.base import VehicleProfile
from routing.providers.registry import ROUTING, routing_providers

KARACHI = "24.8607,67.0011"
LAHORE = "31.5204,74.3587"


def _latlon(value: str) -> tuple[float, float]:
    """'lat,lon' -> (lon, lat), the engine's coordinate order."""
    try:
        lat, lon = (float(x) for x in value.split(","))
    except ValueError as exc:
        raise CommandError(f"Expected 'lat,lon', got {value!r}") from exc
    return (lon, lat)


class Command(BaseCommand):
    help = "Plan a truck route through the configured routing providers (default: Karachi to Lahore, 40 t)."

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="origin", default=KARACHI, help="lat,lon (default: Karachi)")
        parser.add_argument("--to", dest="destination", default=LAHORE, help="lat,lon (default: Lahore)")
        parser.add_argument("--weight", type=float, default=40.0, help="gross vehicle weight, tonnes")
        parser.add_argument("--height", type=float, default=None, help="vehicle height, metres")
        parser.add_argument("--only", choices=sorted(ROUTING), help="use just this provider")

    def handle(self, *args, **opts):
        vehicle = VehicleProfile(gross_weight_t=opts["weight"], height_m=opts["height"])
        origin, destination = _latlon(opts["origin"]), _latlon(opts["destination"])
        if opts["only"]:
            provider = ROUTING[opts["only"]]()
            if not provider.is_configured():
                raise CommandError(f"{provider.name} is not configured (see backend/.env.example).")
            providers = [provider]
        else:
            providers = routing_providers()
        if not providers:
            raise CommandError("No routing provider is configured. Set VALHALLA_URL or OSRM_BASE_URL.")
        self.stdout.write(f"Providers (in order): {', '.join(p.name for p in providers)}")
        try:
            found = routes.fetch_routes(origin, destination, vehicle, providers=providers)
        except ProviderError as exc:
            raise CommandError(f"Routing failed ({exc.status}): {exc}") from exc

        for i, r in enumerate(found, 1):
            km = r.distance_m / 1000
            self.stdout.write(
                f"Route {i}: {km:,.0f} km ({r.distance_m / METERS_PER_MILE:,.0f} mi), "
                f"{r.duration_s / 3600:.1f} h, provider={r.provider}"
                f"{', via point' if r.synthetic else ''}; roads: {', '.join(r.roads[:3]) or '-'}"
            )
        self.stdout.write(self.style.SUCCESS(f"OK: {len(found)} route(s)"))
