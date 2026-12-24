"""Phase 3 gate: an alert reaches people within 15 minutes of a trip's forecast changing.

The whole path runs for real (beat, due trips, re-check, planner, the weather cache, alerting), with
the clock moved in five-minute beats and the routing and weather fetches faked. The forecast turns
stormy at several offsets between beats, including just after a fetch was cached.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from alerts import tasks
from alerts.models import Alert
from fleet import services as fleet_services
from orgs.tests.helpers import make_org, make_trip, make_user, make_vehicle
from routing.providers import open_meteo
from routing.tests.factories import hourly, straight_route

# Near the real clock: the company is on its free trial, which includes monitoring.
START = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
BEAT = timedelta(minutes=5)
GATE = timedelta(minutes=15)


@override_settings(WEATHER_PROVIDER="open-meteo", OPEN_METEO_SECOND_MODEL="")
class AlertLatency(TestCase):
    def setUp(self):
        self.owner = make_user("owner@indus.pk")
        self.org = make_org(self.owner)
        self.vehicle = make_vehicle(self.org)

    def run_beats(self, changes_after: timedelta, depart_in: timedelta) -> timedelta | None:
        """Plan at START, turn the forecast stormy at START + changes_after; how long until the alert?"""
        cache.clear()
        Alert.objects.all().delete()
        clock = {"now": START}
        stormy = {"on": False}

        def fetch(cells, start, end):
            wind = 95.0 if stormy["on"] else 10.0
            first = clock["now"].replace(minute=0) - timedelta(hours=2)
            return {c: hourly(first, 200, wind_kmh=wind, gust_kmh=wind + 5) for c in cells}

        with (
            mock.patch("django.utils.timezone.now", side_effect=lambda: clock["now"]),
            mock.patch.object(open_meteo.time, "time", side_effect=lambda: clock["now"].timestamp()),
            mock.patch.object(open_meteo, "_fetch_batch", side_effect=fetch),
            mock.patch(
                "routing.planner.route_service.fetch_routes",
                return_value=[straight_route(120, 80, lat=25.0, lon0=67.0)],
            ),
        ):
            trip = make_trip(self.org, self.vehicle, region="pk", departure=START + depart_in)
            fleet_services.plan_trip(trip)  # the first plan, when the trip is saved: calm
            changed_at = START + changes_after
            t = START
            while t < changed_at + timedelta(hours=2):
                t += BEAT
                clock["now"] = t
                if not stormy["on"] and t >= changed_at:
                    stormy["on"] = True
                tasks.recheck_due_trips()
                if Alert.objects.filter(trip=trip).exists():
                    return t - changed_at
        return None

    def test_trip_leaving_soon_is_alerted_within_15_minutes(self):
        for minute in (1, 3, 4, 6, 9, 11, 14):
            with self.subTest(changed_after_min=minute):
                # Between beats: the change is seen at the first beat after it, at the latest.
                late = self.run_beats(timedelta(minutes=minute, seconds=30), depart_in=timedelta(hours=6))
                self.assertIsNotNone(late)
                self.assertLessEqual(late, GATE)

    def test_change_right_after_a_cached_fetch(self):
        # The forecast changes seconds after a re-check cached the calm one.
        late = self.run_beats(timedelta(minutes=10, seconds=1), depart_in=timedelta(hours=6))
        self.assertLessEqual(late, GATE)

    def test_trips_further_out_are_checked_hourly(self):
        late = self.run_beats(timedelta(minutes=2), depart_in=timedelta(hours=30))
        self.assertIsNotNone(late)
        self.assertLessEqual(late, timedelta(hours=1, minutes=5))
