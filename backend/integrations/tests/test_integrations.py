"""API keys and webhooks: who may make them, what a key may do, and how events go out safely."""

from __future__ import annotations

import hashlib
import hmac
import json
import socket
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from alerts.tests.test_alerts import plan_with
from billing.models import Subscription
from fleet.models import RoadReport, Trip
from integrations import delivery, events, keys
from integrations.models import ApiKey, Webhook
from integrations.tasks import deliver
from orgs.models import Membership
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle

PUBLIC = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]
PRIVATE = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))]


def resolves(infos):
    return mock.patch("integrations.delivery.socket.getaddrinfo", return_value=infos)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk")
        self.org = make_org(self.owner)
        self.vehicle = make_vehicle(self.org)
        self.client.force_login(self.owner)

    def url(self, suffix: str) -> str:
        return f"/api/orgs/{self.org.pk}{suffix}"

    def post(self, path, data=None):
        return self.client.post(path, data or {}, content_type="application/json")

    def make_key(self, access="read") -> str:
        res = self.post(self.url("/api-keys"), {"name": "TMS sync", "access": access})
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()["key"]

    def api(self, method, path, key, data=None):
        kwargs = {"HTTP_AUTHORIZATION": f"Bearer {key}"}
        if data is not None:
            kwargs.update(data=json.dumps(data), content_type="application/json")
        self.client.logout()  # the API never rides on a session
        return getattr(self.client, method)(f"/api/v1{path}", **kwargs)


class Keys(Base):
    def test_shown_once_stored_as_a_digest(self):
        raw = self.make_key()
        key = ApiKey.objects.get()
        self.assertTrue(raw.startswith(key.prefix + "_"))
        self.assertEqual(key.digest, hashlib.sha256(raw.encode()).hexdigest())
        self.assertNotIn(raw, json.dumps(self.client.get(self.url("/api-keys")).json()))

    def test_only_owners_on_plans_with_the_api(self):
        self.client.force_login(add_member(self.org, "disp@indus.pk", Role.DISPATCHER))
        self.assertEqual(self.post(self.url("/api-keys"), {"name": "x"}).status_code, 403)
        self.client.force_login(self.owner)
        Subscription.objects.filter(organization=self.org).update(
            plan="starter", status="active", current_period_end=timezone.now() + timedelta(days=30)
        )
        self.assertEqual(self.post(self.url("/api-keys"), {"name": "x"}).status_code, 402)

    def test_revoked_keys_stop_working(self):
        raw = self.make_key()
        self.assertEqual(self.api("get", "/trips", raw).status_code, 200)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.delete(self.url(f"/api-keys/{ApiKey.objects.get().pk}")).status_code, 204)
        self.assertEqual(self.api("get", "/trips", raw).status_code, 401)


