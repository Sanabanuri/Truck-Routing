from rest_framework.routers import SimpleRouter

from . import views

ORG = r"orgs/(?P<org_id>[0-9a-f-]{36})"

router = SimpleRouter(trailing_slash=False)
router.register(rf"{ORG}/vehicles", views.VehicleViewSet, basename="vehicle")
router.register(rf"{ORG}/drivers", views.DriverViewSet, basename="driver")
router.register(rf"{ORG}/templates", views.TripTemplateViewSet, basename="template")
router.register(rf"{ORG}/trips", views.TripViewSet, basename="trip")

urlpatterns = router.urls
