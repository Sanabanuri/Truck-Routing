"""City truck time windows: when they're in force, and when a route runs into one."""

from __future__ import annotations

import math
from datetime import UTC, datetime, time, timedelta
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from routing import planner, regions, time_windows
from routing.models import TruckTimeWindow
from routing.providers.base import VehicleProfile
from routing.tests.factories import straight_route
from routing.tests.test_planner import DEPART, forecast
from routing.time_windows import TimeWindow

LAT = 30.0
DEG_PER_KM = 1 / (111.2 * math.cos(math.radians(LAT)))
PKT = "Asia/Karachi"  # DEPART (06:00 UTC, a Monday) is 11:00 there


def window(start="07:00", end="22:00", *, days="1111111", min_t=0.0, at_km=90.0, radius=10.0) -> TimeWindow:
    return TimeWindow(
        id="w1",
        name="City: heavy vehicles off by day",
        lon=70.0 + at_km * DEG_PER_KM,
        lat=LAT,
        radius_km=radius,
        tz=PKT,
        start=time.fromisoformat(start),
        end=time.fromisoformat(end),
        days=days,
        min_weight_t=min_t,
        note="Northern Bypass stays open",
    )


def run(*ws, gross=25.0):
    req = planner.TripRequest(
        origin=(70.0, LAT),
        destination=(71.0, LAT),
        departure=DEPART,
        vehicle=VehicleProfile(gross_weight_t=gross),
        interval_km=25,
        profile=regions.PAKISTAN,
        time_windows=tuple(ws),
    )
    with (
        mock.patch.object(planner.route_service, "fetch_routes", return_value=[straight_route(100, 80, lat=LAT)]),
        mock.patch.object(planner.weather, "get_hourly", side_effect=forecast()),
    ):
        return planner.plan(req)["routes"][0]["summary"]["time_windows"]


def pkt(day: int, hh: int, mm: int = 0) -> datetime:
    """A Karachi local time in the week of 5 Jan 2026 (day 0 = Monday) as UTC."""
    return datetime(2026, 1, 5 + day, hh, mm, tzinfo=UTC) - timedelta(hours=5)


class InForce(SimpleTestCase):
    def test_a_day_window(self):
        w = window("07:00", "22:00")
        self.assertTrue(w.in_force(pkt(0, 7)))
        self.assertTrue(w.in_force(pkt(0, 21, 59)))
        self.assertFalse(w.in_force(pkt(0, 22)))
        self.assertFalse(w.in_force(pkt(0, 6, 59)))

    def test_past_midnight_belongs_to_the_day_it_started(self):
        sunday_nights = window("22:00", "06:00", days="0000001")
        self.assertTrue(sunday_nights.in_force(pkt(6, 23)))  # Sunday 23:00
        self.assertTrue(sunday_nights.in_force(pkt(7, 2)))  # Monday 02:00, started Sunday
        self.assertFalse(sunday_nights.in_force(pkt(6, 2)))  # Sunday 02:00, started Saturday
        self.assertFalse(sunday_nights.in_force(pkt(7, 23)))  # Monday 23:00

    def test_first_moment_in_force_while_inside(self):
        w = window("22:00", "06:00")
        self.assertEqual(w.first_in_force(pkt(0, 21, 30), pkt(0, 22, 20)), pkt(0, 22))
        self.assertIsNone(w.first_in_force(pkt(0, 12), pkt(0, 14)))


class Planning(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_reports_where_and_when_the_route_meets_the_ban(self):
        [hit] = run(window())
        self.assertAlmostEqual(hit["km"], 80.0, delta=1.0)  # 10 km before the city centre at km 90
        entered = datetime.fromisoformat(hit["at"])  # about 12:00 Karachi time
        self.assertLess(abs(entered - datetime(2026, 1, 5, 7, tzinfo=UTC)), timedelta(minutes=2))
        self.assertEqual((hit["hours"], hit["tz"], hit["every_day"]), ("07:00–22:00", PKT, True))

    def test_outside_its_hours_days_or_weight_it_does_not_apply(self):
        self.assertEqual(run(window("22:00", "06:00")), [])
        self.assertEqual(run(window(days="0111111")), [])  # not on Mondays
        self.assertEqual(run(window(min_t=30)), [])  # a 25 t truck
        self.assertEqual(len(run(window(min_t=25))), 1)

    def test_a_city_off_the_route_is_ignored(self):
        self.assertEqual(run(window(at_km=150, radius=10)), [])


class Stored(TestCase):
    def make(self, **over) -> TruckTimeWindow:
        data = {
            "name": "Karachi: heavy vehicles off by day",
            "lat": 24.86,
            "lon": 67.0,
            "starts": time(6),
            "ends": time(22),
            "source": "Test notification",
        }
        data.update(over)
        return TruckTimeWindow(**data)

    def test_validation(self):
        self.make().full_clean()
        for bad in ({"timezone": "Mars/Base"}, {"days": "1111"}, {"days": "0000000"}, {"ends": time(6)}):
            with self.assertRaises(ValidationError, msg=bad):
                self.make(**bad).full_clean()

    def test_only_active_windows_near_the_trip_are_handed_to_the_planner(self):
        self.make().save()
        self.make(name="Off", is_active=False).save()
        self.make(name="Riyadh", lat=24.7, lon=46.7, timezone="Asia/Riyadh").save()
        found = time_windows.for_trip((67.0, 24.86), (74.35, 31.55))
        self.assertEqual([w.name for w in found], ["Karachi: heavy vehicles off by day"])
        self.assertEqual(found[0].start, time(6))
