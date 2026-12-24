"""Phase 4 operations: safety approvals, the activity log, the overview, reports and the staff admin."""

from __future__ import annotations

import csv
import io
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from alerts.tests.test_alerts import plan_with
from audit.models import AuditEvent
from fleet.models import Trip
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle
from routing.models import RoadClosure


class Case(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk", full_name="Sana Baloch")
        self.org = make_org(self.owner)
        self.vehicle = make_vehicle(self.org)
        self.client.force_login(self.owner)

    def url(self, suffix="", org=None):
        return f"/api/orgs/{(org or self.org).pk}{suffix}"

    def post(self, path, body=None):
        return self.client.post(path, body or {}, content_type="application/json")

    def patch(self, path, body):
        return self.client.patch(path, body, content_type="application/json")

    def as_user(self, user):
        self.client.force_login(user)

    def plan(self, trip, levels):
        with mock.patch("routing.planner.plan", return_value=plan_with(levels)):
            res = self.post(self.url(f"/trips/{trip.pk}/plan"))
        self.assertEqual(res.status_code, 200, res.content)
        trip.refresh_from_db()
        return trip


class Approvals(Case):
    def setUp(self):
        super().setUp()
        self.org.approval_from = 2
        self.org.save()
        self.safety = add_member(self.org, "safety@indus.pk", Role.SAFETY)
        self.dispatcher = add_member(self.org, "dispatch@indus.pk", Role.DISPATCHER)
        self.trip = make_trip(self.org, self.vehicle, region="pk")

    def start(self, trip):
        return self.post(self.url(f"/trips/{trip.pk}/progress"), {"status": "in_progress"})

    def decide(self, trip, decision, note=""):
        return self.post(self.url(f"/trips/{trip.pk}/approval"), {"decision": decision, "note": note})

    def test_a_high_risk_trip_waits_for_safety(self):
        trip = self.plan(self.trip, [0, 2])
        self.assertEqual((trip.approval, trip.approval_level), ("pending", 2))
        self.assertEqual(self.start(trip).status_code, 400)
        self.assertEqual(self.patch(self.url(f"/trips/{trip.pk}"), {"status": "in_progress"}).status_code, 400)

        self.as_user(self.dispatcher)  # who schedules a trip can't also sign it off
        self.assertEqual(self.decide(trip, "approve").status_code, 403)

        self.as_user(self.safety)
        res = self.decide(trip, "approve", "  Convoy with  escort ")
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.json()["approval"], res.json()["approval_note"]), ("approved", "Convoy with escort"))
        self.assertEqual(res.json()["approval_by_name"], self.safety.display_name)

        self.as_user(self.dispatcher)
        self.assertEqual(self.start(trip).status_code, 200)
        event = AuditEvent.objects.get(action="trip.approved")
        self.assertEqual((event.actor, event.changes["note"][1]), (self.safety, "Convoy with escort"))

    def test_an_approval_holds_until_the_risk_rises_above_it(self):
        trip = self.plan(self.trip, [2])
        self.as_user(self.safety)
        self.decide(trip, "approve")
        self.as_user(self.owner)
        self.assertEqual(self.plan(trip, [2]).approval, "approved")
        trip = self.plan(trip, [3])
        self.assertEqual((trip.approval, trip.approval_level, trip.approval_by), ("pending", 3, None))

    def test_a_refusal_holds_on_replanning_and_clears_with_a_new_time(self):
        trip = self.plan(self.trip, [2])
        self.decide(trip, "reject", "Fog on M-2 all night")
        self.assertEqual(self.plan(trip, [2]).approval, "rejected")
        self.assertIn("not approved", str(self.start(trip).json()["status"]))

        new_time = (timezone.now() + timedelta(hours=20)).isoformat()
        self.assertEqual(self.patch(self.url(f"/trips/{trip.pk}"), {"departure": new_time}).status_code, 200)
        trip.refresh_from_db()
        self.assertEqual((trip.approval, trip.summary), ("", None))
        self.assertIn("Plan this trip", str(self.start(trip).json()["status"]))
        self.assertEqual(self.plan(trip, [0]).approval, "")
        self.assertEqual(self.start(trip).status_code, 200)

    def test_a_refusal_needs_a_reason(self):
        trip = self.plan(self.trip, [2])
        res = self.decide(trip, "reject", "   ")
        self.assertEqual(res.status_code, 400)
        self.assertIn("note", res.json())
        trip.refresh_from_db()
        self.assertEqual(trip.approval, "pending")

    def test_a_pending_request_lapses_when_the_risk_drops(self):
        trip = self.plan(self.trip, [2])
        self.assertEqual(self.plan(trip, [1]).approval, "")
        self.assertEqual(self.decide(trip, "approve").status_code, 400)

    def test_switched_off_no_plan_or_approval_is_needed(self):
        self.org.approval_from = 0
        self.org.save()
        self.assertEqual(self.start(self.trip).status_code, 200)

    def test_the_trip_list_filters_by_approval(self):
        self.plan(self.trip, [2])
        make_trip(self.org, self.vehicle)
        res = self.client.get(self.url("/trips?approval=pending"))
        self.assertEqual([t["id"] for t in res.json()["results"]], [str(self.trip.pk)])
        self.assertEqual(self.client.get(self.url("/trips?approval=maybe")).status_code, 400)

    def test_only_owners_turn_approvals_on_or_off(self):
        self.as_user(self.dispatcher)
        self.assertEqual(self.patch(self.url(), {"approval_from": 0}).status_code, 403)
        self.as_user(self.owner)
        self.assertEqual(self.patch(self.url(), {"approval_from": 3}).status_code, 200)
        self.assertEqual(self.patch(self.url(), {"approval_from": 1}).status_code, 400)
        event = AuditEvent.objects.get(action="company.updated")
        self.assertEqual(event.changes, {"approval_from": [2, 3]})


