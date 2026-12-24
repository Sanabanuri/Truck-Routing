"""The morning digest: the weather on each company's next 24 hours of trips, before the day starts.

Celery beat runs `alerts.send_digests` every hour; a company gets its digest in
the hour DIGEST_HOUR starts in its region's time zone. Without a worker,
`manage.py send_digests` does the same from cron. A `Digest` row per company
and local day makes sending idempotent: a second run that hour sends nothing.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from billing import services as billing
from billing.plans import Feature
from fleet.models import Trip
from fleet.services import ON_ROAD_LOOKBACK
from orgs.models import Membership, Organization
from orgs.roles import ALERT_ROLES
from routing import regions
from routing.risk import Risk

from . import push, texts
from .models import AlertPreference, Digest, PushSubscription

log = logging.getLogger(__name__)

AHEAD = timedelta(hours=24)
MAX_TRIPS = 50  # an email longer than this isn't read; the overview has the rest


def local_zone(org: Organization) -> ZoneInfo:
    return ZoneInfo(regions.get(org.region).timezone)


def due(now: datetime | None = None) -> list[Organization]:
    """Companies whose digest hour is now, with monitoring on their plan, not yet sent today."""
    now = now or timezone.now()
    out = []
    for org in Organization.objects.select_related("subscription"):
        local = now.astimezone(local_zone(org))
        if local.hour != settings.DIGEST_HOUR or not billing.enabled(org, Feature.ALERTS):
            continue
        if not Digest.objects.filter(organization=org, date=local.date()).exists():
            out.append(org)
    return out


def trips_for(org: Organization, now: datetime) -> list[Trip]:
    soon = Q(status=Trip.Status.PLANNED, departure__gte=now - timedelta(hours=1), departure__lte=now + AHEAD)
    on_road = Q(status=Trip.Status.IN_PROGRESS, departure__gte=now - ON_ROAD_LOOKBACK)
    trips = list(Trip.objects.filter(soon | on_road, organization=org).order_by("departure")[: MAX_TRIPS * 2])
    # Worst first, then by departure; trips not planned yet last.
    trips.sort(key=lambda t: (-(_level(t) if _level(t) is not None else -1), t.departure))
    return trips[:MAX_TRIPS]


def _level(trip: Trip) -> int | None:
    return ((trip.summary or {}).get("watch") or {}).get("level")


def _line(trip: Trip) -> dict:
    from .tasks import _local, _route, _where

    summary = trip.summary or {}
    watch = summary.get("watch") or {}
    tz = (summary.get("route") or {}).get("origin_tz")
    when = (
        f"on the road since {_local(trip.departure, tz)}"
        if trip.status == Trip.Status.IN_PROGRESS
        else f"leaves {_local(trip.departure, tz)}"
    )
    closures = [c.get("name", "") for c in (summary.get("route") or {}).get("closures", []) if c.get("name")]
    return {
        "level": texts.level(watch["level"]).ljust(13),
        "route": _route(trip),
        "reference": trip.reference,
        "when": when,
        "where": _where(watch, "en") if watch.get("level", 0) >= Risk.MODERATE else "",
        "hazards": texts.factors(watch.get("factors", [])) if watch.get("factors") else "",
        "closures": ", ".join(closures[:3]),
    }


def _recipients(org: Organization) -> list[tuple[Membership, AlertPreference]]:
    members = Membership.objects.select_related("user", "alert_preference").filter(
        organization=org, role__in=ALERT_ROLES, user__is_active=True
    )
    return [(m, pref) for m in members if (pref := AlertPreference.for_membership(m)).digest]


def _push(org: Organization, user_ids: list[int], attention: list[Trip], checked: int) -> None:
    from .tasks import _route

    for sub in PushSubscription.objects.filter(user_id__in=user_ids):
        lang = sub.language
        if attention:
            title = texts.DIGEST_ATTENTION.get(lang, texts.DIGEST_ATTENTION["en"]).format(n=len(attention))
            body = " · ".join(f"{texts.level(_level(t), lang)}: {_route(t)}" for t in attention[:2])
        else:
            title = texts.DIGEST_CLEAR.get(lang, texts.DIGEST_CLEAR["en"])
            body = texts.DIGEST_CHECKED.get(lang, texts.DIGEST_CHECKED["en"]).format(n=checked)
        message = {
            "title": title,
            "body": body,
            "url": "/fleet",
            "tag": f"digest-{org.pk}",
            "lang": lang,
            "dir": "rtl" if lang in texts.RTL else "ltr",
        }
        try:
            push.send(push.Target(sub.endpoint, sub.p256dh, sub.auth), message, topic=f"digest{org.pk.hex[:20]}")
        except push.Gone:
            sub.delete()
        except push.PushError as exc:  # a morning summary isn't worth a retry; the email carries it
            log.info("digest push to device %s failed: %s", sub.pk, exc)


def send(org: Organization, now: datetime | None = None) -> int:
    """Send one company's digest for its local today. Returns how many people got it (0 if already sent)."""
    now = now or timezone.now()
    local = now.astimezone(local_zone(org))
    try:
        with transaction.atomic():
            record = Digest.objects.create(organization=org, date=local.date())
    except IntegrityError:
        return 0  # another run got here first

    trips = trips_for(org, now)
    checked = [t for t in trips if _level(t) is not None]
    if not checked:  # nothing on the road or leaving today: no email to skim past
        return 0
    attention = [t for t in checked if _level(t) >= Risk.HIGH]
    people = _recipients(org)
    ctx = {
        "organization": org.name,
        "checked_at": local.strftime("%H:%M %Z"),
        "trips": [_line(t) for t in checked],
        "attention": len(attention),
        "unchecked": len(trips) - len(checked),
        "link": f"{settings.FRONTEND_URL}/fleet",
    }
    subject = " ".join(render_to_string("alerts/email/digest_subject.txt", ctx).split())
    sent = 0
    for membership, _pref in people:
        body = render_to_string("alerts/email/digest_message.txt", {**ctx, "name": membership.user.display_name})
        try:
            send_mail(subject, body, None, [membership.user.email])
            sent += 1
        except OSError as exc:  # SMTPException is an OSError: one bad address mustn't stop the rest
            log.warning("digest email for membership %s failed: %s", membership.pk, type(exc).__name__)
    if push.enabled():
        _push(org, [m.user_id for m, pref in people if pref.push], attention, len(checked))
    record.trips, record.recipients = len(checked), sent
    record.save(update_fields=["trips", "recipients"])
    log.info("digest for %s on %s: %d trips, %d people", org.pk, record.date, len(checked), sent)
    return sent
