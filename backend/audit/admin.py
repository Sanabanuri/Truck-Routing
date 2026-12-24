from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """Read-only: the log can't be edited, by anyone."""

    list_display = ["created_at", "organization", "actor_label", "action", "target_label"]
    list_filter = ["target_type"]
    search_fields = ["organization__name", "actor_label", "action", "target_label"]
    date_hierarchy = "created_at"
    list_select_related = ["organization"]

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
