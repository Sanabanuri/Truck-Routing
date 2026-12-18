"""Weather intensity on a grid around the trip corridor, hourly for 0–48 h.

The grid snaps to the same 0.1° cells the checkpoint forecasts use, so a
cell's colour on the map comes from exactly the forecast its checkpoints
were scored against. Spacing grows with trip size to keep the grid near
MAX_POINTS (one weather lookup per point).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from .geo import Coord, cumulative_miles, resample
from .providers import weather
from .risk import intensity

HOURS = 48
MAX_POINTS = 260
MILES_PER_DEG_LAT = 69.0


def _grid(corridors: list[list[Coord]], half_width_mi: float, spacing: float) -> list[tuple[float, float]]:
    """Grid cells (lat, lon) whose centre is within `half_width_mi` of a corridor."""
    cells: set[tuple[int, int]] = set()
    for line in corridors:
        length = cumulative_miles(line)[-1]
        step_mi = spacing * MILES_PER_DEG_LAT / 2
        for lon, lat in resample(line, max(2, int(length / step_mi) + 2)):
            k = max(0.2, math.cos(math.radians(lat)))
            r_lat = half_width_mi / MILES_PER_DEG_LAT / spacing
            r_lon = r_lat / k
            ci, cj = round(lat / spacing), round(lon / spacing)
            for di in range(-math.ceil(r_lat), math.ceil(r_lat) + 1):
                for dj in range(-math.ceil(r_lon), math.ceil(r_lon) + 1):
                    if (di / r_lat) ** 2 + (dj / r_lon) ** 2 <= 1.0:
                        cells.add((ci + di, cj + dj))
    return [(round(i * spacing, 2), round(j * spacing, 2)) for i, j in sorted(cells)]


def build(corridors: list[list[Coord]], departure: datetime, load_lb: float) -> dict:
    longest = max(cumulative_miles(c)[-1] for c in corridors)
    half_width = max(35.0, min(90.0, longest * 0.06))
    spacing = 0.2
    cells = _grid(corridors, half_width, spacing)
    while len(cells) > MAX_POINTS:
        spacing = round(spacing + 0.1, 1)
        cells = _grid(corridors, half_width, spacing)

    forecasts = weather.get_hourly(cells)
    start = departure.replace(minute=0, second=0, microsecond=0)
    points = []
    for lat, lon in cells:
        hourly = forecasts.get(weather.cell_of(lat, lon))
        if hourly is None:
            continue
        values = []
        for h in range(HOURS + 1):
            wx = hourly.at(start + timedelta(hours=h))
            values.append(-1 if wx is None else intensity(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb))
        points.append({"lon": lon, "lat": lat, "v": values})
    return {
        "start": start.isoformat().replace("+00:00", "Z"),
        "hours": HOURS,
        "spacing_deg": spacing,
        "points": points,
    }
