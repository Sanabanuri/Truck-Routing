"""The signed-in member's alert inbox in one organization, their alert settings, and their push devices."""

from __future__ import annotations

import re

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from orgs.tenancy import OrgScopedMixin

from . import push, texts
from .models import AlertPreference, Notification, PushSubscription
from .serializers import (
    AlertPreferenceSerializer,
    NotificationSerializer,
    PushSubscribeSerializer,
    PushSubscriptionSerializer,
)

MAX_DEVICES = 10  # per person; subscribing an eleventh forgets the oldest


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


def device_label(user_agent: str) -> str:
    """ "Chrome on Android" from a User-Agent: enough to tell someone's devices apart, nothing more."""
    ua = user_agent or ""
    browser = next(
        (
            name
            for token, name in (
                ("Edg/", "Edge"),
                ("OPR/", "Opera"),
                ("SamsungBrowser", "Samsung Internet"),
                ("Firefox/", "Firefox"),
                ("CriOS", "Chrome"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if token in ua
        ),
        "Browser",
    )
    system = next(
        (
            name
            for pattern, name in (
                (r"iPhone", "iPhone"),
                (r"iPad", "iPad"),
                (r"Android", "Android"),
                (r"Windows", "Windows"),
                (r"Mac OS X|Macintosh", "Mac"),
                (r"Linux", "Linux"),
            )
            if re.search(pattern, ua)
        ),
        "",
    )
    return f"{browser} on {system}" if system else browser


class PushConfigView(APIView):
    """Whether this server sends push notifications, and the key a browser subscribes with."""

    def get(self, request):
        return Response({"enabled": push.enabled(), "public_key": push.public_key()})


class PushSubscriptionViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """The caller's own devices. Nobody can see or remove another person's."""

    serializer_class = PushSubscriptionSerializer
    pagination_class = None

    def get_queryset(self):
        return PushSubscription.objects.filter(user=self.request.user)

    def get_throttles(self):
        if self.action in {"create", "test"}:
            self.throttle_scope = "push"
            return [*super().get_throttles(), ScopedRateThrottle()]
        return super().get_throttles()

    def create(self, request):
        """Add this browser, or refresh it: a browser that subscribes again may have new keys."""
        if not push.enabled():
            return Response({"detail": "Notifications aren't set up on this server."}, status.HTTP_409_CONFLICT)
        ser = PushSubscribeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        fields = {
            "user": request.user,
            "p256dh": data["keys"]["p256dh"],
            "auth": data["keys"]["auth"],
            "language": data["language"],
            "device": device_label(request.headers.get("User-Agent", ""))[:60],
        }
        # One browser has one endpoint; if someone else signed in on it before, it is now this person's.
        for attempt in range(2):
            try:
                with transaction.atomic():
                    sub, created = PushSubscription.objects.update_or_create(endpoint=data["endpoint"], defaults=fields)
                break
            except IntegrityError:  # the same browser subscribing twice at once: the second updates
                if attempt:
                    raise
        stale = self.get_queryset().values_list("pk", flat=True)[MAX_DEVICES:]
        PushSubscription.objects.filter(pk__in=list(stale)).delete()
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(self.get_serializer(sub).data, status=code)

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        """Send this device a sample notification now, so its owner sees that it works."""
        sub = self.get_object()
        title, body = texts.PUSH_TEST.get(sub.language, texts.PUSH_TEST["en"])
        message = {
            "title": title,
            "body": body,
            "url": "/",
            "tag": "lanecast-test",
            "lang": sub.language,
            "dir": "rtl" if sub.language in texts.RTL else "ltr",
        }
        try:
            push.send(push.Target(sub.endpoint, sub.p256dh, sub.auth), message, ttl=60)
        except push.Gone:
            sub.delete()
            return Response(
                {"detail": "This device stopped accepting notifications. Turn them on again."}, status.HTTP_410_GONE
            )
        except push.PushError:
            return Response(
                {"detail": "The push service didn't take the message. Try again in a minute."},
                status.HTTP_502_BAD_GATEWAY,
            )
        PushSubscription.objects.filter(pk=sub.pk).update(last_sent_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)
