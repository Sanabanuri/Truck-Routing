"""Tenant isolation: one place decides which organization a request may touch.

- Every tenant-owned row carries `organization` (TenantModel).
- Org-scoped endpoints live under /api/orgs/<org_id>/ and resolve the caller's
  membership first. A caller who is not a member gets 404, the same answer as for
  an organization that does not exist, so ids reveal nothing.
- Querysets are always filtered by that organization, and related ids sent by the
  client are only accepted from the same organization (OrgRelatedField).
"""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.core.exceptions import ImproperlyConfigured
from django.db import models
from rest_framework import permissions, serializers, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied

from .models import Membership, Organization
from .roles import Perm

_UNSET: Any = object()


class TenantModel(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


def resolve_membership(request, org_id) -> Membership:
    try:
        org_uuid = org_id if isinstance(org_id, uuid.UUID) else uuid.UUID(str(org_id))
    except ValueError:
        raise NotFound() from None
    membership = (
        Membership.objects.select_related("organization")
        .filter(organization_id=org_uuid, user_id=request.user.pk)
        .first()
    )
    if membership is None:
        raise NotFound()
    return membership


class OrgPermission(permissions.BasePermission):
    """Attach `view.membership`, then require the permission the view asks for."""

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        view.membership = resolve_membership(request, view.kwargs["org_id"])
        needed = view.required_perm(request)
        if needed is None:
            return True
        options = needed if isinstance(needed, tuple) else (needed,)
        if not any(view.membership.has(p) for p in options):
            raise PermissionDenied("Your role in this organization can't do that.")
        return True


class OrgScopedMixin:
    """Shared by every view under /api/orgs/<org_id>/."""

    permission_classes: ClassVar[list] = [permissions.IsAuthenticated, OrgPermission]
    # One permission, any of several (a tuple), or None for "any member". Every
    # view must set both: a forgotten one fails closed instead of opening up.
    read_perm: ClassVar[Any] = _UNSET
    write_perm: ClassVar[Any] = _UNSET
    membership: Membership

    def required_perm(self, request) -> Perm | tuple[Perm, ...] | None:
        perm = self.read_perm if request.method in permissions.SAFE_METHODS else self.write_perm
        if perm is _UNSET:
            raise ImproperlyConfigured(f"{type(self).__name__} must set read_perm and write_perm.")
        return perm

    @property
    def org(self) -> Organization:
        return self.membership.organization

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if hasattr(self, "membership"):
            ctx["org"] = self.org
            ctx["membership"] = self.membership
        return ctx


class OrgScopedViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    """CRUD over one tenant model, always filtered to the caller's organization."""

    model: ClassVar[type[TenantModel]]
    http_method_names: ClassVar[list[str]] = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return self.model.objects.filter(organization=self.org)

    def perform_create(self, serializer) -> None:
        serializer.save(organization=self.org)


class OrgRelatedField(serializers.PrimaryKeyRelatedField):
    """A foreign key the client may only point at rows of its own organization.

    Ids from another organization fail exactly like ids that don't exist.
    """

    def __init__(self, *, org_lookup: str = "organization", **kwargs) -> None:
        self.org_lookup = org_lookup
        super().__init__(**kwargs)

    def get_queryset(self):
        org = self.context.get("org")
        if org is None:  # never fall back to an unscoped queryset
            return super().get_queryset().none()
        return super().get_queryset().filter(**{self.org_lookup: org})
