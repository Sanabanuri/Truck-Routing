from django.urls import path, re_path
from rest_framework.routers import SimpleRouter

from . import api, views

ORG = r"orgs/(?P<org_id>[0-9a-f-]{36})"

router = SimpleRouter(trailing_slash=False)
router.register(rf"{ORG}/api-keys", views.ApiKeyViewSet, basename="api-key")
router.register(rf"{ORG}/webhooks", views.WebhookViewSet, basename="webhook")

urlpatterns = [
    *router.urls,
    path("v1/trips", api.TripList.as_view()),
    re_path(r"^v1/trips/(?P<pk>[0-9a-f-]{36})$", api.TripDetail.as_view()),
    re_path(r"^v1/trips/(?P<pk>[0-9a-f-]{36})/plan$", api.TripPlan.as_view()),
    path("v1/vehicles", api.VehicleList.as_view()),
]
