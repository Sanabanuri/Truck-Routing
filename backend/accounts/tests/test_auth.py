"""Sign-up, email verification, login, 2FA and password reset through allauth's headless API."""

from __future__ import annotations

import re

from allauth.mfa.totp.internal.auth import (
    TOTP,
    format_hotp_value,
    generate_totp_secret,
    hotp_value,
    yield_hotp_counters_from_time,
)
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings

from accounts.models import User
from orgs.tests.helpers import PASSWORD, make_user

AUTH = "/api/auth/browser/v1"


def code_in(message) -> str:
    match = re.search(r"^\s*([A-Z0-9]{4}-?[A-Z0-9]{4})\s*$", message.body, re.MULTILINE)
    assert match, message.body
    return match.group(1)


def pending(resp) -> set[str]:
    return {f["id"] for f in resp.json()["data"]["flows"] if f.get("is_pending")}


class SignupAndVerify(TestCase):
    def setUp(self):
        cache.clear()

    def post(self, path, body):
        return self.client.post(f"{AUTH}{path}", body, content_type="application/json")

    def test_signup_needs_the_emailed_code_before_signing_in(self):
        resp = self.post("/auth/signup", {"email": "Owner@Indus.PK", "password": PASSWORD})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(pending(resp), {"verify_email"})
        self.assertEqual(User.objects.get().email, "owner@indus.pk")
        self.assertIsNone(self.client.get("/api/me").json()["user"])

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Lanecast", mail.outbox[0].subject)
        self.assertNotIn("localhost", mail.outbox[0].body)
        resp = self.post("/auth/email/verify", {"key": code_in(mail.outbox[0])})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["meta"]["is_authenticated"])
        self.assertEqual(self.client.get("/api/me").json()["user"]["email"], "owner@indus.pk")

    def test_wrong_code_is_refused(self):
        self.post("/auth/signup", {"email": "a@indus.pk", "password": PASSWORD})
        resp = self.post("/auth/email/verify", {"key": "WRONG1"})
        self.assertEqual(resp.status_code, 400)
        self.assertIsNone(self.client.get("/api/me").json()["user"])

    def test_weak_passwords_are_refused(self):
        for pw in ("short1", "password123", "1234567890123"):
            resp = self.post("/auth/signup", {"email": "a@indus.pk", "password": pw})
            self.assertEqual(resp.status_code, 400, pw)
        self.assertFalse(User.objects.exists())

    def test_existing_address_is_not_revealed(self):
        make_user("taken@indus.pk")
        resp = self.post("/auth/signup", {"email": "TAKEN@indus.pk", "password": PASSWORD})
        # Same answer as a fresh signup; the owner of the address gets a notice instead.
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(User.objects.filter(email__iexact="taken@indus.pk").count(), 1)

    @override_settings(SIGNUP_OPEN=False)
    def test_signup_can_be_closed(self):
        resp = self.post("/auth/signup", {"email": "a@indus.pk", "password": PASSWORD})
        self.assertEqual(resp.status_code, 403)


class Login(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("dispatch@indus.pk")

    def login(self, password=PASSWORD, email="dispatch@indus.pk"):
        return self.client.post(
            f"{AUTH}/auth/login", {"email": email, "password": password}, content_type="application/json"
        )

    def test_login_and_logout(self):
        resp = self.login(email="Dispatch@Indus.pk")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.client.get("/api/me").json()["user"]["email"], "dispatch@indus.pk")
        self.client.delete(f"{AUTH}/auth/session")
        self.assertIsNone(self.client.get("/api/me").json()["user"])

    def test_wrong_password(self):
        self.assertEqual(self.login(password="Not-the-password-1").status_code, 400)
        self.assertIsNone(self.client.get("/api/me").json()["user"])

    def test_unverified_address_must_verify_first(self):
        make_user("new@indus.pk", verified=False)
        resp = self.login(email="new@indus.pk")
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(pending(resp), {"verify_email"})

    def test_second_factor_is_required_once_enabled(self):
        secret = generate_totp_secret()
        TOTP.activate(self.user, secret)
        resp = self.login()
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(pending(resp), {"mfa_authenticate"})
        self.assertIsNone(self.client.get("/api/me").json()["user"])

        bad = self.client.post(f"{AUTH}/auth/2fa/authenticate", {"code": "000000"}, content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        code = format_hotp_value(hotp_value(secret, next(yield_hotp_counters_from_time())))
        ok = self.client.post(f"{AUTH}/auth/2fa/authenticate", {"code": code}, content_type="application/json")
        self.assertEqual(ok.status_code, 200)
        self.assertIsNotNone(self.client.get("/api/me").json()["user"])

    @override_settings(ACCOUNT_RATE_LIMITS={"login_failed": "3/5m/key"})
    def test_repeated_failures_lock_the_account_briefly(self):
        for _ in range(3):
            self.login(password="Not-the-password-1")
        resp = self.login()  # even the right password waits out the lock
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["errors"][0]["code"], "too_many_login_attempts")
        self.assertIsNone(self.client.get("/api/me").json()["user"])


