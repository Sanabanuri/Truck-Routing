from rest_framework import generics
from rest_framework.exceptions import ValidationError

from orgs.roles import Perm
from orgs.tenancy import OrgScopedMixin

from .models import AuditEvent
from .serializers import AuditEventSerializer

TYPES = frozenset({"company", "member", "invitation", "vehicle", "driver", "route", "trip"})


class ActivityView(OrgScopedMixin, generics.ListAPIView):
    """GET ?type=trip: the company's activity log, newest first."""

    serializer_class = AuditEventSerializer
    read_perm = Perm.AUDIT_VIEW
    write_perm = Perm.AUDIT_VIEW

    def get_queryset(self):
        qs = AuditEvent.objects.filter(organization=self.org).select_related("actor")
        if kind := self.request.query_params.get("type"):
            if kind not in TYPES:
                raise ValidationError({"type": f"Use one of: {', '.join(sorted(TYPES))}."})
            qs = qs.filter(target_type=kind)
        if target := self.request.query_params.get("target"):
            qs = qs.filter(target_id=target[:64])
        return qs
