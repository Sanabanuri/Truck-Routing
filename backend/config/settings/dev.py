"""Local development."""

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, APP_ENV, APP_VERSION, CELERY_BROKER_URL, SENTRY_DSN, SENTRY_TRACES_SAMPLE_RATE
from .env import env_bool, env_list, env_str

DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = env_str("DJANGO_SECRET_KEY") or "dev-only-not-secret"  # noqa: S105
ALLOWED_HOSTS = ALLOWED_HOSTS or ["localhost", "127.0.0.1", "[::1]"]

# Without a real broker, run Celery tasks inline so nothing silently queues forever.
CELERY_TASK_ALWAYS_EAGER = CELERY_BROKER_URL.startswith("memory://")

from config.observability import init_sentry  # noqa: E402

init_sentry(SENTRY_DSN, environment=APP_ENV, release=APP_VERSION, traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE)

# WhatsApp alerts are logged, masked, instead of sent.
WHATSAPP_PROVIDER = env_str("WHATSAPP_PROVIDER", "console")

# A pretend card gateway, so the whole checkout can be tried locally.
BILLING_GATEWAYS = env_list("BILLING_GATEWAYS", "sandbox,bank_transfer")
BILLING_SANDBOX_SECRET = env_str("BILLING_SANDBOX_SECRET") or "dev-only-sandbox-secret"  # noqa: S105
BILLING_BANK_DETAILS = (
    env_str("BILLING_BANK_DETAILS") or "Lanecast (Pvt) Ltd · IBAN PK00 TEST 0000 0000 0000 0000 · Test Bank"
)

# A local superuser can open the admin without setting up an authenticator first.
ADMIN_REQUIRE_MFA = env_bool("ADMIN_REQUIRE_MFA", False)
