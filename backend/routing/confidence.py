"""How sure a forecast is, from two independent weather models and how far ahead it looks.

Each checkpoint is scored twice: with the main forecast and with a second model. Where both put
it at the same risk level, and the hour is near, confidence is high. A one-level disagreement,
or an hour three to five days out, makes it medium; two levels apart, or more than five days
out, low. A route's confidence is low when a fifth of its known distance is low, medium when
a fifth is medium or low.
"""

from __future__ import annotations

from .risk import Risk

LEVELS = ("high", "medium", "low")
MEDIUM_AFTER_H = 72
LOW_AFTER_H = 120
SHARE = 0.2


def at_checkpoint(main: Risk, second: Risk | None, lead_h: float) -> str | None:
    if second is None:
        return None  # no second model here: say nothing rather than guess
    apart = abs(int(main) - int(second))
    if apart >= 2 or lead_h > LOW_AFTER_H:
        return "low"
    if apart == 1 or lead_h > MEDIUM_AFTER_H:
        return "medium"
    return "high"


def for_route(km: dict[str, float]) -> str | None:
    total = sum(km.values())
    if total <= 0:
        return None
    if km.get("low", 0.0) / total >= SHARE:
        return "low"
    if (km.get("low", 0.0) + km.get("medium", 0.0)) / total >= SHARE:
        return "medium"
    return "high"
