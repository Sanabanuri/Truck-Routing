"""Planner wiring with routing and weather stubbed out (no network)."""

from datetime import UTC, datetime, timedelta
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from routing import planner
from routing.geo import METERS_PER_MILE
from routing.providers import weather
from routing.providers.base import RawRoute

DEPART = datetime(2026, 1, 5, 6, 0, tzinfo=UTC)


def straight_route(miles: float, mph: float, lat: float = 35.0) -> RawRoute:
    """A due-east line split into 1-mile segments, driven at `mph`."""
    deg_per_mile = 1 / (69.0 * 0.8192)  # cos(35°)
    n = int(miles)
    coords = [(-100 + i * deg_per_mile, lat) for i in range(n + 1)]
    return RawRoute(
        coords=coords,
        seg_distance_m=[METERS_PER_MILE] * n,
        seg_duration_s=[3600 / mph] * n,
        distance_m=METERS_PER_MILE * n,
        duration_s=3600 / mph * n,
        roads=["I 40"],
    )


def fake_forecast(windy_from_lon=None, wind=50):
    """Calm everywhere, or `wind` mph east of a longitude."""

    def get_hourly(cells):
        out = {}
        for lat, lon in cells:
            w = wind if windy_from_lon is not None and lon >= windy_from_lon else 5
            out[(lat, lon)] = weather.Hourly(
                start=DEPART - timedelta(hours=6),
                wind_mph=[w] * 200,
                gust_mph=[w + 10] * 200,
                rain_in=[0.0] * 200,
                snow_in=[0.0] * 200,
                code=[0] * 200,
            )
        return out

    return get_hourly


class Planner(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def plan(self, routes, forecast, load=20_000, interval=10, hos=True):
        req = planner.TripRequest((-100, 35), (-90, 35), DEPART, load, interval, hos)
        with (
            mock.patch.object(planner.route_service, "fetch_routes", return_value=routes),
            mock.patch.object(planner.weather, "get_hourly", side_effect=forecast),
        ):
            return planner.plan(req)

    def test_checkpoints_every_interval_plus_destination(self):
        res = self.plan([straight_route(100, 50)], fake_forecast(), interval=25)
        miles = [c["mile"] for c in res["routes"][0]["checkpoints"]]
        self.assertEqual(miles, [0, 25, 50, 75, 100])

    def test_eta_uses_truck_arrival_time_including_rest(self):
        res = self.plan([straight_route(600, 50)], fake_forecast(), interval=50)
        cps = {c["mile"]: c for c in res["routes"][0]["checkpoints"]}
        self.assertEqual(cps[100]["hours_from_departure"], 2.0)
        self.assertEqual(cps[450]["hours_from_departure"], 9.5)  # 9 h driving + 30 min break
        self.assertEqual(cps[600]["hours_from_departure"], 22.5)  # 12 h driving + break + 10 h reset
        kinds = [s["kind"] for s in res["routes"][0]["stops"]]
        self.assertEqual(kinds, ["break", "rest"])

    def test_miles_by_level_sum_to_route_length(self):
        res = self.plan([straight_route(100, 50)], fake_forecast(windy_from_lon=-99.0))
        mb = res["routes"][0]["summary"]["miles_by_level"]
        self.assertAlmostEqual(sum(mb.values()), 100, places=0)
        self.assertGreater(mb["severe"], 0)

    def test_heavy_load_turns_severe_wind_into_no_travel(self):
        res = self.plan([straight_route(100, 50)], fake_forecast(windy_from_lon=-99.0), load=35_000)
        self.assertGreater(res["routes"][0]["summary"]["miles_by_level"]["no_travel"], 0)
        self.assertEqual(res["recommendation"]["status"], "no_safe_route")

    def test_recommends_calm_route_over_faster_windy_one(self):
        windy_fast = straight_route(100, 60, lat=35.0)
        calm_slow = straight_route(100, 45, lat=40.0)
        forecast = fake_forecast(windy_from_lon=-99.5)

        def by_lat(cells):
            data = forecast(cells)
            for (lat, _), h in data.items():
                if lat >= 39:
                    h.wind_mph = [5] * 200
            return data

        res = self.plan([windy_fast, calm_slow], by_lat)
        rec = res["recommendation"]
        self.assertEqual(rec["route_id"], "route-1")
        self.assertIn("Severe", rec["why_not"]["route-0"])


class DepartureOptions(SimpleTestCase):
    def test_later_departure_avoids_a_passing_storm(self):
        def storm_then_calm(cells):
            out = {}
            for cell in cells:
                # 50 mph from departure until +8 h, calm afterwards.
                wind = [50 if 6 <= i < 14 else 5 for i in range(200)]
                out[cell] = weather.Hourly(
                    start=DEPART - timedelta(hours=6),
                    wind_mph=wind,
                    gust_mph=wind,
                    rain_in=[0.0] * 200,
                    snow_in=[0.0] * 200,
                    code=[0] * 200,
                )
            return out

        req = planner.TripRequest((-100, 35), (-90, 35), DEPART, 20_000, 25, True)
        with (
            mock.patch.object(planner.route_service, "fetch_routes", return_value=[straight_route(100, 50)]),
            mock.patch.object(planner.weather, "get_hourly", side_effect=storm_then_calm),
        ):
            options = {o["offset_hours"]: o for o in planner.plan(req)["departure_options"]}
        self.assertEqual(sorted(options), [0, 3, 6, 12, 24])
        self.assertEqual(options[0]["max_level"], 3)  # Severe wind at departure
        self.assertEqual(options[12]["max_level"], 0)  # storm has passed
        self.assertTrue(options[12]["safe"])
