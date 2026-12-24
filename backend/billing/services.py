"""What a company may do on its plan, what it has used, and how a payment changes its plan."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from orgs.models import Invitation, Membership, Organization

from . import plans
from .models import Invoice, PaymentEvent, Subscription, UsageCounter
from .plans import Feature, Limit

PERIOD = timedelta(days=30)


class PlanLimit(APIException):
    """402: the company's plan doesn't allow this. The UI points the owner to Billing."""

    status_code = status.HTTP_402_PAYMENT_REQUIRED
    default_code = "plan_limit"

    def __init__(self, message: str, *, limit: str = "", feature: str = "", plan: str = ""):
        super().__init__({"detail": message, "code": "plan_limit", "limit": limit, "feature": feature, "plan": plan})


def subscription_for(org: Organization) -> Subscription:
    """The company's subscription; a company without one (made before billing existed) starts a trial."""
    try:
        return org.subscription
    except Subscription.DoesNotExist:
        pass
    trial_end = timezone.now() + timedelta(days=settings.BILLING_TRIAL_DAYS)
    try:
        with transaction.atomic():
            sub = Subscription.objects.create(organization=org, trial_ends_at=trial_end)
    except IntegrityError:  # created by a parallel request
        sub = Subscription.objects.get(organization=org)
    org.subscription = sub
    return sub


def plan_of(org: Organization) -> plans.Plan:
    return subscription_for(org).effective_plan()


def features_of(org: Organization) -> frozenset[Feature]:
    sub = subscription_for(org)
    on = set(sub.effective_plan().features)
    for key, value in (sub.feature_overrides or {}).items():
        if key in Feature._value2member_map_:
            (on.add if value else on.discard)(Feature(key))
    return frozenset(on) - {Feature(f) for f in settings.FEATURES_OFF if f in Feature._value2member_map_}


def enabled(org: Organization, feature: Feature) -> bool:
    return feature in features_of(org)


FEATURE_NAMES = {
    Feature.ALERTS: "Weather alerts",
    Feature.DRIVER_APP: "The driver app",
    Feature.WHATSAPP: "WhatsApp alerts",
    Feature.APPROVALS: "Safety approval",
    Feature.REPORTS: "Reports",
    Feature.AUDIT: "The activity log",
    Feature.API: "The API and webhooks",
}


def require(org: Organization, feature: Feature) -> None:
    if not enabled(org, feature):
        raise PlanLimit(
            f"{FEATURE_NAMES[feature]} isn't included in your plan. See Billing to upgrade.",
            feature=feature,
            plan=plan_of(org).code,
        )


# --- usage and limits ---


def used(org: Organization, kind: Limit) -> int:
    from fleet.models import Vehicle  # fleet builds on billing's checks, not the other way round

    if kind == Limit.VEHICLES:
        return Vehicle.objects.filter(organization=org, is_active=True).count()
    if kind == Limit.MEMBERS:
        return (
            Membership.objects.filter(organization=org).count()
            + Invitation.objects.filter(organization=org).pending().count()
        )
    row = UsageCounter.objects.filter(organization=org, month=UsageCounter.month_of(), metric=kind).first()
    return row.count if row else 0


LIMIT_TEXT = {
    Limit.VEHICLES: "Your plan allows {n} active vehicles.",
    Limit.MEMBERS: "Your plan allows {n} people, invitations included.",
    Limit.TRIP_PLANS: "Your plan allows {n} trip plans a month.",
}


def check(org: Organization, kind: Limit, adding: int = 1, *, lock: bool = False) -> None:
    """Raise PlanLimit if `adding` more of `kind` would pass the plan's limit.

    With `lock` (inside a transaction), parallel requests for the same company wait their turn, so two
    of them can't both take the last free place.
    """
    if lock:
        Organization.objects.select_for_update().filter(pk=org.pk).first()
    plan = plan_of(org)
    cap = plan.limit(kind)
    if cap is not None and used(org, kind) + adding > cap:
        raise PlanLimit(LIMIT_TEXT[kind].format(n=cap) + " See Billing to upgrade.", limit=kind, plan=plan.code)


def count(org: Organization, metric: str, by: int = 1) -> None:
    """Add to this month's counter (one row per company, month and metric)."""
    month = UsageCounter.month_of()
    updated = UsageCounter.objects.filter(organization=org, month=month, metric=metric).update(count=F("count") + by)
    if not updated:
        try:
            with transaction.atomic():
                UsageCounter.objects.create(organization=org, month=month, metric=metric, count=by)
        except IntegrityError:  # a parallel request made the row first
            UsageCounter.objects.filter(organization=org, month=month, metric=metric).update(count=F("count") + by)


