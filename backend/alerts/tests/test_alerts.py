"""Trip monitoring: when alerts are raised, who gets them, how they leave the app, and who may see them."""

from __future__ import annotations

from datetime import timedelta
from smtplib import SMTPException
from unittest import mock

from celery.exceptions import Retry
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from alerts import services, tasks, texts, whatsapp
from alerts.models import Alert, AlertPreference, Delivery, Notification
from fleet import services as fleet_services
from fleet.models import Trip
from orgs.models import Membership
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle
from routing.providers import ProviderError, http


def _iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def plan_with(levels: list[int], *, start=None, factors=None) -> dict:
    """A planner result whose chosen route has one checkpoint per level, an hour apart."""
    start = start or timezone.now() + timedelta(hours=1)
    checkpoints = [
        {
            "index": i,
            "km": 50.0 * i,
            "eta": _iso(start + timedelta(hours=i)),
            "tz": "Asia/Karachi",
            "risk": {"level": lvl, "factors": factors or {"visibility": lvl, "wind": 0}},
        }
        for i, lvl in enumerate(levels)
    ]
    return {
        "region": {"code": "pk"},
        "recommendation": {"route_id": "route-0", "status": "ok", "headline": None, "ranking": ["route-0"]},
        "routes": [
            {
                "id": "route-0",
                "name": "Route A",
                "roads": ["M-2"],
                "distance_km": 375.0,
                "duration_hours": 5.0,
                "arrival": _iso(start + timedelta(hours=len(levels))),
                "origin_tz": "Asia/Karachi",
                "truck_aware": True,
                "summary": {"max_level": max(levels), "km_by_level": {}},
                "checkpoints": checkpoints,
            }
        ],
        "best_departure": None,
    }


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk", full_name="Sana Owner")
        self.org = make_org(self.owner)
        self.vehicle = make_vehicle(self.org)
        self.trip = make_trip(self.org, self.vehicle, region="pk")

    def replan(self, levels, trip=None, **kw):
        trip = trip or self.trip
        with mock.patch("routing.planner.plan", return_value=plan_with(levels, **kw)):
            fleet_services.plan_trip(trip)
        trip.refresh_from_db()
        return trip


class Watch(Base):
    def test_reports_the_first_worst_checkpoint_still_ahead(self):
        now = timezone.now()
        plan = plan_with([3, 1, 2, 2], start=now - timedelta(hours=1, minutes=30))  # km 0 already passed
        w = fleet_services.summarize(plan, now)["watch"]
        self.assertEqual((w["level"], w["km"], w["tz"]), (2, 100.0, "Asia/Karachi"))
        self.assertEqual(w["factors"], ["visibility"])

    def test_nothing_ahead_once_every_checkpoint_is_behind(self):
        plan = plan_with([2, 2], start=timezone.now() - timedelta(hours=5))
        summary = fleet_services.summarize(plan)
        self.assertIsNone(summary["watch"])
        self.assertIsNone(services.level_of(summary))

    def test_summaries_from_before_monitoring_fall_back_to_the_route(self):
        self.assertEqual(services.level_of({"route": {"max_level": 2}}), 2)
        self.assertIsNone(services.level_of(None))


class Raising(Base):
    def test_first_plan_raises_nothing(self):
        self.replan([3])
        self.assertFalse(Alert.objects.exists())

    def test_rise_notifies_dispatch_safety_and_the_trips_driver_only(self):
        dispatcher = add_member(self.org, "disp@indus.pk", Role.DISPATCHER)
        safety = add_member(self.org, "safety@indus.pk", Role.SAFETY)
        add_member(self.org, "viewer@indus.pk", Role.VIEWER)
        drv_user = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        other_drv = add_member(self.org, "drv2@indus.pk", Role.DRIVER)
        make_driver(self.org, name="Other", membership=Membership.objects.get(user=other_drv))
        self.trip.driver = make_driver(self.org, membership=Membership.objects.get(user=drv_user))
        self.trip.save()

        self.replan([0, 1])
        self.replan([0, 3])
        alert = Alert.objects.get()
        self.assertEqual(
            (alert.kind, alert.severity, alert.level_from, alert.level_to), ("risk_rose", "critical", 1, 3)
        )
        self.assertEqual(alert.watch["km"], 50.0)
        self.assertEqual(
            set(alert.notifications.values_list("user_id", flat=True)),
            {self.owner.pk, dispatcher.pk, safety.pk, drv_user.pk},
        )

    def test_small_or_downward_moves_are_quiet_until_risk_eases_from_high(self):
        self.replan([0])
        self.replan([0])  # unchanged
        self.replan([1])  # rose to moderate: info
        self.assertEqual(Alert.objects.get().severity, "info")
        self.replan([2])
        self.replan([1])  # eased from high
        kinds = list(Alert.objects.order_by("created_at").values_list("kind", "level_to"))
        self.assertEqual(kinds, [("risk_rose", 1), ("risk_rose", 2), ("risk_eased", 1)])
        self.replan([0])  # moderate to low: not worth a message
        self.assertEqual(Alert.objects.count(), 3)

    def test_flapping_levels_alert_once_in_the_quiet_period(self):
        self.replan([1])
        self.replan([2])
        self.replan([1])
        self.replan([2])
        self.assertEqual(Alert.objects.filter(kind="risk_rose", level_to=2).count(), 1)