class Activity(Case):
    def test_fleet_changes_are_logged_with_what_changed(self):
        res = self.post(self.url("/vehicles"), {"name": "Volvo FH", "registration": "lea-77", "gross_weight_t": 40})
        vid = res.json()["id"]
        self.patch(self.url(f"/vehicles/{vid}"), {"gross_weight_t": 44})
        self.client.delete(self.url(f"/vehicles/{vid}"))
        events = list(AuditEvent.objects.order_by("id").values_list("action", "target_id", "changes"))
        self.assertEqual([e[0] for e in events], ["vehicle.created", "vehicle.updated", "vehicle.deleted"])
        self.assertEqual({e[1] for e in events}, {vid})
        self.assertEqual(events[1][2], {"gross_weight_t": [40.0, 44.0]})

    def test_personal_details_are_noted_not_copied(self):
        driver = make_driver(self.org)
        self.patch(self.url(f"/drivers/{driver.pk}"), {"phone": "+971501234567"})
        event = AuditEvent.objects.get(action="driver.updated")
        self.assertEqual(event.changes, {"phone": ["", "changed"]})
        self.assertNotIn("971", str(event.changes))

    def test_team_changes_are_logged_with_the_callers_address(self):
        member = add_member(self.org, "v@indus.pk", Role.VIEWER)
        membership = member.memberships.get()
        self.patch(self.url(f"/members/{membership.pk}"), {"role": "dispatcher"})
        self.post(self.url("/invitations"), {"email": "new@indus.pk", "role": "viewer"})
        changed = AuditEvent.objects.get(action="member.role_changed")
        self.assertEqual((changed.target_label, changed.changes), ("v@indus.pk", {"role": ["viewer", "dispatcher"]}))
        self.assertEqual(changed.ip, "127.0.0.1")
        self.assertTrue(AuditEvent.objects.filter(action="invitation.sent", target_label="new@indus.pk").exists())

    def test_who_may_read_the_log(self):
        make_driver(self.org)
        self.post(self.url("/vehicles"), {"name": "Volvo FH", "registration": "LEA-77", "gross_weight_t": 40})
        res = self.client.get(self.url("/activity?type=vehicle"))
        self.assertEqual(res.status_code, 200)
        [item] = res.json()["results"]
        self.assertEqual((item["action"], item["actor"]["email"]), ("vehicle.created", "owner@indus.pk"))
        self.assertEqual(self.client.get(self.url("/activity?type=nope")).status_code, 400)
        self.as_user(add_member(self.org, "s@indus.pk", Role.SAFETY))
        self.assertEqual(self.client.get(self.url("/activity")).status_code, 200)
        self.as_user(add_member(self.org, "d@indus.pk", Role.DISPATCHER))
        self.assertEqual(self.client.get(self.url("/activity")).status_code, 403)
        outsider = make_user("x@other.pk")
        self.as_user(outsider)
        self.assertEqual(self.client.get(self.url("/activity")).status_code, 404)

    def test_the_log_cant_be_changed_through_the_api(self):
        self.assertEqual(self.post(self.url("/activity"), {}).status_code, 405)


