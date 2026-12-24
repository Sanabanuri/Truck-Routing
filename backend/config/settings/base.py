"""Settings shared by every environment. Deploy-specific values come from environment variables."""

from __future__ import annotations

from pathlib import Path

import dj_database_url

from .env import env_bool, env_float, env_int, env_list, env_str

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # backend/

# development, test, loadtest, staging or production (checked at startup: see lanecast.E001).
APP_ENV = env_str("APP_ENV", "development")
APP_ENVS = ("development", "test", "loadtest", "staging", "production")
APP_VERSION = env_str("APP_VERSION", "0.1.0-dev")

SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "accounts.admin_site.LanecastAdminConfig",  # the staff admin (django.contrib.admin)
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "accounts",  # before allauth: its email templates override allauth's
    "allauth",
    "allauth.account",
    "allauth.headless",
    "allauth.mfa",
    "orgs",
    "fleet",
    "alerts",
    "audit",
    "billing",
    "routing",
    "integrations",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.NoIndexOutsideProduction",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",  # plan + heatmap payloads compress ~8x
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
X_FRAME_OPTIONS = "DENY"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# --- Database -------------------------------------------------------------
# PostgreSQL + PostGIS in Docker/CI/production via DATABASE_URL. Without it a
# local SQLite file is used, so the app still runs with no services at all.
DATA_DIR = Path(env_str("DATA_DIR", str(BASE_DIR / "data")))
if not env_str("DATABASE_URL"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)  # SQLite cannot create its own parent folder
DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL",
        default=f"sqlite:///{DATA_DIR / 'db.sqlite3'}",
        conn_max_age=env_int("DATABASE_CONN_MAX_AGE", 60),
        conn_health_checks=True,
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Cache ----------------------------------------------------------------
# Redis when REDIS_URL is set (shared by web workers and Celery, so weather and
# route caches and API throttling are global). Otherwise per-process memory.
REDIS_URL = env_str("REDIS_URL")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "lanecast",
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "OPTIONS": {"MAX_ENTRIES": 20000},
        }
    }

# --- Background jobs (Celery) ----------------------------------------------
CELERY_BROKER_URL = env_str("CELERY_BROKER_URL", REDIS_URL or "memory://localhost/")
CELERY_RESULT_BACKEND = env_str("CELERY_RESULT_BACKEND") or None
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 240
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
# Run by `celery -A config beat`. The minute is off the hour so the job doesn't
# land with everyone else's on the shared free weather and routing services.
CELERY_BEAT_SCHEDULE = {
    # Every 5 minutes; each trip is re-checked only when due (alerts.services.due_trips).
    "recheck-trips": {"task": "alerts.recheck_due_trips", "schedule": 5 * 60.0},
    "purge-old-data": {"task": "billing.purge_old_data", "schedule": 24 * 60 * 60.0},
    # Hourly: each company gets its digest in the hour DIGEST_HOUR starts in its own time zone.
    "morning-digests": {"task": "alerts.send_digests", "schedule": 60 * 60.0},
}

# How long data that grows without end is kept, in days. Trips, vehicles and invoices are kept.
RETENTION_DAYS = {
    "alerts": env_int("RETENTION_ALERTS_DAYS", 400),
    "activity": env_int("RETENTION_ACTIVITY_DAYS", 730),
    "payment_events": env_int("RETENTION_PAYMENT_EVENTS_DAYS", 400),
}

REST_FRAMEWORK = {
    # Browser sessions from allauth. DRF enforces CSRF for every signed-in request.
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env_str("THROTTLE_ANON", "300/min"),
        "user": env_str("THROTTLE_USER", "600/min"),
        "plan": env_str("THROTTLE_PLAN", "20/min"),
        "geocode": env_str("THROTTLE_GEOCODE", "90/min"),
        "stops": env_str("THROTTLE_STOPS", "12/min"),  # each new route is one Overpass query
        "invite": env_str("THROTTLE_INVITE", "30/hour"),
        "checkout": env_str("THROTTLE_CHECKOUT", "20/hour"),
        "webhook": env_str("THROTTLE_WEBHOOK", "120/min"),
        "export": env_str("THROTTLE_EXPORT", "6/hour"),
        "push": env_str("THROTTLE_PUSH", "30/hour"),
        "report": env_str("THROTTLE_REPORT", "20/hour"),
        "report_pdf": env_str("THROTTLE_REPORT_PDF", "30/hour"),
        "api": env_str("THROTTLE_API", "120/min"),  # per API key
        "integrations": env_str("THROTTLE_INTEGRATIONS", "30/hour"),
    },
    "DEFAULT_PAGINATION_CLASS": "orgs.pagination.Pagination",
    "PAGE_SIZE": 25,
    # Client IP for throttling. 0 = use the socket address and ignore
    # X-Forwarded-For (which a client could forge). Behind N trusted proxies
    # (a load balancer, Render, Cloudflare), set it to N.
    "NUM_PROXIES": env_int("TRUSTED_PROXY_COUNT", 0),
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173")
CORS_ALLOWED_ORIGIN_REGEXES = env_list("CORS_ALLOWED_ORIGIN_REGEXES")

