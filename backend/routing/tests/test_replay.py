"""Historical replay: the risk engine on ten documented events, with the forecasts of the time.

The fixtures are Open-Meteo's archived forecasts (routing/tests/replay/record.py), parsed by the
live provider's own code and scored with each region's profile for a 40 t truck.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from routing import regions
from routing.providers import open_meteo
from routing.risk import Risk, assess
from routing.tests.replay.events import EVENTS, Event

FIXTURES = Path(__file__).parent / "replay" / "fixtures"
GROSS_T = 40.0


def worst(ev: Event) -> tuple[Risk, dict[str, Risk]]:
    """The worst level on the corridor in the event's hours, and each factor's worst."""
    data = json.loads((FIXTURES / f"{ev.id}.json").read_text())
    profile = regions.get(ev.region)
    tz = ZoneInfo(ev.tz)
    level, factors = Risk.LOW, dict.fromkeys(("wind", "rain", "snow", "visibility", "heat", "dust", "flood"), Risk.LOW)
    for weather, dust in zip(data["weather"], data["dust"], strict=True):
        hourly = open_meteo._hourly(weather["hourly"], weather["timezone"], None)
        by_time = dict(zip(dust["hourly"]["time"], dust["hourly"]["dust"], strict=True))
        hourly.dust_ugm3 = [by_time.get(t) for t in weather["hourly"]["time"]]
        y, m, d = map(int, ev.day.split("-"))
        for hour in range(ev.hours[0], ev.hours[1] + 1):
            wx = hourly.at(datetime(y, m, d, hour, tzinfo=tz))
            if wx is None:
                continue
            a = assess(wx, GROSS_T, profile)
            level = max(level, a.level)
            for name, lvl in a.factors.items():
                factors[name] = max(factors[name], lvl)
    return level, factors


class Replay(SimpleTestCase):
    def test_every_event_has_a_recording(self):
        self.assertEqual(len(EVENTS), 10)
        for ev in EVENTS:
            self.assertTrue((FIXTURES / f"{ev.id}.json").exists(), ev.id)

    def test_events(self):
        for ev in EVENTS:
            with self.subTest(ev.id):
                level, factors = worst(ev)
                if ev.expect_factor is None:
                    self.assertLessEqual(level, ev.expect_level, f"control raised an alarm: {factors}")
                elif ev.known_miss:
                    self.assertLess(factors[ev.expect_factor], ev.expect_level, "now caught: drop known_miss")
                else:
                    self.assertGreaterEqual(factors[ev.expect_factor], ev.expect_level, factors)
