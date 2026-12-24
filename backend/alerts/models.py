"""Weather alerts on trips, who they reached and how.

An `Alert` is one change in a trip's risk. Each person who should hear about
it gets a `Notification` (the in-app inbox), and every message sent outside
the app (email, WhatsApp) is a `Delivery`, kept as the record of what was sent.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from fleet.models import Driver, Trip
from orgs.models import Membership
from orgs.tenancy import TenantModel
from routing.risk import Risk

LEVEL_CHOICES = [(int(r), r.label) for r in Risk]


class Alert(TenantModel):
    class Kind(models.TextChoices):
        RISK_ROSE = "risk_rose", "Risk rose"
        RISK_EASED = "risk_eased", "Risk eased"

    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        CRITICAL = "critical", "Critical"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="alerts")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    severity = models.CharField(max_length=10, choices=Severity.choices)
    level_from = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES)
    level_to = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES)
    # Where and when the worst of it is: km along the route, ETA, its time zone, the hazards.
    watch = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["organization", "-created_at"], name="alerts_org_created"),
            models.Index(fields=["trip", "-created_at"], name="alerts_trip_created"),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.trip} ({self.level_from}→{self.level_to})"


class Notification(models.Model):
    """One person's copy of an alert in their in-app inbox."""

    alert = models.ForeignKey(Alert, on_delete=models.CASCADE, related_name="notifications")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["alert", "user"], name="alerts_notification_unique")]
        indexes = [models.Index(fields=["user", "read_at"], name="alerts_notification_inbox")]

    def __str__(self) -> str:
        return f"{self.alert_id} for user {self.user_id}"


class Delivery(models.Model):
    """A message about an alert sent outside the app. Created once per channel and recipient."""

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        WHATSAPP = "whatsapp", "WhatsApp"
        PUSH = "push", "Browser push"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    alert = models.ForeignKey(Alert, on_delete=models.CASCADE, related_name="deliveries")
    channel = models.CharField(max_length=10, choices=Channel.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    driver = models.ForeignKey(Driver, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=200, blank=True)  # never holds message text or credentials
    provider_id = models.CharField(max_length=128, blank=True)  # e.g. the WhatsApp message id
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["alert", "channel", "user"], condition=Q(user__isnull=False), name="alerts_delivery_user_unique"
            ),
            models.UniqueConstraint(
                fields=["alert", "channel", "driver"],
                condition=Q(driver__isnull=False),
                name="alerts_delivery_driver_unique",
            ),
            models.CheckConstraint(
                condition=Q(user__isnull=False) ^ Q(driver__isnull=False), name="alerts_delivery_one_recipient"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.channel} for alert {self.alert_id}: {self.status}"


class AlertPreference(models.Model):
    """How one member wants alerts outside the app. In-app alerts always arrive."""

    membership = models.OneToOneField(Membership, on_delete=models.CASCADE, related_name="alert_preference")
    email = models.BooleanField(default=True)
    # Push to the browsers and phones where this person turned notifications on.
    push = models.BooleanField(default=True)
    # A morning email with the weather on the next 24 hours of trips.
    digest = models.BooleanField(default=True)
    # Email only when the risk reaches this level (or eases from it).
    email_level = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES[1:], default=int(Risk.HIGH))
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"alert settings for {self.membership_id}"

    @classmethod
    def for_membership(cls, membership: Membership) -> AlertPreference:
        """The stored preference, or the defaults (unsaved) when the member never changed them."""
        try:
            return membership.alert_preference
        except cls.DoesNotExist:
            return cls(membership=membership)


class PushSubscription(models.Model):
    """A browser or installed app where a person turned notifications on.

    It belongs to the person, not a company: the same phone hears about every
    company they work with, subject to each membership's `AlertPreference.push`.
    """

    class Language(models.TextChoices):
        EN = "en", "English"
        UR = "ur", "Urdu"
        AR = "ar", "Arabic"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    # The push service's URL for this browser. It acts as a secret, so it is never shown back in full.
    endpoint = models.CharField(max_length=1024, unique=True)
    p256dh = models.CharField(max_length=100)
    auth = models.CharField(max_length=32)
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.EN)
    device = models.CharField(max_length=60, blank=True)  # e.g. "Chrome on Android", to tell devices apart
    created_at = models.DateTimeField(auto_now_add=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"push for user {self.user_id} ({self.device or 'browser'})"


class Digest(TenantModel):
    """One morning summary for one company and local day. Unique, so it is never sent twice."""

    date = models.DateField()  # the company's local date
    trips = models.PositiveIntegerField(default=0)
    recipients = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["organization", "date"], name="alerts_digest_unique")]

    def __str__(self) -> str:
        return f"digest {self.date} for {self.organization_id}"