# --- Frontend + static files ------------------------------------------------
# In production the built React app (frontend/dist) is copied to FRONTEND_DIST
# and served by WhiteNoise, so the site and API share one origin.
FRONTEND_DIST = Path(env_str("FRONTEND_DIST", str(BASE_DIR.parent / "frontend" / "dist")))
STATIC_URL = "/assets/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [FRONTEND_DIST / "assets"] if (FRONTEND_DIST / "assets").exists() else []
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None  # favicon etc. at "/"
STORAGES = {"staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"}}
# Templates render only outgoing email (allauth's and ours); the UI is the React app.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",  # the staff admin's pages
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# --- Accounts and sessions ---------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["allauth.account.auth_backends.AuthenticationBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
SESSION_COOKIE_NAME = "lc_session"
SESSION_COOKIE_AGE = 14 * 24 * 3600
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# The React app reads this cookie and echoes it in X-CSRFToken.
CSRF_COOKIE_NAME = "lc_csrf"
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"

# allauth, headless: the React app drives every flow through /api/auth/browser/v1/.
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# Codes (8 characters, XXXX-XXXX) instead of links: nothing to forge, leak or open on the wrong device.
# Each allows 3 attempts; email verification lasts 15 minutes (allauth's default).
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = True
ACCOUNT_PASSWORD_RESET_BY_CODE_ENABLED = True
ACCOUNT_PASSWORD_RESET_BY_CODE_TIMEOUT = 10 * 60  # allauth's 3 minutes is shorter than some mail delays
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False  # never mail addresses that have no account
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_EMAIL_SUBJECT_PREFIX = "[Lanecast] "
ACCOUNT_ADAPTER = "accounts.adapter.AccountAdapter"
SIGNUP_OPEN = env_bool("SIGNUP_OPEN", True)
HEADLESS_ONLY = True
HEADLESS_CLIENTS = ("browser",)
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Lanecast"
ALLAUTH_TRUSTED_PROXY_COUNT = env_int("TRUSTED_PROXY_COUNT", 0)

