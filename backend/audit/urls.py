from django.urls import re_path

from . import views

urlpatterns = [
    re_path(r"^orgs/(?P<org_id>[0-9a-f-]{36})/activity$", views.ActivityView.as_view()),
]
