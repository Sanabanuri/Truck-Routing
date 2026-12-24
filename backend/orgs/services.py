"""Organization rules that must hold however a change is made."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Invitation, Membership, Organization, hash_token
from .roles import Role

LAST_OWNER = "An organization needs at least one owner. Make someone else an owner first."


def delete_organization(org: Organization) -> None:
    """Delete a company and everything in it, as one change.

    Trips go first: a trip PROTECTs its vehicle (a vehicle in use can't be deleted on its
    own), and Django refuses a protected row even when its protector is in the same
    cascade. Alerts, notifications and deliveries cascade from the trips.
    """
    from fleet.models import Trip  # fleet builds on orgs; import late to keep the layering

    with transaction.atomic():
        Trip.objects.filter(organization=org).delete()
        org.delete()


def create_organization(user, *, name: str, region: str, approval_from: int = 0) -> Membership:
    with transaction.atomic():
        owned = Membership.objects.filter(user=user, role=Role.OWNER).count()
        if owned >= settings.MAX_OWNED_ORGS:
            raise ValidationError({"detail": f"You can own at most {settings.MAX_OWNED_ORGS} organizations."})
        org = Organization.objects.create(name=name, region=region, approval_from=approval_from, created_by=user)
        membership = Membership.objects.create(organization=org, user=user, role=Role.OWNER)
        from billing.services import subscription_for  # billing builds on orgs

        subscription_for(org)  # every new company starts on a trial
        return membership


def _lock_org(org_id) -> None:
    # Serializes owner changes per organization, so two requests can't each
    # demote "the other" last owner at the same time.
    Organization.objects.select_for_update().filter(pk=org_id).first()


def _would_orphan(membership: Membership) -> bool:
    if membership.role != Role.OWNER:
        return False
    others = Membership.objects.filter(organization_id=membership.organization_id, role=Role.OWNER)
    return not others.exclude(pk=membership.pk).exists()


def change_role(membership: Membership, role: str) -> Membership:
    with transaction.atomic():
        _lock_org(membership.organization_id)
        membership.refresh_from_db()
        if role != Role.OWNER and _would_orphan(membership):
            raise ValidationError({"role": LAST_OWNER})
        membership.role = role
        membership.save(update_fields=["role"])
    return membership


def remove_member(membership: Membership) -> None:
    with transaction.atomic():
        _lock_org(membership.organization_id)
        if _would_orphan(membership):
            raise ValidationError({"detail": LAST_OWNER})
        membership.delete()  # a linked driver profile keeps its history, unlinked (SET_NULL)


def invite(org: Organization, *, email: str, role: str, by) -> Invitation:
    email = email.strip().lower()
    if Membership.objects.filter(organization=org, user__email__iexact=email).exists():
        raise ValidationError({"email": "This person is already a member."})
    expires = timezone.now() + timedelta(days=settings.INVITATION_TTL_DAYS)
    from billing import services as billing
    from billing.plans import Feature, Limit

    if role == Role.DRIVER:
        billing.require(org, Feature.DRIVER_APP)
    with transaction.atomic():
        open_invites = Invitation.objects.select_for_update().filter(accepted_at__isnull=True)
        inv = open_invites.filter(organization=org, email=email).first()
        if inv is None or inv.is_expired:
            billing.check(org, Limit.MEMBERS, lock=True)  # a re-invite takes no new place
        if inv is None:
            inv = Invitation.objects.create(organization=org, email=email, role=role, invited_by=by, expires_at=expires)
        else:  # re-inviting refreshes the role, the expiry and (when mailed) the link
            inv.role, inv.invited_by, inv.expires_at = role, by, expires
            inv.save(update_fields=["role", "invited_by", "expires_at"])
        from .tasks import send_invitation

        inv_id = str(inv.pk)
        transaction.on_commit(lambda: send_invitation.delay(inv_id))
    return inv


def find_invitation(token: str) -> Invitation | None:
    return (
        Invitation.objects.select_related("organization", "invited_by")
        .filter(token_hash=hash_token(token), accepted_at__isnull=True)
        .first()
    )


INVALID_INVITE = "This invitation link is no longer valid. Ask for a new one."


def accept(token: str, user) -> Membership:
    with transaction.atomic():
        open_invites = Invitation.objects.select_for_update().filter(accepted_at__isnull=True)
        inv = open_invites.filter(token_hash=hash_token(token)).first()
        if inv is None or inv.is_expired:
            raise ValidationError({"detail": INVALID_INVITE})
        if inv.email != user.email.lower():
            # A forwarded link must not let someone else join.
            raise PermissionDenied(f"This invitation was sent to {inv.email}. Sign in with that address to accept it.")
        existing = Membership.objects.filter(organization_id=inv.organization_id, user=user).first()
        if existing is None:
            from billing import services as billing
            from billing.plans import Limit

            # The open invitation already holds a place; joining only turns it into a member.
            billing.check(inv.organization, Limit.MEMBERS, adding=0, lock=True)
        membership, _ = Membership.objects.get_or_create(
            organization_id=inv.organization_id, user=user, defaults={"role": inv.role}
        )
        inv.accepted_at, inv.accepted_by = timezone.now(), user
        inv.save(update_fields=["accepted_at", "accepted_by"])
    return membership
