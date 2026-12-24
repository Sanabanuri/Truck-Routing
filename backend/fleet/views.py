"""Fleet CRUD. Every queryset is scoped to the caller's organization by OrgScopedViewSet."""

from __future__ import annotations

import uuid
from datetime import datetime, time

from django.db import transaction
from django.db.models import ProtectedError, Q
from django.http import HttpResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from audit.mixins import AuditedMixin
from audit.services import record
from billing import services as billing
from billing.plans import Feature, Limit
from integrations import events
from orgs.roles import Perm
from orgs.tenancy import OrgScopedMixin, OrgScopedViewSet
from routing.providers import ProviderError
from routing.views import PlanThrottle, provider_error_response

from . import approvals, export, overview, report_pdf, reports, services
from .models import Driver, RoadReport, Trip, TripTemplate, Vehicle
from .serializers import (
    ApprovalSerializer,
    DriverSerializer,
    RoadReportCreateSerializer,
    RoadReportSerializer,
    TripSerializer,
    TripTemplateSerializer,
    VehicleSerializer,
)

MAX_SEARCH = 100


class ReportThrottle(UserRateThrottle):
    scope = "report"  # each report notifies the whole fleet team


def _active_filter(qs, request):
    active = request.query_params.get("active")
    if active in {"true", "1"}:
        return qs.filter(is_active=True)
    if active in {"false", "0"}:
        return qs.filter(is_active=False)
    return qs


class VehicleViewSet(AuditedMixin, OrgScopedViewSet):
    model = Vehicle
    audit_name = "vehicle"
    audit_fields = (
        "name", "registration", "kind", "gross_weight_t", "axle_load_t", "height_m", "width_m", "length_m",
        "axle_count", "hazmat", "is_active",
    )  # fmt: skip
    serializer_class = VehicleSerializer
    read_perm = Perm.VEHICLES_VIEW
    write_perm = Perm.FLEET_MANAGE
    pagination_class = None  # bounded by fleet size; pickers need the whole list

    def get_queryset(self):
        return _active_filter(super().get_queryset(), self.request)

    def create_extra(self) -> dict:
        billing.check(self.org, Limit.VEHICLES, lock=True)  # runs inside the create's transaction
        return {}

    def perform_update(self, serializer) -> None:
        if serializer.validated_data.get("is_active") and not serializer.instance.is_active:
            with transaction.atomic():  # bringing one back from the archive
                billing.check(self.org, Limit.VEHICLES, lock=True)
                super().perform_update(serializer)
            return
        super().perform_update(serializer)

    def delete_instance(self, instance: Vehicle) -> None:
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError(
                {"detail": "This vehicle has trips on record. Archive it instead, so the history stays."}
            ) from None


class DriverViewSet(AuditedMixin, OrgScopedViewSet):
    model = Driver
    audit_name = "driver"
    audit_fields = ("name", "phone", "language", "whatsapp_opt_in_at", "membership", "is_active")
    serializer_class = DriverSerializer
    read_perm = Perm.DRIVERS_VIEW
    write_perm = Perm.FLEET_MANAGE
    pagination_class = None

    def get_queryset(self):
        return _active_filter(super().get_queryset().select_related("membership__user"), self.request)


class TripTemplateViewSet(AuditedMixin, OrgScopedViewSet):
    model = TripTemplate
    audit_name = "route"
    audit_fields = ("name", "origin_label", "destination_label", "vehicle", "region", "interval_km", "rest_stops")
    serializer_class = TripTemplateSerializer
    read_perm = Perm.TRIPS_VIEW_ALL
    write_perm = Perm.TRIPS_MANAGE
    pagination_class = None

    def get_queryset(self):
        return super().get_queryset().select_related("vehicle")

    def create_extra(self) -> dict:
        return {"created_by": self.request.user}


def _day_bound(raw: str | None, *, end: bool) -> datetime | None:
    if not raw:
        return None
    day = parse_date(raw) if len(raw) <= 10 else None
    if day is None:
        raise ValidationError({"detail": "Dates look like 2027-01-31."})
    return timezone.make_aware(datetime.combine(day, time.max if end else time.min), timezone.get_current_timezone())


