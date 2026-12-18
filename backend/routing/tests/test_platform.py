"""Platform: health endpoint, settings safety, environment parsing, Celery wiring."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.db.utils import OperationalError
from django.test import SimpleTestCase, TestCase

from config.settings import env
from routing.tasks import ping

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Health(TestCase):
    def test_reports_dependencies_and_providers(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["database"], "ok")
        self.assertEqual(body["cache"], "ok")
        self.assertEqual(body["environment"], "test")
        self.assertIn("osrm", body["providers"]["routing"])

    def test_database_down_is_a_503(self):
        with mock.patch("routing.views.connection.cursor", side_effect=OperationalError("down")):
            with self.assertLogs("routing.views", level="ERROR"):
                r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["database"], "error")


class EnvHelpers(SimpleTestCase):
    def test_bool_parsing_is_strict(self):
        with mock.patch.dict(os.environ, {"X_FLAG": "yes"}):
            self.assertTrue(env.env_bool("X_FLAG"))
        with mock.patch.dict(os.environ, {"X_FLAG": "maybe"}):
            with self.assertRaises(ImproperlyConfigured):
                env.env_bool("X_FLAG")

    def test_list_and_numbers(self):
        with mock.patch.dict(os.environ, {"X_LIST": " a, b ,,c ", "X_INT": "5", "X_FLOAT": "0.25"}):
            self.assertEqual(env.env_list("X_LIST"), ["a", "b", "c"])
            self.assertEqual(env.env_int("X_INT", 1), 5)
            self.assertEqual(env.env_float("X_FLOAT", 0.0), 0.25)
        with mock.patch.dict(os.environ, {"X_INT": "five"}):
            with self.assertRaises(ImproperlyConfigured):
                env.env_int("X_INT", 1)


def _load_prod_settings(**extra: str) -> subprocess.CompletedProcess:
    """Import config.settings.prod in a fresh interpreter with the given environment."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "SENTRY_", "DATABASE_URL"))}
    clean.update({"DJANGO_SETTINGS_MODULE": "config.settings.prod", **extra})
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import django; django.setup(); from django.conf import settings; print(settings.DEBUG)",
        ],
        cwd=BACKEND_DIR,
        env=clean,
        capture_output=True,
        text=True,
        timeout=60,
    )


class ProductionSettings(SimpleTestCase):
    STRONG_KEY = "x" * 20 + "0123456789abcdefghijklmnopqrstuv"

    def test_refuses_to_start_without_a_secret_key(self):
        r = _load_prod_settings(DJANGO_ALLOWED_HOSTS="example.com")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", r.stderr)

    def test_refuses_placeholder_and_short_keys(self):
        for key in ("change-me", "django-insecure-abc", "short-but-random-123"):
            r = _load_prod_settings(DJANGO_SECRET_KEY=key, DJANGO_ALLOWED_HOSTS="example.com")
            self.assertNotEqual(r.returncode, 0, key)

    def test_debug_cannot_be_switched_on(self):
        r = _load_prod_settings(
            DJANGO_SECRET_KEY=self.STRONG_KEY, DJANGO_ALLOWED_HOSTS="example.com", DJANGO_DEBUG="true"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "False")


class Celery(SimpleTestCase):
    def test_tasks_run_eagerly_in_tests(self):
        self.assertEqual(ping.delay().get(timeout=5), "pong")

    def test_redis_broker_transport_is_installed(self):
        # Production uses the Redis broker. Its kombu transport has extra
        # dependencies (celery[redis]); without them the worker dies at start.
        from kombu import Connection

        transport = Connection("redis://localhost:6379/0").transport
        self.assertEqual(transport.driver_type, "redis")


class ProductionHosts(SimpleTestCase):
    def test_refuses_to_start_without_allowed_hosts(self):
        r = _load_prod_settings(DJANGO_SECRET_KEY=ProductionSettings.STRONG_KEY)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_ALLOWED_HOSTS", r.stderr)
