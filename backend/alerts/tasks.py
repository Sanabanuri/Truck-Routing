"""Background work: the weather re-check of trips and sending alerts out.

Celery beat runs `alerts.recheck_due_trips` every 5 minutes (see CELERY_BEAT_SCHEDULE); it queues only
the trips that are due: every 10 minutes near departure or on the road, hourly further out.
Without a worker, `manage.py recheck_trips` does the same from cron (run it every 5 minutes).
"""

from __future__ import annotations

import logging
from smtplib import SMTPException
from zoneinfo import ZoneInfo

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError

from billing import services as billing
from billing.plans import Feature
from fleet.models import RoadReport, Trip
from fleet.services import plan_trip
from orgs.models import Membership, Organization
from orgs.roles import ALERT_ROLES, Role
from routing.providers import ProviderError
from routing.risk import Risk

from . import push, texts, whatsapp
from .models import Alert, AlertPreference, Delivery, PushSubscription
from .services import FRESH_WEATHER_S, due_trips, recheck_interval

log = logging.getLogger(__name__)

MAX_PER_RUN = 500  # one beat never queues more than this; the rest wait for the next beat
LOCK_S = 10 * 60
MAX_SEND_ATTEMPTS = 4


def due_ids() -> list[str]:
    """Trips due for a re-check, in companies whose plan includes monitoring (at most MAX_PER_RUN)."""
    due = due_trips()
    # Monitoring is a plan feature: decide once per company, then let the database pick the trips.
    companies = Organization.objects.filter(pk__in=due.values("organization_id")).select_related("subscription")
    watched = [org.pk for org in companies if billing.enabled(org, Feature.ALERTS)]
    return [str(pk) for pk in due.filter(organization_id__in=watched).values_list("pk", flat=True)[:MAX_PER_RUN]]


@shared_task(name="alerts.notify_road_report")
def notify_road_report(report_id: str) -> int:
    """Tell the fleet team's devices that a driver reported something. Returns devices reached."""
    report = RoadReport.objects.select_related("trip", "reported_by", "organization").filter(pk=report_id).first()
    if report is None or not push.enabled():
        return 0
    team = Membership.objects.select_related("alert_preference").filter(
        organization_id=report.organization_id, role__in=ALERT_ROLES, user__is_active=True
    )
    users = [m.user_id for m in team if AlertPreference.for_membership(m).push and m.user_id != report.reported_by_id]
    reached = 0
    for sub in PushSubscription.objects.filter(user_id__in=users):
        lang = sub.language
        parts = [_route(report.trip)] if report.trip else []
        if report.note:
            parts.append(report.note[:140])
        if report.reported_by:
            parts.append(report.reported_by.display_name)
        message = {
            "title": texts.report_title(report.kind, lang),
            "body": " · ".join(p for p in parts if p),
            "url": "/fleet",
            "tag": f"report-{report.pk}",
            "lang": lang,
            "dir": "rtl" if lang in texts.RTL else "ltr",
            "urgent": report.kind in ("closed", "accident", "flooding"),
        }
        try:
            push.send(push.Target(sub.endpoint, sub.p256dh, sub.auth), message, urgency="high")
            reached += 1
        except push.Gone:
            sub.delete()
        except push.PushError as exc:
            log.info("road report push to device %s failed: %s", sub.pk, exc)
    return reached


@shared_task(name="alerts.send_digests")
def send_digests() -> int:
    """Send the morning digest to every company whose digest hour it is now."""
    from . import digest

    orgs = digest.due()
    for org in orgs:
        digest.send(org)
    return len(orgs)


@shared_task(name="alerts.recheck_due_trips")
def recheck_due_trips() -> int:
    ids = due_ids()
    for trip_id in ids:
        recheck_trip.delay(trip_id)
    log.info("queued %d trip re-checks", len(ids))
    return len(ids)


@shared_task(
    name="alerts.recheck_trip",
    autoretry_for=(ProviderError,),
    retry_backoff=120,
    max_retries=2,
    rate_limit="30/m",  # the free routing and weather services are shared; don't burst
)
def recheck_trip(trip_id: str) -> bool:
    """Re-plan one trip. Returns whether it was planned. Safe to run twice: a lock and a freshness check."""
    key = f"alerts:recheck:{trip_id}"
    if not cache.add(key, 1, LOCK_S):
        return False
    try:
        trip = (
            Trip.objects.select_related("vehicle", "driver")
            .filter(pk=trip_id, status__in=[Trip.Status.PLANNED, Trip.Status.IN_PROGRESS])
            .first()
        )
        now = timezone.now()
        if trip is None or (trip.planned_at and trip.planned_at > now - recheck_interval(trip, now) / 2):
            return False
        arrival = ((trip.summary or {}).get("route") or {}).get("arrival")
        if trip.status == Trip.Status.IN_PROGRESS and arrival and (at := parse_datetime(arrival)) and at < now:
            return False  # should have arrived: nothing ahead to watch
        try:
            plan_trip(trip, weather_max_age_s=FRESH_WEATHER_S)
        except ValidationError:  # left the forecast window since it was queued
            return False
        billing.count(trip.organization, "rechecks")  # metered for cost, never limited: it's safety
        return True
    finally:
        cache.delete(key)