class PublicApi(Base):
    def setUp(self):
        super().setUp()
        self.trip = make_trip(self.org, self.vehicle, reference="PO-1")
        other = make_org(make_user("boss@khyber.pk"), name="Khyber Haulage")
        self.foreign = make_trip(other, make_vehicle(other, "KHI-1"))

    def test_reads_only_its_own_company(self):
        raw = self.make_key()
        listed = self.api("get", "/trips", raw).json()
        self.assertEqual([t["id"] for t in listed["results"]], [str(self.trip.pk)])
        self.assertEqual(self.api("get", f"/trips/{self.trip.pk}", raw).status_code, 200)
        self.assertEqual(self.api("get", f"/trips/{self.foreign.pk}", raw).status_code, 404)
        self.assertEqual(self.api("get", "/vehicles", raw).json()["results"][0]["registration"], "LES-1234")

    def test_bad_keys(self):
        for header in ("Bearer nope", "Bearer lc_123_abc", "Bearer", "Bearer a b"):
            self.client.logout()
            res = self.client.get("/api/v1/trips", HTTP_AUTHORIZATION=header)
            self.assertEqual(res.status_code, 401, header)
        self.assertEqual(self.client.get("/api/v1/trips").status_code, 401)  # nothing sent

    def test_a_session_is_not_a_key(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/api/v1/trips").status_code, 401)

    def test_read_keys_cannot_write(self):
        raw = self.make_key("read")
        body = {
            "origin": {"label": "Karachi", "lat": 24.86, "lon": 67.0},
            "destination": {"label": "Lahore", "lat": 31.55, "lon": 74.35},
            "departure": (timezone.now() + timedelta(hours=3)).isoformat(),
            "vehicle": str(self.vehicle.pk),
        }
        self.assertEqual(self.api("post", "/trips", raw, body).status_code, 403)
        self.assertEqual(self.api("post", f"/trips/{self.trip.pk}/plan", raw, {}).status_code, 403)

    def test_write_keys_create_and_plan(self):
        raw = self.make_key("write")
        trip = Trip.objects.get(pk=self.trip.pk)
        body = {
            "origin": {"label": trip.origin_label, "lat": trip.origin_lat, "lon": trip.origin_lon},
            "destination": {"label": trip.destination_label, "lat": trip.destination_lat, "lon": trip.destination_lon},
            "departure": (timezone.now() + timedelta(hours=3)).isoformat(),
            "vehicle": str(self.vehicle.pk),
            "reference": "API-7",
        }
        res = self.api("post", "/trips", raw, body)
        self.assertEqual(res.status_code, 201, res.content)
        created = Trip.objects.get(reference="API-7")
        self.assertEqual(created.organization, self.org)
        with mock.patch("routing.planner.plan", return_value=plan_with([0, 1])):
            res = self.api("post", f"/trips/{created.pk}/plan", raw, {})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIsNotNone(Trip.objects.get(pk=created.pk).summary)

    def test_another_companys_vehicle_is_refused(self):
        raw = self.make_key("write")
        body = {
            "origin": {"label": "A", "lat": 24.8, "lon": 67.0},
            "destination": {"label": "B", "lat": 31.5, "lon": 74.3},
            "departure": (timezone.now() + timedelta(hours=3)).isoformat(),
            "vehicle": str(self.foreign.vehicle_id),
        }
        self.assertEqual(self.api("post", "/trips", raw, body).status_code, 400)

    def test_a_lapsed_plan_stops_the_api(self):
        raw = self.make_key()
        Subscription.objects.filter(organization=self.org).update(
            plan="starter", status="active", current_period_end=timezone.now() + timedelta(days=30)
        )
        self.assertEqual(self.api("get", "/trips", raw).status_code, 402)


class Addresses(TestCase):
    def test_static_rules(self):
        for url in (
            "http://hooks.example.com/x",
            "https://user:pw@hooks.example.com/x",
            "https://hooks.example.com:22/x",
            "https://10.0.0.5/x",
            "https://[::1]/x",
            "https://localhost/x",
            "https://db.internal/x",
            "https://intranet/x",
        ):
            with self.assertRaises(delivery.Refused, msg=url):
                delivery.check_url(url)
        self.assertEqual(
            delivery.check_url("https://hooks.example.com:8443/in?a=1"), ("hooks.example.com", 8443, "/in?a=1")
        )

    def test_hosts_that_resolve_to_private_addresses(self):
        with resolves(PRIVATE), self.assertRaises(delivery.Refused):
            delivery.public_address("hooks.example.com", 443)
        with resolves(PUBLIC + PRIVATE), self.assertRaises(delivery.Refused):
            delivery.public_address("hooks.example.com", 443)  # any private answer is enough to refuse
        with resolves(PUBLIC):
            self.assertEqual(delivery.public_address("hooks.example.com", 443), "93.184.215.14")


class Sending(TestCase):
    def test_signed_and_sent_to_the_checked_address(self):
        reply = mock.Mock(status=204)
        with resolves(PUBLIC), mock.patch("integrations.delivery.urllib3.HTTPSConnectionPool") as pool_cls:
            pool_cls.return_value.urlopen.return_value = reply
            delivery.post("https://hooks.example.com/in", "whsec_test", "trip.started", {"a": 1})
        args, kwargs = pool_cls.call_args
        self.assertEqual(args[0], "93.184.215.14")  # connect to the address we checked…
        self.assertEqual((kwargs["server_hostname"], kwargs["assert_hostname"]), ("hooks.example.com",) * 2)
        self.assertEqual(kwargs["cert_reqs"], "CERT_REQUIRED")  # …and still verify the name
        method, path = pool_cls.return_value.urlopen.call_args.args
        sent = pool_cls.return_value.urlopen.call_args.kwargs
        self.assertEqual((method, path, sent["redirect"]), ("POST", "/in", False))
        sig = dict(p.split("=", 1) for p in sent["headers"]["Lanecast-Signature"].split(","))
        expected = hmac.new(b"whsec_test", f"{sig['t']}.".encode() + sent["body"], hashlib.sha256).hexdigest()
        self.assertEqual(sig["v1"], expected)
        self.assertEqual(json.loads(sent["body"])["type"], "trip.started")

    def test_answers(self):
        def answer(status):
            with resolves(PUBLIC), mock.patch("integrations.delivery.urllib3.HTTPSConnectionPool") as pool_cls:
                pool_cls.return_value.urlopen.return_value = mock.Mock(status=status)
                return delivery.post("https://hooks.example.com/in", "s", "ping", {})

        self.assertEqual(answer(200).status, 200)
        with self.assertRaises(delivery.Failed):
            answer(503)
        with self.assertRaises(delivery.Failed):
            answer(429)
        with self.assertRaises(delivery.Refused):
            answer(404)
        with self.assertRaises(delivery.Refused):
            answer(301)  # redirects aren't followed


class Webhooks(Base):
    def make_hook(self, events=("trip.started",)) -> dict:
        with resolves(PUBLIC):
            res = self.post(self.url("/webhooks"), {"url": "https://hooks.example.com/in", "events": list(events)})
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()

    def test_secret_shown_on_create_and_rotate_only(self):
        made = self.make_hook()
        self.assertTrue(made["secret"].startswith("whsec_"))
        self.assertNotIn("secret", self.client.get(self.url("/webhooks")).json()[0])
        rotated = self.post(self.url(f"/webhooks/{made['id']}/rotate")).json()
        self.assertNotEqual(rotated["secret"], made["secret"])

    def test_addresses_are_checked_when_saved(self):
        with resolves(PRIVATE):
            res = self.post(self.url("/webhooks"), {"url": "https://hooks.example.com/in", "events": ["trip.started"]})
        self.assertEqual(res.status_code, 400)
        res = self.post(self.url("/webhooks"), {"url": "http://hooks.example.com/in", "events": ["trip.started"]})
        self.assertEqual(res.status_code, 400)
        with resolves(PUBLIC):
            res = self.post(self.url("/webhooks"), {"url": "https://hooks.example.com/in", "events": ["trip.exploded"]})
        self.assertEqual(res.status_code, 400)

    def test_events_reach_only_subscribed_hooks_after_commit(self):
        self.make_hook(events=["trip.started"])
        self.make_hook(events=["road_report.created"])
        drv = add_member(self.org, "drv@indus.pk", Role.DRIVER)
        driver = make_driver(self.org, membership=Membership.objects.get(user=drv))
        trip = make_trip(self.org, self.vehicle, driver=driver)
        self.client.force_login(drv)
        with mock.patch("integrations.tasks.deliver.delay") as send, mock.patch("alerts.tasks.recheck_trip.delay"):
            with self.captureOnCommitCallbacks(execute=True):
                res = self.post(self.url(f"/trips/{trip.pk}/progress"), {"status": "in_progress"})
        self.assertEqual(res.status_code, 200, res.content)
        [(hook_id, event, data)] = [c.args for c in send.call_args_list]
        self.assertEqual(event, "trip.started")
        self.assertEqual(data["trip"]["id"], str(trip.pk))
        self.assertEqual(Webhook.objects.get(pk=hook_id).events, ["trip.started"])

    def test_a_report_event(self):
        self.make_hook(events=["road_report.created"])
        trip = make_trip(self.org, self.vehicle, status=Trip.Status.IN_PROGRESS)
        with (
            mock.patch("integrations.tasks.deliver.delay") as send,
            mock.patch("alerts.tasks.notify_road_report.delay"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                self.post(self.url(f"/trips/{trip.pk}/report"), {"kind": "closed"})
        self.assertEqual(send.call_args.args[1], "road_report.created")
        self.assertEqual(send.call_args.args[2]["report"]["kind"], RoadReport.Kind.CLOSED)

    def test_failures_switch_a_hook_off(self):
        hook = Webhook.objects.get(pk=self.make_hook()["id"])
        Webhook.objects.filter(pk=hook.pk).update(failures=Webhook.MAX_FAILURES - 1)
        with mock.patch("integrations.delivery.post", side_effect=delivery.Refused("404")):
            self.assertEqual(deliver.apply(args=[str(hook.pk), "trip.started", {}]).get(), "refused")
        hook.refresh_from_db()
        self.assertFalse(hook.is_active)
        self.assertEqual(hook.last_status, "refused: 404")
        self.assertEqual(events.emit(self.org.pk, "trip.started", {}), 0)  # off: nothing more is queued

    def test_a_success_clears_the_count(self):
        hook = Webhook.objects.get(pk=self.make_hook()["id"])
        Webhook.objects.filter(pk=hook.pk).update(failures=3)
        with mock.patch("integrations.delivery.post", return_value=delivery.Result(200)):
            deliver.apply(args=[str(hook.pk), "trip.started", {}])
        hook.refresh_from_db()
        self.assertEqual((hook.failures, hook.last_status), (0, "200"))

    def test_test_ping(self):
        hook = self.make_hook()
        with mock.patch("integrations.delivery.post", side_effect=delivery.Failed("timeout")):
            self.assertEqual(
                self.post(self.url(f"/webhooks/{hook['id']}/test")).json(), {"ok": False, "status": "timeout"}
            )

    def test_principal(self):
        key = ApiKey(prefix="lc_x", digest="d", name="n", organization=self.org)
        self.assertTrue(keys.KeyPrincipal(key).is_authenticated)