class Overview(Case):
    def test_today_at_a_glance(self):
        now = timezone.now()
        risky = self.plan(make_trip(self.org, self.vehicle, reference="PO-1"), [0, 3])
        Trip.objects.filter(pk=risky.pk).update(status=Trip.Status.IN_PROGRESS)
        calm = self.plan(make_trip(self.org, self.vehicle, departure=now + timedelta(hours=2)), [0])
        make_trip(self.org, self.vehicle, departure=now + timedelta(days=4))  # beyond the 48 h window
        other = make_org(make_user("o@other.pk"), name="Other")
        make_trip(other, make_vehicle(other))

        res = self.client.get(self.url("/overview?tz=Asia/Karachi"))
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["counts"]["on_road"], 1)
        self.assertEqual(data["counts"]["attention"], 1)
        self.assertEqual(data["risk_ahead"]["severe"], 1)
        self.assertEqual(data["risk_ahead"]["low"], 1)
        self.assertEqual([t["reference"] for t in data["attention"]], ["PO-1"])
        self.assertEqual([t["id"] for t in data["next_departures"]], [str(calm.pk)])
        self.assertEqual(len(data["map"]), 2)

    def test_bad_zone_and_drivers(self):
        self.assertEqual(self.client.get(self.url("/overview?tz=Mars/Base")).status_code, 400)
        driver_user = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        self.as_user(driver_user)
        self.assertEqual(self.client.get(self.url("/overview")).status_code, 403)


