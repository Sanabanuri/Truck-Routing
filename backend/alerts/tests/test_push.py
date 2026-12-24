"""Browser push: which addresses we call, that only the browser can read a message, the API, and delivery."""

from __future__ import annotations

import json
import os
import time
from unittest import mock

import http_ece
from celery.exceptions import Retry
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from alerts import push
from alerts.models import Alert, AlertPreference, Delivery, PushSubscription
from alerts.tests.test_alerts import Base
from alerts.views import device_label
from orgs.models import Membership
from orgs.roles import Role
from orgs.tests.helpers import make_driver, make_user
from routing.providers import http

KEY = push.new_private_key()
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


def browser_keys() -> tuple[ec.EllipticCurvePrivateKey, bytes, dict]:
    """What a browser holds: its private key and auth secret, and the public half it shares."""
    key = ec.generate_private_key(ec.SECP256R1())
    secret = os.urandom(16)
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return key, secret, {"p256dh": push.b64url(point), "auth": push.b64url(secret)}


def accepted(status: int = 201):
    return mock.patch.object(http, "post", return_value=http.Reply(status, b""))


class Endpoints(TestCase):
    def test_only_known_push_services_over_https(self):
        good = [
            ENDPOINT,
            "https://updates.push.services.mozilla.com/wpush/v2/gAAA",
            "https://web.push.apple.com/QGuQ",
            "https://wns2-par02p.notify.windows.com/w/?token=x",
        ]
        bad = [
            "http://fcm.googleapis.com/fcm/send/abc",  # not https
            "https://fcm.googleapis.com.evil.example/fcm",  # look-alike host
            "https://evilfcm.googleapis.com.example/x",
            "https://localhost/push",
            "https://127.0.0.1/push",
            "https://169.254.169.254/latest/meta-data",  # cloud metadata
            "https://user:pw@fcm.googleapis.com/fcm/send/abc",  # credentials
            "https://fcm.googleapis.com:8443/fcm/send/abc",  # another port
            "https://fcm.googleapis.com",  # no path
            "https://fcm.googleapis.com:99999/x",  # not a port
            "ftp://fcm.googleapis.com/x",
            "",
        ]
        for url in good:
            self.assertTrue(push.allowed_endpoint(url), url)
        for url in bad:
            self.assertFalse(push.allowed_endpoint(url), url)

    def test_keys_must_be_a_real_point_and_a_16_byte_secret(self):
        _, _, keys = browser_keys()
        self.assertTrue(push.valid_keys(keys["p256dh"], keys["auth"]))
        self.assertFalse(push.valid_keys(keys["p256dh"], push.b64url(b"short")))
        self.assertFalse(push.valid_keys(push.b64url(b"\x04" + b"\x01" * 64), keys["auth"]))  # not on the curve
        self.assertFalse(push.valid_keys("not base64 !!", keys["auth"]))


@override_settings(WEBPUSH_VAPID_PRIVATE_KEY=KEY, WEBPUSH_CONTACT="mailto:ops@lanecast.test")
class Sending(TestCase):
    def setUp(self):
        self.browser_key, self.secret, keys = browser_keys()
        self.target = push.Target(ENDPOINT, keys["p256dh"], keys["auth"])

    def test_only_the_browser_can_read_the_message(self):
        message = {"title": "Risk up to Severe", "body": "Karachi → Lahore"}
        with accepted() as post:
            push.send(self.target, message, urgency="high", topic="trip-1")
        body = post.call_args.kwargs["data"]
        self.assertNotIn(b"Karachi", body)
        plain = http_ece.decrypt(body, private_key=self.browser_key, auth_secret=self.secret, version="aes128gcm")
        self.assertEqual(json.loads(plain), message)
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(
            (headers["Content-Encoding"], headers["Urgency"], headers["Topic"]), ("aes128gcm", "high", "trip-1")
        )
        self.assertEqual(headers["TTL"], str(push.TTL_S))

    def test_the_vapid_token_is_signed_for_that_push_service(self):
        token = push.vapid_token(ENDPOINT, now=1_000_000)
        header, claims, signature = token.split(".")
        decoded = json.loads(push.b64url_decode(claims))
        self.assertEqual(
            decoded,
            {"aud": "https://fcm.googleapis.com", "exp": 1_000_000 + 12 * 3600, "sub": "mailto:ops@lanecast.test"},
        )
        raw = push.b64url_decode(signature)
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.b64url_decode(push.public_key()))
        public.verify(der, f"{header}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))  # raises if forged
        self.assertGreater(json.loads(push.b64url_decode(push.vapid_token(ENDPOINT).split(".")[1]))["exp"], time.time())

    def test_replies_decide_what_happens_next(self):
        for status, error in ((410, push.Gone), (404, push.Gone)):
            with accepted(status), self.assertRaises(error):
                push.send(self.target, {"title": "x"})
        for status, transient in ((429, True), (503, True), (400, False), (413, False), (403, False)):
            with accepted(status), self.assertRaises(push.PushError) as ctx:
                push.send(self.target, {"title": "x"})
            self.assertEqual(ctx.exception.transient, transient, status)

    def test_an_address_outside_the_push_services_is_never_called(self):
        target = push.Target("https://169.254.169.254/latest", self.target.p256dh, self.target.auth)
        with accepted() as post, self.assertRaises(push.PushError):
            push.send(target, {"title": "x"})
        post.assert_not_called()

    def test_messages_over_the_size_limit_are_refused(self):
        with accepted() as post, self.assertRaises(push.PushError):
            push.send(self.target, {"body": "x" * 4000})
        post.assert_not_called()

    def test_off_without_a_key(self):
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY=""):
            self.assertFalse(push.enabled())
            self.assertEqual(push.public_key(), "")
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY="not-a-key"):
            self.assertFalse(push.enabled())


