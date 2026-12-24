"""Staging and production. Refuses to start with an unsafe configuration."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, APP_ENV, APP_VERSION, SECRET_KEY, SENTRY_DSN, SENTRY_TRACES_SAMPLE_RATE
from .env import env_bool, env_int

DEBUG = False  # never configurable in production

_PLACEHOLDER_KEYS = {"change-me", "dev-only-not-secret", "test-only-not-secret", "build"}
if not SECRET_KEY or SECRET_KEY in _PLACEHOLDER_KEYS or SECRET_KEY.startswith("django-insecure"):
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY to a long random value in production.")
if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be at least 32 characters in production.")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set DJANGO_ALLOWED_HOSTS in production.")

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
# Platform health checks call over plain HTTP inside the network.
SECURE_REDIRECT_EXEMPT = [r"^api/health$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env_int("DJANGO_SECURE_HSTS_SECONDS", 0)  # raise once HTTPS is confirmed everywhere
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)  # a commitment: read hstspreload.org first
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

from config.observability import init_sentry  # noqa: E402

init_sentry(SENTRY_DSN, environment=APP_ENV, release=APP_VERSION, traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE)

# __Host- cookies: browsers only accept them over HTTPS, for this exact host, on path /.
SESSION_COOKIE_NAME = "__Host-lc_session"
CSRF_COOKIE_NAME = "__Host-lc_csrf"
