from django.urls import re_path
from rest_framework.routers import SimpleRouter

from . import views

ORG = r"orgs/(?P<org_id>[0-9a-f-]{36})"

router = SimpleRouter(trailing_slash=False)
router.register(rf"{ORG}/vehicles", views.VehicleViewSet, basename="vehicle")
router.register(rf"{ORG}/drivers", views.DriverViewSet, basename="driver")
router.register(rf"{ORG}/templates", views.TripTemplateViewSet, basename="template")
router.register(rf"{ORG}/trips", views.TripViewSet, basename="trip")
router.register(rf"{ORG}/road-reports", views.RoadReportViewSet, basename="road-report")

urlpatterns = [
    *router.urls,
    re_path(rf"^{ORG}/overview$", views.OverviewView.as_view()),
    re_path(rf"^{ORG}/reports/summary$", views.ReportSummaryView.as_view()),
    re_path(rf"^{ORG}/reports/trips\.csv$", views.ReportCsvView.as_view()),
    re_path(rf"^{ORG}/reports/trips\.pdf$", views.ReportPdfView.as_view()),
    re_path(rf"^{ORG}/export$", views.ExportView.as_view()),
]