@override_settings(WHATSAPP_PROVIDER="console")
class Delivering(Base):
    def setUp(self):
        super().setUp()
        self.driver = make_driver(self.org, language="ur", whatsapp_opt_in_at=timezone.now())
        self.trip.driver = self.driver
        self.trip.reference = "PO-7"
        self.trip.save()

    def raise_alert(self, levels_before=(0,), levels_after=(0, 3)):
        self.replan(list(levels_before))
        with self.captureOnCommitCallbacks(execute=True):
            self.replan(list(levels_after))
        return Alert.objects.latest("created_at")

    def test_email_and_whatsapp_go_out_once(self):
        with self.assertLogs("alerts.whatsapp", "INFO") as logs:
            alert = self.raise_alert()
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["owner@indus.pk"])
        self.assertIn("Severe risk ahead: Karachi → Lahore (PO-7)", msg.subject)
        self.assertIn("https://app.test/fleet/alerts", msg.body)
        self.assertIn("fog / low visibility", msg.body)
        line = logs.output[0]
        self.assertIn("+92••••••4567", line)
        self.assertNotIn("3001234567", line)  # the full number never reaches a log
        self.assertIn(texts.level(3, "ur"), line)
        statuses = set(alert.deliveries.values_list("channel", "status"))
        self.assertEqual(statuses, {("email", "sent"), ("whatsapp", "sent")})

        tasks.deliver_alert(str(alert.pk))  # a second run sends nothing new
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(alert.deliveries.count(), 2)

    def test_preferences_and_consent_decide_the_channels(self):
        pref = AlertPreference.for_membership(Membership.objects.get(user=self.owner))
        pref.email_level = 4
        pref.save()
        self.driver.whatsapp_opt_in_at = None
        self.driver.save()
        alert = self.raise_alert()
        self.assertEqual(alert.deliveries.count(), 0)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(alert.notifications.count(), 1)  # the in-app copy still arrives

    def test_moderate_rises_stay_in_the_app(self):
        alert = self.raise_alert(levels_after=(0, 1))
        self.assertEqual(alert.deliveries.count(), 0)

    def test_failed_sends_retry_then_give_up(self):
        with mock.patch("alerts.tasks.send_mail", side_effect=SMTPException("down")):
            with self.assertRaises(Retry):  # eager Celery surfaces the scheduled retry
                self.raise_alert()
        d = Delivery.objects.get(channel="email")
        self.assertEqual((d.status, d.attempts, d.error), ("pending", 1, "SMTPException"))
        for _ in range(3):
            with mock.patch("alerts.tasks.send_mail", side_effect=SMTPException("down")):
                try:
                    tasks.send_delivery.run(d.pk)
                except Retry:
                    pass
        d.refresh_from_db()
        self.assertEqual((d.status, d.attempts), ("failed", 4))


class WhatsAppMeta(TestCase):
    def send(self, reply=None, exc=None):
        with (
            override_settings(WHATSAPP_PROVIDER="meta", WHATSAPP_ACCESS_TOKEN="tok", WHATSAPP_PHONE_NUMBER_ID="123"),
            mock.patch.object(http, "post", return_value=reply, side_effect=exc) as post,
        ):
            return whatsapp.send_template("+923001234567", "lanecast_risk_alert", "ur", ["a\nb", "x" * 500]), post

    def test_posts_a_template_with_clean_parameters(self):
        msg_id, post = self.send(http.Reply(200, b'{"messages":[{"id":"wamid.1"}]}'))
        self.assertEqual(msg_id, "wamid.1")
        url, kwargs = post.call_args.args[0], post.call_args.kwargs
        self.assertEqual(url, "https://graph.facebook.com/v21.0/123/messages")
        self.assertEqual(kwargs["headers"], {"Authorization": "Bearer tok"})
        body = kwargs["json"]
        self.assertEqual((body["to"], body["template"]["language"]["code"]), ("923001234567", "ur"))
        params = [p["text"] for p in body["template"]["components"][0]["parameters"]]
        self.assertEqual(params[0], "a b")
        self.assertEqual(len(params[1]), whatsapp.PARAM_MAX)

    def test_tells_lasting_failures_from_passing_ones(self):
        for status, transient in ((400, False), (401, False), (429, True), (503, True)):
            with self.assertRaises(whatsapp.WhatsAppError) as caught:
                self.send(http.Reply(status, b'{"error":{"code":131026}}'))
            self.assertEqual(caught.exception.transient, transient, status)
        with self.assertRaises(whatsapp.WhatsAppError) as caught:
            self.send(exc=http.DeadlineExceeded("slow"))
        self.assertTrue(caught.exception.transient)
        self.assertNotIn("tok", str(caught.exception))