def usage(org: Organization) -> dict:
    plan = plan_of(org)
    return {kind.value: {"used": used(org, kind), "limit": plan.limit(kind)} for kind in Limit}


# --- buying ---


def currency_for(org: Organization) -> str:
    return plans.CURRENCY_BY_REGION.get(org.region, "USD")


def quote(org: Organization, plan: plans.Plan) -> dict:
    currency = currency_for(org)
    unit = plan.prices.get(currency)
    trucks = max(1, used(org, Limit.VEHICLES))
    return {"currency": currency, "unit_amount": unit, "quantity": trucks, "amount": unit * trucks if unit else None}


def create_invoice(org: Organization, plan_code: str, gateway: str, by) -> Invoice:
    plan = plans.PLANS.get(plan_code)
    if plan is None or not plan.self_serve or not plan.prices:
        raise ValidationError({"plan": "This plan can't be bought in the app."})
    q = quote(org, plan)
    if q["unit_amount"] is None:
        raise ValidationError({"plan": f"This plan isn't sold in {q['currency']} yet."})
    if q["quantity"] > (plan.limit(Limit.VEHICLES) or q["quantity"]):
        raise ValidationError({"plan": f"{plan.name} covers at most {plan.limit(Limit.VEHICLES)} active vehicles."})
    now = timezone.now()
    sub = subscription_for(org)
    # Renewing the same plan before it runs out extends it; anything else starts today.
    renew = sub.plan == plan.code and sub.state(now) in {"active", "grace"} and sub.status == sub.Status.ACTIVE
    start = max(now, sub.current_period_end) if renew and sub.current_period_end else now
    with transaction.atomic():
        # One open invoice at a time: a new checkout replaces the last unpaid one.
        Invoice.objects.filter(organization=org, status=Invoice.Status.OPEN).update(status=Invoice.Status.VOID)
        inv = Invoice.objects.create(
            organization=org,
            plan=plan.code,
            quantity=q["quantity"],
            unit_amount=q["unit_amount"],
            amount=q["amount"],
            currency=q["currency"],
            period_start=start,
            period_end=start + PERIOD,
            gateway=gateway,
            created_by=by,
        )
        inv.number = f"LC-{now:%Y}-{inv.pk:06d}"
        inv.save(update_fields=["number"])
    return inv


def mark_paid(invoice: Invoice, *, reference: str = "", actor=None, request=None) -> bool:
    """Settle an open invoice and move the company onto its plan. Returns False if it was already settled."""
    from audit.services import record

    with transaction.atomic():
        inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if inv.status != Invoice.Status.OPEN:
            return False
        inv.status, inv.paid_at = Invoice.Status.PAID, timezone.now()
        inv.gateway_reference = reference[:120]
        inv.save(update_fields=["status", "paid_at", "gateway_reference"])
        sub = Subscription.objects.select_for_update().get(pk=subscription_for(inv.organization).pk)
        before = sub.plan
        sub.plan, sub.status = inv.plan, Subscription.Status.ACTIVE
        sub.current_period_end = inv.period_end
        sub.save(update_fields=["plan", "status", "current_period_end", "updated_at"])
        record(
            inv.organization,
            "billing.paid",
            actor=actor,
            target=inv,
            label=inv.number,
            changes={"plan": [before, inv.plan]} if before != inv.plan else None,
            request=request,
        )
    invoice.refresh_from_db()
    return True


def cancel(org: Organization, *, actor=None, request=None) -> Subscription:
    """Stop renewing: the company keeps its plan to the end of what it paid for, then moves to Free."""
    from audit.services import record

    sub = subscription_for(org)
    if sub.status == Subscription.Status.ACTIVE:
        sub.status = Subscription.Status.CANCELLED
        sub.save(update_fields=["status", "updated_at"])
        record(org, "billing.cancelled", actor=actor, target=org, request=request)
    return sub


def settle_event(gateway: str, event) -> str:
    """Apply a verified gateway event once. Returns what happened, for the response and the logs."""
    inv = Invoice.objects.filter(number=event.invoice_number, gateway=gateway).first()
    try:
        with transaction.atomic():
            # The unique (gateway, event_id) row is the lock: a replay or a parallel retry stops here.
            PaymentEvent.objects.create(
                gateway=gateway, event_id=event.id, invoice=inv, kind=event.kind, payload=event.payload
            )
    except IntegrityError:
        return "duplicate"
    if inv is None:
        return "unknown_invoice"
    if event.kind != "payment.succeeded":
        return "ignored"
    # The amount comes from our invoice, never from the message; a mismatch is not a payment.
    if event.amount != inv.amount or event.currency != inv.currency:
        return "amount_mismatch"
    return "paid" if mark_paid(inv, reference=event.reference) else "already_settled"
