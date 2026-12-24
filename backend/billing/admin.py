from datetime import timedelta

from django.contrib import admin, messages
from django.utils import timezone

from . import services
from .models import Invoice, PaymentEvent, Subscription, UsageCounter


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ["organization", "plan", "status", "state_now", "trial_ends_at", "current_period_end"]
    list_filter = ["plan", "status"]
    search_fields = ["organization__name"]
    fields = ["organization", "plan", "status", "trial_ends_at", "current_period_end", "feature_overrides"]
    readonly_fields = ["organization"]
    actions = ["extend_trial"]

    @admin.display(description="Now")
    def state_now(self, sub: Subscription) -> str:
        return sub.state()

    @admin.action(description="Extend the trial by 14 days")
    def extend_trial(self, request, queryset) -> None:
        n = 0
        for sub in queryset.filter(status=Subscription.Status.TRIALING):
            sub.trial_ends_at = max(sub.trial_ends_at or timezone.now(), timezone.now()) + timedelta(days=14)
            sub.save(update_fields=["trial_ends_at", "updated_at"])
            n += 1
        self.message_user(request, f"Extended {n} trial(s).")

    def has_add_permission(self, request) -> bool:
        return False  # made with the company

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "organization", "plan", "amount_display", "status", "gateway", "created_at", "paid_at"]
    list_filter = ["status", "gateway", "currency", "plan"]
    search_fields = ["number", "organization__name", "gateway_reference"]
    ordering = ["-created_at"]
    actions = ["mark_paid"]

    @admin.display(description="Amount")
    def amount_display(self, inv: Invoice) -> str:
        return f"{inv.currency} {inv.amount / 100:,.2f}"

    @admin.action(description="Mark as paid (bank transfer received)")
    def mark_paid(self, request, queryset) -> None:
        paid = 0
        for inv in queryset.filter(status=Invoice.Status.OPEN, gateway="bank_transfer"):
            paid += services.mark_paid(inv, reference=f"manual by {request.user.email}", actor=request.user)
        skipped = queryset.count() - paid
        self.message_user(request, f"Marked {paid} invoice(s) paid.")
        if skipped:
            self.message_user(
                request, f"Skipped {skipped}: only open bank-transfer invoices can be marked by hand.", messages.WARNING
            )

    # Invoices are made by checkout and settled by payment; staff never edit their amounts.
    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in Invoice._meta.fields]

    def has_add_permission(self, request) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(PaymentEvent)
class PaymentEventAdmin(admin.ModelAdmin):
    list_display = ["gateway", "event_id", "kind", "invoice", "received_at"]
    list_filter = ["gateway", "kind"]
    search_fields = ["event_id", "invoice__number"]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in PaymentEvent._meta.fields]

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(UsageCounter)
class UsageCounterAdmin(admin.ModelAdmin):
    list_display = ["organization", "month", "metric", "count"]
    list_filter = ["metric", "month"]
    search_fields = ["organization__name"]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in UsageCounter._meta.fields]

    def has_add_permission(self, request) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
