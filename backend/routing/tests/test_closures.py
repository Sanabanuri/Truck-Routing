"""Road closures: how they change the plan, and which ones the planner is handed."""

from __future__ import annotations

import math
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from routing import closures, geo, planner, regions
from routing.closures import Closure
from routing.models import RoadClosure
from routing.providers.base import VehicleProfile
from routing.tests.factories import straight_route
from routing.tests.test_planner import DEPART, forecast

LAT = 30.0
DEG_PER_KM = 1 / (111.2 * math.cos(math.radians(LAT)))


def closure(km=50.0, *, kind="closed", lat=LAT, starts=None, ends=None, radius=2.0, cid="c1") -> Closure:
    return Closure(
        id=cid,
        kind=kind,
        name="M-2 closed at Kallar Kahar",
        road="M-2",
        note="Fog",
        lon=70.0 + km * DEG_PER_KM,
        lat=lat,
        radius_km=radius,
        starts_at=starts or DEPART - timedelta(hours=1),
        ends_at=ends,
    )


def run(routes, *cs):
    req = planner.TripRequest(
        origin=(70.0, LAT),
        destination=(71.0, LAT),
        departure=DEPART,
        vehicle=VehicleProfile(gross_weight_t=25),
        interval_km=25,
        profile=regions.PAKISTAN,
        closures=tuple(cs),
    )
    with (
        mock.patch.object(planner.route_service, "fetch_routes", return_value=routes),
        mock.patch.object(planner.weather, "get_hourly", side_effect=forecast()),
    ):
        return planner.plan(req)


class Geometry(SimpleTestCase):
    def test_nearest_point_and_distance_along_the_line(self):
        line = [(70.0, LAT), (70.0 + 100 * DEG_PER_KM, LAT)]
        dist, km = geo.nearest_on_line((70.0 + 40 * DEG_PER_KM, LAT + 3 / 111.2), line, [0.0, 100.0])
        self.assertAlmostEqual(dist, 3.0, delta=0.05)
        self.assertAlmostEqual(km, 40.0, delta=0.1)


class Planning(SimpleTestCase):
    def setUp(self):
        cache.clear()
        # Route A (fast) runs along LAT; route B (slower) 30 km north, clear of the closure.
        self.a = straight_route(100, 80, lat=LAT)
        self.b = straight_route(100, 70, lat=LAT + 0.27)

    def test_a_closed_road_ranks_last_whatever_the_weather(self):
        res = run([self.a, self.b], closure())
        a, b = res["routes"]
        self.assertTrue(a["summary"]["closed"])
        self.assertEqual(a["summary"]["closures"][0]["km"], 50.0)
        self.assertEqual(b["summary"]["closures"], [])
        self.assertEqual(res["recommendation"]["route_id"], "route-1")
        self.assertEqual(res["recommendation"]["why_not"]["route-0"]["reason"], "closed")

    def test_only_closures_in_force_when_the_truck_gets_there_count(self):
        reaches = DEPART + timedelta(minutes=50 / 80 * 60)
        ended = closure(ends=reaches - timedelta(minutes=5))
        later = closure(starts=reaches + timedelta(minutes=5), cid="c2")
        res = run([self.a, self.b], ended, later)
        self.assertEqual(res["routes"][0]["summary"]["closures"], [])
        self.assertEqual(res["recommendation"]["route_id"], "route-0")

    def test_restrictions_warn_without_changing_the_ranking(self):
        res = run([self.a, self.b], closure(kind="restricted"))
        self.assertEqual(res["routes"][0]["summary"]["closures"][0]["kind"], "restricted")
        self.assertFalse(res["routes"][0]["summary"]["closed"])
        self.assertEqual(res["recommendation"]["route_id"], "route-0")

    def test_a_closure_beyond_its_radius_is_ignored(self):
        res = run([self.a], closure(lat=LAT + 0.05, radius=2.0))  # ~5.6 km off the road
        self.assertEqual(res["routes"][0]["summary"]["closures"], [])

    def test_every_route_closed_means_no_recommendation(self):
        res = run([self.a], closure())
        rec = res["recommendation"]
        self.assertEqual((rec["status"], rec["route_id"], rec["headline"]["kind"]), ("no_safe_route", None, "closed"))

    def test_departure_options_wait_for_the_road_to_reopen(self):
        res = run([self.a], closure(ends=DEPART + timedelta(hours=5)))
        by_offset = {o["offset_hours"]: o for o in res["departure_options"]}
        self.assertFalse(by_offset[0]["safe"])
        self.assertTrue(by_offset[6]["safe"])


class Loading(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def add(self, **over) -> RoadClosure:
        data = {"name": "N-5 closed", "lat": 31.0, "lon": 73.0, "starts_at": self.now - timedelta(hours=1)}
        data.update(over)
        return RoadClosure.objects.create(**data)

    def test_loads_closures_near_the_trip_in_its_window(self):
        keep = self.add()
        self.add(name="withdrawn", is_active=False)
        self.add(name="over", ends_at=self.now - timedelta(minutes=1))
        self.add(name="far away", lat=24.0, lon=46.0)
        self.add(name="next week", starts_at=self.now + timedelta(days=6))
        found = closures.for_trip((67.0, 24.86), (74.35, 31.55), self.now)
        self.assertEqual([c.id for c in found], [str(keep.id)])

    def test_the_map_endpoint_lists_what_is_in_force(self):
        self.add(note="Use N-5 via Sheikhupura")
        self.add(name="old", ends_at=self.now - timedelta(minutes=30))
        res = self.client.get("/api/closures")
        self.assertEqual(res.status_code, 200)
        [only] = res.json()["results"]
        self.assertEqual((only["name"], only["note"], only["lat"]), ("N-5 closed", "Use N-5 via Sheikhupura", 31.0))
        self.assertNotIn("km", only)

    def test_a_closure_must_end_after_it_starts(self):
        from django.core.exceptions import ValidationError

        bad = RoadClosure(name="x", lat=31, lon=73, starts_at=self.now, ends_at=self.now - timedelta(hours=1))
        with self.assertRaises(ValidationError):
            bad.full_clean()
