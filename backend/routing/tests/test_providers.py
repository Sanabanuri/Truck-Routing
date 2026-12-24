"""Provider layer: Valhalla parsing, the routing chain, the registry and startup checks (no network)."""

from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.core.checks import run_checks
from django.test import SimpleTestCase, override_settings

from routing.providers import ProviderError, routes, valhalla
from routing.providers.base import RawRoute, RoutingProvider, VehicleProfile
from routing.providers.registry import routing_providers


def encode_polyline(coords: list[tuple[float, float]], precision: int = 6) -> str:
    """(lon, lat) pairs -> encoded polyline, the inverse of valhalla.decode_polyline."""
    factor = 10**precision
    out = []
    prev_lat = prev_lon = 0
    for lon, lat in coords:
        ilat, ilon = round(lat * factor), round(lon * factor)
        for delta in (ilat - prev_lat, ilon - prev_lon):
            v = ~(delta << 1) if delta < 0 else delta << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def valhalla_trip(shape, maneuvers, length_km, time_s):
    return {
        "legs": [{"shape": encode_polyline(shape), "maneuvers": maneuvers}],
        "summary": {"length": length_km, "time": time_s},
    }


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class ValhallaParsing(SimpleTestCase):
    SHAPE = [(67.0, 24.8), (67.1, 24.8), (67.2, 24.8), (67.3, 24.8)]

    def test_polyline_round_trip(self):
        self.assertEqual(valhalla.decode_polyline(encode_polyline(self.SHAPE)), self.SHAPE)

    def test_maneuver_time_and_length_spread_over_segments(self):
        trip = valhalla_trip(
            self.SHAPE,
            [
                {"begin_shape_index": 0, "end_shape_index": 2, "length": 20.0, "time": 1200, "street_names": ["N-5"]},
                {"begin_shape_index": 2, "end_shape_index": 3, "length": 10.0, "time": 300, "street_names": ["M-9"]},
                {"begin_shape_index": 3, "end_shape_index": 3, "length": 0.0, "time": 0},
            ],
            length_km=30.0,
            time_s=1500,
        )
        r = valhalla.parse_trip(trip)
        self.assertEqual(len(r.coords) - 1, len(r.seg_distance_m))
        self.assertEqual(len(r.seg_distance_m), len(r.seg_duration_s))
        # Equal-length segments share the first maneuver equally.
        self.assertAlmostEqual(r.seg_distance_m[0], 10_000, places=3)
        self.assertAlmostEqual(r.seg_duration_s[1], 600, places=3)
        self.assertAlmostEqual(sum(r.seg_distance_m), 30_000, places=3)
        self.assertAlmostEqual(sum(r.seg_duration_s), 1500, places=3)
        self.assertEqual(r.distance_m, 30_000)
        self.assertEqual(r.roads, ["N-5", "M-9"])
        self.assertEqual(r.provider, "valhalla")

    def test_multi_leg_trip_shares_the_boundary_point(self):
        leg = {"begin_shape_index": 0, "end_shape_index": 1, "length": 10.0, "time": 600}
        trip = {
            "legs": [
                {"shape": encode_polyline(self.SHAPE[:2]), "maneuvers": [leg]},
                {"shape": encode_polyline(self.SHAPE[1:3]), "maneuvers": [leg]},
            ],
            "summary": {"length": 20.0, "time": 1200},
        }
        r = valhalla.parse_trip(trip)
        self.assertEqual(r.coords, self.SHAPE[:3])
        self.assertEqual(len(r.seg_distance_m), 2)

    def test_alternates_become_extra_routes(self):
        trip = valhalla_trip(self.SHAPE[:2], [], 10.0, 600)
        routes_ = valhalla.parse_response({"trip": trip, "alternates": [{"trip": trip}]})
        self.assertEqual(len(routes_), 2)

    def test_request_carries_truck_limits_and_alternates(self):
        vehicle = VehicleProfile(gross_weight_t=40, height_m=4.2, hazmat=True)
        body = valhalla.build_request([(67.0, 24.8), (74.3, 31.5)], 3, vehicle, "truck")
        self.assertEqual(body["costing"], "truck")
        self.assertEqual(body["alternates"], 2)
        self.assertEqual(body["costing_options"]["truck"], {"weight": 40, "height": 4.2, "hazmat": True})
        self.assertEqual(body["locations"][0], {"lat": 24.8, "lon": 67.0, "type": "break"})

    def test_via_point_passes_through_without_alternates(self):
        body = valhalla.build_request([(67.0, 24.8), (70.0, 28.0), (74.3, 31.5)], 1, None, "truck")
        self.assertEqual(body["locations"][1]["type"], "through")
        self.assertNotIn("alternates", body)
        self.assertNotIn("costing_options", body)

    @override_settings(VALHALLA_URL="http://valhalla:8002")
    def test_no_path_error_is_a_422(self):
        resp = FakeResponse(400, {"error_code": 442, "error": "No path could be found for input"})
        with mock.patch("routing.providers.valhalla.http.post", return_value=resp):
            with self.assertRaises(ProviderError) as ctx:
                valhalla.ValhallaRouter().route([(67.0, 24.8), (74.3, 31.5)], 3)
        self.assertEqual(ctx.exception.status, 422)

    @override_settings(VALHALLA_URL="http://valhalla:8002")
    def test_server_error_is_a_502(self):
        with mock.patch("routing.providers.valhalla.http.post", return_value=FakeResponse(500, None)):
            with self.assertRaises(ProviderError) as ctx:
                valhalla.ValhallaRouter().route([(67.0, 24.8), (74.3, 31.5)], 3)
        self.assertEqual(ctx.exception.status, 502)


