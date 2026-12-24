from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register(r"orgs/(?P<org_id>[0-9a-f-]{36})/members", views.MemberViewSet, basename="member")
router.register(r"orgs/(?P<org_id>[0-9a-f-]{36})/invitations", views.InvitationViewSet, basename="invitation")

urlpatterns = [
    path("me", views.me_view),
    path("orgs", views.OrganizationListView.as_view()),
    path("orgs/<uuid:org_id>", views.OrganizationDetailView.as_view()),
    path("orgs/<uuid:org_id>/delete", views.OrganizationDeleteView.as_view()),
    path("orgs/<uuid:org_id>/leave", views.LeaveView.as_view()),
    path("invitations/preview", views.invitation_preview_view),
    path("invitations/accept", views.invitation_accept_view),
    *router.urls,
]
