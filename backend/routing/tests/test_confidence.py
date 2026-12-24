"""Forecast confidence: two models and the lead time, per checkpoint and per route."""

from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from routing import confidence, planner, regions
from routing.providers.base import VehicleProfile
from routing.risk import Risk
from routing.tests.factories import straight_route
from routing.tests.test_planner import DEPART, forecast


class Rules(SimpleTestCase):
    def test_checkpoint(self):
        self.assertEqual(confidence.at_checkpoint(Risk.LOW, Risk.LOW, 10), "high")
        self.assertEqual(confidence.at_checkpoint(Risk.LOW, Risk.MODERATE, 10), "medium")
        self.assertEqual(confidence.at_checkpoint(Risk.LOW, Risk.HIGH, 10), "low")
        self.assertEqual(confidence.at_checkpoint(Risk.LOW, Risk.LOW, 80), "medium")  # 3+ days out
        self.assertEqual(confidence.at_checkpoint(Risk.LOW, Risk.LOW, 130), "low")  # 5+ days out
        self.assertIsNone(confidence.at_checkpoint(Risk.LOW, None, 10))

    def test_route(self):
        self.assertEqual(confidence.for_route({"high": 90, "medium": 10, "low": 0}), "high")
        self.assertEqual(confidence.for_route({"high": 70, "medium": 20, "low": 10}), "medium")
        self.assertEqual(confidence.for_route({"high": 70, "medium": 5, "low": 25}), "low")
        self.assertIsNone(confidence.for_route({"high": 0, "medium": 0, "low": 0}))


def run(second_wind: float | None):
    def with_second(cells, max_age_s=None):
        out = forecast()(cells)
        if second_wind is not None:
            for h in out.values():
                h.second = forecast(windy_from_lon=-180, wind=second_wind)([(0, 0)])[(0, 0)]
        return out

    req = planner.TripRequest(
        origin=(70.0, 30.0),
        destination=(71.0, 30.0),
        departure=DEPART,
        vehicle=VehicleProfile(gross_weight_t=25),
        interval_km=25,
        profile=regions.PAKISTAN,
    )
    with (
        mock.patch.object(planner.route_service, "fetch_routes", return_value=[straight_route(100, 80, lat=30.0)]),
        mock.patch.object(planner.weather, "get_hourly", side_effect=with_second),
    ):
        return planner.plan(req)["routes"][0]


class Planning(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_models_agree(self):
        route = run(second_wind=5.0)
        self.assertEqual(route["summary"]["confidence"], "high")
        self.assertEqual({c["confidence"] for c in route["checkpoints"]}, {"high"})

    def test_models_disagree(self):
        route = run(second_wind=95.0)  # the second model sees a gale
        self.assertEqual(route["summary"]["confidence"], "low")
        self.assertEqual(route["summary"]["max_level"], 0, "the main forecast still decides the risk")

    def test_no_second_model(self):
        route = run(second_wind=None)
        self.assertIsNone(route["summary"]["confidence"])
        self.assertEqual({c["confidence"] for c in route["checkpoints"]}, {None})
