from django.urls import path

from . import views

urlpatterns = [
    path("health", views.health),
    path("regions", views.regions_view),
    path("geocode", views.geocode_view),
    path("plan", views.plan_view),
    path("heatmap", views.heatmap_view),
    path("closures", views.closures_view),
    path("stops", views.stops_view),
]
