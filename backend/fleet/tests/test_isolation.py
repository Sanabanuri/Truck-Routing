"""Phase 2 gate: two organizations' data never mix.

For every fleet resource, a member of organization A must not be able to list,
read, change or delete B's rows, or point A's rows at B's rows by id.
"""

from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase

from fleet.models import Driver, Trip, TripTemplate, Vehicle
from orgs.models import Membership
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle, point, trip_body


class TenantIsolation(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = make_user("alice@indus.pk")
        self.a = make_org(self.alice, name="Indus Freight")
        self.bob = make_user("bob@gulf.ae")
        self.b = make_org(self.bob, name="Gulf Haulage", region="ae")

        self.a_vehicle = make_vehicle(self.a, "LES-1111")
        self.b_vehicle = make_vehicle(self.b, "DXB-2222")
        self.b_driver = make_driver(self.b, "Rashid")
        self.b_trip = make_trip(self.b, self.b_vehicle, driver=self.b_driver)
        self.b_template = TripTemplate.objects.create(
            organization=self.b,
            name="Dubai run",
            origin_label="Dubai",
            origin_lat=25.2,
            origin_lon=55.27,
            destination_label="Riyadh",
            destination_lat=24.71,
            destination_lon=46.67,
            vehicle=self.b_vehicle,
        )
        self.b_member = Membership.objects.get(organization=self.b, user=self.bob)
        self.client.force_login(self.alice)

    def url(self, org, suffix):
        return f"/api/orgs/{org.pk}{suffix}"

    def test_lists_only_show_your_own_organization(self):
        make_trip(self.a, self.a_vehicle)
        for path, expect in (("/vehicles", 1), ("/drivers", 0), ("/templates", 0)):
            rows = self.client.get(self.url(self.a, path)).json()
            self.assertEqual(len(rows), expect, path)
        trips = self.client.get(self.url(self.a, "/trips")).json()
        self.assertEqual(trips["count"], 1)
        self.assertNotIn(str(self.b_trip.pk), str(trips))

    def test_another_organizations_rows_are_404_through_your_own_org(self):
        targets = {
            "/vehicles": self.b_vehicle.pk,
            "/drivers": self.b_driver.pk,
            "/templates": self.b_template.pk,
            "/trips": self.b_trip.pk,
        }
        for path, pk in targets.items():
            item = self.url(self.a, f"{path}/{pk}")
            self.assertEqual(self.client.get(item).status_code, 404, path)
            self.assertEqual(
                self.client.patch(item, {"name": "x"}, content_type="application/json").status_code, 404, path
            )
            self.assertEqual(self.client.delete(item).status_code, 404, path)
        self.assertEqual(self.client.post(self.url(self.a, f"/trips/{self.b_trip.pk}/plan")).status_code, 404)
        # Nothing changed on B's side.
        self.assertTrue(Vehicle.objects.filter(pk=self.b_vehicle.pk, name="Hino 500").exists())
        self.assertTrue(Driver.objects.filter(pk=self.b_driver.pk).exists())
        self.assertTrue(Trip.objects.filter(pk=self.b_trip.pk).exists())

    def test_another_organizations_endpoints_are_404(self):
        for path in ("", "/vehicles", "/drivers", "/templates", "/trips", "/members", "/invitations"):
            self.assertEqual(self.client.get(self.url(self.b, path)).status_code, 404, path)
        resp = self.client.post(
            self.url(self.b, "/vehicles"),
            {"name": "Mine", "registration": "X-1", "gross_weight_t": 10},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(Vehicle.objects.filter(registration="X-1").exists())

    def test_cannot_point_your_rows_at_another_organizations_ids(self):
        a_trip_url = self.url(self.a, "/trips")
        resp = self.client.post(a_trip_url, trip_body(self.b_vehicle.pk), content_type="application/json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("vehicle", resp.json())

        body = trip_body(self.a_vehicle.pk, driver=str(self.b_driver.pk))
        resp = self.client.post(a_trip_url, body, content_type="application/json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("driver", resp.json())

        resp = self.client.post(
            self.url(self.a, "/drivers"),
            {"name": "Spy", "membership": self.b_member.pk},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("membership", resp.json())

        resp = self.client.post(
            self.url(self.a, "/templates"),
            {
                "name": "Copy",
                "origin": point(24.86, 67.0, "Karachi"),
                "destination": point(31.55, 74.35, "Lahore"),
                "vehicle": str(self.b_vehicle.pk),
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("vehicle", resp.json())

        # Updating an existing row to point across is refused too.
        a_trip = make_trip(self.a, self.a_vehicle)
        resp = self.client.patch(
            self.url(self.a, f"/trips/{a_trip.pk}"),
            {"vehicle": str(self.b_vehicle.pk)},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        a_trip.refresh_from_db()
        self.assertEqual(a_trip.vehicle, self.a_vehicle)

    def test_filters_cannot_reach_across(self):
        resp = self.client.get(self.url(self.a, f"/trips?vehicle={self.b_vehicle.pk}"))
        self.assertEqual(resp.json()["count"], 0)
        resp = self.client.get(self.url(self.a, f"/trips?driver={self.b_driver.pk}"))
        self.assertEqual(resp.json()["count"], 0)

    def test_organization_field_in_a_body_is_ignored(self):
        resp = self.client.post(
            self.url(self.a, "/vehicles"),
            {"name": "Sneaky", "registration": "LES-9", "gross_weight_t": 12, "organization": str(self.b.pk)},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(Vehicle.objects.get(registration="LES-9").organization, self.a)

    def test_same_registration_and_names_are_fine_across_organizations(self):
        resp = self.client.post(
            self.url(self.a, "/vehicles"),
            {"name": "Twin", "registration": "dxb-2222", "gross_weight_t": 12},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201)

    def test_a_member_of_both_sees_each_separately(self):
        Membership.objects.create(organization=self.b, user=self.alice, role=Role.VIEWER)
        self.assertEqual(len(self.client.get(self.url(self.a, "/vehicles")).json()), 1)
        b_rows = self.client.get(self.url(self.b, "/vehicles")).json()
        self.assertEqual([r["registration"] for r in b_rows], ["DXB-2222"])
        # Viewer in B: reading is fine, writing is not, even though Alice owns A.
        resp = self.client.patch(
            self.url(self.b, f"/vehicles/{self.b_vehicle.pk}"), {"name": "x"}, content_type="application/json"
        )
        self.assertEqual(resp.status_code, 403)

    def test_driver_of_one_org_sees_nothing_of_the_others_trips(self):
        driver_user = add_member(self.a, "driver@indus.pk", Role.DRIVER)
        self.client.force_login(driver_user)
        self.assertEqual(self.client.get(self.url(self.b, "/trips")).status_code, 404)
        self.assertEqual(self.client.get(self.url(self.a, "/trips")).json()["count"], 0)


class FailClosed(TestCase):
    def test_a_view_that_forgets_its_permissions_refuses_everyone(self):
        from django.core.exceptions import ImproperlyConfigured
        from rest_framework.test import APIRequestFactory, force_authenticate

        from orgs.tenancy import OrgScopedViewSet

        class Careless(OrgScopedViewSet):
            model = Vehicle

        owner = make_user("o@indus.pk")
        org = make_org(owner)
        request = APIRequestFactory().get("/")
        force_authenticate(request, owner)
        with self.assertRaises(ImproperlyConfigured):
            Careless.as_view({"get": "list"})(request, org_id=str(org.pk))
