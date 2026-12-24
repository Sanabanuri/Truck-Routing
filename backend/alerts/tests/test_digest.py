"""The morning digest: when it goes out, what it says, who gets it, and that it goes once."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from alerts import digest, push
from alerts.models import AlertPreference, Digest, PushSubscription
from alerts.tests.test_alerts import Base
from alerts.tests.test_push import ENDPOINT, KEY, browser_keys
from billing.models import Subscription
from orgs.models import Membership
from orgs.tests.helpers import add_member, make_org, make_trip, make_user, make_vehicle

# 05:30 in Karachi (UTC+5): the digest hour for Pakistani companies.
DIGEST_TIME = datetime(2026, 12, 25, 0, 30, tzinfo=UTC)


class Digests(Base):
    def setUp(self):
        super().setUp()
        self.trip.reference = "PO-7"
        self.trip.save()
        self.replan([0, 3, 1])  # Severe ahead
        calm = make_trip(self.org, self.vehicle, origin_label="Lahore", destination_label="Islamabad")
        self.replan([0, 0], trip=calm)
        make_trip(self.org, self.vehicle, destination_label="Quetta")  # not planned yet
        make_trip(self.org, self.vehicle, departure=timezone.now() + timedelta(days=3))  # not today

    def test_goes_out_in_the_companys_morning_once(self):
        self.assertEqual(digest.due(DIGEST_TIME), [self.org])
        self.assertEqual(digest.due(DIGEST_TIME + timedelta(hours=1)), [])  # 06:30 in Karachi
        self.assertEqual(digest.send(self.org), 1)
        self.assertEqual(digest.send(self.org), 0)  # already sent today
        self.assertEqual(len(mail.outbox), 1)
        record = Digest.objects.get()
        self.assertEqual((record.trips, record.recipients), (2, 1))
        self.assertEqual(str(digest.local_zone(self.org)), "Asia/Karachi")

    def test_worst_first_with_what_and_where(self):
        digest.send(self.org)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["owner@indus.pk"])
        self.assertEqual(msg.subject, "Today's trips: 1 at High risk or worse · Indus Freight")
        body = msg.body
        self.assertLess(body.index("Karachi → Lahore (PO-7)"), body.index("Lahore → Islamabad"))
        self.assertIn("Severe", body)
        self.assertIn("fog / low visibility", body)
        self.assertIn("Not checked yet: 1 trip(s)", body)
        self.assertIn("https://app.test/fleet", body)
        self.assertNotIn("Quetta", body)

    def test_only_the_fleet_team_and_only_if_they_want_it(self):
        add_member(self.org, "driver@indus.pk", "driver")
        add_member(self.org, "viewer@indus.pk", "viewer")
        safety = add_member(self.org, "safety@indus.pk", "safety")
        pref = AlertPreference.for_membership(Membership.objects.get(user=safety))
        pref.digest = False
        pref.save()
        digest.send(self.org)
        self.assertEqual([m.to for m in mail.outbox], [["owner@indus.pk"]])

    def test_nothing_to_say_sends_nothing(self):
        owner = make_user("quiet@khyber.pk")
        org = make_org(owner, name="Khyber Haulage")
        make_vehicle(org)
        self.assertEqual(digest.send(org), 0)
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(Digest.objects.filter(organization=org).exists())  # and won't try again today

    def test_only_on_plans_with_monitoring(self):
        Subscription.objects.filter(organization=self.org).update(
            plan="free", status="active", current_period_end=timezone.now() + timedelta(days=30)
        )
        self.assertEqual(digest.due(DIGEST_TIME), [])

    @override_settings(WEBPUSH_VAPID_PRIVATE_KEY=KEY)
    def test_a_short_version_reaches_their_devices(self):
        _, _, keys = browser_keys()
        PushSubscription.objects.create(user=self.owner, endpoint=ENDPOINT, language="ar", **keys)
        with mock.patch.object(push, "send") as send:
            digest.send(self.org)
        message = send.call_args.args[1]
        self.assertEqual(message["title"], "رحلات اليوم: 1 تحتاج انتباهًا")
        self.assertIn("Karachi → Lahore", message["body"])
        self.assertEqual((message["url"], message["dir"]), ("/fleet", "rtl"))

    def test_the_cron_command(self):
        out = StringIO()
        with mock.patch("django.utils.timezone.now", return_value=DIGEST_TIME):
            call_command("send_digests", stdout=out)
        self.assertIn("1 company due", out.getvalue())
