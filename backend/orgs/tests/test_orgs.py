"""Organizations, roles, members and invitations."""

from __future__ import annotations

import re
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from orgs.models import Invitation, Membership, Organization, hash_token
from orgs.roles import ROLE_PERMS, Perm, Role

from .helpers import add_member, make_driver, make_org, make_trip, make_user, make_vehicle


class ApiCase(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk", full_name="Sana Baloch")
        self.org = make_org(self.owner)
        self.client.force_login(self.owner)

    def as_user(self, user):
        self.client.force_login(user)

    def url(self, suffix="", org=None):
        return f"/api/orgs/{(org or self.org).pk}{suffix}"

    def get(self, path):
        return self.client.get(path)

    def post(self, path, body=None):
        return self.client.post(path, body or {}, content_type="application/json")

    def patch(self, path, body):
        return self.client.patch(path, body, content_type="application/json")


class Organizations(ApiCase):
    def test_creator_becomes_owner_and_sees_permissions(self):
        resp = self.post("/api/orgs", {"name": "  Gulf   Haulage ", "region": "ae"})
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["organization"]["name"], "Gulf Haulage")
        self.assertEqual(body["role"], "owner")
        self.assertEqual(set(body["permissions"]), {p.value for p in Perm})
        me = self.get("/api/me").json()
        self.assertEqual([m["organization"]["name"] for m in me["memberships"]], ["Gulf Haulage", "Indus Freight"])

    def test_names_are_validated(self):
        for name in ("", "   ", "Evil\nSubject", "x" * 121):
            self.assertEqual(self.post("/api/orgs", {"name": name}).status_code, 400, repr(name))
        self.assertEqual(self.post("/api/orgs", {"name": "A", "region": "xx"}).status_code, 400)

    @override_settings(MAX_OWNED_ORGS=2)
    def test_owned_organizations_are_capped(self):
        self.assertEqual(self.post("/api/orgs", {"name": "Two"}).status_code, 201)
        self.assertEqual(self.post("/api/orgs", {"name": "Three"}).status_code, 400)

    def test_owner_renames_but_others_cannot(self):
        self.assertEqual(
            self.patch(self.url(), {"name": "Indus Logistics"}).json()["organization"]["name"], "Indus Logistics"
        )
        for role in (Role.DISPATCHER, Role.SAFETY, Role.VIEWER, Role.DRIVER):
            self.as_user(add_member(self.org, f"{role}@indus.pk", role))
            self.assertEqual(self.get(self.url()).status_code, 200, role)
            self.assertEqual(self.patch(self.url(), {"name": "Mine now"}).status_code, 403, role)

    def test_strangers_get_404_not_403(self):
        self.as_user(make_user("stranger@else.pk"))
        for path in ("", "/members", "/invitations", "/vehicles", "/drivers", "/trips", "/templates"):
            self.assertEqual(self.get(self.url(path)).status_code, 404, path)
        self.assertEqual(self.get("/api/orgs/00000000-0000-0000-0000-000000000000").status_code, 404)
        self.assertEqual(self.get("/api/orgs/------------------------------------/members").status_code, 404)

    def test_anonymous_gets_403_everywhere(self):
        self.client.logout()
        self.assertEqual(self.get("/api/orgs").status_code, 403)
        self.assertEqual(self.get(self.url("/trips")).status_code, 403)

    def test_delete_needs_the_exact_name(self):
        self.assertEqual(self.post(self.url("/delete"), {"confirm": "indus freight"}).status_code, 400)
        self.as_user(add_member(self.org, "d@indus.pk", Role.DISPATCHER))
        self.assertEqual(self.post(self.url("/delete"), {"confirm": "Indus Freight"}).status_code, 403)
        self.as_user(self.owner)
        self.assertEqual(self.post(self.url("/delete"), {"confirm": "Indus Freight"}).status_code, 204)
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(Membership.objects.exists())

    def test_delete_takes_trips_and_their_alerts_with_it(self):
        from alerts.models import Alert, Notification
        from fleet.models import Trip, Vehicle

        trip = make_trip(self.org, make_vehicle(self.org))
        alert = Alert.objects.create(
            organization=self.org, trip=trip, kind="risk_rose", severity="warning", level_from=0, level_to=2
        )
        Notification.objects.create(alert=alert, user=self.owner)
        self.assertEqual(self.post(self.url("/delete"), {"confirm": "Indus Freight"}).status_code, 204)
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(Trip.objects.exists() or Vehicle.objects.exists() or Notification.objects.exists())


