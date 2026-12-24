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

from routing import heatmap, regions
from routing.providers import ProviderError, open_meteo, osrm, photon
from routing.providers.base import Hourly
from routing.tests.factories import hourly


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
        with mock.patch.object(osrm.http, "get", return_value=_resp(200, payload)) as get:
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
            with self.subTest(status=status), mock.patch.object(osrm.http, "get", return_value=response):
                with self.assertRaises(ProviderError) as ctx:
                    osrm.OsrmRouter().route([LINE[0], LINE[-1]], 1)
                self.assertEqual(ctx.exception.status, status)

    def test_network_failure(self):
        with mock.patch.object(osrm.http, "get", side_effect=requests.ConnectionError()):
            with self.assertRaises(ProviderError) as ctx:
                osrm.OsrmRouter().route([LINE[0], LINE[-1]], 1)
        self.assertEqual(ctx.exception.status, 502)

    @override_settings(OSRM_BASE_URL="")
    def test_not_configured_without_url(self):
        self.assertFalse(osrm.OsrmRouter().is_configured())


T0 = 1798070400  # 2026-12-24T00:00Z


def _forecast(hours=3, wind=10.0, tz="Asia/Karachi"):
    return {
        "timezone": tz,
        "hourly": {
            "time": [T0 + h * 3600 for h in range(hours)],
            "wind_speed_10m": [wind] * hours,
            "wind_gusts_10m": [wind + 5] * hours,
            "rain": [1.0] * hours,
            "showers": [0.5] * hours,
            "snowfall": [0.0] * hours,
            "temperature_2m": [12.0] * hours,
            "visibility": [None] * hours,
            "weather_code": [45] * hours,
        },
    }


def _dust(hours=3, value=80.0, offset_h=0):
    return {"hourly": {"time": [T0 + (h + offset_h) * 3600 for h in range(hours)], "dust": [value] * hours}}


def _route_get(weather, dust=None):
    """requests.get stand-in that answers the forecast and air-quality URLs."""

    def get(url, params=None, **kwargs):
        if "air-quality" in url:
            if isinstance(dust, Exception):
                raise dust
            return _resp(200, dust) if dust is not None else _resp(503, {})
        return weather

    return mock.Mock(side_effect=get)


@override_settings(OPEN_METEO_SECOND_MODEL="")  # one model: the plain variable names
class OpenMeteoProviderTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_batches_cells_and_caches_results(self):
        cells = [(31.5, 74.3), (31.6, 74.3)]
        get = _route_get(_resp(200, [_forecast(), _forecast(wind=20)]), [_dust(), _dust(value=900)])
        with mock.patch.object(open_meteo.http, "get", get):
            first = open_meteo.OpenMeteoWeather().get_hourly(cells + [cells[0]])  # duplicates are fetched once
            second = open_meteo.OpenMeteoWeather().get_hourly(cells)
        self.assertEqual(get.call_count, 2, "one forecast + one dust request, then the cache")
        params = get.call_args_list[0].kwargs["params"]
        self.assertEqual(params["latitude"], "31.50,31.60")
        self.assertEqual(params["wind_speed_unit"], "kmh")
        self.assertEqual(params["precipitation_unit"], "mm")
        self.assertEqual(params["timeformat"], "unixtime")
        self.assertNotIn("apikey", params)
        h = first[cells[1]]
        self.assertEqual(h.wind_kmh, [20.0] * 3)
        self.assertEqual(h.rain_mm, [1.5] * 3, "rain and showers are both liquid precipitation")
        self.assertEqual(h.dust_ugm3, [900.0] * 3)
        self.assertEqual(h.tz, "Asia/Karachi")
        self.assertEqual(first[cells[0]].start, datetime(2026, 12, 24, tzinfo=UTC))
        self.assertEqual(second.keys(), first.keys())

    def test_reading_in_engine_units(self):
        get = _route_get(_resp(200, _forecast(hours=8)), _dust(hours=8, offset_h=1))
        with mock.patch.object(open_meteo.http, "get", get):
            h = open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])[(31.5, 74.3)]
        wx = h.at(datetime(2026, 12, 24, 7, tzinfo=UTC))
        self.assertEqual(wx["flood_mm_6h"], 9.0, "6 hours x 1.5 mm")
        self.assertIsNone(wx["visibility_m"], "missing visibility stays unknown")
        self.assertEqual(wx["temp_c"], 12.0)
        self.assertEqual(wx["dust_ugm3"], 80.0)
        self.assertIsNone(h.at(datetime(2026, 12, 24, 0, tzinfo=UTC))["dust_ugm3"], "dust starts an hour later")

    def test_dust_outage_only_loses_dust(self):
        for failure in (None, requests.Timeout()):
            cache.clear()
            with self.subTest(failure=failure):
                with mock.patch.object(open_meteo.http, "get", _route_get(_resp(200, _forecast()), failure)):
                    h = open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])[(31.5, 74.3)]
                self.assertIsNone(h.dust_ugm3)

    @override_settings(OPEN_METEO_AIR_URL="")
    def test_dust_can_be_disabled(self):
        get = _route_get(_resp(200, _forecast()), [_dust()])
        with mock.patch.object(open_meteo.http, "get", get):
            open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
        self.assertEqual(get.call_count, 1)

    def test_single_location_object_response(self):
        with mock.patch.object(open_meteo.http, "get", _route_get(_resp(200, _forecast()), _dust())):
            out = open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
        self.assertIsInstance(out[(31.5, 74.3)], Hourly)

    @override_settings(OPEN_METEO_API_KEY="k-123")
    def test_sends_api_key_when_configured(self):
        get = _route_get(_resp(200, _forecast()), _dust())
        with mock.patch.object(open_meteo.http, "get", get):
            open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
        for call in get.call_args_list:
            self.assertEqual(call.kwargs["params"]["apikey"], "k-123")

    def test_errors_map_to_provider_errors(self):
        malformed = _resp(200, [{"hourly": {"time": []}}])
        wrong_count = _resp(200, [_forecast(), _forecast()])
        cases = [(_resp(429), 503), (_resp(500), 502), (_resp(200, json_error=True), 502), (malformed, 502),
                 (wrong_count, 502)]  # fmt: skip
        for response, status in cases:
            cache.clear()
            with self.subTest(status=status), mock.patch.object(open_meteo.http, "get", _route_get(response)):
                with self.assertRaises(ProviderError) as ctx:
                    open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])
                self.assertEqual(ctx.exception.status, status)
        with mock.patch.object(open_meteo.http, "get", side_effect=requests.Timeout()):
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
                {"type": "Feature", "properties": {"name": "Broken"}},  # no geometry: skipped
            ]
        }
        with mock.patch.object(photon.http, "get", return_value=_resp(200, payload)) as get:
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
        cases = {
            "status": _resp(503, {}),
            "not json": _resp(200, json_error=True),
            "not an object": _resp(200, ["x"]),
        }
        for name, response in cases.items():
            cache.clear()
            with self.subTest(name), mock.patch.object(photon.http, "get", return_value=response):
                with self.assertRaises(ProviderError):
                    photon.PhotonGeocoder().search("Karachi")


