from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register(r"orgs/(?P<org_id>[0-9a-f-]{36})/alerts", views.NotificationViewSet, basename="notification")

urlpatterns = [
    path("orgs/<uuid:org_id>/alert-settings", views.AlertPreferenceView.as_view()),
    *router.urls,
]