class Members(ApiCase):
    def setUp(self):
        super().setUp()
        self.dispatcher = add_member(self.org, "dispatch@indus.pk", Role.DISPATCHER)
        self.mine = Membership.objects.get(user=self.owner)
        self.theirs = Membership.objects.get(user=self.dispatcher)

    def test_list_marks_the_caller(self):
        rows = self.get(self.url("/members")).json()
        self.assertEqual(
            [(r["user"]["email"], r["is_you"]) for r in rows], [("owner@indus.pk", True), ("dispatch@indus.pk", False)]
        )

    def test_drivers_cannot_list_members(self):
        self.as_user(add_member(self.org, "drv@indus.pk", Role.DRIVER))
        self.assertEqual(self.get(self.url("/members")).status_code, 403)

    def test_only_owners_change_roles(self):
        resp = self.patch(self.url(f"/members/{self.theirs.pk}"), {"role": "safety"})
        self.assertEqual(resp.json()["role"], "safety")
        self.as_user(self.dispatcher)
        self.assertEqual(self.patch(self.url(f"/members/{self.mine.pk}"), {"role": "viewer"}).status_code, 403)
        self.assertEqual(self.patch(self.url(f"/members/{self.theirs.pk}"), {"role": "owner"}).status_code, 403)

    def test_the_last_owner_cannot_be_demoted_removed_or_leave(self):
        self.assertEqual(self.patch(self.url(f"/members/{self.mine.pk}"), {"role": "viewer"}).status_code, 400)
        self.assertEqual(self.client.delete(self.url(f"/members/{self.mine.pk}")).status_code, 400)
        self.assertEqual(self.post(self.url("/leave")).status_code, 400)
        # With a second owner, the first may step down.
        self.patch(self.url(f"/members/{self.theirs.pk}"), {"role": "owner"})
        self.assertEqual(self.patch(self.url(f"/members/{self.mine.pk}"), {"role": "viewer"}).status_code, 200)

    def test_removing_a_member_unlinks_their_driver_profile(self):
        driver = make_driver(self.org, membership=self.theirs)
        self.assertEqual(self.client.delete(self.url(f"/members/{self.theirs.pk}")).status_code, 204)
        driver.refresh_from_db()
        self.assertIsNone(driver.membership)

    def test_members_may_leave(self):
        self.as_user(self.dispatcher)
        self.assertEqual(self.post(self.url("/leave")).status_code, 204)
        self.assertEqual(self.get(self.url()).status_code, 404)

    def test_member_ids_from_another_org_are_404(self):
        other = make_org(make_user("other@else.pk"), name="Other")
        stranger = Membership.objects.get(organization=other)
        self.assertEqual(self.patch(self.url(f"/members/{stranger.pk}"), {"role": "viewer"}).status_code, 404)
        self.assertEqual(self.client.delete(self.url(f"/members/{stranger.pk}")).status_code, 404)
        self.assertEqual(self.client.delete(self.url("/members/not-a-number")).status_code, 404)


def link_token(message) -> str:
    match = re.search(r"/invite#([A-Za-z0-9_-]{40,})", message.body)
    assert match, message.body
    return match.group(1)