def _wants_email(alert: Alert, pref: AlertPreference) -> bool:
    if not pref.email:
        return False
    if alert.kind == Alert.Kind.RISK_EASED:
        return alert.level_from >= pref.email_level  # they heard it rise; tell them it passed
    return alert.level_to >= pref.email_level


@shared_task(name="alerts.deliver")
def deliver_alert(alert_id: str) -> int:
    """Create one delivery per outside channel and recipient, then send each. Idempotent."""
    alert = Alert.objects.select_related("trip__driver", "trip__organization").filter(pk=alert_id).first()
    if alert is None:
        return 0
    memberships = {
        m.user_id: m
        for m in Membership.objects.select_related("alert_preference", "user").filter(
            organization_id=alert.organization_id, user_id__in=alert.notifications.values("user_id")
        )
    }
    with_devices = (
        set(PushSubscription.objects.filter(user_id__in=memberships).values_list("user_id", flat=True))
        if push.enabled()
        else set()
    )
    for user_id, membership in memberships.items():
        if not membership.user.is_active:
            continue
        pref = AlertPreference.for_membership(membership)
        if _wants_email(alert, pref):
            Delivery.objects.get_or_create(alert=alert, channel=Delivery.Channel.EMAIL, user_id=user_id)
        if pref.push and user_id in with_devices:
            Delivery.objects.get_or_create(alert=alert, channel=Delivery.Channel.PUSH, user_id=user_id)

    driver = alert.trip.driver
    serious = alert.level_to >= Risk.HIGH or alert.kind == Alert.Kind.RISK_EASED
    if (
        whatsapp.enabled()
        and billing.enabled(alert.trip.organization, Feature.WHATSAPP)
        and serious
        and driver is not None
        and driver.is_active
        and driver.phone
        and driver.whatsapp_opt_in_at is not None
    ):
        Delivery.objects.get_or_create(alert=alert, channel=Delivery.Channel.WHATSAPP, driver=driver)

    pending = list(alert.deliveries.filter(status=Delivery.Status.PENDING).values_list("pk", flat=True))
    for pk in pending:
        send_delivery.delay(pk)
    return len(pending)


def _short(label: str) -> str:
    """ "Karachi, Sindh, PK" → "Karachi": the way the app names places in lists."""
    return label.split(",", 1)[0].strip() or label


def _route(trip: Trip) -> str:
    return f"{_short(trip.origin_label)} → {_short(trip.destination_label)}"


def _local(dt, tz: str | None) -> str:
    """A time in the zone it happens in, with that zone's abbreviation (e.g. "25 Dec 02:00 PKT")."""
    try:
        dt = dt.astimezone(ZoneInfo(tz or "UTC"))
    except (KeyError, ValueError):
        pass
    return dt.strftime("%d %b %H:%M %Z").strip()


def _where(watch: dict, lang: str) -> str:
    eta = parse_datetime(watch.get("eta") or "")
    if eta is None:
        return ""
    km = watch.get("km")
    when = _local(eta, watch.get("tz"))
    if km is None:
        return when
    return f"km {km:,.0f} · {when}" if lang == "en" else f"{km:,.0f} km · {when}"


def _email(delivery: Delivery) -> None:
    alert, user = delivery.alert, delivery.user
    trip = alert.trip
    ctx = {
        "name": user.display_name,
        "route": _route(trip),
        "reference": trip.reference,
        "departure": _local(trip.departure, ((trip.summary or {}).get("route") or {}).get("origin_tz")),
        "rose": alert.kind == Alert.Kind.RISK_ROSE,
        "level_from": texts.level(alert.level_from),
        "level_to": texts.level(alert.level_to),
        "where": _where(alert.watch, "en"),
        "hazards": texts.factors(alert.watch.get("factors", [])),
        "link": f"{settings.FRONTEND_URL}/fleet/alerts",
        "organization": alert.organization.name,
    }
    subject = " ".join(render_to_string("alerts/email/alert_subject.txt", ctx).split())
    send_mail(subject, render_to_string("alerts/email/alert_message.txt", ctx), None, [user.email])


