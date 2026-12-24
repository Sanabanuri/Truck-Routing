"""Everything a company has stored with us, as one JSON document (the owner's copy of their data)."""

from __future__ import annotations

from django.utils import timezone

from orgs.models import Invitation, Membership, Organization

from .models import Driver, Trip, TripTemplate, Vehicle

FORMAT_VERSION = 1


def build(org: Organization, ctx: dict) -> dict:
    # Every other app builds on fleet; their serializers are imported here, when an export runs.
    from alerts.models import Alert
    from alerts.serializers import AlertSerializer
    from audit.models import AuditEvent
    from audit.serializers import AuditEventSerializer
    from billing.models import Invoice
    from billing.serializers import InvoiceSerializer
    from orgs.serializers import MemberSerializer, OrganizationSerializer

    from .serializers import DriverSerializer, TripSerializer, TripTemplateSerializer, VehicleSerializer

    trips = Trip.objects.filter(organization=org).select_related("vehicle", "driver", "approval_by", "created_by")
    return {
        "format": FORMAT_VERSION,
        "exported_at": timezone.now(),
        "company": OrganizationSerializer(org).data,
        "members": MemberSerializer(
            Membership.objects.filter(organization=org).select_related("user"), many=True, context=ctx
        ).data,
        "invitations": [
            {"email": i.email, "role": i.role, "created_at": i.created_at, "expires_at": i.expires_at}
            for i in Invitation.objects.filter(organization=org).pending()
        ],
        "vehicles": VehicleSerializer(Vehicle.objects.filter(organization=org), many=True, context=ctx).data,
        "drivers": DriverSerializer(
            Driver.objects.filter(organization=org).select_related("membership__user"), many=True, context=ctx
        ).data,
        "routes": TripTemplateSerializer(
            TripTemplate.objects.filter(organization=org).select_related("vehicle"), many=True, context=ctx
        ).data,
        "trips": TripSerializer(trips.order_by("departure"), many=True, context=ctx).data,
        "alerts": AlertSerializer(
            Alert.objects.filter(trip__organization=org).select_related("trip").order_by("created_at"),
            many=True,
            context=ctx,
        ).data,
        "activity": AuditEventSerializer(
            AuditEvent.objects.filter(organization=org).select_related("actor").order_by("created_at"),
            many=True,
            context=ctx,
        ).data,
        "invoices": InvoiceSerializer(Invoice.objects.filter(organization=org).order_by("created_at"), many=True).data,
    }
