"""Turn road travel time into the truck's real clock time.

Two adjustments on top of the routing engine's durations:

1. Truck speed cap. No segment is driven faster than the region's truck
   limit (see regions.py), whatever the router assumed.
2. Rest stops from the region's RestPolicy: a short break once
   `break_after_h` hours have been driven in a shift, and a long rest after
   `shift_driving_h` hours of driving. Weekly limits are out of scope.

Without (2), a long trip would "arrive" a night early and every checkpoint
after the first shift would be matched to the wrong hour of weather. That is
why rest stops are on by default.
"""

from __future__ import annotations

from dataclasses import dataclass

HOUR = 3600.0


@dataclass(frozen=True)
class RestPolicy:
    """Driving-time rules used to place breaks and rests on the timeline."""

    code: str  # stable id for the UI, e.g. "fmcsa" or "eu561"
    break_after_h: float  # driving in a shift before the short break
    break_h: float
    shift_driving_h: float  # driving in a shift before the long rest
    rest_h: float

    def __post_init__(self):
        if not 0 < self.break_after_h < self.shift_driving_h:
            raise ValueError("break_after_h must be positive and shorter than shift_driving_h")
        if self.break_h <= 0 or self.rest_h <= 0:
            raise ValueError("break_h and rest_h must be positive")

    @property
    def break_after_s(self) -> float:
        return self.break_after_h * HOUR

    @property
    def break_s(self) -> float:
        return self.break_h * HOUR

    @property
    def shift_s(self) -> float:
        return self.shift_driving_h * HOUR

    @property
    def rest_s(self) -> float:
        return self.rest_h * HOUR

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "break_after_h": self.break_after_h,
            "break_h": self.break_h,
            "shift_driving_h": self.shift_driving_h,
            "rest_h": self.rest_h,
        }


# US FMCSA, simplified: 30 min after 8 h driving, 10 h off after 11 h.
FMCSA = RestPolicy("fmcsa", break_after_h=8, break_h=0.5, shift_driving_h=11, rest_h=10)
# EU Regulation 561/2006 style, the safety default for Pakistan and the GCC
# (neither enforces a tachograph regime for domestic haulage): 45 min after
# 4.5 h, 11 h daily rest after 9 h driving.
EU561 = RestPolicy("eu561", break_after_h=4.5, break_h=0.75, shift_driving_h=9, rest_h=11)


def capped_duration_s(distance_m: float, duration_s: float, max_kmh: float) -> float:
    """Duration of a segment, never faster than `max_kmh`."""
    min_s = (distance_m / 1000.0) / max_kmh * HOUR
    return max(duration_s, min_s)


def _shifts(driving_s: float, policy: RestPolicy) -> tuple[int, float]:
    """(completed shifts followed by a rest, driving in the last shift)."""
    full = int(driving_s // policy.shift_s)
    rem = driving_s - full * policy.shift_s
    if rem == 0:
        # Arriving exactly at the end of a shift: no rest is taken after it.
        full -= 1
        rem = policy.shift_s
    return full, rem


def elapsed_s(driving_s: float, policy: RestPolicy | None) -> float:
    """Clock time needed to accumulate `driving_s` of driving (no stops when `policy` is None)."""
    if policy is None or driving_s <= 0:
        return max(0.0, driving_s)
    full, rem = _shifts(driving_s, policy)
    clock = full * (policy.shift_s + policy.break_s + policy.rest_s) + rem
    if rem > policy.break_after_s:
        clock += policy.break_s
    return clock


def stops(driving_s: float, policy: RestPolicy | None) -> dict[str, int]:
    """How many breaks and rests a trip of `driving_s` needs."""
    if policy is None or driving_s <= 0:
        return {"breaks": 0, "rests": 0}
    full, rem = _shifts(driving_s, policy)
    return {"breaks": full + (1 if rem > policy.break_after_s else 0), "rests": full}
