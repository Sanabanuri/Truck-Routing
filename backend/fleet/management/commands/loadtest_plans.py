"""Plan many trips at once against a running server and report latency: `manage.py loadtest_plans`.

    manage.py loadtest_plans --url http://127.0.0.1:8020 --count 100

It makes a throwaway company with one vehicle and `--count` trips, signs in as its owner (a session made
here, in the same database the server uses), sends every plan request at once, prints p50/p95/max, and
deletes the company. Run the server with the stub providers (ROUTING_PROVIDERS=stub WEATHER_PROVIDER=stub)
so the test measures this app and never loads the free public services. Refused in production.
"""

from __future__ import annotations

import random
import secrets
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY, get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from fleet.models import Trip, Vehicle
from orgs.services import create_organization, delete_organization

# Real corridors in Pakistan and the Gulf: (from, to) as (label, lat, lon).
CORRIDORS = [
    (("Karachi", 24.86, 67.0), ("Lahore", 31.55, 74.35)),
    (("Lahore", 31.55, 74.35), ("Islamabad", 33.68, 73.05)),
    (("Karachi", 24.86, 67.0), ("Quetta", 30.18, 66.98)),
    (("Multan", 30.2, 71.47), ("Peshawar", 34.01, 71.58)),
    (("Dubai", 25.2, 55.27), ("Riyadh", 24.71, 46.68)),
    (("Abu Dhabi", 24.45, 54.38), ("Dammam", 26.43, 50.1)),
]


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p / 100 * len(s)) - 1))]


class Command(BaseCommand):
    help = "Send many trip plans to a running server at once and report latency (stub providers advised)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--url", default="http://127.0.0.1:8020", help="The running server.")
        parser.add_argument("--count", type=int, default=100, help="Trip plans to send.")
        parser.add_argument("--concurrency", type=int, default=0, help="Requests in flight (default: all).")
        parser.add_argument("--timeout", type=float, default=60.0, help="Seconds before a request counts as failed.")

    def handle(self, *args, **opts) -> None:
        if settings.APP_ENV == "production":
            raise CommandError("Not in production: this creates and deletes a company.")
        count = max(1, min(opts["count"], 1000))
        user = get_user_model().objects.create_user(
            email=f"loadtest+{secrets.token_hex(4)}@lanecast.test", password=secrets.token_urlsafe(24)
        )
        org = create_organization(user, name=f"Load test {timezone.now():%H%M%S}", region="pk").organization
        session = SessionStore()
        try:
            vehicle = Vehicle.objects.create(organization=org, name="Load test", registration="LT-1", gross_weight_t=25)
            rng = random.Random(7)
            trips = []
            for i in range(count):
                (a, alat, alon), (b, blat, blon) = rng.choice(CORRIDORS)
                trips.append(
                    Trip.objects.create(
                        organization=org,
                        vehicle=vehicle,
                        reference=f"LT-{i:04d}",
                        origin_label=a,
                        origin_lat=alat,
                        origin_lon=alon,
                        destination_label=b,
                        destination_lat=blat,
                        destination_lon=blon,
                        departure=timezone.now() + timedelta(hours=rng.randint(2, 30)),
                        created_by=user,
                    )
                )
            session[SESSION_KEY] = str(user.pk)
            session[BACKEND_SESSION_KEY] = settings.AUTHENTICATION_BACKENDS[0]
            session[HASH_SESSION_KEY] = user.get_session_auth_hash()
            session.create()
            csrf = secrets.token_hex(16)
            cookies = {settings.SESSION_COOKIE_NAME: session.session_key, settings.CSRF_COOKIE_NAME: csrf}
            base = opts["url"].rstrip("/")

            def plan(trip: Trip) -> tuple[int, float]:
                started = time.perf_counter()
                try:
                    res = requests.post(
                        f"{base}/api/orgs/{org.pk}/trips/{trip.pk}/plan",
                        cookies=cookies,
                        headers={"X-CSRFToken": csrf, "Accept": "application/json"},
                        timeout=opts["timeout"],
                    )
                    code = res.status_code
                except requests.RequestException:
                    code = 0
                return code, time.perf_counter() - started

            workers = opts["concurrency"] or count
            self.stdout.write(f"Planning {count} trips, {workers} at a time, against {base} …")
            wall = time.perf_counter()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(plan, trips))
            wall = time.perf_counter() - wall
        finally:
            session.delete()
            delete_organization(org)
            user.delete()

        ok = [t for code, t in results if code == 200]
        codes: dict[int, int] = {}
        for code, _ in results:
            codes[code] = codes.get(code, 0) + 1
        times = [t for _, t in results]
        self.stdout.write(f"status codes: {dict(sorted(codes.items()))}  (0 = no response)")
        self.stdout.write(
            f"latency s: p50 {statistics.median(times):.2f} · p95 {pct(times, 95):.2f} · max {max(times):.2f}"
            f" · wall {wall:.1f} · {len(results) / wall:.1f} plans/s"
        )
        if len(ok) != len(results):
            raise CommandError(f"{len(results) - len(ok)} of {len(results)} plans failed.")
