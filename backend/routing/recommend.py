"""Pick the best route using the brief's order of preference.

1. Fewest Severe miles  2. Fewest High miles  3. Lowest average risk
4. Shortest travel time

The brief doesn't rank "No Travel" miles. We treat any No Travel mile as
disqualifying: such a route can never be recommended over one without, and
if every route has some, nothing is recommended and the UI says so.

Miles are compared to 0.1 mi and average risk to 0.001 so floating-point
noise can't decide between two routes that are effectively tied.
"""

from __future__ import annotations


def _mins(hours: float) -> str:
    total = round(hours * 60)
    h, m = divmod(total, 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def rank_key(route: dict) -> tuple:
    s = route["summary"]
    mb = s["miles_by_level"]
    return (
        mb["no_travel"] > 0,
        round(mb["severe"], 1),
        round(mb["high"], 1),
        round(s["avg_risk"] if s["avg_risk"] is not None else 99, 3),
        route["duration_hours"],
    )


def _why(best: dict, other: dict) -> str:
    """One sentence naming the first criterion that separates the two."""
    b, o = best["summary"], other["summary"]
    bm, om = b["miles_by_level"], o["miles_by_level"]
    if (om["no_travel"] > 0) != (bm["no_travel"] > 0):
        return f"{other['name']} crosses {om['no_travel']:.0f} mi of No Travel conditions."
    if round(bm["severe"], 1) != round(om["severe"], 1):
        return f"{other['name']} has more Severe miles ({om['severe']:.0f} vs {bm['severe']:.0f})."
    if round(bm["high"], 1) != round(om["high"], 1):
        return f"Same Severe miles; {other['name']} has more High miles ({om['high']:.0f} vs {bm['high']:.0f})."
    if round(b["avg_risk"] or 0, 3) != round(o["avg_risk"] or 0, 3):
        return (
            f"Same Severe and High miles; {other['name']} has a higher average risk "
            f"({o['avg_risk']:.2f} vs {b['avg_risk']:.2f})."
        )
    diff = other["duration_hours"] - best["duration_hours"]
    if abs(diff) < 1 / 60:
        return f"{other['name']} is equivalent; listed second only by order."
    return f"Same weather risk; {other['name']} takes {_mins(diff)} longer."


def recommend(routes: list[dict]) -> dict:
    if not routes:
        return {"route_id": None, "status": "no_routes", "headline": "No routes found.", "ranking": [], "why_not": {}}
    ranked = sorted(routes, key=rank_key)
    best = ranked[0]
    ranking = [r["id"] for r in ranked]
    if best["summary"]["miles_by_level"]["no_travel"] > 0:
        return {
            "route_id": None,
            "status": "no_safe_route",
            "headline": "Every route crosses No Travel conditions at your arrival times. Consider a later departure.",
            "ranking": ranking,
            "why_not": {},
        }
    mb = best["summary"]["miles_by_level"]
    if mb["severe"] == 0 and mb["high"] == 0:
        headline = "No High or Severe weather expected on this route"
    elif mb["severe"] == 0:
        headline = f"No Severe weather; {mb['high']:.0f} mi of High risk"
    else:
        headline = f"Least severe exposure: {mb['severe']:.0f} mi Severe"
    if len(ranked) > 1 and rank_key(ranked[1])[:4] == rank_key(best)[:4]:
        headline += ", and the fastest of the equally safe routes"
    return {
        "route_id": best["id"],
        "status": "ok",
        "headline": headline + ".",
        "ranking": ranking,
        "why_not": {r["id"]: _why(best, r) for r in ranked[1:]},
    }
