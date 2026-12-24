"""Stops along a route: parsing OSM answers, placing and thinning stops, and the endpoint."""

from __future__ import annotations

import json
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from routing import stops
from routing.providers import ProviderError, overpass
from routing.providers.base import Stop, StopsFound
from routing.providers.http import Reply

LINE = [(74.0 + i * 0.01, 31.0) for i in range(101)]  # ~95 km due east


class Parse(SimpleTestCase):
    def test_kinds_names_and_odd_elements(self):
        payload = {
            "elements": [
                {"type": "node", "lat": 31.0, "lon": 74.1, "tags": {"amenity": "fuel", "name": "PSO", "hgv": "yes"}},
                {
                    "type": "way",
                    "center": {"lat": 31.0, "lon": 74.2},
                    "tags": {"highway": "services", "name:en": "Bhera"},
                },
                {"type": "node", "lat": 31.0, "lon": 74.3, "tags": {"amenity": "weighbridge"}},
                {"type": "node", "lat": 31.0, "lon": 74.3, "tags": {"amenity": "weighbridge"}},  # duplicate
                {"type": "node", "lat": 31.0, "lon": 74.4, "tags": {"amenity": "cafe"}},  # not a stop
                {"type": "way", "tags": {"amenity": "fuel"}},  # no position
                {"type": "node", "lat": "x", "lon": 1, "tags": {"amenity": "fuel"}},
                {"type": "node", "lat": 99, "lon": 1, "tags": {"amenity": "fuel"}},
            ]
        }
        got = overpass.parse(payload)
        self.assertTrue(got.complete)
        self.assertEqual(
            [(s.kind, s.name, s.truck_ok) for s in got.stops],
            [("fuel", "PSO", True), ("rest_area", "Bhera", None), ("weighbridge", "", None)],
        )

    def test_server_error_is_not_an_answer(self):
        with self.assertRaises(ValueError):
            overpass.parse({"elements": [], "remark": 'runtime error: Query timed out in "query" at line 1'})

    def test_capped_answer_is_incomplete(self):
        el = {"lat": 31, "lon": 74.5, "tags": {"amenity": "fuel"}}
        self.assertFalse(overpass.parse({"elements": [el] * overpass.MAX_ELEMENTS}).complete)

    def test_query_is_bounded(self):
        q = overpass._query([(74.0, 31.0), (74.5, 31.2)], 1500)
        self.assertIn("(around:1500,31.00000,74.00000,31.20000,74.50000)", q)
        self.assertIn(f"out center {overpass.MAX_ELEMENTS};", q)
        self.assertTrue(q.startswith("[out:json][timeout:"))


