"""Region profiles: risk thresholds, truck speed and rest rules per market.

A trip is scored against one profile, chosen by the client or detected from
the origin. Thresholds are initial calibrations from public guidance
(NHMP fog closures, NCM/UAE dust and heat advisories, monsoon flooding
records) and are expected to be tuned with pilot fleets; keep every number
here so the rules can be read and tested in one place.

Country outlines are deliberately coarse (a few dozen vertices). They only
pick a default profile, which the user can change, so a few kilometres of
error near a border is acceptable.
"""

from __future__ import annotations

from dataclasses import dataclass

from .eta import EU561, FMCSA, RestPolicy
from .geo import Coord
from .risk import Bands, LoadRule, Risk


@dataclass(frozen=True)
class RiskProfile:
    code: str
    name: str
    countries: tuple[str, ...]  # ISO 3166-1 alpha-2, upper case
    timezone: str  # IANA name, used when a forecast has none
    truck_max_kmh: float
    rest: RestPolicy
    wind: Bands  # sustained, km/h
    gust: Bands  # km/h
    rain: Bands  # mm/h
    snow: Bands  # cm/h
    visibility: Bands  # m, descending
    heat: Bands  # °C
    dust: Bands  # µg/m³
    flood: Bands  # mm in the last 6 h
    load_rules: tuple[LoadRule, ...] = ()

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "countries": list(self.countries),
            "timezone": self.timezone,
            "truck_max_kmh": self.truck_max_kmh,
            "rest": self.rest.as_dict(),
            "factors": {
                "wind": self.wind.as_dict(),
                "gust": self.gust.as_dict(),
                "rain": self.rain.as_dict(),
                "snow": self.snow.as_dict(),
                "visibility": self.visibility.as_dict(),
                "heat": self.heat.as_dict(),
                "dust": self.dust.as_dict(),
                "flood": self.flood.as_dict(),
            },
            "load_rules": [r.as_dict() for r in self.load_rules],
        }


# --- Shared bands ---------------------------------------------------------------

# Wind physics doesn't change at a border. 40/56/72/89 km/h are the
# 25/35/45/55 mph bands of the original brief.
WIND = Bands(40, 56, 72, no_travel=89, top_inclusive=True)
GUST = Bands(60, 75, 90, no_travel=110, top_inclusive=True)
SNOW = Bands(1.0, 2.5, 5.0, no_travel=7.5)
# Fog: NHMP closes motorway sections in dense fog; under 50 m is a stop.
VISIBILITY = Bands(1000, 500, 200, no_travel=50, descending=True)

# Light, high-sided vehicles are the ones that blow over.
LIGHT_VEHICLE_T = 12.0
LIGHT_VEHICLE_RULES = (
    LoadRule(at=Risk.HIGH, raise_to=Risk.SEVERE, max_gross_t=LIGHT_VEHICLE_T),
    LoadRule(at=Risk.SEVERE, raise_to=Risk.NO_TRAVEL, max_gross_t=LIGHT_VEHICLE_T),
)

# --- Profiles -------------------------------------------------------------------

PAKISTAN = RiskProfile(
    code="pk",
    name="Pakistan",
    countries=("PK",),
    timezone="Asia/Karachi",
    truck_max_kmh=80,  # heavy vehicles on motorways and national highways
    rest=EU561,
    wind=WIND,
    gust=GUST,
    rain=Bands(4, 8, 16, no_travel=35),  # monsoon downpours
    snow=SNOW,  # Karakoram Highway, Babusar, Lowari
    visibility=VISIBILITY,  # Punjab and Sindh winter fog and smog
    heat=Bands(42, 45, 48, floor=30),
    dust=Bands(250, 600, 1200, no_travel=2500),
    flood=Bands(30, 60, 90, no_travel=130),  # urban flooding (Karachi, Lahore)
    load_rules=LIGHT_VEHICLE_RULES,
)

_GCC = dict(
    truck_max_kmh=80,  # speed limiters on heavy vehicles
    rest=EU561,
    wind=WIND,
    gust=GUST,
    rain=Bands(2, 5, 10, no_travel=20),  # little drainage; wadis flash-flood
    snow=SNOW,
    visibility=VISIBILITY,
    heat=Bands(46, 49, 52, floor=34),  # summer highs of 45 °C are routine
    dust=Bands(200, 500, 1000, no_travel=2000),  # shamal and haboob dust storms
    flood=Bands(15, 30, 50, no_travel=80),
    load_rules=LIGHT_VEHICLE_RULES,
)

UAE = RiskProfile(code="ae", name="United Arab Emirates", countries=("AE",), timezone="Asia/Dubai", **_GCC)
SAUDI_ARABIA = RiskProfile(code="sa", name="Saudi Arabia", countries=("SA",), timezone="Asia/Riyadh", **_GCC)

