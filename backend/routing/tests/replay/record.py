"""Record the archived forecasts the replay tests run on (needs the network; run by hand).

    .venv/bin/python -m routing.tests.replay.record

Writes one JSON file per event to fixtures/: the forecast as it stood for that day (Open-Meteo's
historical forecast API, the same variables the live provider asks for) and its dust forecast.
"""

from __future__ import annotations

import json
from pathlib import Path

import requests

from routing.providers.open_meteo import HOURLY_VARS
from routing.tests.replay.events import EVENTS

FORECAST = "https://historical-forecast-api.open-meteo.com/v1/forecast"
AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
OUT = Path(__file__).parent / "fixtures"


def fetch(url: str, params: dict) -> list[dict]:
    r = requests.get(url, params=params, timeout=60)
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else [data]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for ev in EVENTS:
        where = {
            "latitude": ",".join(f"{lat:.2f}" for lat, _ in ev.points),
            "longitude": ",".join(f"{lon:.2f}" for _, lon in ev.points),
            "start_date": ev.day,
            "end_date": ev.day,
            "timezone": ev.tz,
            "timeformat": "unixtime",
        }
        weather = fetch(
            FORECAST, {**where, "hourly": HOURLY_VARS, "wind_speed_unit": "kmh", "precipitation_unit": "mm"}
        )
        dust = fetch(AIR, {**where, "hourly": "dust"})
        keep = [{"timezone": w["timezone"], "hourly": w["hourly"]} for w in weather]
        dust = [{"hourly": d["hourly"]} for d in dust]
        (OUT / f"{ev.id}.json").write_text(json.dumps({"weather": keep, "dust": dust}, separators=(",", ":")))
        print("recorded", ev.id)


if __name__ == "__main__":
    main()
