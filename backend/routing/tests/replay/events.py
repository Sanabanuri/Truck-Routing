"""Ten documented weather events on Pakistan and GCC corridors, replayed against the risk engine.

Each event names the road, the day and hours it hit, where it was reported, and what the engine
should have said with the forecast it had at the time (Open-Meteo's archived forecasts, recorded
by record.py). Two controls, calm days on the same corridors, guard against crying wolf.

`expect_factor` must reach `expect_level` somewhere on the corridor in the window. A known miss
is an event the free forecasts do not show: it stays listed, with the reason, so the scorecard
is honest and a later improvement shows up as a test to update.
"""

from __future__ import annotations

from dataclasses import dataclass

from routing.risk import Risk


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    region: str  # regions.py profile code
    tz: str
    day: str  # local date, YYYY-MM-DD
    hours: tuple[int, int]  # local hours, inclusive
    points: tuple[tuple[float, float], ...]  # (lat, lon) along the corridor
    source: str
    expect_level: Risk
    expect_factor: str | None = None  # None: a control, nothing above expect_level
    known_miss: str = ""


EVENTS: tuple[Event, ...] = (
    Event(
        "pk-m2-fog-2024-12-24",
        "M-2 shut by fog, Thokar Niaz Beg to Kala Shah Kaku and Kot Momin to Lillah",
        "pk",
        "Asia/Karachi",
        "2024-12-24",
        (0, 8),
        ((31.47, 74.24), (31.72, 74.27), (32.19, 73.03), (32.57, 72.92)),
        "https://arynews.tv/these-sections-of-motorway-closed-amid-dense-fog",
        Risk.MODERATE,
        "visibility",
    ),
    Event(
        "pk-m2-fog-2024-01-06",
        "M-2 shut by fog, Islamabad toll plaza to Balkasar",
        "pk",
        "Asia/Karachi",
        "2024-01-06",
        (0, 9),
        ((33.6, 73.0), (33.3, 72.85), (32.93, 72.68)),
        "https://en.dailypakistan.com.pk/06-Jan-2024/sections-of-motorway-m2-m5-closed-amid-heavy-fog-check-latest-updates-here",
        Risk.MODERATE,
        "visibility",
    ),
    Event(
        "pk-smog-2024-11-13",
        "Smog and fog on M-2 and M-3 out of Lahore",
        "pk",
        "Asia/Karachi",
        "2024-11-13",
        (0, 10),
        ((31.6, 74.2), (31.72, 74.0), (32.0, 73.6)),
        "https://en.dailypakistan.com.pk/13-Nov-2024/lahore-islamabad-motorway-update-as-dense-smog-engulfs-parts-of-punjab",
        Risk.MODERATE,
        "visibility",
    ),
    Event(
        "pk-sindh-heat-2024-05-26",
        "Upper Sindh heatwave, 53 °C at Mohenjo-daro (N-55 Indus Highway)",
        "pk",
        "Asia/Karachi",
        "2024-05-26",
        (11, 17),
        ((27.33, 68.14), (27.56, 68.2), (28.28, 68.44)),
        "https://www.dawn.com/news/1835911",
        Risk.SEVERE,
        "heat",
    ),
    Event(
        "ae-floods-2024-04-16",
        "UAE record rain, E11 Dubai to Abu Dhabi flooded",
        "ae",
        "Asia/Dubai",
        "2024-04-16",
        (0, 23),
        ((25.2, 55.3), (25.0, 55.1), (24.45, 54.4)),
        "https://www.thenationalnews.com/news/uae/2024/04/16/live-weather-rain-dubai/",
        Risk.HIGH,
        "flood",
    ),
    Event(
        "ae-fog-2025-11-20",
        "Red fog alert, Abu Dhabi and Dubai, visibility under 1 km",
        "ae",
        "Asia/Dubai",
        "2025-11-20",
        (3, 10),
        ((24.45, 54.6), (25.0, 55.15)),
        "https://www.thenationalnews.com/news/uae/2025/11/20/uae-weather-heavy-fog-continues-as-motorists-urged-to-slow-down",
        Risk.HIGH,
        "visibility",
    ),
    Event(
        "sa-riyadh-dust-2025-04-11",
        "Dust storm over Riyadh, highway security warns of low visibility",
        "sa",
        "Asia/Riyadh",
        "2025-04-11",
        (8, 20),
        ((24.7, 46.7), (25.0, 46.5)),
        "https://arabnews.com/node/2596690",
        Risk.HIGH,
        "dust",
    ),
    Event(
        "sa-jeddah-rain-2025-01-06",
        "Jeddah and Makkah flooded, red alert, schools shut",
        "sa",
        "Asia/Riyadh",
        "2025-01-06",
        (0, 23),
        ((21.5, 39.2), (21.42, 39.8)),
        "https://saudigazette.com.sa/article/648401",
        Risk.HIGH,
        "rain",
    ),
    Event(
        "pk-control-2024-03-11",
        "Control: a clear March night on M-2 Lahore to Islamabad",
        "pk",
        "Asia/Karachi",
        "2024-03-11",
        (0, 12),
        ((31.5, 74.3), (32.19, 73.03), (33.6, 73.0)),
        "",
        Risk.LOW,
    ),
    Event(
        "ae-control-2025-02-10",
        "Control: a calm February day on E11 Dubai to Abu Dhabi",
        "ae",
        "Asia/Dubai",
        "2025-02-10",
        (0, 23),
        ((25.2, 55.3), (24.9, 55.0), (24.45, 54.4)),
        "",
        Risk.LOW,
    ),
)
