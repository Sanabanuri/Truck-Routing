from __future__ import annotations

from rest_framework import serializers

from accounts.models import User

from .models import APPROVAL_CHOICES, REGION_CHOICES, Invitation, Membership, Organization
from .roles import Role
from .validators import plain_text


def _clean_name(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise serializers.ValidationError("This field may not be blank.")
    return value


class OrganizationSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=120, validators=[plain_text])
    region = serializers.ChoiceField(choices=REGION_CHOICES, default="pk")
    approval_from = serializers.ChoiceField(choices=APPROVAL_CHOICES, default=0)

    class Meta:
        model = Organization
        fields = ["id", "name", "region", "approval_from", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value: str) -> str:
        return _clean_name(value)


class MembershipSummarySerializer(serializers.ModelSerializer):
    """One of the caller's own memberships, with what the role allows."""

    organization = OrganizationSerializer(read_only=True)
    permissions = serializers.SerializerMethodField()
    plan = serializers.SerializerMethodField()
    features = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ["id", "organization", "role", "permissions", "plan", "features"]

    def get_permissions(self, m: Membership) -> list[str]:
        return sorted(m.permissions)

    def get_plan(self, m: Membership) -> dict:
        from billing.services import subscription_for  # billing builds on orgs

        sub = subscription_for(m.organization)
        return {"code": sub.effective_plan().code, "state": sub.state(), "trial_ends_at": sub.trial_ends_at}

    def get_features(self, m: Membership) -> list[str]:
        from billing.services import features_of

        return sorted(features_of(m.organization))


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(max_length=150, allow_blank=True, required=False, validators=[plain_text])

    class Meta:
        model = User
        fields = ["id", "email", "full_name"]
        read_only_fields = ["id", "email"]

    def validate_full_name(self, value: str) -> str:
        return " ".join(value.split())


class MemberSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    is_you = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ["id", "user", "role", "created_at", "is_you"]
        read_only_fields = ["id", "user", "created_at", "is_you"]

    def get_is_you(self, m: Membership) -> bool:
        return m.user_id == self.context["request"].user.pk


class RoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Role.choices)


class InvitationSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(max_length=254)
    role = serializers.ChoiceField(choices=Role.choices)
    invited_by = serializers.SerializerMethodField()
    expired = serializers.BooleanField(source="is_expired", read_only=True)

    class Meta:
        model = Invitation
        fields = ["id", "email", "role", "invited_by", "created_at", "expires_at", "sent_at", "expired"]
        read_only_fields = ["id", "invited_by", "created_at", "expires_at", "sent_at", "expired"]

    def get_invited_by(self, inv: Invitation) -> str | None:
        return inv.invited_by.display_name if inv.invited_by else None


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(min_length=20, max_length=128, trim_whitespace=True)


class ConfirmNameSerializer(serializers.Serializer):
    confirm = serializers.CharField(max_length=120)
