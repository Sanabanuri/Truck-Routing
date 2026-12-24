from django.contrib import admin
from django.utils import timezone

from .models import RoadClosure


@admin.register(RoadClosure)
class RoadClosureAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "road", "starts_at", "ends_at", "in_force", "is_active"]
    list_filter = ["kind", "is_active"]
    search_fields = ["name", "road", "note", "source"]
    ordering = ["-starts_at"]
    fieldsets = [
        (None, {"fields": ["kind", "name", "road", "note", "source"]}),
        ("Where", {"fields": ["lat", "lon", "radius_km"], "description": "A point on the road, in decimal degrees."}),
        ("When", {"fields": ["starts_at", "ends_at", "is_active"]}),
        ("Record", {"fields": ["created_by", "created_at", "updated_at"]}),
    ]
    readonly_fields = ["created_by", "created_at", "updated_at"]
    actions = ["end_now"]

    @admin.display(boolean=True, description="In force now")
    def in_force(self, closure: RoadClosure) -> bool:
        now = timezone.now()
        return closure.is_active and closure.starts_at <= now and (closure.ends_at is None or now < closure.ends_at)

    @admin.action(description="End the selected closures now")
    def end_now(self, request, queryset) -> None:
        now = timezone.now()
        ended = queryset.filter(starts_at__lt=now).update(ends_at=now, updated_at=now)
        queryset.filter(starts_at__gte=now).update(is_active=False, updated_at=now)
        self.message_user(request, f"Ended {ended} closure(s).")

    def save_model(self, request, obj: RoadClosure, form, change) -> None:
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
