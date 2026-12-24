"""The signed-in member's alert inbox in one organization, and their alert settings."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from orgs.tenancy import OrgScopedMixin

from .models import AlertPreference, Notification
from .serializers import AlertPreferenceSerializer, NotificationSerializer


class NotificationViewSet(OrgScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Only ever the caller's own notifications: there is no way to name another person's."""

    serializer_class = NotificationSerializer
    read_perm = None  # any member: each sees only their own inbox
    write_perm = None

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user, alert__organization=self.org).select_related(
            "alert__trip"
        )
        if self.action == "list" and self.request.query_params.get("unread") in {"1", "true"}:
            qs = qs.filter(read_at__isnull=True)
        return qs

    @action(detail=False, methods=["get"], url_path="unread-count", pagination_class=None)
    def unread_count(self, request, org_id):
        return Response({"count": self.get_queryset().filter(read_at__isnull=True).count()})

    @action(detail=True, methods=["post"])
    def read(self, request, org_id, pk=None):
        n = self.get_object()
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return Response(self.get_serializer(n).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request, org_id):
        updated = self.get_queryset().filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"updated": updated})


class AlertPreferenceView(OrgScopedMixin, APIView):
    permission_classes = OrgScopedMixin.permission_classes
    read_perm = None
    write_perm = None

    def get(self, request, org_id):
        return Response(AlertPreferenceSerializer(AlertPreference.for_membership(self.membership)).data)

    def patch(self, request, org_id):
        pref = AlertPreference.for_membership(self.membership)
        ser = AlertPreferenceSerializer(pref, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save(membership=self.membership)
        return Response(ser.data)
