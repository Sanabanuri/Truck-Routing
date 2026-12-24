"""The staff admin: tenants, road closures, the activity log and message deliveries.

It has no sign-in of its own. Staff sign in through the product (the same rate limits,
email verification and two-step verification) and are sent back here. In production a
staff account must also have two-step verification turned on (ADMIN_REQUIRE_MFA).
"""

from __future__ import annotations

from urllib.parse import urlencode

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.apps import AdminConfig
from django.http import HttpResponseForbidden, HttpResponseRedirect


def has_mfa(user) -> bool:
    from allauth.mfa.utils import is_mfa_enabled

    return is_mfa_enabled(user)


class LanecastAdminSite(admin.AdminSite):
    site_header = "Lanecast admin"
    site_title = "Lanecast admin"
    index_title = "Platform"
    enable_nav_sidebar = False

    def has_permission(self, request) -> bool:
        user = request.user
        if not (user.is_active and user.is_staff):
            return False
        return not settings.ADMIN_REQUIRE_MFA or has_mfa(user)

    def login(self, request, extra_context=None):
        if request.user.is_authenticated:
            # Signed in, but not staff, or staff without two-step verification.
            return HttpResponseForbidden(
                "This area is for Lanecast staff with two-step verification turned on.",
                content_type="text/plain; charset=utf-8",
            )
        back = request.GET.get("next") or request.path
        if not back.startswith("/") or back.startswith("//"):
            back = "/"
        return HttpResponseRedirect("/login?" + urlencode({"next": back, "server": "1"}))


class LanecastAdminConfig(AdminConfig):
    default_site = "accounts.admin_site.LanecastAdminSite"
