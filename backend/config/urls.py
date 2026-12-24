from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, HttpResponse
from django.urls import include, path, re_path


def spa(request):
    """Serve the built React app; the API lives under /api/."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        return HttpResponse(
            "Frontend not built. Run `npm run build` in frontend/, or use the Vite dev server.", status=404
        )
    return FileResponse(open(index, "rb"), content_type="text/html")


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
    path(settings.ADMIN_URL, admin.site.urls),
    re_path(r"^(?!api/).*$", spa),
]
