"""Staff admin for drivers' road reports."""

from __future__ import annotations

from datetime import timedelta

from django.contrib import admin, messages
from django.utils import timezone

from routing.models import RoadClosure

from .models import RoadReport


@admin.register(RoadReport)
class RoadReportAdmin(admin.ModelAdmin):
    """Drivers' reports. Staff may publish a confirmed one as a road closure that every company's routes see."""

    list_display = ["created_at", "kind", "organization", "note", "resolved_at"]
    list_filter = ["kind", ("resolved_at", admin.EmptyFieldListFilter)]
    search_fields = ["note", "organization__name"]
    readonly_fields = [f.name for f in RoadReport._meta.fields]
    actions = ["publish_as_closure"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Publish as a road closure for everyone (12 h)")
    def publish_as_closure(self, request, queryset):
        made = 0
        for report in queryset.filter(lat__isnull=False):
            RoadClosure.objects.create(
                kind=RoadClosure.Kind.CLOSED if report.kind == RoadReport.Kind.CLOSED else RoadClosure.Kind.INCIDENT,
                name=f"{report.get_kind_display()} (driver report)"[:120],
                note=report.note[:300],
                lat=report.lat,
                lon=report.lon,
                radius_km=2.0,
                ends_at=timezone.now() + timedelta(hours=RoadReport.LIFETIME_HOURS),
                source="Driver report, confirmed by Lanecast staff",
                created_by=request.user,
            )
            made += 1
        skipped = queryset.count() - made
        msg = f"{made} closure(s) published."
        if skipped:
            msg += f" {skipped} report(s) had no position and were skipped."
        self.message_user(request, msg, messages.SUCCESS if made else messages.WARNING)
