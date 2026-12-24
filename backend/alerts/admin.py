from django.contrib import admin

from .models import Delivery, PushSubscription


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    """Read-only, to see why an email or WhatsApp message didn't arrive."""

    list_display = ["created_at", "channel", "status", "attempts", "error"]
    list_filter = ["channel", "status"]
    fields = ["alert", "channel", "status", "attempts", "error", "provider_id", "created_at", "sent_at"]

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(PushSubscription)
class PushSubscriptionAdmin(admin.ModelAdmin):
    """Which people get browser notifications, and on what. Read-only; the endpoint stays hidden."""

    list_display = ["user", "device", "language", "created_at", "last_sent_at"]
    list_filter = ["language"]
    search_fields = ["user__email"]
    fields = ["user", "device", "language", "created_at", "last_sent_at"]

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False
