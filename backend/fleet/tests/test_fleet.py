"""Vehicles, drivers, saved routes and trips."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from fleet import services
from fleet.models import Trip, Vehicle
from orgs.models import Membership
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle, point, trip_body
from routing.providers import ProviderError


class FleetCase(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk")
        self.org = make_org(self.owner)
        self.client.force_login(self.owner)

    def url(self, suffix=""):
        return f"/api/orgs/{self.org.pk}{suffix}"

    def post(self, suffix, body=None):
        return self.client.post(self.url(suffix), body or {}, content_type="application/json")

    def patch(self, suffix, body):
        return self.client.patch(self.url(suffix), body, content_type="application/json")


class Vehicles(FleetCase):
    def test_create_normalizes_the_registration(self):
        resp = self.post(
            "/vehicles",
            {
                "name": " Hino  500 ",
                "registration": " les  1234 ",
                "gross_weight_t": 25,
                "kind": "tanker",
                "hazmat": True,
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual((resp.json()["name"], resp.json()["registration"]), ("Hino 500", "LES 1234"))
        self.assertEqual(
            self.post("/vehicles", {"name": "B", "registration": "LES 1234", "gross_weight_t": 20}).status_code, 400
        )

    def test_physical_bounds(self):
        for over in (
            {"gross_weight_t": 0.5},
            {"gross_weight_t": 101},
            {"height_m": 6},
            {"axle_count": 1},
            {"kind": "spaceship"},
            {"registration": "A\nB"},
        ):
            body = {"name": "T", "registration": "R-1", "gross_weight_t": 20, **over}
            self.assertEqual(self.post("/vehicles", body).status_code, 400, over)

    def test_vehicle_with_trips_is_archived_not_deleted(self):
        v = make_vehicle(self.org)
        make_trip(self.org, v)
        self.assertEqual(self.client.delete(self.url(f"/vehicles/{v.pk}")).status_code, 400)
        self.assertEqual(self.patch(f"/vehicles/{v.pk}", {"is_active": False}).status_code, 200)
        self.assertEqual(len(self.client.get(self.url("/vehicles?active=true")).json()), 0)
        self.assertEqual(len(self.client.get(self.url("/vehicles?active=false")).json()), 1)
        # Archived vehicles can't take new trips...
        self.assertEqual(self.post("/trips", trip_body(v.pk)).status_code, 400)
        unused = make_vehicle(self.org, "LES-2")
        self.assertEqual(self.client.delete(self.url(f"/vehicles/{unused.pk}")).status_code, 204)

    def test_profile_feeds_the_planner(self):
        v = make_vehicle(self.org, axle_count=5, hazmat=True)
        p = v.profile()
        self.assertEqual((p.gross_weight_t, p.height_m, p.axle_count, p.hazmat), (25, 4.0, 5, True))


class Drivers(FleetCase):
    def test_phone_must_be_international(self):
        self.assertEqual(self.post("/drivers", {"name": "Asif", "phone": "0300 1234567"}).status_code, 400)
        resp = self.post("/drivers", {"name": "Asif", "phone": "+92 300-1234567"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["phone"], "+923001234567")

    def test_link_to_a_member_once(self):
        user = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        m = Membership.objects.get(user=user)
        resp = self.post("/drivers", {"name": "Asif", "membership": m.pk})
        self.assertEqual(resp.json()["member_email"], "drv@indus.pk")
        self.assertEqual(self.post("/drivers", {"name": "Copy", "membership": m.pk}).status_code, 400)

    def test_only_fleet_managers_write_and_drivers_cannot_read(self):
        self.client.force_login(add_member(self.org, "v@indus.pk", Role.VIEWER))
        self.assertEqual(self.client.get(self.url("/drivers")).status_code, 200)
        self.assertEqual(self.post("/drivers", {"name": "X"}).status_code, 403)
        self.client.force_login(add_member(self.org, "d@indus.pk", Role.DRIVER))
        self.assertEqual(self.client.get(self.url("/drivers")).status_code, 403)
        self.assertEqual(self.client.get(self.url("/vehicles")).status_code, 200)


class Templates(FleetCase):
    def test_save_and_reuse_a_route(self):
        v = make_vehicle(self.org)
        body = {
            "name": "KHI-LHE",
            "origin": point(24.86, 67.0, "Karachi"),
            "destination": point(31.55, 74.35, "Lahore"),
            "vehicle": str(v.pk),
            "region": "pk",
            "interval_km": 50,
        }
        resp = self.post("/templates", body)
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(data["origin"], {"lat": 24.86, "lon": 67.0, "label": "Karachi"})
        self.assertEqual(data["vehicle_name"], "Hino 500")
        self.assertEqual(self.post("/templates", body).status_code, 400)  # same name
        same = {**body, "name": "Loop", "destination": point(24.8601, 67.0001, "Karachi")}
        self.assertEqual(self.post("/templates", same).status_code, 400)


class Trips(FleetCase):
    def setUp(self):
        super().setUp()
        self.vehicle = make_vehicle(self.org)

    def test_create_returns_the_planner_shape(self):
        resp = self.post("/trips", trip_body(self.vehicle.pk, reference=" JOB-7 "))
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(data["status"], "planned")
        self.assertEqual(data["reference"], "JOB-7")
        self.assertEqual(data["destination"]["label"], "Lahore")
        self.assertEqual(data["vehicle_registration"], "LES-1234")
        self.assertIsNone(data["summary"])
        self.assertEqual(Trip.objects.get().created_by, self.owner)

    def test_input_rules(self):
        naive = trip_body(self.vehicle.pk, departure="2027-01-05T06:00:00")
        self.assertEqual(self.post("/trips", naive).status_code, 400)
        far = trip_body(self.vehicle.pk, departure=(timezone.now() + timedelta(days=400)).isoformat())
        self.assertEqual(self.post("/trips", far).status_code, 400)
        self.assertEqual(self.post("/trips", trip_body(self.vehicle.pk, status="completed")).status_code, 400)
        self.assertEqual(self.post("/trips", trip_body(self.vehicle.pk, interval_km=7)).status_code, 400)
        self.assertEqual(self.post("/trips", {**trip_body(self.vehicle.pk), "vehicle": None}).status_code, 400)

    def test_status_moves_forward_only(self):
        trip_id = self.post("/trips", trip_body(self.vehicle.pk)).json()["id"]
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"status": "completed"}).status_code, 400)
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"status": "in_progress"}).status_code, 200)
        # On the road: the route is fixed.
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"interval_km": 50}).status_code, 400)
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"reference": "J-1"}).status_code, 200)
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"status": "completed"}).status_code, 200)
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"status": "planned"}).status_code, 400)
        self.assertEqual(self.client.delete(self.url(f"/trips/{trip_id}")).status_code, 400)

    def test_cancelled_trips_can_be_reopened_or_deleted(self):
        trip_id = self.post("/trips", trip_body(self.vehicle.pk)).json()["id"]
        self.patch(f"/trips/{trip_id}", {"status": "cancelled"})
        self.assertEqual(self.patch(f"/trips/{trip_id}", {"status": "planned"}).status_code, 200)
        self.assertEqual(self.client.delete(self.url(f"/trips/{trip_id}")).status_code, 204)

    def test_changing_inputs_clears_the_stored_plan(self):
        trip = make_trip(self.org, self.vehicle, summary={"status": "ok"}, planned_at=timezone.now())
        self.patch(f"/trips/{trip.pk}", {"reference": "keep"})
        trip.refresh_from_db()
        self.assertIsNotNone(trip.summary)
        self.patch(f"/trips/{trip.pk}", {"interval_km": 50})
        trip.refresh_from_db()
        self.assertIsNone(trip.summary)
        self.assertIsNone(trip.planned_at)

    def test_driver_sees_only_their_trips_and_cannot_edit(self):
        user = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        mine = make_driver(self.org, membership=Membership.objects.get(user=user))
        own = make_trip(self.org, self.vehicle, driver=mine)
        make_trip(self.org, self.vehicle, driver=make_driver(self.org, "Other"))
        make_trip(self.org, self.vehicle)
        self.client.force_login(user)
        rows = self.client.get(self.url("/trips")).json()["results"]
        self.assertEqual([r["id"] for r in rows], [str(own.pk)])
        self.assertEqual(self.patch(f"/trips/{own.pk}", {"reference": "x"}).status_code, 403)
        self.assertEqual(self.post("/trips", trip_body(self.vehicle.pk)).status_code, 403)
        self.assertEqual(self.client.get(self.url("/templates")).status_code, 403)

    def test_history_filters_and_pages(self):
        now = timezone.now()
        for i in range(30):
            make_trip(
                self.org,
                self.vehicle,
                departure=now - timedelta(days=i),
                reference=f"JOB-{i}",
                status="completed" if i % 2 else "planned",
            )
        page = self.client.get(self.url("/trips")).json()
        self.assertEqual((page["count"], len(page["results"])), (30, 25))
        self.assertEqual(page["results"][0]["reference"], "JOB-0")  # newest first
        self.assertEqual(self.client.get(self.url("/trips?status=completed")).json()["count"], 15)
        self.assertEqual(self.client.get(self.url("/trips?status=completed,planned&q=job-1")).json()["count"], 11)
        day = (now - timedelta(days=3)).date().isoformat()
        self.assertGreaterEqual(self.client.get(self.url(f"/trips?from={day}")).json()["count"], 3)
        self.assertEqual(self.client.get(self.url("/trips?status=lost")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/trips?from=yesterday")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/trips?vehicle=nope")).status_code, 400)
        self.assertEqual(len(self.client.get(self.url("/trips?page_size=500")).json()["results"]), 30)


FAKE_PLAN = {
    "region": {"code": "pk"},
    "recommendation": {
        "route_id": "route-1",
        "status": "ok",
        "headline": {"kind": "clear", "km": 0},
        "ranking": ["route-1", "route-0"],
        "why_not": {},
    },
    "routes": [
        {"id": "route-0", "name": "Route A"},
        {
            "id": "route-1",
            "name": "Route B",
            "roads": ["M-2"],
            "distance_km": 375.2,
            "duration_hours": 5.1,
            "arrival": "2027-01-05T11:00:00Z",
            "origin_tz": "Asia/Karachi",
            "truck_aware": True,
            "summary": {
                "max_level": 1,
                "km_by_level": {"low": 300, "moderate": 75.2, "high": 0, "severe": 0, "no_travel": 0},
            },
        },
    ],
    "best_departure": {"departure": "2027-01-05T08:00:00Z", "improves_on_now": True, "route_id": "route-1"},
}


class PlanTrip(FleetCase):
    def setUp(self):
        super().setUp()
        self.trip = make_trip(self.org, make_vehicle(self.org, axle_count=5), region="pk")

    def test_plans_on_the_server_with_the_fleet_vehicle(self):
        with mock.patch("routing.planner.plan", return_value=FAKE_PLAN) as plan:
            resp = self.post(f"/trips/{self.trip.pk}/plan")
        self.assertEqual(resp.status_code, 200)
        req = plan.call_args.args[0]
        self.assertEqual((req.vehicle.gross_weight_t, req.vehicle.axle_count, req.profile.code), (25, 5, "pk"))
        summary = resp.json()["trip"]["summary"]
        self.assertEqual(summary["route"]["name"], "Route B")
        self.assertEqual(summary["route"]["distance_km"], 375.2)
        self.assertTrue(summary["best_departure"]["improves_on_now"])
        self.assertEqual(resp.json()["plan"], FAKE_PLAN)
        self.trip.refresh_from_db()
        self.assertIsNotNone(self.trip.planned_at)

    def test_refuses_departures_outside_the_forecast(self):
        self.trip.departure = timezone.now() - timedelta(hours=3)
        self.trip.save()
        self.assertEqual(self.post(f"/trips/{self.trip.pk}/plan").status_code, 400)
        self.trip.departure = timezone.now() + timedelta(days=9)
        self.trip.save()
        self.assertEqual(self.post(f"/trips/{self.trip.pk}/plan").status_code, 400)

    def test_finished_trips_are_not_planned(self):
        Trip.objects.filter(pk=self.trip.pk).update(status="completed")
        self.assertEqual(self.post(f"/trips/{self.trip.pk}/plan").status_code, 400)

    def test_provider_failure_is_reported(self):
        with mock.patch("routing.planner.plan", side_effect=ProviderError("Routing service is down.", 502)):
            resp = self.post(f"/trips/{self.trip.pk}/plan")
        self.assertEqual(resp.status_code, 502)
        self.trip.refresh_from_db()
        self.assertIsNone(self.trip.summary)

    def test_read_only_roles_cannot_plan(self):
        self.client.force_login(add_member(self.org, "safety@indus.pk", Role.SAFETY))
        self.assertEqual(self.post(f"/trips/{self.trip.pk}/plan").status_code, 403)

    def test_detected_region_when_none_is_set(self):
        self.trip.region = ""
        self.trip.save()
        req = services.request_for(self.trip)
        self.assertEqual(req.profile.code, "pk")  # Karachi

    def test_summary_without_routes(self):
        out = services.summarize(
            {
                "region": {"code": "pk"},
                "routes": [],
                "best_departure": None,
                "recommendation": {"route_id": None, "status": "no_routes", "headline": None, "ranking": []},
            }
        )
        self.assertEqual((out["status"], out["route"], out["best_departure"]), ("no_routes", None, None))


class VehicleModel(TestCase):
    def test_str(self):
        org = make_org(make_user("o@indus.pk"))
        v = make_vehicle(org)
        self.assertEqual(str(v), "Hino 500 (LES-1234)")
        self.assertEqual(Vehicle.objects.count(), 1)


class RegionField(FleetCase):
    def test_null_or_blank_region_means_detect(self):
        v = make_vehicle(self.org)
        for value in (None, ""):
            resp = self.post("/trips", trip_body(v.pk, region=value))
            self.assertEqual(resp.status_code, 201, value)
            self.assertEqual(resp.json()["region"], "")
        self.assertEqual(self.post("/trips", trip_body(v.pk, region="mars")).status_code, 400)