class TripViewSet(AuditedMixin, OrgScopedViewSet):
    model = Trip
    audit_name = "trip"
    audit_fields = (
        "reference", "origin_label", "destination_label", "departure", "vehicle", "driver", "region", "status",
    )  # fmt: skip
    serializer_class = TripSerializer
    read_perm = (Perm.TRIPS_VIEW_ALL, Perm.TRIPS_VIEW_OWN)
    write_perm = Perm.TRIPS_MANAGE

    def get_queryset(self):
        qs = super().get_queryset().select_related("vehicle", "driver", "created_by", "approval_by", "organization")
        if not self.membership.has(Perm.TRIPS_VIEW_ALL):
            # A driver sees only the trips assigned to their own driver profile.
            qs = qs.filter(driver__membership=self.membership)
        if self.action != "list":
            return qs
        p = self.request.query_params
        statuses = [s for s in p.get("status", "").split(",") if s]
        if statuses:
            if not set(statuses) <= set(Trip.Status.values):
                raise ValidationError({"status": f"Use one or more of: {', '.join(Trip.Status.values)}."})
            qs = qs.filter(status__in=statuses)
        if start := _day_bound(p.get("from"), end=False):
            qs = qs.filter(departure__gte=start)
        if end := _day_bound(p.get("to"), end=True):
            qs = qs.filter(departure__lte=end)
        for field in ("vehicle", "driver"):
            if value := p.get(field):
                qs = qs.filter(**{f"{field}_id": self._uuid(value, field)})
        if approval := p.get("approval"):
            if approval not in {a for a in Trip.Approval.values if a}:
                raise ValidationError({"approval": "Use pending, approved or rejected."})
            qs = qs.filter(approval=approval)
        if q := " ".join(p.get("q", "").split())[:MAX_SEARCH]:
            qs = qs.filter(Q(reference__icontains=q) | Q(origin_label__icontains=q) | Q(destination_label__icontains=q))
        return qs

    @staticmethod
    def _uuid(value: str, field: str) -> uuid.UUID:
        try:
            return uuid.UUID(value)
        except ValueError:
            raise ValidationError({field: "Not a valid id."}) from None

    def audit_label(self, trip: Trip) -> str:
        lane = f"{trip.origin_label.split(',')[0]} → {trip.destination_label.split(',')[0]}"
        return f"{lane} ({trip.reference})" if trip.reference else lane

    def create_extra(self) -> dict:
        return {"created_by": self.request.user}

    def required_perm(self, request):
        if self.action in ("progress", "report"):
            return (Perm.TRIPS_MANAGE, Perm.TRIPS_DRIVE)
        if self.action == "approval":
            return Perm.TRIPS_APPROVE
        if self.action == "alerts":
            return self.read_perm
        return super().required_perm(request)

    def get_throttles(self):
        if self.action == "plan":
            return [PlanThrottle()]
        if self.action == "report":
            return [ReportThrottle()]
        return super().get_throttles()

    @action(detail=True, methods=["post"])
    def plan(self, request, org_id, pk=None):
        """Plan the saved trip on the server; stores a summary and returns the full plan."""
        trip = self.get_object()
        billing.check(self.org, Limit.TRIP_PLANS)
        try:
            result = services.plan_trip(trip)
        except ProviderError as exc:
            return provider_error_response(exc)
        billing.count(self.org, Limit.TRIP_PLANS)
        return Response({"trip": self.get_serializer(trip).data, "plan": result})

    # The two steps a driver takes from the road. Anything else stays with dispatch.
    PROGRESS = {Trip.Status.IN_PROGRESS: Trip.Status.PLANNED, Trip.Status.COMPLETED: Trip.Status.IN_PROGRESS}

    @action(detail=True, methods=["post"])
    def progress(self, request, org_id, pk=None):
        """Start or finish a trip: {"status": "in_progress" | "completed"}."""
        target = request.data.get("status") if isinstance(request.data, dict) else None
        if target not in self.PROGRESS:
            raise ValidationError({"status": "Use in_progress or completed."})
        with transaction.atomic():
            trip = self.get_queryset().select_for_update(of=("self",)).get(pk=self.get_object().pk)
            if trip.status != self.PROGRESS[target]:
                raise ValidationError(
                    {
                        "status": f"A trip that is {trip.get_status_display().lower()} can't become "
                        f"{Trip.Status(target).label.lower()}."
                    }
                )
            if target == Trip.Status.IN_PROGRESS and (why := approvals.start_blocker(trip)):
                raise ValidationError({"status": why})
            trip.status = target
            trip.save(update_fields=["status", "updated_at"])
            self.audit("started" if target == Trip.Status.IN_PROGRESS else "completed", trip)
            events.emit(
                self.org.pk,
                f"trip.{'started' if target == Trip.Status.IN_PROGRESS else 'completed'}",
                {"trip": events.trip_data(trip)},
            )
            if target == Trip.Status.IN_PROGRESS:
                from alerts.tasks import recheck_trip  # watch the road ahead from the real start

                trip_id = str(trip.pk)
                transaction.on_commit(lambda: recheck_trip.delay(trip_id))
        return Response(self.get_serializer(trip).data)

    @action(detail=True, methods=["post"])
    def approval(self, request, org_id, pk=None):
        """A safety decision: {"decision": "approve" | "reject", "note": "..."}."""
        s = ApprovalSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        approve = s.validated_data["decision"] == "approve"
        with transaction.atomic():
            trip = self.get_queryset().select_for_update(of=("self",)).get(pk=self.get_object().pk)
            approvals.decide(trip, request.user, approve=approve, note=s.validated_data["note"])
            self.audit(
                "approved" if approve else "rejected",
                trip,
                changes={"note": ["", s.validated_data["note"]]} if s.validated_data["note"] else None,
            )
        return Response(self.get_serializer(trip).data)

    @action(detail=True, methods=["post"])
    def report(self, request, org_id, pk=None):
        """A driver reports something on the road: {"kind", "note", "lat", "lon"}. Only on the road."""
        trip = self.get_object()  # drivers only ever see their own trips
        if trip.status != Trip.Status.IN_PROGRESS:
            raise ValidationError({"detail": "Reports are for trips on the road."})
        s = RoadReportCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        report = s.save(organization=self.org, trip=trip, reported_by=request.user)
        self.audit("reported", trip, changes={"report": ["", report.get_kind_display()]})
        events.emit(self.org.pk, "road_report.created", {"report": events.report_data(report)})
        from alerts.tasks import notify_road_report

        report_id = str(report.pk)
        transaction.on_commit(lambda: notify_road_report.delay(report_id))
        return Response(RoadReportSerializer(report).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], pagination_class=None)
    def alerts(self, request, org_id, pk=None):
        """This trip's alert history, newest first."""
        from alerts.serializers import AlertSerializer

        trip = self.get_object()
        alerts = trip.alerts.select_related("trip")[:50]
        return Response(AlertSerializer(alerts, many=True).data)

    def destroy(self, request, *args, **kwargs):
        trip = self.get_object()
        if trip.status in {Trip.Status.IN_PROGRESS, Trip.Status.COMPLETED}:
            return Response(
                {"detail": "Trips on the road or completed are history and can't be deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        self.perform_destroy(trip)
        return Response(status=status.HTTP_204_NO_CONTENT)


class OverviewView(OrgScopedMixin, APIView):
    """GET ?tz=Asia/Karachi: today's trips, the risk ahead across the fleet, and what needs a decision."""

    read_perm = Perm.TRIPS_VIEW_ALL
    write_perm = Perm.TRIPS_VIEW_ALL  # read-only: GET is the only method

    def get(self, request, org_id):
        data = overview.build(self.org, overview.zone(request.query_params.get("tz")))
        ctx = self.get_serializer_context()
        for key in ("attention", "next_departures", "approvals"):
            data[key] = TripSerializer(data[key], many=True, context=ctx).data
        data["road_reports"] = RoadReportSerializer(data["road_reports"], many=True).data
        return Response(data)

    def get_serializer_context(self):
        return {"request": self.request, "org": self.org, "membership": self.membership}


def _report_trips(view, request):
    billing.require(view.org, Feature.REPORTS)
    tz = overview.zone(request.query_params.get("tz"))
    start, end, lo, hi = reports.period(request.query_params, tz, timezone.now().astimezone(tz).date())
    trips = Trip.objects.filter(organization=view.org, departure__gte=lo, departure__lt=hi)
    return tz, start, end, trips


class ReportSummaryView(OrgScopedMixin, APIView):
    """GET ?from=2027-01-01&to=2027-01-31&tz=...: totals for trips departing in the period."""

    read_perm = Perm.REPORTS_VIEW
    write_perm = Perm.REPORTS_VIEW

    def get(self, request, org_id):
        _, start, end, trips = _report_trips(self, request)
        return Response({"from": start, "to": end, **reports.summary(trips)})


class ReportCsvView(OrgScopedMixin, APIView):
    """GET ?from&to&tz: every trip departing in the period, one row each (UTF-8 CSV)."""

    read_perm = Perm.REPORTS_VIEW
    write_perm = Perm.REPORTS_VIEW

    def get(self, request, org_id):
        tz, start, end, trips = _report_trips(self, request)
        response = StreamingHttpResponse(reports.csv_rows(trips, tz), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="lanecast-trips-{start}-to-{end}.csv"'
        response["Cache-Control"] = "no-store"
        return response


class ReportPdfThrottle(UserRateThrottle):
    scope = "report_pdf"  # rendering a PDF costs real CPU


class ReportPdfView(OrgScopedMixin, APIView):
    """GET ?from&to&tz: the period's summary and trips as a PDF to file or send on."""

    read_perm = Perm.REPORTS_VIEW
    write_perm = Perm.REPORTS_VIEW
    throttle_classes = [ReportPdfThrottle]

    def get(self, request, org_id):
        tz, start, end, trips = _report_trips(self, request)
        pdf = report_pdf.render(self.org, trips, reports.summary(trips), tz, start, end)
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="lanecast-trips-{start}-to-{end}.pdf"'
        response["Cache-Control"] = "no-store"
        return response


class ExportThrottle(UserRateThrottle):
    scope = "export"  # the whole company in one response: heavy, and rarely needed


class ExportView(OrgScopedMixin, APIView):
    """GET: a JSON file of everything the company has stored with us. Owners only."""

    read_perm = Perm.ORG_MANAGE
    write_perm = Perm.ORG_MANAGE
    throttle_classes = [ExportThrottle]

    def get(self, request, org_id):
        data = export.build(self.org, {"request": request, "org": self.org, "membership": self.membership})
        record(self.org, "company.exported", target=self.org, request=request)
        stamp = timezone.now().strftime("%Y%m%d")
        return Response(data, headers={"Content-Disposition": f'attachment; filename="lanecast-export-{stamp}.json"'})


class RoadReportViewSet(OrgScopedViewSet):
    """What drivers reported. GET lists the open ones (`?all=1`: the last 100); POST …/resolve closes one."""

    model = RoadReport
    serializer_class = RoadReportSerializer
    pagination_class = None
    http_method_names = ["get", "post", "head", "options"]
    read_perm = Perm.TRIPS_VIEW_ALL
    write_perm = Perm.TRIPS_MANAGE

    def get_queryset(self):
        qs = super().get_queryset().select_related("trip", "reported_by")
        if self.action == "list" and self.request.query_params.get("all") != "1":
            return overview.open_reports(qs)
        return qs[:100] if self.action == "list" else qs

    def create(self, request, *args, **kwargs):  # reports come from a trip: POST /trips/<id>/report
        return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)

    @action(detail=True, methods=["post"])
    def resolve(self, request, org_id, pk=None):
        with transaction.atomic():
            report = self.get_queryset().select_for_update(of=("self",)).get(pk=self.get_object().pk)
            if report.resolved_at is None:
                report.resolved_at, report.resolved_by = timezone.now(), request.user
                report.save(update_fields=["resolved_at", "resolved_by"])
                record(
                    self.org,
                    "road_report.resolved",
                    target=report,
                    label=f"Road report: {report.get_kind_display()}",
                    request=request,
                )
        return Response(self.get_serializer(report).data)
