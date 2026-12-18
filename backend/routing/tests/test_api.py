from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from routing.providers import ProviderError


def body(**over):
    data = {
        "origin": {"lat": 32.78, "lon": -96.8},
        "destination": {"lat": 39.74, "lon": -104.99},
        "departure": (timezone.now() + timedelta(hours=2)).isoformat(),
        "load_lb": 30000,
        "interval_mi": 25,
    }
    data.update(over)
    return data


class PlanApi(SimpleTestCase):
    def post(self, data):
        return self.client.post("/api/plan", data, content_type="application/json")

    def test_rejects_unknown_interval(self):
        self.assertEqual(self.post(body(interval_mi=15)).status_code, 400)

    def test_rejects_past_departure(self):
        r = self.post(body(departure=(timezone.now() - timedelta(days=1)).isoformat()))
        self.assertEqual(r.status_code, 400)
        self.assertIn("departure", r.json())

    def test_rejects_same_origin_and_destination(self):
        self.assertEqual(self.post(body(destination={"lat": 32.78, "lon": -96.8})).status_code, 400)

    def test_provider_failure_is_a_clear_error(self):
        with mock.patch("routing.planner.plan", side_effect=ProviderError("Routing down", 503)):
            r = self.post(body())
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"], "Routing down")
