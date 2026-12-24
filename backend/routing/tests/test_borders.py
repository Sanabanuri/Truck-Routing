"""Border crossings: the wait by arrival hour, and how it moves every time after the border."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time, timedelta
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from routing import borders, planner, regions
from routing.borders import Crossing
from routing.models import BorderCrossing
from routing.providers.base import VehicleProfile
from routing.tests.factories import straight_route
from routing.tests.test_planner import DEPART, forecast
from routing.tests.test_time_windows import DEG_PER_KM, LAT, PKT, pkt


def crossing(usual=60, busy=None, start=None, end=None, *, at_km=50.0, radius=3.0) -> Crossing:
    return Crossing(
        id="b1",
        name="Test crossing",
        lon=70.0 + at_km * DEG_PER_KM,
        lat=LAT,
        radius_km=radius,
        tz=PKT,
        usual_min=usual,
        busy_min=busy,
        busy_start=time.fromisoformat(start) if start else None,
        busy_end=time.fromisoformat(end) if end else None,
        note="Bring the GD",
    )


def run(*bs, rest_stops=False):
    req = planner.TripRequest(
        origin=(70.0, LAT),
        destination=(71.0, LAT),
        departure=DEPART,  # Monday 11:00 Karachi time
        vehicle=VehicleProfile(gross_weight_t=25),
        interval_km=25,
        profile=regions.PAKISTAN,
        rest_stops=rest_stops,
        borders=tuple(bs),
    )
    with (
        mock.patch.object(planner.route_service, "fetch_routes", return_value=[straight_route(100, 80, lat=LAT)]),
        mock.patch.object(planner.weather, "get_hourly", side_effect=forecast()),
    ):
        return planner.plan(req)["routes"][0]


class Wait(SimpleTestCase):
    def test_busy_hours(self):
        b = crossing(60, 240, "08:00", "18:00")
        self.assertEqual(b.wait_min(pkt(0, 9)), 240)
        self.assertEqual(b.wait_min(pkt(0, 19)), 60)
        self.assertEqual(crossing(45).wait_min(pkt(0, 9)), 45)  # no busy hours entered


class Planning(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_wait_moves_everything_after_the_border(self):
        plain = run()
        held = run(crossing(90))
        self.assertEqual(held["summary"]["border_wait_min"], 90)
        [b] = held["summary"]["borders"]
        self.assertAlmostEqual(b["km"], 50.0, delta=1.0)
        self.assertEqual((b["wait_min"], b["busy"], b["note"]), (90, False, "Bring the GD"))
        self.assertAlmostEqual(held["duration_hours"] - plain["duration_hours"], 1.5, delta=0.01)
        before = [c for c in held["checkpoints"] if c["km"] < 49]
        after = [c for c in held["checkpoints"] if c["km"] > 51]
        for c_plain, c_held in zip(plain["checkpoints"], held["checkpoints"]):
            shift = datetime.fromisoformat(c_held["eta"]) - datetime.fromisoformat(c_plain["eta"])
            expected = timedelta(minutes=90) if c_held["km"] > 51 else timedelta(0)
            if c_held["km"] < 49 or c_held["km"] > 51:
                self.assertEqual(shift, expected, c_held["km"])
        self.assertTrue(before and after)

    def test_busy_hours_at_arrival(self):
        # The truck reaches km 50 about 40 minutes after 11:00.
        self.assertEqual(run(crossing(60, 300, "11:30", "13:00"))["summary"]["border_wait_min"], 300)
        self.assertEqual(run(crossing(60, 300, "12:00", "13:00"))["summary"]["border_wait_min"], 60)

    def test_second_crossing_sees_the_first_wait(self):
        first = crossing(120, at_km=30)
        second = replace(
            first,
            id="b2",
            lon=70.0 + 70 * DEG_PER_KM,
            usual_min=10,
            busy_min=600,
            busy_start=time(13),
            busy_end=time(15),
        )
        # Without the first wait the truck reaches km 70 near 11:53 (not busy); with it, near 13:53 (busy).
        summary = run(first, second)["summary"]
        self.assertEqual([b["wait_min"] for b in summary["borders"]], [120, 600])
        self.assertEqual(summary["border_wait_min"], 720)

    def test_off_route_crossing_is_ignored(self):
        self.assertEqual(run(replace(crossing(), lat=LAT + 1))["summary"]["borders"], [])

    def test_with_rest_stops(self):
        held = run(crossing(30), rest_stops=True)
        self.assertEqual(held["summary"]["border_wait_min"], 30)


class Stored(TestCase):
    def make(self, **over) -> BorderCrossing:
        data = {"name": "Torkham", "lat": 34.13, "lon": 71.09, "usual_wait_min": 120, "source": "Test"}
        data.update(over)
        return BorderCrossing(**data)

    def test_validation(self):
        self.make().full_clean()
        self.make(busy_wait_min=300, busy_starts=time(8), busy_ends=time(18)).full_clean()
        for bad in (
            {"busy_wait_min": 300},  # busy hours half filled
            {"busy_wait_min": 300, "busy_starts": time(8), "busy_ends": time(8)},
            {"busy_days": "0000000"},
            {"timezone": "Mars/Base"},
            {"usual_wait_min": 99999},
            {"source": ""},
        ):
            with self.assertRaises(ValidationError, msg=bad):
                self.make(**bad).full_clean()

    def test_for_trip_finds_active_crossings_near_the_trip(self):
        self.make().save()
        self.make(name="Far", lat=24.0, lon=60.0).save()
        self.make(name="Off", is_active=False).save()
        found = borders.for_trip((71.5, 34.0), (69.2, 34.5))  # Peshawar -> Kabul
        self.assertEqual([c.name for c in found], ["Torkham"])
