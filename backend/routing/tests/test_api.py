from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from routing import regions, views
from routing.providers import ProviderError
from routing.providers.base import VehicleProfile


def body(**over):
    data = {
        "origin": {"lat": 24.86, "lon": 67.0, "label": "Karachi"},
        "destination": {"lat": 31.55, "lon": 74.35, "label": "Lahore"},
        "departure": (timezone.now() + timedelta(hours=2)).isoformat(),
        "vehicle": {"gross_weight_t": 40, "height_m": 4.2, "axle_count": 5},
        "interval_km": 25,
    }
    data.update(over)
    return data


class PlanApi(TestCase):
    def setUp(self):
        cache.clear()

    def post(self, data):
        return self.client.post("/api/plan", data, content_type="application/json")

    def planned(self, data):
        with mock.patch("routing.planner.plan", return_value={"ok": True}) as plan:
            r = self.post(data)
        self.assertEqual(r.status_code, 200, r.content)
        return plan.call_args.args[0]

    def test_builds_the_trip_request(self):
        req = self.planned(body())
        self.assertEqual(req.origin, (67.0, 24.86))
        self.assertEqual(req.vehicle, VehicleProfile(gross_weight_t=40, height_m=4.2, axle_count=5))
        self.assertEqual(req.interval_km, 25)
        self.assertTrue(req.rest_stops)

    def test_region_is_detected_from_the_origin(self):
        self.assertIs(self.planned(body()).profile, regions.PAKISTAN)

    def test_explicit_region_wins(self):
        self.assertIs(self.planned(body(region="ae")).profile, regions.UAE)

    def test_rejects_unknown_region(self):
        self.assertEqual(self.post(body(region="xx")).status_code, 400)

    def test_rejects_unknown_interval(self):
        self.assertEqual(self.post(body(interval_km=15)).status_code, 400)

    def test_rejects_bad_vehicles(self):
        for vehicle in [{}, {"gross_weight_t": 0}, {"gross_weight_t": 500}, {"gross_weight_t": 40, "height_m": 9}]:
            with self.subTest(vehicle=vehicle):
                r = self.post(body(vehicle=vehicle))
                self.assertEqual(r.status_code, 400)
                self.assertIn("vehicle", r.json())

    def test_rejects_past_and_far_departures(self):
        for delta in (timedelta(days=-1), timedelta(days=6)):
            with self.subTest(delta=delta):
                r = self.post(body(departure=(timezone.now() + delta).isoformat()))
                self.assertEqual(r.status_code, 400)
                self.assertIn("departure", r.json())

    def test_rejects_naive_departure(self):
        naive = (timezone.now() + timedelta(hours=2)).replace(tzinfo=None).isoformat()
        self.assertEqual(self.post(body(departure=naive)).status_code, 400)

    def test_rejects_same_origin_and_destination(self):
        self.assertEqual(self.post(body(destination={"lat": 24.86, "lon": 67.0})).status_code, 400)

    def test_rejects_oversized_labels(self):
        self.assertEqual(self.post(body(origin={"lat": 24.86, "lon": 67.0, "label": "x" * 201})).status_code, 400)

    def test_provider_failure_is_a_clear_error(self):
        with mock.patch("routing.planner.plan", side_effect=ProviderError("Routing down", 503)):
            r = self.post(body())
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"], "Routing down")


class HeatmapApi(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def post(self, **over):
        data = {
            "corridors": [[[67.0, 24.86], [74.35, 31.55]]],
            "departure": (timezone.now() + timedelta(hours=1)).isoformat(),
            "gross_weight_t": 40,
        }
        data.update(over)
        return self.client.post("/api/heatmap", data, content_type="application/json")

    def test_region_detected_from_corridor_start(self):
        with mock.patch("routing.heatmap.build", return_value={}) as build:
            self.assertEqual(self.post().status_code, 200)
        self.assertIs(build.call_args.args[3], regions.PAKISTAN)

    def test_rejects_out_of_range_coordinates(self):
        self.assertEqual(self.post(corridors=[[[67.0, 24.86], [200.0, 31.55]]]).status_code, 400)
        self.assertEqual(self.post(corridors=[[[67.0, 24.86], [74.0, 95.0]]]).status_code, 400)

    def test_rejects_too_many_corridors(self):
        line = [[67.0, 24.86], [74.35, 31.55]]
        self.assertEqual(self.post(corridors=[line] * 6).status_code, 400)


class RegionsApi(SimpleTestCase):
    def test_lists_profiles(self):
        data = self.client.get("/api/regions").json()
        self.assertEqual(data["default"], "intl")
        self.assertEqual({p["code"] for p in data["profiles"]}, {"pk", "ae", "sa", "intl"})
        self.assertNotIn("detected", data)

    def test_detects_a_location(self):
        self.assertEqual(self.client.get("/api/regions?lat=25.2&lon=55.27").json()["detected"], "ae")

    def test_rejects_bad_location(self):
        self.assertEqual(self.client.get("/api/regions?lat=abc&lon=55").status_code, 400)
        self.assertEqual(self.client.get("/api/regions?lat=25").status_code, 400)


class ThrottleTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_geocode_is_throttled_and_forwarded_for_is_not_trusted(self):
        rates = {**views.GeocodeThrottle.THROTTLE_RATES, "geocode": "2/min"}
        with (
            mock.patch.object(views.GeocodeThrottle, "THROTTLE_RATES", rates),
            mock.patch("routing.providers.geocode.search", return_value=[]),
        ):
            codes = [
                self.client.get("/api/geocode?q=Lahore", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}").status_code
                for i in range(3)
            ]
        self.assertEqual(codes, [200, 200, 429], "a forged X-Forwarded-For must not reset the limit")
