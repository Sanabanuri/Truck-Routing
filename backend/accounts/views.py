"""Account extras the headless API doesn't cover."""

from __future__ import annotations

from allauth.mfa.adapter import get_adapter as get_mfa_adapter
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import get_totp_secret
from allauth.mfa.utils import is_mfa_enabled
from django.http import HttpResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response


@api_view(["GET"])
def totp_qr_view(request):
    """QR code for the authenticator secret allauth is offering this session.

    Same secret as GET /api/auth/browser/v1/account/authenticators/totp, drawn on
    the server so the browser needs no QR library. Never cached.
    """
    if is_mfa_enabled(request.user, [Authenticator.Type.TOTP]):
        return Response({"detail": "Two-factor authentication is already on."}, status=409)
    adapter = get_mfa_adapter()
    svg = adapter.build_totp_svg(adapter.build_totp_url(request.user, get_totp_secret(regenerate=False)))
    resp = HttpResponse(svg, content_type="image/svg+xml")
    resp["Cache-Control"] = "no-store"
    resp["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