class HeatmapTests(SimpleTestCase):
    def test_grid_values_cover_every_hour(self):
        start = datetime(2026, 12, 18, 6, tzinfo=UTC)

        def fake_hourly(cells):
            return {c: hourly(start, heatmap.HOURS + 1, wind_kmh=80.0, gust_kmh=95.0) for c in cells}

        with mock.patch.object(heatmap.weather, "get_hourly", side_effect=fake_hourly) as get:
            out = heatmap.build([LINE], start, 40.0, regions.PAKISTAN)

        cells = get.call_args.args[0]
        self.assertLessEqual(len(cells), heatmap.MAX_POINTS)
        self.assertEqual(out["start"], "2026-12-18T06:00:00Z")
        self.assertEqual(out["hours"], 48)
        self.assertEqual(out["region"], "pk")
        self.assertEqual(len(out["points"]), len(cells))
        for p in out["points"]:
            self.assertEqual(len(p["v"]), 49)
            self.assertTrue(all(v >= 3 for v in p["v"]), "80 km/h wind is Severe on every hour")

    def test_hours_beyond_the_forecast_are_marked_missing(self):
        start = datetime(2026, 12, 18, 6, tzinfo=UTC)

        with mock.patch.object(
            heatmap.weather, "get_hourly", side_effect=lambda cells: {c: hourly(start, 10) for c in cells}
        ):
            out = heatmap.build([LINE], start, 40.0, regions.PAKISTAN)
        self.assertEqual(out["points"][0]["v"][10:], [-1] * 39)


def _two_models(second_wind=40.0, covered=True):
    one = _forecast(wind=10.0)
    h = one["hourly"]
    both = {"time": h["time"]}
    for name, values in h.items():
        if name == "time":
            continue
        both[f"{name}_best_match"] = values
        alt = [second_wind] * len(values) if name == "wind_speed_10m" else values
        both[f"{name}_gfs_seamless"] = alt if covered else [None] * len(values)
    return {"timezone": one["timezone"], "hourly": both}


@override_settings(OPEN_METEO_SECOND_MODEL="gfs_seamless")
class OpenMeteoTwoModels(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_second_model_rides_along(self):
        get = _route_get(_resp(200, _two_models()), _dust(value=300))
        with mock.patch.object(open_meteo.http, "get", get):
            h = open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])[(31.5, 74.3)]
        self.assertEqual(get.call_args_list[0].kwargs["params"]["models"], "best_match,gfs_seamless")
        self.assertEqual(h.wind_kmh, [10.0] * 3)
        self.assertEqual(h.second.wind_kmh, [40.0] * 3)
        self.assertEqual(h.second.dust_ugm3, h.dust_ugm3)
        self.assertEqual(h.second.tz, "Asia/Karachi")

    def test_a_model_that_does_not_cover_the_place_is_dropped(self):
        get = _route_get(_resp(200, _two_models(covered=False)), _dust())
        with mock.patch.object(open_meteo.http, "get", get):
            h = open_meteo.OpenMeteoWeather().get_hourly([(31.5, 74.3)])[(31.5, 74.3)]
        self.assertIsNone(h.second)