class Invitations(ApiCase):
    def invite(self, email="new@indus.pk", role="dispatcher"):
        # Mail goes out when the transaction commits; TestCase never commits, so run the hooks.
        with self.captureOnCommitCallbacks(execute=True):
            return self.post(self.url("/invitations"), {"email": email, "role": role})

    def resend(self, inv_id):
        with self.captureOnCommitCallbacks(execute=True):
            return self.post(self.url(f"/invitations/{inv_id}/resend"))

    def test_invite_emails_a_link_and_stores_only_a_hash(self):
        resp = self.invite("New@Indus.pk")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["email"], "new@indus.pk")
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["new@indus.pk"])
        self.assertIn("Indus Freight", msg.subject)
        self.assertIn("Sana Baloch", msg.body)
        token = link_token(msg)
        self.assertTrue(msg.body.count("https://app.test/invite#"))
        inv = Invitation.objects.get()
        self.assertIsNotNone(inv.sent_at)
        self.assertEqual(inv.token_hash, hash_token(token))
        self.assertNotIn(token, str(Invitation.objects.values().get()))

    def test_preview_then_accept_with_the_matching_account(self):
        self.invite()
        token = link_token(mail.outbox[0])
        self.client.logout()
        preview = self.post("/api/invitations/preview", {"token": token})
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["organization"], "Indus Freight")
        self.assertEqual(self.post("/api/invitations/accept", {"token": token}).status_code, 403)  # signed out

        self.as_user(make_user("someone@else.pk"))
        self.assertEqual(self.post("/api/invitations/accept", {"token": token}).status_code, 403)

        invitee = make_user("new@indus.pk")
        self.as_user(invitee)
        resp = self.post("/api/invitations/accept", {"token": token})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["role"], "dispatcher")
        self.assertTrue(Membership.objects.filter(user=invitee, organization=self.org, role="dispatcher").exists())
        # Used once only.
        self.assertEqual(self.post("/api/invitations/accept", {"token": token}).status_code, 400)
        self.assertEqual(self.post("/api/invitations/preview", {"token": token}).status_code, 404)

    def test_expired_and_unknown_tokens_fail_the_same_way(self):
        self.invite()
        token = link_token(mail.outbox[0])
        Invitation.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.as_user(make_user("new@indus.pk"))
        self.assertEqual(self.post("/api/invitations/accept", {"token": token}).status_code, 400)
        self.assertEqual(self.post("/api/invitations/preview", {"token": token}).status_code, 404)
        self.assertEqual(self.post("/api/invitations/preview", {"token": "x" * 43}).status_code, 404)
        self.assertEqual(self.post("/api/invitations/preview", {"token": "short"}).status_code, 400)

    def test_resending_replaces_the_link(self):
        inv_id = self.invite().json()["id"]
        old = link_token(mail.outbox[0])
        self.assertEqual(self.resend(inv_id).status_code, 200)
        new = link_token(mail.outbox[1])
        self.assertNotEqual(old, new)
        self.assertEqual(Invitation.objects.count(), 1)
        self.assertEqual(self.post("/api/invitations/preview", {"token": old}).status_code, 404)
        self.assertEqual(self.post("/api/invitations/preview", {"token": new}).status_code, 200)

    def test_cannot_invite_an_existing_member(self):
        add_member(self.org, "dispatch@indus.pk", Role.DISPATCHER)
        self.assertEqual(self.invite("DISPATCH@indus.pk").status_code, 400)

    def test_only_owners_invite_and_see_invitations(self):
        self.as_user(add_member(self.org, "dispatch@indus.pk", Role.DISPATCHER))
        self.assertEqual(self.invite().status_code, 403)
        self.assertEqual(self.get(self.url("/invitations")).status_code, 403)

    def test_revoke(self):
        inv_id = self.invite().json()["id"]
        token = link_token(mail.outbox[0])
        self.assertEqual(self.client.delete(self.url(f"/invitations/{inv_id}")).status_code, 204)
        self.assertEqual(self.post("/api/invitations/preview", {"token": token}).status_code, 404)
        self.assertEqual(self.get(self.url("/invitations")).json(), [])

    def test_invitations_of_another_org_are_out_of_reach(self):
        other_owner = make_user("other@else.pk")
        other = make_org(other_owner, name="Other")
        self.as_user(other_owner)
        inv_id = self.post(self.url("/invitations", org=other), {"email": "x@else.pk", "role": "viewer"}).json()["id"]
        self.as_user(self.owner)
        self.assertEqual(self.client.delete(self.url(f"/invitations/{inv_id}")).status_code, 404)
        self.assertEqual(self.post(self.url(f"/invitations/{inv_id}/resend")).status_code, 404)

    @override_settings(REST_FRAMEWORK={"DEFAULT_THROTTLE_RATES": {"invite": "2/hour"}})
    def test_sending_is_throttled(self):
        # The class reads its rate when instantiated, so override the cached THROTTLE_RATES too.
        from rest_framework.settings import api_settings
        from rest_framework.throttling import SimpleRateThrottle

        rates = SimpleRateThrottle.THROTTLE_RATES
        SimpleRateThrottle.THROTTLE_RATES = {**api_settings.DEFAULT_THROTTLE_RATES, "invite": "2/hour"}
        try:
            self.assertEqual(self.invite("a@x.pk").status_code, 201)
            self.assertEqual(self.invite("b@x.pk").status_code, 201)
            self.assertEqual(self.invite("c@x.pk").status_code, 429)
        finally:
            SimpleRateThrottle.THROTTLE_RATES = rates


class RoleTable(TestCase):
    def test_every_role_has_an_entry_and_owner_has_everything(self):
        self.assertEqual(set(ROLE_PERMS), set(Role.values))
        self.assertEqual(ROLE_PERMS[Role.OWNER], frozenset(Perm))
        self.assertNotIn(Perm.DRIVERS_VIEW, ROLE_PERMS[Role.DRIVER])  # other drivers' phone numbers
        self.assertNotIn(Perm.TRIPS_VIEW_ALL, ROLE_PERMS[Role.DRIVER])
