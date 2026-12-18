"""Turn road travel time into the truck's real clock time.

Two adjustments on top of the routing engine's car-based durations:

1. Truck speed cap. No segment is driven faster than TRUCK_MAX_MPH.
2. Hours-of-service breaks (FMCSA, simplified): a 30-minute break once
   8 hours have been driven in a shift, and a 10-hour off-duty reset after
   11 hours of driving. The 14-hour window and 60/70-hour weekly limits are
   out of scope.

Without (2), a 1,500-mile trip would "arrive" a full night early, and every
checkpoint after the first shift would be matched to the wrong hour of
weather. That is why the rest stops are on by default.
"""

from __future__ import annotations

TRUCK_MAX_MPH = 65.0

HOUR = 3600.0
BREAK_AFTER_DRIVING_S = 8 * HOUR
BREAK_S = 0.5 * HOUR
SHIFT_DRIVING_S = 11 * HOUR
RESET_S = 10 * HOUR


def capped_duration_s(distance_m: float, duration_s: float, max_mph: float = TRUCK_MAX_MPH) -> float:
    min_s = (distance_m / 1609.344) / max_mph * HOUR
    return max(duration_s, min_s)


def elapsed_s(driving_s: float, hos: bool = True) -> float:
    """Clock time needed to accumulate `driving_s` of driving."""
    if not hos or driving_s <= 0:
        return max(0.0, driving_s)
    full_shifts = int(driving_s // SHIFT_DRIVING_S)
    rem = driving_s - full_shifts * SHIFT_DRIVING_S
    if rem == 0:
        # Arriving exactly at the end of a shift: no reset is taken after it.
        full_shifts -= 1
        rem = SHIFT_DRIVING_S
    shift_clock = SHIFT_DRIVING_S + BREAK_S + RESET_S
    clock = full_shifts * shift_clock + rem
    if rem > BREAK_AFTER_DRIVING_S:
        clock += BREAK_S
    return clock


def stops(driving_s: float, hos: bool = True) -> dict[str, int]:
    """How many breaks/resets a trip of `driving_s` needs."""
    if not hos or driving_s <= 0:
        return {"breaks": 0, "resets": 0}
    full_shifts = int(driving_s // SHIFT_DRIVING_S)
    rem = driving_s - full_shifts * SHIFT_DRIVING_S
    if rem == 0:
        full_shifts -= 1
        rem = SHIFT_DRIVING_S
    return {"breaks": full_shifts + (1 if rem > BREAK_AFTER_DRIVING_S else 0), "resets": full_shifts}
