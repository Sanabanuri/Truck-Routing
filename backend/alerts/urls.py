from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register(r"orgs/(?P<org_id>[0-9a-f-]{36})/alerts", views.NotificationViewSet, basename="notification")
router.register(r"push/subscriptions", views.PushSubscriptionViewSet, basename="push-subscription")

urlpatterns = [
    path("orgs/<uuid:org_id>/alert-settings", views.AlertPreferenceView.as_view()),
    path("push/config", views.PushConfigView.as_view()),
    *router.urls,
]
