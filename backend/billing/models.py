"""A company's subscription, its invoices, the payment events that settle them, and usage counters."""

from __future__ import annotations

from datetime import date, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from orgs.models import Organization
from orgs.tenancy import TenantModel

from . import plans
from .plans import CURRENCIES, Feature


class Subscription(models.Model):
    class Status(models.TextChoices):
        TRIALING = "trialing", "Trial"
        ACTIVE = "active", "Active"  # paid up to current_period_end (plus the grace period)
        CANCELLED = "cancelled", "Cancelled"  # runs to the end of what was paid, then Free

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="subscription")
    plan = models.CharField(max_length=16, choices=plans.PLAN_CHOICES, default=plans.TRIAL_PLAN.code)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TRIALING)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    # Per-company switches on top of the plan, set by staff: {"whatsapp": true, "reports": false}.
    feature_overrides = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.organization} · {self.plan} ({self.status})"

    def clean(self) -> None:
        if not isinstance(self.feature_overrides, dict):
            raise ValidationError({"feature_overrides": 'Use an object such as {"whatsapp": true}.'})
        known = {f.value for f in Feature}
        for key, value in self.feature_overrides.items():
            if key not in known or not isinstance(value, bool):
                raise ValidationError(
                    {"feature_overrides": f"Unknown feature or value: {key!r}. Use {sorted(known)} with true/false."}
                )

    def state(self, now=None) -> str:
        """trial | active | grace | expired: what the company gets right now."""
        now = now or timezone.now()
        if self.plan == plans.FREE.code:
            return "active"
        if self.status == self.Status.TRIALING:
            return "trial" if self.trial_ends_at and now < self.trial_ends_at else "expired"
        if self.current_period_end is None:
            return "active" if self.status == self.Status.ACTIVE else "expired"
        if now < self.current_period_end:
            return "active"
        grace = timedelta(days=settings.BILLING_GRACE_DAYS)
        if self.status == self.Status.ACTIVE and now < self.current_period_end + grace:
            return "grace"
        return "expired"

    def effective_plan(self, now=None) -> plans.Plan:
        return plans.FREE if self.state(now) == "expired" else plans.get(self.plan)


class Invoice(TenantModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PAID = "paid", "Paid"
        VOID = "void", "Void"

    id = models.BigAutoField(primary_key=True)
    number = models.CharField(max_length=24, unique=True, null=True, editable=False)  # noqa: DJ001
    plan = models.CharField(max_length=16, choices=plans.PLAN_CHOICES)
    quantity = models.PositiveIntegerField()  # trucks billed
    unit_amount = models.PositiveIntegerField()  # per truck, minor units
    amount = models.PositiveBigIntegerField()  # quantity × unit_amount
    currency = models.CharField(max_length=3, choices=[(c, c) for c in CURRENCIES])
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    gateway = models.CharField(max_length=24)
    gateway_reference = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["organization", "-created_at"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(period_end__gt=models.F("period_start")), name="billing_invoice_period"
            ),
        ]

    def __str__(self) -> str:
        return self.number or f"invoice {self.pk}"


class PaymentEvent(models.Model):
    """One message from a payment gateway, kept once: a replayed webhook finds its event and stops."""

    gateway = models.CharField(max_length=24)
    event_id = models.CharField(max_length=120)
    invoice = models.ForeignKey(Invoice, null=True, on_delete=models.SET_NULL, related_name="events")
    kind = models.CharField(max_length=40)
    payload = models.JSONField(default=dict)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["gateway", "event_id"], name="billing_event_once"),
        ]

    def __str__(self) -> str:
        return f"{self.gateway}:{self.event_id}"


class UsageCounter(TenantModel):
    """How much of a metered thing a company used in a calendar month (UTC)."""

    month = models.DateField()  # the first of the month
    metric = models.CharField(max_length=24)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "month", "metric"], name="billing_usage_once"),
        ]

    @staticmethod
    def month_of(now=None) -> date:
        return (now or timezone.now()).date().replace(day=1)
