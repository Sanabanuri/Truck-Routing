"""Test suite: no network services, deterministic, fast."""

from .base import *  # noqa: F403
from .env import env_str

APP_ENV = "test"
DEBUG = False
SECRET_KEY = "test-only-not-secret"  # noqa: S105
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# CI sets DATABASE_URL to PostgreSQL; locally an in-memory SQLite database is enough.
if not env_str("DATABASE_URL"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_BROKER_URL = "memory://localhost/"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
SENTRY_DSN = ""
VALHALLA_URL = ""

# Fast hashing and no allauth rate limits; tests that need them turn them on.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
ACCOUNT_RATE_LIMITS = False
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
FRONTEND_URL = "https://app.test"
WHATSAPP_PROVIDER = ""
BILLING_GATEWAYS = ["sandbox", "bank_transfer"]
BILLING_SANDBOX_SECRET = "test-only-sandbox-secret"  # noqa: S105
