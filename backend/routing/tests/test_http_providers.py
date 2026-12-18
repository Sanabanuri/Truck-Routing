"""HTTP providers (OSRM, Open-Meteo, Photon) and the heatmap, with the network mocked.

These pin down how each provider turns a response, or a failure, into the
engine's types and errors, so a provider swap or API change shows up here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest import mock

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing import heatmap
from routing.providers import ProviderError, open_meteo, osrm, photon
from routing.providers.base import Hourly


def _resp(status: int = 200, payload=None, json_error: bool = False):
    r = mock.Mock(status_code=status)
    if json_error:
        r.json.side_effect = ValueError("not json")
    else:
        r.json.return_value = payload
    r.raise_for_status.side_effect = requests.HTTPError(str(status)) if status >= 400 else None
    return r


def _osrm_route(coords, distance=3000.0, duration=150.0, refs=(("M-2", 2500.0),)):
    n = len(coords) - 1
    return {
        "distance": distance,
        "duration": duration,
        "geometry": {"coordinates": [list(c) for c in coords]},
        "legs": [
            {
                "summary": "Motorway M-2, GT Road",
                "annotation": {"distance": [distance / n] * n, "duration": [duration / n] * n},
                "steps": [{"ref": ref, "distance": d} for ref, d in refs],
            }
        ],
    }


LINE = [(74.30, 31.50), (74.20, 31.70), (74.00, 32.00)]


class OsrmProviderTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def _route(self, payload, points=None, alternatives=3):
        with mock.patch.object(osrm.requests, "get", return_value=_resp(200, payload)) as get:
            routes = osrm.OsrmRouter().route(points or [LINE[0], LINE[-1]], alternatives)
        return routes, get

    def test_parses_route_and_main_roads(self):
        routes, get = self._route({"code": "Ok", "routes": [_osrm_route(LINE)]})
        (r,) = routes
        self.assertEqual(r.provider, "osrm")
        self.assertEqual(r.coords, LINE)
        self.assertEqual(len(r.seg_distance_m), 2)
        self.assertAlmostEqual(sum(r.seg_duration_s), 150.0)
        self.assertEqual(r.roads, ["M-2"])
        self.assertEqual(get.call_args.kwargs["params"]["alternatives"], "3")

    def test_falls_back_to_leg_summary_without_highway_refs(self):
        routes, _ = self._route({"code": "Ok", "routes": [_osrm_route(LINE, refs=())]})
        self.assertEqual(routes[0].roads, ["Motorway M-2", "GT Road"])

    def test_multipoint_request_disables_alternatives(self):
        _, get = self._route({"code": "Ok", "routes": [_osrm_route(LINE)]}, points=LINE)
        self.assertEqual(get.call_args.kwargs["params"]["alternatives"], "false")

    def test_mismatched_annotations_are_respread_by_length(self):
        route = _osrm_route(LINE)
        route["legs"][0]["annotation"] = {"distance": [3000.0], "duration": [150.0]}  # 1 value for 2 segments
        routes, _ = self._route({"code": "Ok", "routes": [route]})
        r = routes[0]
        self.assertEqual(len(r.seg_distance_m), len(r.coords) - 1)
        self.assertAlmostEqual(sum(r.seg_distance_m), 3000.0)
        self.assertAlmostEqual(sum(r.seg_duration_s), 150.0)

    def test_errors_map_to_provider_errors(self):
        cases = [
            (_resp(429, {}), 503),
            (_resp(200, json_error=True), 502),
            (_resp(200, {"code": "NoRoute"}), 422),
            (_resp(200, {"code": "InvalidQuery", "message": "bad"}), 502),
        ]
        for response, status in cases:
            with self.subTest(status=status), mock.patch.object(osrm.requests, "get", return_value=response):
                with self.assertRaises(ProviderError) as ctx:
                    osrm.OsrmRouter().route([LINE[0], LINE[-1]], 1)
                self.assertEqual(ctx.exception.status, status)

    def test_network_failure(self):
        with mock.patch.object(osrm.requests, "get", side_effect=requests.ConnectionError()):
            with self.assertRaises(ProviderError) as ctx:
                osrm.OsrmRouter().route([LINE[0], LINE[-1]], 1)
        self.assertEqual(ctx.exception.status, 502)

    @override_settings(OSRM_BASE_URL="")
    def test_not_configured_without_url(self):
        self.assertFalse(osrm.OsrmRouter().is_configured())


def _forecast(hours=3, wind=10.0):
    return {
        "hourly": {
            "time": [f"2026-12-18T{h:02d}:00" for h in range(hours)],
            "wind_speed_10m": [wind] * hours,
            "wind_gusts_10m": [wind + 5] * hours,
            "rain": [0.0] * hours,
            "snowfall": [0.0] * hours,
            "weather_code": [3] * hours,
        }
    }


class OpenMeteoProviderTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_batches_cells_and_caches_results(self):
        cells = [(31.5, 74.3), (31.6, 74.3)]
        with mock.patch.object(
            open_meteo.requests, "get", return_value=_resp(200, [_forecast(), _forecast(wind=20)])
        ) as get:
            first = open_meteo.OpenMeteoWeather().get_hourly(cells + [cells[0]])  # duplicates are fetched once
            second = open_meteo.OpenMeteoWeather().get_hourly(cells)
        self.assertEqual(get.call_count, 1, "second call should be served from cache")
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["latitude"], "31.50,31.60")
        self.assertEqual(params["wind_speed_unit"], "mph")
        self.assertNotIn("apikey", params)
        self.assertEqual(first[cells[1]].wind_mph, [20.0] * 3)
        self.assertEqual(first[cells[0]].start, datetime(2026, 12, 18, tzinfo=UTC))
        self.assertEqual(second.keys(), first.keys())

    def test_single_location_object_response(self):
        with mock.patch.object(open_meteo.requests, "get", return_value=_resp(200, _forecast())):
            out = open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
        self.assertIsInstance(out[(31.5, 74.3)], Hourly)

    @override_settings(OPEN_METEO_API_KEY="k-123")
    def test_sends_api_key_when_configured(self):
        with mock.patch.object(open_meteo.requests, "get", return_value=_resp(200, _forecast())) as get:
            open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
        self.assertEqual(get.call_args.kwargs["params"]["apikey"], "k-123")

    def test_errors_map_to_provider_errors(self):
        for response, status in [(_resp(429), 503), (_resp(500), 502)]:
            cache.clear()
            with self.subTest(status=status), mock.patch.object(open_meteo.requests, "get", return_value=response):
                with self.assertRaises(ProviderError) as ctx:
                    open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
                self.assertEqual(ctx.exception.status, status)
        with mock.patch.object(open_meteo.requests, "get", side_effect=requests.Timeout()):
            with self.assertRaises(ProviderError):
                open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])


def _feature(lon, lat, **props):
    return {"geometry": {"coordinates": [lon, lat]}, "properties": props}


class PhotonProviderTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_labels_dedupes_and_caches(self):
        payload = {
            "features": [
                _feature(74.35, 31.52, name="Lahore", state="Punjab", countrycode="PK"),
                _feature(74.35, 31.52, name="Lahore", state="Punjab", countrycode="PK"),  # duplicate
                _feature(74.30, 31.50, street="Mall Road", housenumber="12", city="Lahore", countrycode="PK"),
                _feature(0, 0),  # no name: skipped
            ]
        }
        with mock.patch.object(photon.requests, "get", return_value=_resp(200, payload)) as get:
            results = photon.PhotonGeocoder().search("  Lahore ")
            again = photon.PhotonGeocoder().search("lahore")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["params"]["q"], "Lahore")
        self.assertEqual(
            results,
            [
                {"name": "Lahore", "region": "Punjab, PK", "lat": 31.52, "lon": 74.35},
                {"name": "12 Mall Road", "region": "Lahore, PK", "lat": 31.50, "lon": 74.30},
            ],
        )
        self.assertEqual(again, results)

    def test_failure_is_a_provider_error(self):
        with mock.patch.object(photon.requests, "get", return_value=_resp(503, {})):
            with self.assertRaises(ProviderError):
                photon.PhotonGeocoder().search("Karachi")


class HeatmapTests(SimpleTestCase):
    def test_grid_values_cover_every_hour(self):
        start = datetime(2026, 12, 18, 6, tzinfo=UTC)

        def fake_hourly(cells):
            n = heatmap.HOURS + 1
            return {
                c: Hourly(
                    start=start,
                    wind_mph=[50.0] * n,
                    gust_mph=[60.0] * n,
                    rain_in=[0.0] * n,
                    snow_in=[0.0] * n,
                    code=[0] * n,
                )
                for c in cells
            }

        with mock.patch.object(heatmap.weather, "get_hourly", side_effect=fake_hourly) as get:
            out = heatmap.build([LINE], start, 38000)

        cells = get.call_args.args[0]
        self.assertLessEqual(len(cells), heatmap.MAX_POINTS)
        self.assertEqual(out["start"], "2026-12-18T06:00:00Z")
        self.assertEqual(out["hours"], 48)
        self.assertEqual(len(out["points"]), len(cells))
        for p in out["points"]:
            self.assertEqual(len(p["v"]), 49)
            self.assertTrue(all(v > 0 for v in p["v"]), "50 mph wind should register on every hour")

    def test_hours_beyond_the_forecast_are_marked_missing(self):
        start = datetime(2026, 12, 18, 6, tzinfo=UTC)

        def short_hourly(cells):
            return {
                c: Hourly(
                    start=start,
                    wind_mph=[5.0] * 10,
                    gust_mph=[5.0] * 10,
                    rain_in=[0.0] * 10,
                    snow_in=[0.0] * 10,
                    code=[0] * 10,
                )
                for c in cells
            }

        with mock.patch.object(heatmap.weather, "get_hourly", side_effect=short_hourly):
            out = heatmap.build([LINE], start, 38000)
        self.assertEqual(out["points"][0]["v"][10:], [-1] * 39)
