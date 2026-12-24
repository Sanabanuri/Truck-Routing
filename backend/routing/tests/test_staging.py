"""Staging: it names itself, stays out of search, may use the sandbox, and APP_ENV typos stop startup."""

from __future__ import annotations

import tempfile
from pathlib import Path

from django.test import Client, TestCase, override_settings

from billing.checks import billing_settings
from config import urls
from routing.checks import provider_settings


class Environments(TestCase):
    def test_an_unknown_app_env_is_an_error(self):
        with override_settings(APP_ENV="prod"):
            self.assertIn("lanecast.E001", {p.id for p in provider_settings(None)})
        for env in ("development", "staging", "production"):
            with override_settings(APP_ENV=env):
                self.assertNotIn("lanecast.E001", {p.id for p in provider_settings(None)}, env)

    def test_staging_may_use_the_sandbox_and_production_may_not(self):
        live = {"DEBUG": False, "BILLING_GATEWAYS": ["sandbox"], "BILLING_SANDBOX_SECRET": "x" * 32}
        with override_settings(**live, APP_ENV="staging"):
            self.assertNotIn("billing.E001", {p.id for p in billing_settings(None)})
        with override_settings(**live, APP_ENV="production"):
            self.assertIn("billing.E001", {p.id for p in billing_settings(None)})

    def test_only_production_is_indexed(self):
        with override_settings(APP_ENV="staging"):
            self.assertEqual(Client().get("/api/health")["X-Robots-Tag"], "noindex, nofollow")
        with override_settings(APP_ENV="production"):
            self.assertNotIn("X-Robots-Tag", Client().get("/api/health"))


class AppPage(TestCase):
    def setUp(self):
        self.dist = Path(tempfile.mkdtemp())
        (self.dist / "index.html").write_text("<html><head><title>Lanecast</title></head><body></body></html>")
        urls._index.cache_clear()
        self.addCleanup(urls._index.cache_clear)

    def page(self, env: str) -> str:
        urls._index.cache_clear()
        with override_settings(FRONTEND_DIST=self.dist, APP_ENV=env):
            return Client().get("/fleet").content.decode()

    def test_the_page_says_which_environment_it_is(self):
        self.assertIn('<meta name="lanecast-env" content="staging"></head>', self.page("staging"))
        self.assertNotIn("lanecast-env", self.page("production"))

    def test_missing_build(self):
        with override_settings(FRONTEND_DIST=self.dist / "nope"):
            self.assertEqual(Client().get("/fleet").status_code, 404)
