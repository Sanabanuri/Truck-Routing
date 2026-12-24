"""Small cross-cutting response rules."""

from __future__ import annotations

from django.conf import settings


class NoIndexOutsideProduction:
    """Keep staging, previews and local servers out of search engines.

    Only production may be indexed: a staging copy that shows up in search results
    confuses customers and exposes test data.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.noindex = settings.APP_ENV != "production"

    def __call__(self, request):
        response = self.get_response(request)
        if self.noindex:
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response
