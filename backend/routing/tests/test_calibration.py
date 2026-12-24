"""Staff-tuned risk thresholds: what is accepted, what planning sees, and the admin form."""

from __future__ import annotations

import math
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from fleet.services import request_for
from orgs.tests.helpers import make_org, make_trip, make_user, make_vehicle
from routing import calibration, regions
from routing.admin import RegionCalibrationForm
from routing.models import RegionCalibration
from routing.risk import Risk


class Apply(TestCase):
    def test_changes_only_the_edges_given(self):
        profile = calibration.apply(regions.PAKISTAN, {"visibility": {"high": 400}}, truck_max_kmh=70)
        self.assertEqual(profile.visibility.high, 400)
        self.assertEqual(profile.visibility.moderate, regions.PAKISTAN.visibility.moderate)
        self.assertEqual(profile.truck_max_kmh, 70)
        self.assertEqual(profile.visibility.level(450), Risk.MODERATE)
        self.assertEqual(profile.visibility.level(350), Risk.HIGH)  # was Moderate with the defaults
        self.assertEqual(regions.PAKISTAN.visibility.high, 500)  # the defaults are untouched
        self.assertIs(calibration.apply(regions.PAKISTAN, {}), regions.PAKISTAN)

    def test_refuses_what_would_break_the_scale(self):
        cases = {
            "must fall": {"visibility": {"high": 1500}},  # above Moderate's 1000 m
            "must rise": {"heat": {"high": 41}},  # below Moderate (42)
            "between": {"wind": {"high": 2000}},  # an extra zero
            "number": {"rain": {"high": "8"}},
            "unknown factor": {"hail": {"high": 1}},
            "unknown edge": {"rain": {"extreme": 1}},
        }
        for expected, thresholds in cases.items():
            with self.assertRaises(ValueError, msg=expected) as ctx:
                calibration.apply(regions.PAKISTAN, thresholds)
            self.assertIn(expected.split()[-1], str(ctx.exception).lower(), expected)
        for bad in (True, math.nan, math.inf):
            with self.assertRaises(ValueError):
                calibration.apply(regions.PAKISTAN, {"rain": {"high": bad}})
        with self.assertRaises(ValueError):
            calibration.apply(regions.PAKISTAN, {}, truck_max_kmh=300)
        with self.assertRaises(ValueError):
            calibration.apply(regions.PAKISTAN, ["visibility"])


class Resolve(TestCase):
    def setUp(self):
        cache.clear()

    def calibrate(self, region="pk", **fields):
        with self.captureOnCommitCallbacks(execute=True):
            return RegionCalibration.objects.create(region=region, reason="Pilot feedback", **fields)

    def test_planning_and_the_regions_list_use_the_calibration(self):
        owner = make_user("owner@indus.pk")
        org = make_org(owner)
        trip = make_trip(org, make_vehicle(org), region="pk")
        self.assertEqual(request_for(trip).profile.visibility.high, 500)
        self.calibrate(thresholds={"visibility": {"high": 400}})
        self.assertEqual(request_for(trip).profile.visibility.high, 400)
        listed = {p["code"]: p for p in self.client.get("/api/regions").json()["profiles"]}
        self.assertEqual(listed["pk"]["factors"]["visibility"]["high"], 400)
        self.assertEqual(listed["ae"]["factors"]["visibility"]["high"], 500)  # other regions keep theirs

    def test_a_change_reaches_planning_at_once(self):
        row = self.calibrate(thresholds={"heat": {"high": 44}})
        self.assertEqual(calibration.resolve(regions.PAKISTAN).heat.high, 44)
        with self.captureOnCommitCallbacks(execute=True):
            row.thresholds = {"heat": {"high": 46}}
            row.save()
        self.assertEqual(calibration.resolve(regions.PAKISTAN).heat.high, 46)
        with self.captureOnCommitCallbacks(execute=True):
            RegionCalibration.objects.all().delete()  # the admin's bulk delete
        self.assertEqual(calibration.resolve(regions.PAKISTAN).heat.high, 45)

    def test_a_bad_row_never_breaks_planning(self):
        RegionCalibration.objects.bulk_create(
            [RegionCalibration(region="pk", reason="x", thresholds={"heat": {"high": 1}})]
        )  # skips validation, as a hand-edited row would
        with self.assertLogs("routing.calibration", "ERROR"):
            self.assertIs(calibration.resolve(regions.PAKISTAN), regions.PAKISTAN)

    def test_the_model_validates_too(self):
        row = RegionCalibration(region="pk", reason="x", thresholds={"flood": {"severe": 10}})
        with self.assertRaises(ValidationError):
            row.full_clean()


class AdminForm(TestCase):
    def form(self, **data):
        return RegionCalibrationForm(data={"region": "pk", "reason": "Pilot: M-2 fog closures", **data})

    def test_stores_only_the_fields_filled_in(self):
        form = self.form(visibility__high="400", visibility__no_travel="80")
        self.assertTrue(form.is_valid(), form.errors)
        row = form.save()
        self.assertEqual(row.thresholds, {"visibility": {"high": 400.0, "no_travel": 80.0}})
        again = RegionCalibrationForm(instance=row)
        self.assertEqual(again.initial["visibility__high"], 400.0)
        self.assertIn("PK 500", again.fields["visibility__high"].help_text)  # the default, for comparison

    def test_explains_what_is_wrong(self):
        form = self.form(visibility__high="1500")
        self.assertFalse(form.is_valid())
        self.assertIn("must fall from Moderate to No travel", str(form.errors))
        self.assertFalse(self.form(reason="").is_valid())  # a reason is required


@override_settings(ADMIN_URL="admin/", ADMIN_REQUIRE_MFA=True)
class AdminPages(TestCase):
    def test_staff_only(self):
        url = "/admin/routing/regioncalibration/add/"
        self.client.force_login(make_user("someone@indus.pk"))
        self.assertNotEqual(self.client.get(url).status_code, 200)
        staff = make_user("ops@lanecast.app", is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        with mock.patch("accounts.admin_site.has_mfa", return_value=True):
            self.assertEqual(self.client.get(url).status_code, 200)
            res = self.client.post(url, {"region": "sa", "reason": "Pilot", "heat__severe": "51"})
        self.assertEqual(res.status_code, 302)
        row = RegionCalibration.objects.get()
        self.assertEqual((row.thresholds, row.updated_by), ({"heat": {"severe": 51.0}}, staff))
