"""Outgoing organization email."""

from __future__ import annotations

import logging
import secrets
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Invitation, hash_token

log = logging.getLogger(__name__)


@shared_task(
    name="orgs.send_invitation",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=30,
    max_retries=3,
)
def send_invitation(invitation_id: str) -> bool:
    """Mint a fresh token, store only its hash, and email the link.

    The token never leaves this task except inside the email, so it is not in
    the broker, the database or any log. Each send invalidates older links.
    """
    with transaction.atomic():
        inv = (
            # Lock only the invitation: PostgreSQL refuses FOR UPDATE on the nullable side of a join.
            Invitation.objects.select_for_update(of=("self",))
            .select_related("organization", "invited_by")
            .filter(pk=invitation_id, accepted_at__isnull=True)
            .first()
        )
        if inv is None or inv.is_expired:
            return False
        token = secrets.token_urlsafe(32)
        inv.token_hash = hash_token(token)
        inv.sent_at = timezone.now()
        inv.save(update_fields=["token_hash", "sent_at"])

    ctx = {
        "product": "Lanecast",
        "organization": inv.organization.name,
        "inviter": inv.invited_by.display_name if inv.invited_by else "",
        "role": inv.get_role_display(),
        # The token rides in the fragment: browsers never send it to any server or in a Referer.
        "link": f"{settings.FRONTEND_URL}/invite#{token}",
        "days": settings.INVITATION_TTL_DAYS,
    }
    subject = " ".join(render_to_string("orgs/email/invitation_subject.txt", ctx).split())
    send_mail(subject, render_to_string("orgs/email/invitation_message.txt", ctx), None, [inv.email])
    log.info("invitation %s sent", inv.pk)
    return True