class Monitoring(Base):
    def test_due_trips_are_the_upcoming_and_the_ones_on_the_road(self):
        now = timezone.now()
        soon = self.trip  # departs in 6 h, never planned
        far = make_trip(self.org, self.vehicle, departure=now + timedelta(days=3))
        on_road = make_trip(self.org, self.vehicle, departure=now - timedelta(hours=5), status="in_progress")
        old_road = make_trip(self.org, self.vehicle, departure=now - timedelta(days=2), status="in_progress")
        fresh = make_trip(self.org, self.vehicle, planned_at=now - timedelta(minutes=5))
        done = make_trip(self.org, self.vehicle, status="completed")
        near_stale = make_trip(self.org, self.vehicle, planned_at=now - timedelta(minutes=12))
        later = make_trip(
            self.org, self.vehicle, departure=now + timedelta(hours=30), planned_at=now - timedelta(minutes=30)
        )
        later_stale = make_trip(
            self.org, self.vehicle, departure=now + timedelta(hours=30), planned_at=now - timedelta(minutes=70)
        )
        due = set(services.due_trips(now).values_list("pk", flat=True))
        self.assertEqual(due, {soon.pk, on_road.pk, near_stale.pk, later_stale.pk})
        self.assertTrue({far.pk, old_road.pk, fresh.pk, done.pk, later.pk}.isdisjoint(due))

    def test_on_road_trips_replan_from_their_real_departure(self):
        trip = make_trip(self.org, self.vehicle, departure=timezone.now() - timedelta(hours=5), status="in_progress")
        self.replan([1, 2], trip=trip, start=timezone.now())
        self.assertIsNotNone(trip.planned_at)
        trip.status = Trip.Status.PLANNED  # a planned trip may not be more than an hour late
        with self.assertRaises(ValidationError):
            fleet_services.plan_trip(trip)

    def test_recheck_task_and_command(self):
        with mock.patch("routing.planner.plan", return_value=plan_with([0])):
            self.assertEqual(tasks.recheck_due_trips(), 1)
        self.trip.refresh_from_db()
        self.assertIsNotNone(self.trip.planned_at)
        self.assertFalse(tasks.recheck_trip(str(self.trip.pk)))  # just checked: skipped

        Trip.objects.update(planned_at=timezone.now() - timedelta(hours=2))
        with mock.patch("routing.planner.plan", side_effect=ProviderError("down")):
            call_command("recheck_trips", stdout=mock.Mock(), stderr=mock.Mock())
        self.assertFalse(cache.get(f"alerts:recheck:{self.trip.pk}"))  # the lock is released after a failure

    def test_concurrent_recheck_is_refused(self):
        cache.add(f"alerts:recheck:{self.trip.pk}", 1)
        with mock.patch("routing.planner.plan") as plan:
            self.assertFalse(tasks.recheck_trip(str(self.trip.pk)))
        plan.assert_not_called()