class Reports(Case):
    def setUp(self):
        super().setUp()
        self.trip = self.plan(make_trip(self.org, self.vehicle, reference="=HYPERLINK(evil)"), [0, 2])
        self.driver = make_driver(self.org, name="Asif Khan")
        Trip.objects.filter(pk=self.trip.pk).update(driver=self.driver, status=Trip.Status.COMPLETED)
        make_trip(self.org, self.vehicle, status=Trip.Status.CANCELLED)

    def window(self) -> str:
        # The test trips leave in 6 h, which can be tomorrow in Karachi: cover both days.
        today = timezone.now().date()
        return f"tz=Asia/Karachi&from={today - timedelta(days=1)}&to={today + timedelta(days=2)}"

    def test_summary(self):
        res = self.client.get(self.url(f"/reports/summary?{self.window()}"))
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual((data["trips"], data["by_status"]["completed"], data["by_status"]["cancelled"]), (2, 1, 1))
        self.assertEqual(data["by_max_level"]["high"], 1)
        self.assertEqual(data["distance_km"], 375.0)

    def test_csv_has_every_trip_and_defuses_formulas(self):
        res = self.client.get(self.url(f"/reports/trips.csv?{self.window()}"))
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment;", res["Content-Disposition"])
        body = b"".join(res.streaming_content).decode("utf-8")
        self.assertTrue(body.startswith("\ufeff"))
        rows = list(csv.reader(io.StringIO(body.lstrip("\ufeff"))))
        self.assertEqual(rows[0][0], "Reference")
        self.assertEqual(len(rows), 3)
        done = next(r for r in rows if r[1] == "Completed")
        self.assertEqual((done[0], done[8], done[11]), ("'=HYPERLINK(evil)", "Asif Khan", "High"))

    def test_pdf_for_filing(self):
        from pypdf import PdfReader

        Trip.objects.filter(pk=self.trip.pk).update(origin_label="لاہور <b>Lahore</b>")
        res = self.client.get(self.url(f"/reports/trips.pdf?{self.window()}"))
        self.assertEqual((res.status_code, res["Content-Type"]), (200, "application/pdf"))
        self.assertIn('filename="lanecast-trips-', res["Content-Disposition"])
        self.assertTrue(res.content.startswith(b"%PDF"))
        text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(res.content)).pages)
        for expected in ("Trip report", "Indus Freight", "=HYPERLINK(e", "Asif Khan", "<b>Lahore</b>", "High"):
            self.assertIn(expected, text)

    def test_pdf_caps_its_rows(self):
        with mock.patch("fleet.report_pdf.MAX_ROWS", 1):
            res = self.client.get(self.url(f"/reports/trips.pdf?{self.window()}"))
        self.assertEqual(res.status_code, 200)

    def test_period_rules_and_permissions(self):
        self.assertEqual(self.client.get(self.url("/reports/trips.pdf?from=2027-02-01&to=2027-01-01")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/reports/summary?from=2027-02-01&to=2027-01-01")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/reports/summary?from=2025-01-01&to=2027-01-01")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/reports/summary?from=31-01-2027")).status_code, 400)
        self.as_user(add_member(self.org, "drv@indus.pk", Role.DRIVER))
        self.assertEqual(self.client.get(self.url("/reports/trips.csv")).status_code, 403)
        self.assertEqual(self.client.get(self.url("/reports/trips.pdf")).status_code, 403)


@override_settings(ADMIN_URL="admin/", ADMIN_REQUIRE_MFA=True)
class StaffAdmin(TestCase):
    def setUp(self):
        self.staff = make_user("ops@lanecast.app", is_staff=True, is_superuser=True)

    def test_sign_in_happens_in_the_product(self):
        self.client.logout()
        res = self.client.get("/admin/")
        self.assertEqual(res.status_code, 302)
        login = self.client.get(res["Location"])
        self.assertEqual(login.status_code, 302)
        self.assertTrue(login["Location"].startswith("/login?next=%2Fadmin%2F&server=1"))

    def test_staff_need_two_step_verification(self):
        self.client.force_login(make_user("someone@indus.pk"))
        self.assertEqual(self.client.get("/admin/login/").status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/admin/login/").status_code, 403)
        with mock.patch("accounts.admin_site.has_mfa", return_value=True):
            self.assertEqual(self.client.get("/admin/").status_code, 200)
            res = self.client.post(
                "/admin/routing/roadclosure/add/",
                {
                    "kind": "closed",
                    "name": "M-2 closed (fog)",
                    "lat": 32.9,
                    "lon": 72.7,
                    "radius_km": 3,
                    "starts_at_0": "2027-01-10",
                    "starts_at_1": "02:00:00",
                    "is_active": "on",
                },
            )
        self.assertEqual(res.status_code, 302, res.content[:2000])
        self.assertEqual(RoadClosure.objects.get().created_by, self.staff)

    def test_the_log_is_read_only_even_for_staff(self):
        self.client.force_login(self.staff)
        with mock.patch("accounts.admin_site.has_mfa", return_value=True):
            self.assertEqual(self.client.get("/admin/audit/auditevent/add/").status_code, 403)


class AdminChecks(TestCase):
    def ids(self, **over):
        from accounts.checks import admin_settings

        with override_settings(**over):
            return {p.id for p in admin_settings(None)}

    def test_deployments_warn_about_a_guessable_or_unprotected_admin(self):
        live = {"DEBUG": False, "APP_ENV": "development"}
        self.assertEqual(self.ids(**live, ADMIN_URL="admin/"), {"accounts.W004"})
        self.assertEqual(self.ids(**live, ADMIN_URL="ops-7f3k/", ADMIN_REQUIRE_MFA=False), {"accounts.W003"})
        self.assertEqual(self.ids(**live, ADMIN_URL="ops-7f3k/", ADMIN_REQUIRE_MFA=True), set())
        self.assertEqual(self.ids(DEBUG=True, ADMIN_URL="admin/", ADMIN_REQUIRE_MFA=False), set())

    def test_the_admin_cant_shadow_the_api(self):
        self.assertIn("accounts.E001", self.ids(ADMIN_URL="api/admin/"))
