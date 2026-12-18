from django.test import SimpleTestCase

from routing.recommend import recommend


def route(rid, severe=0.0, high=0.0, avg=0.0, hours=10.0, no_travel=0.0):
    return {
        "id": rid,
        "name": rid,
        "duration_hours": hours,
        "summary": {
            "miles_by_level": {"low": 100, "moderate": 0, "high": high, "severe": severe, "no_travel": no_travel},
            "avg_risk": avg,
        },
    }


class Recommend(SimpleTestCase):
    def test_fewest_severe_miles_beats_everything_else(self):
        rec = recommend([route("fast", severe=5, hours=8), route("safe", severe=0, high=200, avg=2, hours=14)])
        self.assertEqual(rec["route_id"], "safe")
        self.assertIn("Severe", rec["why_not"]["fast"])

    def test_then_fewest_high_miles(self):
        rec = recommend([route("a", high=30, hours=8), route("b", high=10, hours=12)])
        self.assertEqual(rec["route_id"], "b")

    def test_then_lowest_average_risk(self):
        rec = recommend([route("a", avg=0.8, hours=8), route("b", avg=0.3, hours=12)])
        self.assertEqual(rec["route_id"], "b")

    def test_then_shortest_time(self):
        rec = recommend([route("slow", hours=12), route("fast", hours=9)])
        self.assertEqual(rec["route_id"], "fast")
        self.assertIn("3 h 00 min longer", rec["why_not"]["slow"])

    def test_float_noise_does_not_decide(self):
        rec = recommend([route("a", severe=10.000001, hours=9), route("b", severe=10.0, hours=10)])
        self.assertEqual(rec["route_id"], "a")

    def test_no_travel_disqualifies(self):
        rec = recommend([route("blocked", no_travel=3, hours=5), route("ok", severe=40, hours=15)])
        self.assertEqual(rec["route_id"], "ok")

    def test_all_routes_blocked(self):
        rec = recommend([route("a", no_travel=3), route("b", no_travel=1)])
        self.assertIsNone(rec["route_id"])
        self.assertEqual(rec["status"], "no_safe_route")