def _whatsapp(delivery: Delivery) -> str:
    alert, driver = delivery.alert, delivery.driver
    trip, lang = alert.trip, driver.language
    rose = alert.kind == Alert.Kind.RISK_ROSE
    return whatsapp.send_template(
        driver.phone,
        settings.WHATSAPP_TEMPLATE_RISK if rose else settings.WHATSAPP_TEMPLATE_EASED,
        lang,
        [
            _route(trip),
            texts.level(alert.level_to, lang),
            _where(alert.watch, lang) or "—",
            texts.factors(alert.watch.get("factors", []), lang),
        ],
    )


def push_message(alert: Alert, lang: str, url: str) -> dict:
    """The notification a browser shows: title, one line of detail, and where a tap leads."""
    trip, rose = alert.trip, alert.kind == Alert.Kind.RISK_ROSE
    detail = [_route(trip), _where(alert.watch, lang)]
    if rose:
        detail.append(texts.factors(alert.watch.get("factors", []), lang))
    return {
        "title": texts.push_title(rose, alert.level_to, lang),
        "body": " · ".join(part for part in detail if part),
        "url": url,
        "tag": f"trip-{trip.pk}",  # a newer alert on the same trip replaces the older one on screen
        "lang": lang,
        "dir": "rtl" if lang in texts.RTL else "ltr",
        "urgent": alert.severity == Alert.Severity.CRITICAL,
    }


def _push(delivery: Delivery) -> int:
    """Send to every device the person turned notifications on. Returns how many took it."""
    alert = delivery.alert
    role = (
        Membership.objects.filter(organization_id=alert.organization_id, user_id=delivery.user_id)
        .values_list("role", flat=True)
        .first()
    )
    url = "/driver" if role == Role.DRIVER else "/fleet/alerts"
    urgency = "high" if alert.kind == Alert.Kind.RISK_ROSE and alert.level_to >= Risk.HIGH else "normal"
    sent, retry = 0, False
    for sub in PushSubscription.objects.filter(user_id=delivery.user_id):
        target = push.Target(sub.endpoint, sub.p256dh, sub.auth)
        try:
            push.send(target, push_message(alert, sub.language, url), urgency=urgency, topic=alert.trip_id.hex)
        except push.Gone:
            sub.delete()  # turned off or expired on that device: forget it
        except push.PushError as exc:
            retry = retry or exc.transient
        else:
            sent += 1
            PushSubscription.objects.filter(pk=sub.pk).update(last_sent_at=timezone.now())
    if sent:
        return sent
    raise push.PushError("no device took it", transient=retry)


@shared_task(name="alerts.send_delivery", bind=True, max_retries=MAX_SEND_ATTEMPTS - 1)
def send_delivery(self, delivery_id: int) -> str:
    # One sender at a time per delivery, so a re-queued copy can't send the message twice.
    key = f"alerts:delivery:{delivery_id}"
    if not cache.add(key, 1, LOCK_S):
        return "busy"
    try:
        return _send(self, delivery_id)
    finally:
        cache.delete(key)


def _send(task, delivery_id: int) -> str:
    with transaction.atomic():
        delivery = (
            # Lock only the delivery: PostgreSQL refuses FOR UPDATE on the nullable side of a join.
            Delivery.objects.select_for_update(of=("self",))
            .select_related("alert__trip", "alert__organization", "user", "driver")
            .filter(pk=delivery_id, status=Delivery.Status.PENDING)
            .first()
        )
        if delivery is None:
            return "skipped"
        delivery.attempts += 1
        delivery.save(update_fields=["attempts"])

    transient = True
    try:
        if delivery.channel == Delivery.Channel.EMAIL:
            _email(delivery)
        elif delivery.channel == Delivery.Channel.PUSH:
            delivery.provider_id = f"{_push(delivery)} device(s)"
        else:
            delivery.provider_id = _whatsapp(delivery)
    except (SMTPException, OSError) as exc:
        error = type(exc).__name__
    except (whatsapp.WhatsAppError, push.PushError) as exc:
        error, transient = str(exc), exc.transient
    else:
        delivery.status, delivery.sent_at, delivery.error = Delivery.Status.SENT, timezone.now(), ""
        delivery.save(update_fields=["status", "sent_at", "error", "provider_id"])
        return "sent"

    delivery.error = error[:200]
    if transient and delivery.attempts < MAX_SEND_ATTEMPTS:
        delivery.save(update_fields=["error"])
        raise task.retry(countdown=60 * 2**delivery.attempts)
    delivery.status = Delivery.Status.FAILED
    delivery.save(update_fields=["status", "error"])
    log.warning("delivery %s (%s) failed: %s", delivery.pk, delivery.channel, delivery.error)
    return "failed"
