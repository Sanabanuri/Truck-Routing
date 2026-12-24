"""Plans, limits, features, checkout and payment webhooks."""

from __future__ import annotations

import json
import time
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from alerts.models import Alert
from alerts.tests.test_alerts import plan_with
from audit.models import AuditEvent
from billing import services
from billing.gateways import sandbox
from billing.models import Invoice, PaymentEvent, Subscription, UsageCounter
from billing.plans import Feature, Limit
from fleet.models import Trip
from orgs.roles import Role
from orgs.tests.helpers import add_member, make_org, make_trip, make_user, make_vehicle


class Case(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner@indus.pk", full_name="Sana Baloch")
        self.org = make_org(self.owner)
        self.client.force_login(self.owner)

    def url(self, suffix="", org=None):
        return f"/api/orgs/{(org or self.org).pk}{suffix}"

    def post(self, path, body=None, **extra):
        return self.client.post(path, body or {}, content_type="application/json", **extra)

    def sub(self) -> Subscription:
        return Subscription.objects.get(organization=self.org)

    def set_plan(self, plan: str, **over):
        Subscription.objects.filter(organization=self.org).update(
            plan=plan, status=over.pop("status", "active"), current_period_end=over.pop("end", None), **over
        )
        self.org = type(self.org).objects.get(pk=self.org.pk)  # drop the cached subscription

    def end_trial(self):
        Subscription.objects.filter(organization=self.org).update(trial_ends_at=timezone.now() - timedelta(minutes=1))
        self.org = type(self.org).objects.get(pk=self.org.pk)


class Lifecycle(Case):
    def test_a_new_company_tries_business_then_falls_to_free(self):
        sub = self.sub()
        self.assertEqual((sub.plan, sub.status, sub.state()), ("business", "trialing", "trial"))
        self.assertGreater(sub.trial_ends_at, timezone.now() + timedelta(days=13))
        me = self.client.get("/api/me").json()["memberships"][0]
        self.assertEqual(me["plan"]["code"], "business")
        self.assertIn("reports", me["features"])

        self.end_trial()
        self.assertEqual(services.plan_of(self.org).code, "free")
        self.assertEqual(services.features_of(self.org), frozenset())
        self.assertEqual(self.client.get("/api/me").json()["memberships"][0]["plan"]["code"], "free")

    def test_a_late_payment_keeps_the_plan_for_the_grace_period(self):
        now = timezone.now()
        self.set_plan("starter", end=now - timedelta(days=2))
        self.assertEqual((self.sub().state(), self.sub().effective_plan().code), ("grace", "starter"))
        self.set_plan("starter", end=now - timedelta(days=8))
        self.assertEqual((self.sub().state(), self.sub().effective_plan().code), ("expired", "free"))

    def test_cancelling_runs_to_the_end_of_what_was_paid(self):
        end = timezone.now() + timedelta(days=10)
        self.set_plan("starter", end=end)
        self.assertEqual(self.post(self.url("/billing/cancel")).status_code, 204)
        sub = self.sub()
        self.assertEqual((sub.status, sub.state(), sub.effective_plan().code), ("cancelled", "active", "starter"))
        self.assertEqual(sub.state(end + timedelta(days=1)), "expired")  # no grace after a cancel
        self.assertTrue(AuditEvent.objects.filter(action="billing.cancelled").exists())

    def test_staff_switch_features_per_company_and_everywhere(self):
        self.set_plan("starter", end=timezone.now() + timedelta(days=5))
        sub = self.sub()
        sub.feature_overrides = {"reports": True, "alerts": False}
        sub.save()
        self.org = type(self.org).objects.get(pk=self.org.pk)
        self.assertEqual(services.features_of(self.org), {Feature.REPORTS, Feature.DRIVER_APP})
        with override_settings(FEATURES_OFF=["reports"]):
            self.assertNotIn(Feature.REPORTS, services.features_of(self.org))

    def test_overrides_are_validated(self):
        from django.core.exceptions import ValidationError

        sub = self.sub()
        for bad in ({"teleport": True}, {"reports": "yes"}, ["reports"]):
            sub.feature_overrides = bad
            with self.assertRaises(ValidationError):
                sub.full_clean()


class Limits(Case):
    def setUp(self):
        super().setUp()
        self.end_trial()  # Free: 2 vehicles, 1 person, 20 plans a month, no features

    def test_vehicles(self):
        for reg in ("LES-1", "LES-2"):
            self.assertEqual(
                self.post(
                    self.url("/vehicles"), {"name": "Hino", "registration": reg, "gross_weight_t": 25}
                ).status_code,
                201,
            )
        res = self.post(self.url("/vehicles"), {"name": "Hino", "registration": "LES-3", "gross_weight_t": 25})
        self.assertEqual(res.status_code, 402)
        self.assertEqual(
            (res.json()["code"], res.json()["limit"], res.json()["plan"]), ("plan_limit", "vehicles", "free")
        )
        # Archiving frees a place; bringing one back needs one.
        vid = self.client.get(self.url("/vehicles")).json()[0]["id"]
        self.client.patch(self.url(f"/vehicles/{vid}"), {"is_active": False}, content_type="application/json")
        self.assertEqual(
            self.post(
                self.url("/vehicles"), {"name": "Hino", "registration": "LES-3", "gross_weight_t": 25}
            ).status_code,
            201,
        )
        res = self.client.patch(self.url(f"/vehicles/{vid}"), {"is_active": True}, content_type="application/json")
        self.assertEqual(res.status_code, 402)

    def test_members_and_drivers(self):
        res = self.post(self.url("/invitations"), {"email": "d@indus.pk", "role": "dispatcher"})
        self.assertEqual((res.status_code, res.json()["limit"]), (402, "members"))
        self.set_plan("starter", end=timezone.now() + timedelta(days=5))
        self.assertEqual(
            self.post(self.url("/invitations"), {"email": "x@indus.pk", "role": "driver"}).status_code, 201
        )

    def test_drivers_need_the_driver_app(self):
        self.set_plan("starter", end=timezone.now() + timedelta(days=5))
        sub = self.sub()
        sub.feature_overrides = {"driver_app": False}
        sub.save()
        res = self.post(self.url("/invitations"), {"email": "x@indus.pk", "role": "driver"})
        self.assertEqual((res.status_code, res.json()["feature"]), (402, "driver_app"))

    def test_trip_plans_a_month(self):
        trip = make_trip(self.org, make_vehicle(self.org))
        UsageCounter.objects.create(organization=self.org, month=UsageCounter.month_of(), metric="trip_plans", count=19)
        with mock.patch("routing.planner.plan", return_value=plan_with([0, 2])):
            self.assertEqual(self.post(self.url(f"/trips/{trip.pk}/plan")).status_code, 200)
            res = self.post(self.url(f"/trips/{trip.pk}/plan"))
        self.assertEqual((res.status_code, res.json()["limit"]), (402, "trip_plans"))
        self.assertEqual(services.used(self.org, Limit.TRIP_PLANS), 20)
        # Free has no monitoring: planning raises no alert.
        self.assertFalse(Alert.objects.exists())

    def test_features_off_the_plan(self):
        self.assertEqual(self.client.get(self.url("/reports/summary")).status_code, 402)
        self.assertEqual(self.client.get(self.url("/reports/trips.csv")).status_code, 402)
        res = self.client.get(self.url("/activity"))
        self.assertEqual((res.status_code, res.json()["feature"]), (402, "audit"))
        res = self.client.patch(self.url(), {"approval_from": 2}, content_type="application/json")
        self.assertEqual(res.status_code, 402)
        self.assertEqual(
            self.client.patch(self.url(), {"name": "Indus"}, content_type="application/json").status_code, 200
        )

    def test_approvals_stop_when_the_plan_loses_them(self):
        self.set_plan("business", end=timezone.now() + timedelta(days=5))
        type(self.org).objects.filter(pk=self.org.pk).update(approval_from=2)
        trip = make_trip(self.org, make_vehicle(self.org))
        with mock.patch("routing.planner.plan", return_value=plan_with([2])):
            self.post(self.url(f"/trips/{trip.pk}/plan"))
        trip.refresh_from_db()
        self.assertEqual(trip.approval, "pending")
        self.set_plan("starter", end=timezone.now() + timedelta(days=5))
        res = self.post(self.url(f"/trips/{trip.pk}/progress"), {"status": "in_progress"})
        self.assertEqual(res.status_code, 200)  # no plan feature, no gate

    def test_monitoring_only_watches_companies_on_a_plan_with_alerts(self):
        from alerts import tasks

        make_trip(self.org, make_vehicle(self.org), departure=timezone.now() + timedelta(hours=3))
        other = make_org(make_user("o@other.pk"), name="Other")  # on its trial
        watched = make_trip(other, make_vehicle(other), departure=timezone.now() + timedelta(hours=3))
        with mock.patch.object(tasks.recheck_trip, "delay") as delay:
            self.assertEqual(tasks.recheck_due_trips(), 1)
        delay.assert_called_once_with(str(watched.pk))

    def test_counters_add_up(self):
        for _ in range(3):
            services.count(self.org, "rechecks")
        self.assertEqual(UsageCounter.objects.get(organization=self.org, metric="rechecks").count, 3)


class Checkout(Case):
    def setUp(self):
        super().setUp()
        for reg in ("LES-1", "LES-2", "LES-3"):
            make_vehicle(self.org, registration=reg)

    def checkout(self, plan="starter", gateway="sandbox"):
        return self.post(self.url("/billing/checkout"), {"plan": plan, "gateway": gateway})

    def test_the_billing_page(self):
        data = self.client.get(self.url("/billing")).json()
        self.assertEqual((data["currency"], data["subscription"]["state"]), ("PKR", "trial"))
        self.assertEqual(data["usage"]["vehicles"], {"used": 3, "limit": 200})
        starter = next(p for p in data["plans"] if p["code"] == "starter")
        self.assertEqual(
            starter["price"], {"currency": "PKR", "unit_amount": 150_000, "quantity": 3, "amount": 450_000}
        )
        self.assertEqual([g["code"] for g in data["gateways"]], ["sandbox", "bank_transfer"])

    def test_only_owners(self):
        self.client.force_login(add_member(self.org, "d@indus.pk", Role.DISPATCHER))
        self.assertEqual(self.client.get(self.url("/billing")).status_code, 403)
        self.assertEqual(self.checkout().status_code, 403)

    def test_pay_with_the_sandbox(self):
        res = self.checkout()
        self.assertEqual(res.status_code, 201)
        inv = res.json()["invoice"]
        self.assertRegex(inv["number"], r"^LC-\d{4}-\d{6}$")
        self.assertEqual((inv["amount"], inv["currency"], inv["status"]), (450_000, "PKR", "open"))
        self.assertEqual(res.json()["checkout"]["kind"], "sandbox")

        paid = self.post(self.url(f"/billing/invoices/{inv['number']}/sandbox-pay"))
        self.assertEqual((paid.status_code, paid.json()["result"]), (200, "paid"))
        sub = self.sub()
        self.assertEqual((sub.plan, sub.status, sub.state()), ("starter", "active", "active"))
        self.assertGreater(sub.current_period_end, timezone.now() + timedelta(days=29))
        self.assertEqual(self.post(self.url(f"/billing/invoices/{inv['number']}/sandbox-pay")).status_code, 400)
        event = AuditEvent.objects.get(action="billing.paid")
        self.assertEqual(event.changes, {"plan": ["business", "starter"]})

    def test_a_new_checkout_voids_the_last_unpaid_invoice_and_gcc_pays_in_its_currency(self):
        first = self.checkout().json()["invoice"]["number"]
        type(self.org).objects.filter(pk=self.org.pk).update(region="ae")
        with override_settings(BILLING_BANK_DETAILS="Lanecast FZ-LLC · IBAN AE07 0331 2345 6789 0123 456"):
            res = self.checkout("business", "bank_transfer").json()
        self.assertEqual(Invoice.objects.get(number=first).status, "void")
        self.assertEqual((res["invoice"]["currency"], res["invoice"]["amount"]), ("AED", 18_000))
        self.assertEqual(res["checkout"]["kind"], "instructions")
        self.assertIn("IBAN AE07", res["checkout"]["instructions"])

    def test_what_cant_be_bought(self):
        self.assertEqual(self.checkout("enterprise").status_code, 400)
        self.assertEqual(self.checkout("free").status_code, 400)
        self.assertEqual(self.checkout("starter", "paypal").status_code, 400)
        with override_settings(BILLING_GATEWAYS=["bank_transfer"]):
            self.assertEqual(self.checkout("starter", "sandbox").status_code, 400)

    def test_another_companys_invoice_is_out_of_reach(self):
        number = self.checkout().json()["invoice"]["number"]
        other = make_user("o@other.pk")
        make_org(other, name="Other")
        self.client.force_login(other)
        res = self.post(f"/api/orgs/{other.memberships.get().organization_id}/billing/invoices/{number}/sandbox-pay")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(Invoice.objects.get(number=number).status, "open")


class Webhooks(Case):
    def setUp(self):
        super().setUp()
        make_vehicle(self.org)
        self.inv = services.create_invoice(self.org, "starter", "sandbox", self.owner)

    def send(self, *, event_id="evt_1", amount=None, currency="PKR", kind="payment.succeeded", sig=None, at=None):
        body = json.dumps(
            {
                "id": event_id,
                "type": kind,
                "invoice": self.inv.number,
                "amount": self.inv.amount if amount is None else amount,
                "currency": currency,
            }
        ).encode()
        header = sig if sig is not None else sandbox.sign(body, at=at)
        self.client.logout()
        return self.client.generic(
            "POST", "/api/billing/webhooks/sandbox", body, content_type="application/json",
            HTTP_LANECAST_SIGNATURE=header,
        )  # fmt: skip

    def test_a_signed_event_pays_once(self):
        res = self.send()
        self.assertEqual((res.status_code, res.json()["result"]), (200, "paid"))
        self.assertEqual(self.send().json()["result"], "duplicate")  # replayed
        self.assertEqual(self.send(event_id="evt_2").json()["result"], "already_settled")
        self.assertEqual(PaymentEvent.objects.count(), 2)

    def test_forgeries_are_refused(self):
        self.assertEqual(self.send(sig="t=1,v1=00").status_code, 400)
        self.assertEqual(self.send(sig="").status_code, 400)
        self.assertEqual(self.send(sig=sandbox.sign(b"{}")).status_code, 400)  # signed a different body
        self.assertEqual(self.send(at=int(time.time()) - 3600).status_code, 400)  # too old to trust
        wrong_key = sandbox.sign(b"x", secret="another-secret-entirely")
        self.assertEqual(self.send(sig=wrong_key).status_code, 400)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, "open")
        self.assertFalse(PaymentEvent.objects.exists())

    def test_the_amount_must_match_the_invoice(self):
        self.assertEqual(self.send(amount=1).json()["result"], "amount_mismatch")
        self.assertEqual(self.send(event_id="evt_2", currency="USD").json()["result"], "amount_mismatch")
        self.assertEqual(self.send(event_id="evt_3", kind="payment.failed").json()["result"], "ignored")
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, "open")

    def test_unknown_gateways_and_bank_transfer_have_no_webhook(self):
        self.assertEqual(
            self.client.post("/api/billing/webhooks/paypal", "{}", content_type="application/json").status_code, 404
        )
        self.assertEqual(
            self.client.post("/api/billing/webhooks/bank_transfer", "{}", content_type="application/json").status_code,
            400,
        )


