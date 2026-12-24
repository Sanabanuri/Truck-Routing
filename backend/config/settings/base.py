"""Settings shared by every environment. Deploy-specific values come from environment variables."""

from __future__ import annotations

from pathlib import Path

import dj_database_url

from .env import env_float, env_int, env_list, env_str

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # backend/

APP_ENV = env_str("APP_ENV", "development")
APP_VERSION = env_str("APP_VERSION", "0.1.0-dev")

SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "routing",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",  # plan + heatmap payloads compress ~8x
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",  # DRF API views are exempt; protects any future form views
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
X_FRAME_OPTIONS = "DENY"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# --- Database -------------------------------------------------------------
# PostgreSQL + PostGIS in Docker/CI/production via DATABASE_URL. Without it a
# local SQLite file is used, so the app still runs with no services at all.
# There are no models yet (the API is stateless); accounts and fleets arrive in Phase 2.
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

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env_str("THROTTLE_ANON", "300/min"),
        "plan": env_str("THROTTLE_PLAN", "20/min"),
        "geocode": env_str("THROTTLE_GEOCODE", "90/min"),
    },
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
TEMPLATES = []

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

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

# Self-hosted Valhalla (truck routing). Empty = disabled. See docs/valhalla.md.
VALHALLA_URL = env_str("VALHALLA_URL")
VALHALLA_COSTING = env_str("VALHALLA_COSTING", "truck")
OSRM_BASE_URL = env_str("OSRM_BASE_URL", "https://router.project-osrm.org")
# Open-Meteo's public endpoint is free for non-commercial use only. Point this at
# the commercial endpoint (with OPEN_METEO_API_KEY) or a self-hosted instance before a paid launch.
OPEN_METEO_URL = env_str("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
OPEN_METEO_API_KEY = env_str("OPEN_METEO_API_KEY")
# Dust forecast (CAMS) for the dust-storm factor. Empty disables it; the
# engine then scores dust as unknown (Low) instead of failing.
OPEN_METEO_AIR_URL = env_str("OPEN_METEO_AIR_URL", "https://air-quality-api.open-meteo.com/v1/air-quality")
PHOTON_URL = env_str("PHOTON_URL", "https://photon.komoot.io/api/")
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
