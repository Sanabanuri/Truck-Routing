from functools import lru_cache
from html import escape

from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path, re_path


@lru_cache(maxsize=1)
def _index(mtime: float) -> bytes:
    """The built page. Outside production it names its environment, so the app can say "Staging"."""
    html = (settings.FRONTEND_DIST / "index.html").read_bytes()
    if settings.APP_ENV != "production":
        meta = f'<meta name="lanecast-env" content="{escape(settings.APP_ENV)}">'.encode()
        html = html.replace(b"</head>", meta + b"</head>", 1)
    return html


def spa(request):
    """Serve the built React app; the API lives under /api/."""
    index = settings.FRONTEND_DIST / "index.html"
    try:
        mtime = index.stat().st_mtime
    except FileNotFoundError:
        return HttpResponse(
            "Frontend not built. Run `npm run build` in frontend/, or use the Vite dev server.", status=404
        )
    return HttpResponse(_index(mtime), content_type="text/html; charset=utf-8")


urlpatterns = [
    # Sign-up, login, email codes, password reset and 2FA (allauth, headless): /api/auth/browser/v1/...
    path("api/auth/", include("allauth.headless.urls")),
    path("api/", include("accounts.urls")),
    path("api/", include("orgs.urls")),
    path("api/", include("fleet.urls")),
    path("api/", include("alerts.urls")),
    path("api/", include("audit.urls")),
    path("api/", include("billing.urls")),
    path("api/", include("routing.urls")),
    path("api/", include("integrations.urls")),
    path(settings.ADMIN_URL, admin.site.urls),
    re_path(r"^(?!api/).*$", spa),
]
