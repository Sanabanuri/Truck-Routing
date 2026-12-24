"""Pick the best route in a fixed order of preference.

0. Not through a road closure in force when the truck gets there
1. No "No Travel" distance (any is disqualifying)
2. Fewest Severe km  3. Fewest High km  4. Lowest average risk
5. Shortest travel time

If every route is closed or has some No Travel distance, nothing is recommended
and the UI suggests a later departure.

Distances are compared to 0.1 km and average risk to 0.001 so floating-point
noise can't decide between two routes that are effectively tied.

The result is structured (reason codes and numbers, not sentences) so the
client can phrase it in the user's language.
"""

from __future__ import annotations


def rank_key(route: dict) -> tuple:
    s = route["summary"]
    kb = s["km_by_level"]
    return (
        bool(s.get("closed")),
        kb["no_travel"] > 0,
        round(kb["severe"], 1),
        round(kb["high"], 1),
        round(s["avg_risk"] if s["avg_risk"] is not None else 99, 3),
        route["duration_hours"],
    )


def _why(best: dict, other: dict) -> dict:
    """The first criterion that separates `other` from `best`."""
    b, o = best["summary"], other["summary"]
    bk, ok = b["km_by_level"], o["km_by_level"]
    if bool(o.get("closed")) != bool(b.get("closed")):
        return {"reason": "closed", "value": 0, "best": 0}
    if (ok["no_travel"] > 0) != (bk["no_travel"] > 0):
        return {"reason": "no_travel", "value": ok["no_travel"], "best": bk["no_travel"]}
    for level in ("severe", "high"):
        if round(bk[level], 1) != round(ok[level], 1):
            return {"reason": level, "value": ok[level], "best": bk[level]}
    if round(b["avg_risk"] or 0, 3) != round(o["avg_risk"] or 0, 3):
        return {"reason": "avg_risk", "value": o["avg_risk"], "best": b["avg_risk"]}
    diff = other["duration_hours"] - best["duration_hours"]
    if abs(diff) < 1 / 60:
        return {"reason": "equivalent", "value": 0, "best": 0}
    return {"reason": "slower", "value": round(diff, 2), "best": 0}


def recommend(routes: list[dict]) -> dict:
    if not routes:
        return {"route_id": None, "status": "no_routes", "headline": None, "ranking": [], "why_not": {}}
    ranked = sorted(routes, key=rank_key)
    best = ranked[0]
    ranking = [r["id"] for r in ranked]
    kb = best["summary"]["km_by_level"]
    if best["summary"].get("closed"):
        return {
            "route_id": None,
            "status": "no_safe_route",
            "headline": {"kind": "closed", "km": 0, "fastest_of_equal": False},
            "ranking": ranking,
            "why_not": {},
        }
    if kb["no_travel"] > 0:
        return {
            "route_id": None,
            "status": "no_safe_route",
            "headline": {"kind": "no_safe_route", "km": kb["no_travel"], "fastest_of_equal": False},
            "ranking": ranking,
            "why_not": {},
        }
    if kb["severe"] == 0 and kb["high"] == 0:
        headline = {"kind": "clear", "km": 0}
    elif kb["severe"] == 0:
        headline = {"kind": "high_only", "km": kb["high"]}
    else:
        headline = {"kind": "least_severe", "km": kb["severe"]}
    headline["fastest_of_equal"] = len(ranked) > 1 and rank_key(ranked[1])[:5] == rank_key(best)[:5]
    return {
        "route_id": best["id"],
        "status": "ok",
        "headline": headline,
        "ranking": ranking,
        "why_not": {r["id"]: _why(best, r) for r in ranked[1:]},
    }
