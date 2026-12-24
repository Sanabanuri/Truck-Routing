"""Session context, organizations, members and invitations."""

from __future__ import annotations

from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from audit.services import diff, record, snapshot

from . import services
from .models import Invitation, Membership
from .roles import Perm
from .serializers import (
    ConfirmNameSerializer,
    InvitationSerializer,
    MemberSerializer,
    MembershipSummarySerializer,
    OrganizationSerializer,
    RoleSerializer,
    TokenSerializer,
    UserSerializer,
)
from .tenancy import OrgScopedMixin


class InviteThrottle(UserRateThrottle):
    scope = "invite"  # sending invitations and redeeming links: both mail or probe tokens


def _memberships(user):
    return (
        Membership.objects.filter(user=user)
        .select_related("organization", "organization__subscription")
        .order_by("organization__name")
    )


@ensure_csrf_cookie  # the React app's first call: it also hands the browser its CSRF cookie
@api_view(["GET", "PATCH"])
@permission_classes([permissions.AllowAny])
def me_view(request):
    user = request.user
    if not user.is_authenticated:
        if request.method != "GET":
            return Response({"detail": "Sign in first."}, status=status.HTTP_401_UNAUTHORIZED)
        return Response({"user": None, "memberships": []})
    if request.method == "PATCH":
        s = UserSerializer(user, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
    return Response(
        {
            "user": UserSerializer(user).data,
            "memberships": MembershipSummarySerializer(_memberships(user), many=True).data,
        }
    )


class OrganizationListView(APIView):
    def get(self, request):
        return Response(MembershipSummarySerializer(_memberships(request.user), many=True).data)

    def post(self, request):
        s = OrganizationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        membership = services.create_organization(request.user, **s.validated_data)
        record(membership.organization, "company.created", target=membership.organization, request=request)
        return Response(MembershipSummarySerializer(membership).data, status=status.HTTP_201_CREATED)


class OrganizationDetailView(OrgScopedMixin, APIView):
    read_perm = None  # any member may read their organization
    write_perm = Perm.ORG_MANAGE

    def get(self, request, org_id):
        return Response(MembershipSummarySerializer(self.membership).data)

    def patch(self, request, org_id):
        s = OrganizationSerializer(self.org, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        if s.validated_data.get("approval_from") and s.validated_data["approval_from"] != self.org.approval_from:
            from billing import services as billing
            from billing.plans import Feature

            billing.require(self.org, Feature.APPROVALS)
        fields = ("name", "region", "approval_from")
        before = snapshot(self.org, fields)
        s.save()
        if changes := diff(before, snapshot(s.instance, fields)):
            record(s.instance, "company.updated", target=s.instance, changes=changes, request=request)
        self.membership.organization = s.instance
        return Response(MembershipSummarySerializer(self.membership).data)


class OrganizationDeleteView(OrgScopedMixin, APIView):
    """Deletes the organization and everything in it. The caller retypes its name."""

    read_perm = None
    write_perm = Perm.ORG_MANAGE

    def post(self, request, org_id):
        s = ConfirmNameSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["confirm"].strip() != self.org.name:
            raise ValidationError({"confirm": "Type the organization's name exactly to delete it."})
        services.delete_organization(self.org)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LeaveView(OrgScopedMixin, APIView):
    read_perm = None
    write_perm = None  # any member may leave

    def post(self, request, org_id):
        services.remove_member(self.membership)
        record(self.org, "member.left", label=request.user.email, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberViewSet(
    OrgScopedMixin, mixins.ListModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    serializer_class = MemberSerializer
    read_perm = Perm.MEMBERS_VIEW
    write_perm = Perm.MEMBERS_MANAGE
    pagination_class = None  # bounded by the size of one organization
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return Membership.objects.filter(organization=self.org).select_related("user").order_by("created_at")

    def partial_update(self, request, *args, **kwargs):
        target = self.get_object()
        s = RoleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        before = target.role
        services.change_role(target, s.validated_data["role"])
        if target.role != before:
            record(
                self.org,
                "member.role_changed",
                target=target,
                label=target.user.email,
                changes={"role": [before, target.role]},
                request=request,
            )
        return Response(self.get_serializer(target).data)

    def perform_destroy(self, instance: Membership) -> None:
        email = instance.user.email
        services.remove_member(instance)
        record(self.org, "member.removed", label=email, request=self.request)


class InvitationViewSet(
    OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    serializer_class = InvitationSerializer
    read_perm = Perm.MEMBERS_MANAGE  # pending emails are visible to those who can invite
    write_perm = Perm.MEMBERS_MANAGE
    pagination_class = None

    def get_queryset(self):
        return (
            Invitation.objects.filter(organization=self.org, accepted_at__isnull=True)
            .select_related("invited_by")
            .order_by("-created_at")
        )

    def get_throttles(self):
        if self.action in {"create", "resend"}:
            return [InviteThrottle()]
        return super().get_throttles()

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        inv = services.invite(self.org, by=request.user, **s.validated_data)
        inv.refresh_from_db()
        record(
            self.org, "invitation.sent", target=inv, label=inv.email, changes={"role": ["", inv.role]}, request=request
        )
        return Response(self.get_serializer(inv).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def resend(self, request, org_id, pk=None):
        inv = self.get_object()
        services.invite(self.org, email=inv.email, role=inv.role, by=request.user)
        inv.refresh_from_db()
        record(self.org, "invitation.resent", target=inv, label=inv.email, request=request)
        return Response(self.get_serializer(inv).data)

    def perform_destroy(self, instance: Invitation) -> None:
        email = instance.email
        instance.delete()
        record(self.org, "invitation.revoked", label=email, request=self.request)


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([InviteThrottle])
def invitation_preview_view(request):
    """What an invitation link offers, so the page can explain it before sign-in."""
    s = TokenSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    inv = services.find_invitation(s.validated_data["token"])
    if inv is None or inv.is_expired:
        return Response({"detail": services.INVALID_INVITE}, status=status.HTTP_404_NOT_FOUND)
    return Response(
        {
            "organization": inv.organization.name,
            "role": inv.role,
            "email": inv.email,
            "invited_by": inv.invited_by.display_name if inv.invited_by else None,
            "expires_at": inv.expires_at,
        }
    )


@api_view(["POST"])
@throttle_classes([InviteThrottle])
def invitation_accept_view(request):
    s = TokenSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    membership = services.accept(s.validated_data["token"], request.user)
    record(
        membership.organization,
        "member.joined",
        target=membership,
        label=request.user.email,
        changes={"role": ["", membership.role]},
        request=request,
    )
    return Response(MembershipSummarySerializer(membership).data)