class Api(Base):
    def setUp(self):
        super().setUp()
        self.replan([0])
        self.replan([2])
        self.client.force_login(self.owner)

    def url(self, suffix=""):
        return f"/api/orgs/{self.org.pk}{suffix}"

    def test_inbox_read_and_read_all(self):
        body = self.client.get(self.url("/alerts")).json()
        self.assertEqual(body["count"], 1)
        item = body["results"][0]
        self.assertEqual((item["alert"]["level_to"], item["alert"]["trip"]["origin"]), (2, "Karachi"))
        self.assertEqual(self.client.get(self.url("/alerts/unread-count")).json(), {"count": 1})
        self.assertEqual(self.client.post(self.url(f"/alerts/{item['id']}/read")).status_code, 200)
        self.assertEqual(self.client.get(self.url("/alerts?unread=1")).json()["count"], 0)
        self.replan([0], trip=self.trip)  # eased
        self.assertEqual(self.client.post(self.url("/alerts/read-all")).json(), {"updated": 1})

    def test_nobody_reads_another_persons_or_another_orgs_alerts(self):
        n = Notification.objects.get()
        viewer = add_member(self.org, "viewer@indus.pk", Role.VIEWER)
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(self.url("/alerts")).json()["count"], 0)
        self.assertEqual(self.client.post(self.url(f"/alerts/{n.pk}/read")).status_code, 404)

        outsider = make_user("x@other.pk")
        other_org = make_org(outsider, name="Other")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url("/alerts")).status_code, 404)
        resp = self.client.get(f"/api/orgs/{other_org.pk}/alerts")
        self.assertEqual(resp.json()["count"], 0)
        n.refresh_from_db()
        self.assertIsNone(n.read_at)

    def test_alert_settings(self):
        defaults = {"email": True, "email_level": 2, "push": True, "digest": True}
        self.assertEqual(self.client.get(self.url("/alert-settings")).json(), defaults)
        resp = self.client.patch(self.url("/alert-settings"), {"email_level": 3}, content_type="application/json")
        self.assertEqual(resp.json(), {**defaults, "email_level": 3})
        resp = self.client.patch(self.url("/alert-settings"), {"push": False}, content_type="application/json")
        self.assertEqual(resp.json(), {**defaults, "email_level": 3, "push": False})
        for bad in ({"email_level": 0}, {"email_level": 9}, {"email": "maybe"}):
            resp = self.client.patch(self.url("/alert-settings"), bad, content_type="application/json")
            self.assertEqual(resp.status_code, 400, bad)

    def test_trip_alert_history_follows_trip_visibility(self):
        self.assertEqual(len(self.client.get(self.url(f"/trips/{self.trip.pk}/alerts")).json()), 1)
        drv = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        self.client.force_login(drv)
        self.assertEqual(self.client.get(self.url(f"/trips/{self.trip.pk}/alerts")).status_code, 404)


class DriverProgress(TestCase):
    def setUp(self):
        cache.clear()
        owner = make_user("owner@indus.pk")
        self.org = make_org(owner)
        vehicle = make_vehicle(self.org)
        self.user = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        driver = make_driver(self.org, membership=Membership.objects.get(user=self.user))
        self.mine = make_trip(self.org, vehicle, driver=driver)
        self.other = make_trip(self.org, vehicle)
        self.client.force_login(self.user)

    def progress(self, trip, status):
        return self.client.post(
            f"/api/orgs/{self.org.pk}/trips/{trip.pk}/progress", {"status": status}, content_type="application/json"
        )

    def test_a_driver_starts_and_finishes_their_own_trip(self):
        with mock.patch("routing.planner.plan", return_value=plan_with([0])):
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.progress(self.mine, "in_progress").json()["status"], "in_progress")
        self.mine.refresh_from_db()
        self.assertIsNotNone(self.mine.planned_at)  # the road ahead is checked from the real start
        self.assertEqual(self.progress(self.mine, "in_progress").status_code, 400)
        self.assertEqual(self.progress(self.mine, "completed").status_code, 200)
        self.assertEqual(self.progress(self.mine, "planned").status_code, 400)

    def test_only_their_own_and_only_these_steps(self):
        self.assertEqual(self.progress(self.other, "in_progress").status_code, 404)
        self.assertEqual(self.progress(self.mine, "cancelled").status_code, 400)
        resp = self.client.patch(
            f"/api/orgs/{self.org.pk}/trips/{self.mine.pk}", {"status": "in_progress"}, content_type="application/json"
        )
        self.assertEqual(resp.status_code, 403)  # editing the trip stays with dispatch

    def test_viewers_cannot_move_trips(self):
        self.client.force_login(add_member(self.org, "v@indus.pk", Role.VIEWER))
        self.assertEqual(self.progress(self.other, "in_progress").status_code, 403)


class WhatsAppConsent(TestCase):
    def setUp(self):
        self.owner = make_user("owner@indus.pk")
        self.org = make_org(self.owner)
        self.client.force_login(self.owner)

    def save(self, body, pk=None):
        url = f"/api/orgs/{self.org.pk}/drivers" + (f"/{pk}" if pk else "")
        send = self.client.patch if pk else self.client.post
        return send(url, body, content_type="application/json")

    def test_consent_is_timestamped_and_tied_to_the_number(self):
        self.assertEqual(self.save({"name": "A", "whatsapp_opt_in": True}).status_code, 400)  # no phone
        d = self.save({"name": "A", "phone": "+923001234567", "whatsapp_opt_in": True, "language": "ur"}).json()
        self.assertIsNotNone(d["whatsapp_opt_in_at"])
        self.assertNotIn("whatsapp_opt_in", d)
        again = self.save({"name": "B", "whatsapp_opt_in": True}, d["id"]).json()
        self.assertEqual(again["whatsapp_opt_in_at"], d["whatsapp_opt_in_at"])  # first consent time is kept
        moved = self.save({"phone": "+923009999999"}, d["id"]).json()
        self.assertIsNone(moved["whatsapp_opt_in_at"])  # a new number needs new consent
        self.assertEqual(self.save({"language": "fr"}, d["id"]).status_code, 400)