class PasswordReset(TestCase):
    def setUp(self):
        cache.clear()
        make_user("driver@indus.pk")

    def post(self, path, body):
        return self.client.post(f"{AUTH}{path}", body, content_type="application/json")

    def test_reset_by_emailed_code(self):
        resp = self.post("/auth/password/request", {"email": "driver@indus.pk"})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(pending(resp), {"password_reset_by_code"})
        code = code_in(mail.outbox[-1])
        new = "Another-strong-pass-7"
        self.assertEqual(self.post("/auth/password/reset", {"key": code, "password": new}).status_code, 401)
        self.client.logout()
        resp = self.post("/auth/login", {"email": "driver@indus.pk", "password": new})
        self.assertEqual(resp.status_code, 200)

    def test_unknown_address_looks_the_same_and_sends_nothing(self):
        resp = self.post("/auth/password/request", {"email": "nobody@indus.pk"})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(mail.outbox, [])


class SessionEndpoint(TestCase):
    def test_me_sets_the_csrf_cookie_for_anonymous_visitors(self):
        resp = self.client.get("/api/me")
        self.assertEqual(resp.json(), {"user": None, "memberships": []})
        self.assertIn("lc_csrf", resp.cookies)

    def test_anonymous_cannot_change_profile(self):
        resp = self.client.patch("/api/me", {"full_name": "X"}, content_type="application/json")
        self.assertEqual(resp.status_code, 401)

    def test_profile_name_is_cleaned(self):
        user = make_user("a@indus.pk")
        self.client.force_login(user)
        resp = self.client.patch("/api/me", {"full_name": "  Ayesha   Malik "}, content_type="application/json")
        self.assertEqual(resp.json()["user"]["full_name"], "Ayesha Malik")
        resp = self.client.patch("/api/me", {"full_name": "Evil\u202eName"}, content_type="application/json")
        self.assertEqual(resp.status_code, 400)
        resp = self.client.patch("/api/me", {"email": "x@evil.pk"}, content_type="application/json")
        user.refresh_from_db()
        self.assertEqual(user.email, "a@indus.pk")

    def test_signed_in_writes_need_the_csrf_token(self):
        user = make_user("a@indus.pk")
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        body = {"name": "Indus Freight", "region": "pk"}
        self.assertEqual(client.post("/api/orgs", body, content_type="application/json").status_code, 403)
        token = client.get("/api/me").cookies["lc_csrf"].value
        resp = client.post("/api/orgs", body, content_type="application/json", headers={"X-CSRFToken": token})
        self.assertEqual(resp.status_code, 201)


class UserModel(TestCase):
    def test_email_is_unique_whatever_the_case(self):
        User.objects.create_user("Ops@Indus.pk", PASSWORD)
        self.assertEqual(User.objects.get().email, "ops@indus.pk")
        with self.assertRaises(IntegrityError):
            User.objects.create_user("OPS@indus.pk", PASSWORD)

    def test_superuser_and_display_name(self):
        admin = User.objects.create_superuser("root@indus.pk", PASSWORD)
        self.assertTrue(admin.is_staff and admin.is_superuser)
        self.assertEqual(admin.display_name, "root")
        with self.assertRaises(ValueError):
            User.objects.create_user("", PASSWORD)


class TotpSetup(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("ops@indus.pk")
        self.client.force_login(self.user)

    def test_qr_matches_the_offered_secret_and_activation_works(self):
        offer = self.client.get(f"{AUTH}/account/authenticators/totp")
        self.assertEqual(offer.status_code, 404)  # not active yet: allauth offers a secret
        secret = offer.json()["meta"]["secret"]
        qr = self.client.get("/api/me/totp-qr.svg")
        self.assertEqual(qr.status_code, 200)
        self.assertEqual(qr["Content-Type"], "image/svg+xml")
        self.assertEqual(qr["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", qr["Content-Security-Policy"])
        self.assertTrue(qr.content.startswith(b"<?xml") or b"<svg" in qr.content[:200])
        self.assertEqual(self.client.session["mfa.totp.secret"], secret)

        code = format_hotp_value(hotp_value(secret, next(yield_hotp_counters_from_time())))
        activate = f"{AUTH}/account/authenticators/totp"
        resp = self.client.post(activate, {"code": code}, content_type="application/json")
        self.assertEqual(resp.status_code, 401)  # turning 2FA on asks for the password again
        self.assertIn("reauthenticate", {f["id"] for f in resp.json()["data"]["flows"]})
        reauth = self.client.post(
            f"{AUTH}/auth/reauthenticate", {"password": PASSWORD}, content_type="application/json"
        )
        self.assertEqual(reauth.status_code, 200)
        resp = self.client.post(activate, {"code": code}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.client.get("/api/me/totp-qr.svg").status_code, 409)

    def test_qr_needs_a_session(self):
        self.client.logout()
        self.assertEqual(self.client.get("/api/me/totp-qr.svg").status_code, 403)
