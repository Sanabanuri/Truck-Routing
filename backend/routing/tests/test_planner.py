"""Planner wiring with routing and weather stubbed out (no network)."""

from datetime import UTC, datetime, timedelta
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from routing import planner, regions
from routing.providers.base import VehicleProfile
from routing.tests.factories import hourly, straight_route

DEPART = datetime(2026, 1, 5, 6, 0, tzinfo=UTC)
FORECAST_START = DEPART - timedelta(hours=6)  # departure is index 6


def forecast(windy_from_lon=None, wind=80.0, tz="Asia/Karachi", **series):
    """Calm everywhere, or `wind` km/h east of a longitude."""

    def get_hourly(cells, max_age_s=None):
        out = {}
        for lat, lon in cells:
            w = wind if windy_from_lon is not None and lon >= windy_from_lon else 10.0
            out[(lat, lon)] = hourly(FORECAST_START, wind_kmh=w, gust_kmh=w + 5, tz=tz, **series)
        return out

    return get_hourly


def run(routes, get_hourly, gross_t=40.0, interval=10, rest=True, profile=regions.PAKISTAN):
    req = planner.TripRequest(
        origin=(70.0, 30.0),
        destination=(80.0, 30.0),
        departure=DEPART,
        vehicle=VehicleProfile(gross_weight_t=gross_t),
        interval_km=interval,
        profile=profile,
        rest_stops=rest,
    )
    with (
        mock.patch.object(planner.route_service, "fetch_routes", return_value=routes) as fetch,
        mock.patch.object(planner.weather, "get_hourly", side_effect=get_hourly),
    ):
        result = planner.plan(req)
    fetch.assert_called_once_with(req.origin, req.destination, req.vehicle)
    return result


class CheckpointTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_checkpoints_every_interval_plus_destination(self):
        res = run([straight_route(100, 80)], forecast(), interval=25)
        self.assertEqual([c["km"] for c in res["routes"][0]["checkpoints"]], [0, 25, 50, 75, 100])

    def test_eta_follows_the_regions_rest_rules(self):
        # Pakistan uses EU-561 style rules: 45 min after 4.5 h, 11 h rest after 9 h.
        res = run([straight_route(1000, 80)], forecast(), interval=50)
        cps = {c["km"]: c for c in res["routes"][0]["checkpoints"]}
        self.assertEqual(cps[200]["hours_from_departure"], 2.5)
        self.assertEqual(cps[400]["hours_from_departure"], 5.75)
        self.assertEqual(cps[800]["hours_from_departure"], 21.75)
        self.assertEqual([s["kind"] for s in res["routes"][0]["stops"]], ["break", "rest"])

    def test_rest_stops_can_be_turned_off(self):
        res = run([straight_route(1000, 80)], forecast(), interval=50, rest=False)
        route = res["routes"][0]
        self.assertEqual(route["stops"], [])
        self.assertEqual(route["duration_hours"], 12.5)

    def test_truck_speed_is_capped_by_region(self):
        res = run([straight_route(160, 120)], forecast(), interval=50, rest=False)
        self.assertEqual(res["routes"][0]["driving_hours"], 2.0)  # 160 km at 80 km/h, not 120

    def test_local_time_zone_on_checkpoints_and_stops(self):
        res = run([straight_route(1000, 80)], forecast(tz="Asia/Dubai"), interval=50)
        route = res["routes"][0]
        self.assertEqual({c["tz"] for c in route["checkpoints"]}, {"Asia/Dubai"})
        self.assertEqual({s["tz"] for s in route["stops"]}, {"Asia/Dubai"})
        self.assertEqual((route["origin_tz"], route["destination_tz"]), ("Asia/Dubai", "Asia/Dubai"))

    def test_missing_forecast_falls_back_to_region_time_zone(self):
        res = run([straight_route(50, 80)], lambda cells, max_age_s=None: {}, interval=25)
        route = res["routes"][0]
        self.assertEqual(route["checkpoints"][0]["tz"], "Asia/Karachi")
        self.assertEqual(route["summary"]["unknown_km"], 50)
        self.assertIsNone(route["summary"]["avg_risk"])


class ScoringTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_km_by_level_sum_to_route_length(self):
        res = run([straight_route(100, 80)], forecast(windy_from_lon=70.5))
        summary = res["routes"][0]["summary"]
        self.assertAlmostEqual(sum(summary["km_by_level"].values()), 100, places=0)
        self.assertGreater(summary["km_by_level"]["severe"], 0)
        self.assertGreater(summary["hazard_km"]["wind"], 0)

    def test_fog_is_scored_and_named(self):
        res = run([straight_route(100, 80)], forecast(visibility_m=150.0))
        cp = res["routes"][0]["checkpoints"][3]
        self.assertEqual(cp["risk"]["key"], "severe")
        self.assertEqual(cp["risk"]["drivers"], ["visibility"])
        self.assertEqual(cp["weather"]["visibility_m"], 150.0)

    def test_light_vehicle_turns_severe_wind_into_no_travel(self):
        res = run([straight_route(100, 80)], forecast(windy_from_lon=70.5, wind=75.0), gross_t=8)
        self.assertGreater(res["routes"][0]["summary"]["km_by_level"]["no_travel"], 0)
        self.assertEqual(res["recommendation"]["status"], "no_safe_route")

    def test_recommends_calm_route_over_faster_windy_one(self):
        windy_fast = straight_route(100, 80, lat=30.0)
        calm_slow = straight_route(100, 60, lat=34.0)
        base = forecast(windy_from_lon=70.3)

        def by_lat(cells, max_age_s=None):
            data = base(cells)
            for (lat, _), h in data.items():
                if lat >= 33:
                    h.wind_kmh = [10.0] * len(h.wind_kmh)
                    h.gust_kmh = [15.0] * len(h.gust_kmh)
            return data

        res = run([windy_fast, calm_slow], by_lat)
        rec = res["recommendation"]
        self.assertEqual(rec["route_id"], "route-1")
        self.assertEqual(rec["why_not"]["route-0"]["reason"], "severe")

    def test_response_echoes_region_and_vehicle(self):
        res = run([straight_route(50, 80)], forecast(), interval=25, profile=regions.UAE)
        self.assertEqual(res["request"]["region"], "ae")
        self.assertEqual(res["request"]["vehicle"], {"gross_weight_t": 40.0, "hazmat": False})
        self.assertEqual(res["region"]["code"], "ae")
        self.assertIn("rest", res["region"])


class DepartureTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_later_departure_avoids_a_passing_storm(self):
        # 80 km/h wind (Severe) from departure until +8 h, calm afterwards.
        storm = [80.0 if 6 <= i < 14 else 10.0 for i in range(200)]
        res = run(
            [straight_route(100, 80)],
            lambda cells, max_age_s=None: {c: hourly(FORECAST_START, wind_kmh=storm, gust_kmh=storm) for c in cells},
            interval=25,
        )
        options = {o["offset_hours"]: o for o in res["departure_options"]}
        self.assertEqual(sorted(options), [0, 3, 6, 12, 24])
        self.assertEqual(options[0]["max_level"], 3)
        self.assertEqual(options[12]["max_level"], 0)
        self.assertTrue(options[12]["safe"])

        best = res["best_departure"]
        self.assertEqual(best["offset_hours"], 8, "earliest hour after the storm")
        self.assertEqual(best["max_level"], 0)
        self.assertTrue(best["improves_on_now"])

    def test_best_departure_is_now_when_weather_is_calm(self):
        res = run([straight_route(100, 80)], forecast(), interval=25)
        self.assertEqual(res["best_departure"]["offset_hours"], 0)
        self.assertFalse(res["best_departure"]["improves_on_now"])

    def test_no_best_departure_without_forecasts(self):
        res = run([straight_route(100, 80)], lambda cells, max_age_s=None: {}, interval=25)
        self.assertIsNone(res["best_departure"])
        self.assertFalse(res["departure_options"][0]["complete"])