@override_settings(WEBPUSH_VAPID_PRIVATE_KEY=KEY)
class Api(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("sana@indus.pk")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        _, _, self.keys = browser_keys()

    def subscribe(self, endpoint=ENDPOINT, client=None, **extra):
        body = {"endpoint": endpoint, "keys": self.keys, "language": "ur", **extra}
        return (client or self.client).post(
            "/api/push/subscriptions", body, format="json", HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14) Chrome/131"
        )

    def test_config_gives_the_public_key(self):
        res = self.client.get("/api/push/config")
        self.assertEqual(res.json(), {"enabled": True, "public_key": push.public_key()})
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY=""):
            self.assertEqual(self.client.get("/api/push/config").json(), {"enabled": False, "public_key": ""})
        self.assertEqual(APIClient().get("/api/push/config").status_code, 403)

    def test_subscribe_then_refresh_without_showing_the_endpoint(self):
        first = self.subscribe()
        self.assertEqual(first.status_code, 201)
        self.assertNotIn("endpoint", first.json())
        self.assertEqual((first.json()["device"], first.json()["language"]), ("Chrome on Android", "ur"))
        _, _, self.keys = browser_keys()  # the browser rotated its keys
        again = self.subscribe(language="ar")
        self.assertEqual(again.status_code, 200)
        sub = PushSubscription.objects.get()
        self.assertEqual((sub.p256dh, sub.language), (self.keys["p256dh"], "ar"))
        listed = self.client.get("/api/push/subscriptions").json()
        self.assertEqual([d["id"] for d in listed], [sub.pk])
        self.assertNotIn(ENDPOINT, json.dumps(listed))

    def test_refuses_addresses_that_are_not_push_services(self):
        for url in ("http://127.0.0.1:6379/", "https://169.254.169.254/latest", "https://example.com/push"):
            res = self.subscribe(url)
            self.assertEqual(res.status_code, 400, url)
            self.assertIn("endpoint", res.json())
        self.keys = {"p256dh": "abc", "auth": "def"}
        self.assertEqual(self.subscribe().status_code, 400)
        self.assertFalse(PushSubscription.objects.exists())

    def test_off_when_the_server_has_no_key(self):
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY=""):
            self.assertEqual(self.subscribe().status_code, 409)

    def test_people_only_see_and_remove_their_own_devices(self):
        sub_id = self.subscribe().json()["id"]
        other = APIClient()
        other.force_authenticate(make_user("rival@else.pk"))
        self.assertEqual(other.get("/api/push/subscriptions").json(), [])
        self.assertEqual(other.delete(f"/api/push/subscriptions/{sub_id}").status_code, 404)
        self.assertEqual(other.post(f"/api/push/subscriptions/{sub_id}/test").status_code, 404)
        self.assertTrue(PushSubscription.objects.filter(pk=sub_id).exists())
        self.assertEqual(self.client.delete(f"/api/push/subscriptions/{sub_id}").status_code, 204)
        self.assertFalse(PushSubscription.objects.exists())

    def test_a_browser_shared_by_two_accounts_belongs_to_the_last_one(self):
        self.subscribe()
        other = APIClient()
        other.force_authenticate(make_user("second@indus.pk"))
        self.assertEqual(self.subscribe(client=other).status_code, 200)
        self.assertEqual(PushSubscription.objects.get().user.email, "second@indus.pk")
        self.assertEqual(self.client.get("/api/push/subscriptions").json(), [])

    def test_at_most_ten_devices(self):
        for i in range(12):
            _, _, self.keys = browser_keys()
            self.subscribe(f"{ENDPOINT}-{i}")
        self.assertEqual(PushSubscription.objects.filter(user=self.user).count(), 10)
        self.assertFalse(PushSubscription.objects.filter(endpoint=f"{ENDPOINT}-0").exists())  # the oldest went

    def test_a_test_message_in_the_devices_language(self):
        sub_id = self.subscribe().json()["id"]
        with mock.patch.object(push, "send") as send:
            self.assertEqual(self.client.post(f"/api/push/subscriptions/{sub_id}/test").status_code, 204)
        message = send.call_args.args[1]
        self.assertEqual((message["lang"], message["dir"]), ("ur", "rtl"))
        self.assertIsNotNone(PushSubscription.objects.get().last_sent_at)
        with mock.patch.object(push, "send", side_effect=push.PushError("HTTP 503", transient=True)):
            self.assertEqual(self.client.post(f"/api/push/subscriptions/{sub_id}/test").status_code, 502)
        with mock.patch.object(push, "send", side_effect=push.Gone("HTTP 410")):
            self.assertEqual(self.client.post(f"/api/push/subscriptions/{sub_id}/test").status_code, 410)
        self.assertFalse(PushSubscription.objects.exists())

    def test_device_names(self):
        cases = {
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit Version/18.1 Mobile Safari/604.1": (
                "Safari on iPhone"
            ),
            "Mozilla/5.0 (Windows NT 10.0) AppleWebKit Chrome/131 Safari/537.36 Edg/131": "Edge on Windows",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.6; rv:133.0) Gecko/20100101 Firefox/133.0": "Firefox on Mac",
            "curl/8.0": "Browser",
        }
        for ua, label in cases.items():
            self.assertEqual(device_label(ua), label, ua)