INTERNATIONAL = RiskProfile(
    code="intl",
    name="International",
    countries=(),
    timezone="UTC",
    truck_max_kmh=105,  # 65 mph
    rest=FMCSA,
    wind=WIND,
    gust=GUST,
    rain=Bands(2.5, 6.4, 12.7, no_travel=25.4),  # 0.10/0.25/0.50/1.00 in/h
    snow=Bands(1.3, 2.5, 5.1, no_travel=7.6),  # 0.5/1/2/3 in/h
    visibility=VISIBILITY,
    heat=Bands(40, 44, 48, floor=28),
    dust=Bands(200, 500, 1000, no_travel=2000),
    flood=Bands(25, 50, 75, no_travel=100),
    load_rules=LIGHT_VEHICLE_RULES,
)

PROFILES: dict[str, RiskProfile] = {p.code: p for p in (PAKISTAN, UAE, SAUDI_ARABIA, INTERNATIONAL)}
DEFAULT = INTERNATIONAL


def get(code: str | None) -> RiskProfile:
    """Profile by code; unknown or empty codes fall back to the default."""
    return PROFILES.get((code or "").lower(), DEFAULT)


def for_country(country_code: str | None) -> RiskProfile:
    cc = (country_code or "").upper()
    for p in PROFILES.values():
        if cc in p.countries:
            return p
    return DEFAULT


# --- Detection ------------------------------------------------------------------

# (lon, lat) rings, coarse. Checked in order; the UAE goes before Saudi
# Arabia because their outlines share a border.
_OUTLINES: tuple[tuple[RiskProfile, tuple[Coord, ...]], ...] = (
    (
        UAE,
        (
            (51.55, 24.30), (52.58, 22.94), (55.13, 22.62), (55.66, 24.02), (56.02, 24.07),
            (56.40, 24.85), (56.40, 26.10), (56.08, 26.08), (55.00, 25.55), (54.10, 24.80),
            (52.60, 24.50), (51.75, 24.60),
        ),
    ),
    (
        SAUDI_ARABIA,
        (
            (34.60, 28.10), (34.95, 29.36), (36.07, 29.19), (36.50, 29.50), (37.98, 30.50),
            (37.67, 31.00), (39.20, 32.15), (42.08, 31.11), (44.72, 29.20), (46.55, 29.10),
            (47.70, 28.53), (48.45, 28.50), (49.70, 27.10), (50.25, 26.50), (50.30, 25.80),
            (50.80, 24.75), (51.20, 24.55), (51.55, 24.30), (52.58, 22.94), (55.13, 22.62),
            (55.67, 22.00), (55.00, 20.00), (52.00, 19.00), (49.10, 18.60), (48.20, 17.70),
            (46.40, 17.25), (45.20, 17.40), (43.30, 17.55), (42.80, 16.35), (42.55, 16.30),
            (40.80, 19.00), (38.90, 21.50), (37.90, 24.00), (36.30, 26.20), (35.40, 27.30),
        ),
    ),
    (
        PAKISTAN,
        (
            (61.60, 25.10), (63.20, 26.60), (63.30, 27.20), (62.80, 27.30), (62.80, 28.30),
            (61.90, 28.60), (60.87, 29.86), (62.50, 29.40), (64.20, 29.50), (66.40, 29.90),
            (66.30, 30.90), (67.70, 31.40), (68.80, 31.60), (69.30, 31.90), (69.50, 33.00),
            (70.30, 33.40), (69.90, 34.00), (70.90, 34.00), (71.10, 34.40), (71.60, 35.20),
            (71.50, 36.00), (72.50, 36.80), (74.60, 37.05), (75.80, 36.70), (77.00, 35.60),
            (77.80, 35.50), (76.80, 34.70), (75.00, 34.60), (73.90, 34.40), (74.00, 33.30),
            (74.40, 32.80), (74.60, 32.45), (74.60, 31.10), (74.00, 30.40), (73.40, 29.90),
            (72.00, 28.00), (70.60, 27.80), (69.60, 27.20), (70.20, 25.70), (71.10, 24.40),
            (69.60, 24.20), (68.20, 23.60), (67.00, 24.70), (66.50, 25.30), (64.50, 25.10),
        ),
    ),
)  # fmt: skip


def _inside(point: Coord, ring: tuple[Coord, ...]) -> bool:
    """Even-odd ray casting; points on an edge may fall either side."""
    x, y = point
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def detect(point: Coord) -> RiskProfile:
    """Profile for the country containing `point` (lon, lat), else the default."""
    for profile, ring in _OUTLINES:
        if _inside(point, ring):
            return profile
    return DEFAULT
