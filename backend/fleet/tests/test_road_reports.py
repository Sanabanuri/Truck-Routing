"""Drivers' road reports: who may send one, who sees it, and how it's closed or published."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.admin.sites import site
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from alerts import push
from alerts.models import PushSubscription
from alerts.tasks import notify_road_report
from alerts.tests.test_push import ENDPOINT, KEY, browser_keys
from audit.models import AuditEvent
from fleet.models import RoadReport, Trip
from orgs.models import Membership
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle
from routing.models import RoadClosure

REPORT = {"kind": "accident", "note": "Two trucks blocking the left lane", "lat": 32.9, "lon": 72.8}


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk")
        self.org = make_org(self.owner)
        vehicle = make_vehicle(self.org)
        self.driver_user = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        driver = make_driver(self.org, membership=Membership.objects.get(user=self.driver_user))
        self.trip = make_trip(self.org, vehicle, driver=driver, status=Trip.Status.IN_PROGRESS, reference="PO-9")
        self.other = make_trip(self.org, vehicle, status=Trip.Status.IN_PROGRESS)

    def url(self, suffix: str, org=None) -> str:
        return f"/api/orgs/{(org or self.org).pk}{suffix}"

    def report(self, trip=None, data=None):
        return self.client.post(
            self.url(f"/trips/{(trip or self.trip).pk}/report"), data or REPORT, content_type="application/json"
        )


class Sending(Base):
    def test_a_driver_reports_from_their_trip(self):
        self.client.force_login(self.driver_user)
        with mock.patch("alerts.tasks.notify_road_report.delay") as notify:
            with self.captureOnCommitCallbacks(execute=True):
                res = self.report()
        self.assertEqual(res.status_code, 201, res.content)
        report = RoadReport.objects.get()
        self.assertEqual(
            (report.organization, report.trip, report.reported_by), (self.org, self.trip, self.driver_user)
        )
        notify.assert_called_once_with(str(report.pk))
        self.assertTrue(AuditEvent.objects.filter(action="trip.reported").exists())

    def test_only_their_own_trip_and_only_on_the_road(self):
        self.client.force_login(self.driver_user)
        self.assertEqual(self.report(self.other).status_code, 404)
        Trip.objects.filter(pk=self.trip.pk).update(status=Trip.Status.PLANNED)
        self.assertEqual(self.report().status_code, 400)

    def test_position_is_whole_or_absent_and_text_is_checked(self):
        self.client.force_login(self.driver_user)
        self.assertEqual(self.report(data={"kind": "closed", "lat": 32.9}).status_code, 400)
        self.assertEqual(self.report(data={"kind": "closed", "lat": 132, "lon": 72}).status_code, 400)
        self.assertEqual(self.report(data={"kind": "volcano"}).status_code, 400)
        self.assertEqual(self.report(data={"kind": "other", "note": "x" * 301}).status_code, 400)
        self.assertEqual(self.report(data={"kind": "closed"}).status_code, 201)

    def test_viewers_cannot_report(self):
        self.client.force_login(add_member(self.org, "viewer@indus.pk", Role.VIEWER))
        self.assertIn(self.report().status_code, (403, 404))

    def test_throttled(self):
        from fleet.views import ReportThrottle

        self.client.force_login(self.driver_user)
        with mock.patch.object(ReportThrottle, "THROTTLE_RATES", {"report": "2/hour"}):
            codes = [self.report(data={"kind": "closed"}).status_code for _ in range(3)]
        self.assertEqual(codes, [201, 201, 429])


class FleetSide(Base):
    def setUp(self):
        super().setUp()
        self.open = RoadReport.objects.create(organization=self.org, trip=self.trip, kind="closed", lat=33, lon=73)
        stale = RoadReport.objects.create(organization=self.org, kind="other")
        RoadReport.objects.filter(pk=stale.pk).update(created_at=timezone.now() - timedelta(hours=13))
        self.client.force_login(self.owner)

    def test_the_overview_and_list_show_open_reports_only(self):
        ids = [r["id"] for r in self.client.get(self.url("/overview")).json()["road_reports"]]
        self.assertEqual(ids, [str(self.open.pk)])
        listed = self.client.get(self.url("/road-reports")).json()
        self.assertEqual([r["id"] for r in listed], [str(self.open.pk)])
        self.assertEqual(listed[0]["trip"]["reference"], "PO-9")
        self.assertEqual(len(self.client.get(self.url("/road-reports?all=1")).json()), 2)

    def test_resolving(self):
        res = self.client.post(self.url(f"/road-reports/{self.open.pk}/resolve"))
        self.assertEqual(res.status_code, 200)
        self.assertIsNotNone(res.json()["resolved_at"])
        self.assertEqual(self.client.get(self.url("/road-reports")).json(), [])
        self.assertTrue(AuditEvent.objects.filter(action="road_report.resolved").exists())

    def test_drivers_and_other_companies_cannot_see_or_resolve(self):
        self.client.force_login(self.driver_user)
        self.assertEqual(self.client.get(self.url("/road-reports")).status_code, 403)
        stranger = make_user("boss@khyber.pk")
        other_org = make_org(stranger, name="Khyber Haulage")
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(self.url("/road-reports", other_org)).json(), [])
        self.assertEqual(
            self.client.post(self.url(f"/road-reports/{self.open.pk}/resolve", other_org)).status_code, 404
        )
        self.assertEqual(self.client.post(self.url("/road-reports", other_org), REPORT).status_code, 405)


@override_settings(WEBPUSH_VAPID_PRIVATE_KEY=KEY)
class Notifying(Base):
    def test_the_fleet_team_hears_of_it_not_the_reporter(self):
        _, _, keys = browser_keys()
        PushSubscription.objects.create(user=self.owner, endpoint=ENDPOINT, language="ur", **keys)
        PushSubscription.objects.create(user=self.driver_user, endpoint=ENDPOINT + "x", language="en", **keys)
        report = RoadReport.objects.create(
            organization=self.org, trip=self.trip, reported_by=self.driver_user, kind="flooding", note="Water at km 40"
        )
        with mock.patch.object(push, "send") as send:
            self.assertEqual(notify_road_report(str(report.pk)), 1)
        target, message = send.call_args.args
        self.assertEqual(target.endpoint, ENDPOINT)
        self.assertEqual(message["title"], "ڈرائیور کی اطلاع: سیلابی پانی")
        self.assertIn("Water at km 40", message["body"])
        self.assertTrue(message["urgent"])


class StaffPublish(Base):
    def test_publish_as_a_closure_for_everyone(self):
        with_pos = RoadReport.objects.create(organization=self.org, kind="closed", lat=33.1, lon=73.2, note="Fog")
        RoadReport.objects.create(organization=self.org, kind="accident")  # no position: skipped
        staff = make_user("ops@lanecast.test")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        request = RequestFactory().post("/")
        request.user = staff
        model_admin = site._registry[RoadReport]
        with mock.patch.object(model_admin, "message_user") as told:
            model_admin.publish_as_closure(request, RoadReport.objects.all())
        closure = RoadClosure.objects.get()
        self.assertEqual((closure.kind, closure.lat, closure.lon), ("closed", with_pos.lat, with_pos.lon))
        self.assertIsNotNone(closure.ends_at)
        self.assertIn("1 report(s) had no position", told.call_args.args[1])