METERS_PER_MILE = 1609.344


def line(lon0: float, lat: float, miles: int, mph: float) -> RawRoute:
    step = 1 / 60.0
    coords = [(lon0 + i * step, lat) for i in range(miles + 1)]
    return RawRoute(
        coords=coords,
        seg_distance_m=[METERS_PER_MILE] * miles,
        seg_duration_s=[3600 / mph] * miles,
        distance_m=METERS_PER_MILE * miles,
        duration_s=3600 / mph * miles,
    )


class StubRouter(RoutingProvider):
    def __init__(self, name, result=None, error=None, via_result=None):
        self.name = name
        self.result = result or []
        self.error = error
        self.via_result = via_result
        self.calls = 0
        self.timeouts = []

    def route(self, points, alternatives, vehicle=None, timeout=None):
        self.timeouts.append(timeout)
        self.calls += 1
        if self.error:
            raise self.error
        if len(points) > 2:
            if self.via_result is None:
                raise ProviderError("no road near via point", 422)
            return [self.via_result]
        return list(self.result)


class RoutingChain(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_falls_back_to_the_next_provider(self):
        down = StubRouter("valhalla", error=ProviderError("down", 502))
        up = StubRouter("osrm", result=[line(67, 25, 100, 50)])
        found = routes.fetch_routes((67, 25), (70, 25), providers=[down, up])
        self.assertEqual(found[0].provider, "osrm")

    def test_raises_the_last_error_when_every_provider_fails(self):
        a = StubRouter("valhalla", error=ProviderError("down", 502))
        b = StubRouter("osrm", error=ProviderError("No drivable route", 422))
        with self.assertRaises(ProviderError) as ctx:
            routes.fetch_routes((67, 25), (70, 25), providers=[a, b])
        self.assertEqual(ctx.exception.status, 422)

    def test_no_providers_is_a_503(self):
        with self.assertRaises(ProviderError) as ctx:
            routes.fetch_routes((67, 25), (70, 25), providers=[])
        self.assertEqual(ctx.exception.status, 503)

    def test_via_point_route_is_added_and_marked_synthetic(self):
        main = line(67, 25, 100, 50)
        detour = line(67, 25.5, 110, 50)  # parallel road, no shared geometry
        router = StubRouter("osrm", result=[main], via_result=detour)
        found = routes.fetch_routes((67, 25), (70, 25), providers=[router])
        # Every via point returns the same detour; it is kept once, then rejected as a duplicate road.
        self.assertEqual(len(found), 2)
        self.assertTrue(found[1].synthetic)
        self.assertFalse(found[0].synthetic)

    def test_via_points_stop_at_the_time_budget(self):
        main = line(67, 25, 100, 50)
        router = StubRouter("osrm", result=[main])  # every via point fails
        clock = iter([0.0, 0.0, 5.0, 11.0, 50.0, 60.0])
        with mock.patch.object(routes.time, "monotonic", side_effect=lambda: next(clock)):
            found = routes.fetch_routes((67, 25), (70, 25), providers=[router])
        self.assertEqual(len(found), 1)
        # Deadline at 12 s: tries at t=0, 5 and 11 s would leave < 2 s, so only two via calls run,
        # each capped to the time left.
        self.assertEqual(router.timeouts[1:], [12.0, 7.0])

    def test_absurd_detours_are_rejected(self):
        main = line(67, 25, 100, 50)
        detour = line(67, 25.5, 300, 50)  # 3x the time
        router = StubRouter("osrm", result=[main], via_result=detour)
        found = routes.fetch_routes((67, 25), (70, 25), providers=[router])
        self.assertEqual(len(found), 1)

    def test_results_are_cached_per_provider_and_vehicle(self):
        router = StubRouter("osrm", result=[line(67, 25, 100, 50), line(67, 26, 100, 50), line(67, 27, 100, 50)])
        routes.fetch_routes((67, 25), (70, 25), providers=[router])
        routes.fetch_routes((67, 25), (70, 25), providers=[router])
        self.assertEqual(router.calls, 1)
        routes.fetch_routes((67, 25), (70, 25), VehicleProfile(gross_weight_t=40), providers=[router])
        self.assertEqual(router.calls, 2)


class Registry(SimpleTestCase):
    @override_settings(ROUTING_PROVIDERS=["valhalla", "osrm"], VALHALLA_URL="")
    def test_unconfigured_providers_are_skipped(self):
        self.assertEqual([p.name for p in routing_providers()], ["osrm"])

    @override_settings(ROUTING_PROVIDERS=["valhalla", "osrm"], VALHALLA_URL="http://valhalla:8002")
    def test_valhalla_first_when_configured(self):
        self.assertEqual([p.name for p in routing_providers()], ["valhalla", "osrm"])

    @override_settings(ROUTING_PROVIDERS=["valhala"])
    def test_typo_in_provider_name_fails_the_system_check(self):
        ids = {m.id for m in run_checks()}
        self.assertIn("routing.E001", ids)

    @override_settings(WEATHER_PROVIDER="met-norway")
    def test_unknown_weather_provider_fails_the_system_check(self):
        self.assertIn("routing.E003", {m.id for m in run_checks()})

    @override_settings(APP_ENV="production", OPEN_METEO_API_KEY="")
    def test_production_warns_about_open_meteo_free_tier(self):
        self.assertIn("routing.W001", {m.id for m in run_checks()})
