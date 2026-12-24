from django.contrib import admin

from .models import Delivery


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