@override_settings(WEBPUSH_VAPID_PRIVATE_KEY=KEY)
class Delivering(Base):
    def setUp(self):
        super().setUp()
        _, _, keys = browser_keys()
        self.sub = PushSubscription.objects.create(user=self.owner, endpoint=ENDPOINT, language="ur", **keys)

    def raise_alert(self, levels_after=(0, 3)):
        self.replan([0])
        with self.captureOnCommitCallbacks(execute=True):
            self.replan(list(levels_after))
        return Alert.objects.latest("created_at")

    def test_alerts_reach_the_devices_in_their_language(self):
        with mock.patch.object(push, "send") as send:
            alert = self.raise_alert()
        target, message = send.call_args.args
        self.assertEqual(target.endpoint, ENDPOINT)
        self.assertEqual(message["title"], "خطرہ بڑھ کر شدید ہو گیا")
        self.assertIn("Karachi → Lahore", message["body"])
        self.assertEqual(
            (message["url"], message["dir"], message["tag"]), ("/fleet/alerts", "rtl", f"trip-{alert.trip_id}")
        )
        self.assertEqual(
            (send.call_args.kwargs["urgency"], send.call_args.kwargs["topic"]), ("high", alert.trip_id.hex)
        )
        d = alert.deliveries.get(channel=Delivery.Channel.PUSH)
        self.assertEqual((d.status, d.provider_id), ("sent", "1 device(s)"))

    def test_drivers_land_on_their_own_screen(self):
        driver_user = make_user("asif@indus.pk")
        membership = Membership.objects.create(organization=self.org, user=driver_user, role=Role.DRIVER)
        self.trip.driver = make_driver(self.org, membership=membership)
        self.trip.save()
        self.sub.user = driver_user
        self.sub.save()
        with mock.patch.object(push, "send") as send:
            self.raise_alert()
        self.assertEqual(send.call_args.args[1]["url"], "/driver")

    def test_no_push_when_turned_off_or_not_set_up(self):
        pref = AlertPreference.for_membership(Membership.objects.get(user=self.owner))
        pref.push = False
        pref.save()
        with mock.patch.object(push, "send") as send:
            alert = self.raise_alert()
        send.assert_not_called()
        self.assertFalse(alert.deliveries.filter(channel=Delivery.Channel.PUSH).exists())

    def test_no_push_without_a_server_key(self):
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY=""), mock.patch.object(push, "send") as send:
            alert = self.raise_alert()
        send.assert_not_called()
        self.assertFalse(alert.deliveries.filter(channel=Delivery.Channel.PUSH).exists())

    def test_a_dead_device_is_forgotten(self):
        with mock.patch.object(push, "send", side_effect=push.Gone("HTTP 410")):
            alert = self.raise_alert()
        self.assertFalse(PushSubscription.objects.exists())
        d = alert.deliveries.get(channel=Delivery.Channel.PUSH)
        self.assertEqual(d.status, "failed")

    def test_one_good_device_is_enough(self):
        _, _, keys = browser_keys()
        PushSubscription.objects.create(user=self.owner, endpoint=f"{ENDPOINT}-2", **keys)
        outcomes = iter([push.Gone("HTTP 410"), None])

        def send(*args, **kwargs):
            if (err := next(outcomes)) is not None:
                raise err

        with mock.patch.object(push, "send", side_effect=send):
            alert = self.raise_alert()
        self.assertEqual(alert.deliveries.get(channel=Delivery.Channel.PUSH).status, "sent")
        self.assertEqual(PushSubscription.objects.count(), 1)

    def test_a_busy_push_service_is_retried(self):
        with mock.patch.object(push, "send", side_effect=push.PushError("HTTP 503", transient=True)):
            with self.assertRaises(Retry):
                self.raise_alert()
        d = Delivery.objects.get(channel=Delivery.Channel.PUSH)
        self.assertEqual((d.status, d.error), ("pending", "no device took it"))


class KeyCommand(TestCase):
    def test_prints_a_working_key_pair(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("webpush_keys", stdout=out)
        private = out.getvalue().split("WEBPUSH_VAPID_PRIVATE_KEY=", 1)[1].split()[0]
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY=private):
            self.assertTrue(push.enabled())
            self.assertIn(push.public_key(), out.getvalue())