@override_settings(STOPS_PROVIDER="overpass", OVERPASS_URL="https://overpass.example/api/interpreter")
class Provider(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_answer_is_cached(self):
        body = json.dumps({"elements": [{"lat": 31, "lon": 74.5, "tags": {"amenity": "fuel"}}]}).encode()
        with mock.patch("routing.providers.http.post", return_value=Reply(200, body)) as post:
            a = overpass.OverpassStops().near_line(LINE[:5], 1500)
            b = overpass.OverpassStops().near_line(LINE[:5], 1500)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(a, b)

    def test_error_remark_is_not_cached(self):
        body = json.dumps({"elements": [], "remark": "runtime error: out of memory"}).encode()
        with mock.patch("routing.providers.http.post", return_value=Reply(200, body)) as post:
            for _ in range(2):
                with self.assertRaises(ProviderError):
                    overpass.OverpassStops().near_line(LINE[:5], 1500)
        self.assertEqual(post.call_count, 2)

    def test_site_wide_budget(self):
        body = json.dumps({"elements": []}).encode()
        with mock.patch("routing.providers.http.post", return_value=Reply(200, body)) as post:
            for i in range(overpass.SITE_QUERIES_PER_MIN):
                overpass.OverpassStops().near_line([(74.0, 31.0), (74.1 + i * 0.01, 31.0)], 1500)
            with self.assertRaises(ProviderError) as ctx:
                overpass.OverpassStops().near_line([(75.0, 31.0), (75.5, 31.0)], 1500)
        self.assertEqual((post.call_count, ctx.exception.status), (overpass.SITE_QUERIES_PER_MIN, 503))

    def test_busy_server(self):
        with mock.patch("routing.providers.http.post", return_value=Reply(429, b"")):
            with self.assertRaises(ProviderError) as ctx:
                overpass.OverpassStops().near_line(LINE[:5], 1500)
        self.assertEqual(ctx.exception.status, 503)

    def test_refuses_long_lines(self):
        with self.assertRaises(ValueError):
            overpass.OverpassStops().near_line(LINE * 3, 1500)


class Placing(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def along(self, found):
        with mock.patch("routing.stops.stops_provider") as provider:
            provider.return_value.near_line.return_value = found if isinstance(found, StopsFound) else StopsFound(found)
            return stops.along(LINE)

    def test_km_thinning_and_gap(self):
        found = [
            Stop("fuel", "A", 31.0, 74.10),
            Stop("fuel", "B", 31.0, 74.12, truck_ok=True),  # within 5 km of A and serves trucks: replaces it
            Stop("fuel", "C", 31.0, 74.13),  # within 5 km: dropped
            Stop("rest_area", "R", 31.0, 74.50),
            Stop("weighbridge", "W", 31.001, 74.51),
            Stop("fuel", "Far", 31.2, 74.6),  # 22 km off the road
        ]
        out = self.along(found)
        self.assertEqual([s["name"] for s in out["stops"]], ["B", "R", "W"])
        self.assertAlmostEqual(out["stops"][0]["km"], 11.4, delta=0.3)
        self.assertEqual(out["counts"], {"fuel": 1, "rest_area": 1, "weighbridge": 1})
        # The gap counts every station found (C at ~12.4 km), not only the ones kept after thinning.
        self.assertAlmostEqual(out["longest_without_fuel_km"], out["route_km"] - 12.4, delta=0.3)
        self.assertTrue(out["complete"])

    def test_capped_answer_has_no_gap(self):
        out = self.along(StopsFound([Stop("fuel", "A", 31.0, 74.10)], complete=False))
        self.assertIsNone(out["longest_without_fuel_km"])
        self.assertFalse(out["complete"])

    def test_long_zigzag_is_cheap(self):
        import time

        zigzag = [[67.0 + i * 0.0004, 24.9 + (0.001 if i % 2 else 0.0)] for i in range(5000)]
        t0 = time.perf_counter()
        with mock.patch("routing.stops.stops_provider") as provider:
            provider.return_value.near_line.return_value = StopsFound([])
            stops.along(zigzag)
        self.assertLess(time.perf_counter() - t0, 2.0)

    def test_route_too_long(self):
        with self.assertRaises(ValueError):
            stops.along([[60.0, 25.0], [120.0, 25.0]])

    def test_no_fuel_at_all(self):
        out = self.along([])
        self.assertEqual(out["longest_without_fuel_km"], out["route_km"])


@override_settings(STOPS_PROVIDER="stub", STUB_LATENCY_MS=0)
class Endpoint(TestCase):
    def setUp(self):
        cache.clear()

    def test_stops(self):
        res = self.client.post("/api/stops", {"line": LINE}, content_type="application/json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertGreater(res.json()["counts"]["fuel"], 0)

    def test_bad_lines(self):
        for line in ([[74, 31]], [[200, 31], [74, 31]], "x", [[74, 31]] * 5001):
            res = self.client.post("/api/stops", {"line": line}, content_type="application/json")
            self.assertEqual(res.status_code, 400)

    def test_provider_down(self):
        with mock.patch("routing.stops.stops_provider", side_effect=ProviderError("down", 503)):
            res = self.client.post("/api/stops", {"line": LINE}, content_type="application/json")
        self.assertEqual(res.status_code, 503)
