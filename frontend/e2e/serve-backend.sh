#!/bin/sh
# Django for the end-to-end tests: a fresh SQLite database, stub routing and weather (no network),
# and one verified fleet owner. Run from frontend/ by Playwright.
set -eu
cd "$(dirname "$0")/../../backend"
PYTHON="${PYTHON:-.venv/bin/python}"
DB_DIR="${E2E_DB_DIR:-$(mktemp -d)}"
export DJANGO_SETTINGS_MODULE=config.settings.dev
export DATABASE_URL="sqlite:///$DB_DIR/e2e.sqlite3"
export ROUTING_PROVIDERS=stub WEATHER_PROVIDER=stub STOPS_PROVIDER=stub
export CELERY_BROKER_URL=memory:// REDIS_URL= SENTRY_DSN=
export EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend
"$PYTHON" manage.py migrate --noinput >/dev/null
"$PYTHON" manage.py shell < ../frontend/e2e/seed.py
exec "$PYTHON" manage.py runserver 127.0.0.1:8011 --noreload