class StaffAndChecks(Case):
    def test_staff_mark_bank_transfers_paid(self):
        from django.contrib.admin.sites import site

        from billing.admin import InvoiceAdmin

        make_vehicle(self.org)
        bank = services.create_invoice(self.org, "business", "bank_transfer", self.owner)
        staff = make_user("ops@lanecast.app", is_staff=True, is_superuser=True)
        request = mock.Mock(user=staff)
        admin = InvoiceAdmin(Invoice, site)
        with mock.patch.object(admin, "message_user"):
            admin.mark_paid(request, Invoice.objects.filter(pk=bank.pk))
        bank.refresh_from_db()
        self.assertEqual((bank.status, self.sub().plan, self.sub().status), ("paid", "business", "active"))

    def test_the_sandbox_cant_reach_production(self):
        from billing.checks import billing_settings

        with override_settings(DEBUG=False, APP_ENV="production", BILLING_GATEWAYS=["sandbox"]):
            self.assertIn("billing.E001", {p.id for p in billing_settings(None)})
        with override_settings(BILLING_SANDBOX_SECRET="short"):
            self.assertIn("billing.E002", {p.id for p in billing_settings(None)})
        with override_settings(
            DEBUG=False, APP_ENV="production", BILLING_GATEWAYS=["bank_transfer"], BILLING_BANK_DETAILS=""
        ):
            self.assertEqual({p.id for p in billing_settings(None)}, {"billing.W001"})

    def test_existing_companies_get_a_subscription_on_first_look(self):
        Subscription.objects.filter(organization=self.org).delete()
        org = type(self.org).objects.get(pk=self.org.pk)
        self.assertEqual(services.subscription_for(org).state(), "trial")
        self.assertEqual(Subscription.objects.filter(organization=org).count(), 1)


