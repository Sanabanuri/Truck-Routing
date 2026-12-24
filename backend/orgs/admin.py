from django.contrib import admin
from django.db.models import Count

from .models import Membership, Organization


class MembershipInline(admin.TabularInline):
    model = Membership
    fields = ["user", "role", "created_at"]
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "region", "approval_from", "members", "created_at"]
    list_filter = ["region", "approval_from"]
    search_fields = ["name"]
    ordering = ["-created_at"]
    fields = ["name", "region", "approval_from", "created_by", "created_at"]
    readonly_fields = ["created_by", "created_at"]
    inlines = [MembershipInline]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(member_count=Count("memberships"))

    @admin.display(ordering="member_count")
    def members(self, org) -> int:
        return org.member_count

    def has_add_permission(self, request) -> bool:
        return False  # companies are created by their owners

    def has_delete_permission(self, request, obj=None) -> bool:
        return False  # the owner's own "Delete company" removes trips and history in order