# --- Email -------------------------------------------------------------------
# Development prints mail to the console. Production needs a real SMTP relay.
EMAIL_BACKEND = env_str("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env_str("EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", "Lanecast <no-reply@localhost>")
# Where links in outgoing email point (invitations). The React app's origin.
FRONTEND_URL = env_str("FRONTEND_URL", "http://localhost:5173").rstrip("/")

# --- Staff admin (accounts/admin_site.py) ---------------------------------------
# Path of the admin, e.g. "ops-7f3k2/". Choose an unlisted one in production.
ADMIN_URL = env_str("ADMIN_URL", "admin/").strip("/") + "/"
# Staff must have two-step verification turned on to use the admin.
ADMIN_REQUIRE_MFA = env_bool("ADMIN_REQUIRE_MFA", True)
# Pages of the React app that allauth's own email links point to.
HEADLESS_FRONTEND_URLS = {
    "account_signup": f"{FRONTEND_URL}/signup",
    "account_confirm_email": f"{FRONTEND_URL}/verify-email",
    "account_reset_password": f"{FRONTEND_URL}/forgot-password",
    "account_reset_password_from_key": f"{FRONTEND_URL}/forgot-password",
}

# --- Tenancy ------------------------------------------------------------------
MAX_OWNED_ORGS = env_int("MAX_OWNED_ORGS", 5)
INVITATION_TTL_DAYS = env_int("INVITATION_TTL_DAYS", 7)

# --- Plans and billing (billing/plans.py holds the catalog) ---
BILLING_TRIAL_DAYS = env_int("BILLING_TRIAL_DAYS", 14)  # new companies try Business this long
BILLING_GRACE_DAYS = env_int("BILLING_GRACE_DAYS", 7)  # a late payment keeps the plan this long
BILLING_GATEWAYS = env_list("BILLING_GATEWAYS", "bank_transfer")  # in the order offered
BILLING_BANK_DETAILS = env_str("BILLING_BANK_DETAILS")  # shown with bank-transfer invoices
BILLING_SANDBOX_SECRET = env_str("BILLING_SANDBOX_SECRET")
# Features switched off for every company, whatever the plan (an operational kill switch).
FEATURES_OFF = env_list("FEATURES_OFF")

# --- Time and language ------------------------------------------------------
USE_TZ = True
TIME_ZONE = "UTC"
USE_I18N = True
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ur", "اردو"), ("ar", "العربية")]
LOCALE_PATHS = [BASE_DIR / "locale"]

# --- Third-party services ---------------------------------------------------
# Every external service sits behind a provider interface (routing/providers/).
# Routing: tried in this order; a provider that is not configured is skipped.
ROUTING_PROVIDERS = env_list("ROUTING_PROVIDERS", "valhalla,osrm")
WEATHER_PROVIDER = env_str("WEATHER_PROVIDER", "open-meteo")
GEOCODING_PROVIDER = env_str("GEOCODING_PROVIDER", "photon")
STUB_LATENCY_MS = env_int("STUB_LATENCY_MS", 300)  # the stub providers' delay (load tests only)

# Self-hosted Valhalla (truck routing). Empty = disabled. See docs/valhalla.md.
VALHALLA_URL = env_str("VALHALLA_URL")
VALHALLA_COSTING = env_str("VALHALLA_COSTING", "truck")
OSRM_BASE_URL = env_str("OSRM_BASE_URL", "https://router.project-osrm.org")
# Open-Meteo's public endpoint is free for non-commercial use only. Point this at
# the commercial endpoint (with OPEN_METEO_API_KEY) or a self-hosted instance before a paid launch.
OPEN_METEO_URL = env_str("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
OPEN_METEO_API_KEY = env_str("OPEN_METEO_API_KEY")
# A second weather model fetched in the same request, to show how sure the forecast is.
# Empty turns the comparison off (no confidence shown).
OPEN_METEO_SECOND_MODEL = env_str("OPEN_METEO_SECOND_MODEL", "gfs_seamless")
# Dust forecast (CAMS) for the dust-storm factor. Empty disables it; the
# engine then scores dust as unknown (Low) instead of failing.
OPEN_METEO_AIR_URL = env_str("OPEN_METEO_AIR_URL", "https://air-quality-api.open-meteo.com/v1/air-quality")
PHOTON_URL = env_str("PHOTON_URL", "https://photon.komoot.io/api/")
# Fuel stations, rest areas and weighbridges from OpenStreetMap. The public Overpass server is
# fair-use; self-host it for production traffic.
STOPS_PROVIDER = env_str("STOPS_PROVIDER", "overpass")
OVERPASS_URL = env_str("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
# --- WhatsApp alerts to drivers (Meta WhatsApp Cloud API) -------------------
# "" = off, "console" = log a masked line (development), "meta" = send.
WHATSAPP_PROVIDER = env_str("WHATSAPP_PROVIDER")
WHATSAPP_API_VERSION = env_str("WHATSAPP_API_VERSION", "v21.0")
WHATSAPP_PHONE_NUMBER_ID = env_str("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_ACCESS_TOKEN = env_str("WHATSAPP_ACCESS_TOKEN")
WHATSAPP_TEMPLATE_RISK = env_str("WHATSAPP_TEMPLATE_RISK", "lanecast_risk_alert")
WHATSAPP_TEMPLATE_EASED = env_str("WHATSAPP_TEMPLATE_EASED", "lanecast_risk_eased")

# The morning digest: local hour (in the company's region) it goes out at.
DIGEST_HOUR = env_int("DIGEST_HOUR", 5)

# Browser push notifications (alerts/push.py). Off until a VAPID key is set: `manage.py webpush_keys`
# makes one. Keep it stable: a new key makes every browser subscribe again.
WEBPUSH_VAPID_PRIVATE_KEY = env_str("WEBPUSH_VAPID_PRIVATE_KEY")
WEBPUSH_CONTACT = env_str("WEBPUSH_CONTACT")  # mailto: or https: URL push services can reach; default FRONTEND_URL

HTTP_USER_AGENT = env_str("HTTP_USER_AGENT", "lanecast/0.1 (weather-aware truck routing)")

# --- Observability ----------------------------------------------------------
SENTRY_DSN = env_str("SENTRY_DSN")
SENTRY_TRACES_SAMPLE_RATE = env_float("SENTRY_TRACES_SAMPLE_RATE", 0.0)

LOG_LEVEL = env_str("LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}