class TripsStillWorkOnFree(Case):
    def test_planning_on_free_stores_the_plan(self):
        self.end_trial()
        trip = make_trip(self.org, make_vehicle(self.org))
        with mock.patch("routing.planner.plan", return_value=plan_with([0])):
            self.assertEqual(self.post(self.url(f"/trips/{trip.pk}/plan")).status_code, 200)
        self.assertIsNotNone(Trip.objects.get(pk=trip.pk).summary)


class Privacy(Case):
    def test_owners_export_everything_and_it_is_logged(self):
        make_trip(self.org, make_vehicle(self.org))
        res = self.client.get(self.url("/export"))
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment;", res["Content-Disposition"])
        data = res.json()
        self.assertEqual(data["format"], 1)
        self.assertEqual((len(data["vehicles"]), len(data["trips"]), len(data["members"])), (1, 1, 1))
        self.assertTrue(AuditEvent.objects.filter(action="company.exported").exists())

    def test_only_owners_export(self):
        self.client.force_login(add_member(self.org, "s@indus.pk", Role.SAFETY))
        self.assertEqual(self.client.get(self.url("/export")).status_code, 403)
        outsider = make_user("x@else.pk")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url("/export")).status_code, 404)

    def test_old_data_is_purged_and_records_stay(self):
        from io import StringIO

        from django.core.management import call_command

        trip = make_trip(self.org, make_vehicle(self.org))
        old = timezone.now() - timedelta(days=800)
        AuditEvent.objects.create(organization=self.org, action="trip.created", target_type="trip", created_at=old)
        recent = AuditEvent.objects.create(organization=self.org, action="trip.updated", target_type="trip")
        alert = Alert.objects.create(
            organization=self.org, trip=trip, kind="worse", severity="warning", level_from=0, level_to=2
        )
        Alert.objects.filter(pk=alert.pk).update(created_at=old)
        out = StringIO()
        call_command("purge_old_data", "--dry-run", stdout=out)
        self.assertIn("activity: would delete 1", out.getvalue())
        self.assertTrue(Alert.objects.filter(pk=alert.pk).exists())
        call_command("purge_old_data", stdout=StringIO())
        self.assertFalse(Alert.objects.filter(pk=alert.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(pk=recent.pk).exists())
        self.assertEqual(AuditEvent.objects.filter(created_at__lt=timezone.now() - timedelta(days=700)).count(), 0)
        self.assertTrue(Trip.objects.filter(pk=trip.pk).exists())

    def test_setup_checklist_follows_the_first_steps(self):
        res = self.client.get(self.url("/overview"))
        self.assertEqual(res.json()["setup"], {"vehicle": False, "driver": False, "trip": False, "team": False})
        make_vehicle(self.org)
        self.post(self.url("/invitations"), {"email": "d@indus.pk", "role": "dispatcher"})
        setup = self.client.get(self.url("/overview")).json()["setup"]
        self.assertEqual((setup["vehicle"], setup["team"]), (True, True))
