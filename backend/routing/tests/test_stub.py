"""The load-test stand-ins: shaped like the real providers, and kept out of production."""

from django.test import SimpleTestCase, override_settings

from routing.checks import provider_settings
from routing.providers.base import cell_of
from routing.providers.stub import StubRouter, StubWeather


@override_settings(STUB_LATENCY_MS=0)
class Stub(SimpleTestCase):
    def test_routes_reach_the_destination_and_differ(self):
        a, b = (67.0, 24.86), (74.35, 31.55)
        routes = StubRouter().route([a, b], alternatives=3)
        self.assertEqual(len(routes), 3)
        for r in routes:
            self.assertEqual((r.coords[0], r.coords[-1]), (a, b))
            self.assertEqual(len(r.seg_distance_m), len(r.coords) - 1)
            self.assertAlmostEqual(r.distance_m, sum(r.seg_distance_m))
        self.assertLess(routes[0].distance_m, routes[2].distance_m)

    def test_weather_covers_a_week_for_every_cell(self):
        cells = [cell_of(24.86, 67.0), cell_of(31.55, 74.35)]
        out = StubWeather().get_hourly(cells)
        self.assertEqual(set(out), set(cells))
        self.assertGreaterEqual(len(out[cells[0]].wind_kmh), 7 * 24)

    def test_refused_outside_development(self):
        with override_settings(DEBUG=False, APP_ENV="production", ROUTING_PROVIDERS=["stub"]):
            self.assertIn("routing.E005", {p.id for p in provider_settings(None)})
        with override_settings(DEBUG=False, APP_ENV="loadtest", WEATHER_PROVIDER="stub"):
            self.assertNotIn("routing.E005", {p.id for p in provider_settings(None)})
