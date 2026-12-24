from django.test import SimpleTestCase

from routing.recommend import recommend


def route(rid, severe=0.0, high=0.0, avg=0.0, hours=10.0, no_travel=0.0):
    return {
        "id": rid,
        "name": rid,
        "duration_hours": hours,
        "summary": {
            "km_by_level": {"low": 100, "moderate": 0, "high": high, "severe": severe, "no_travel": no_travel},
            "avg_risk": avg,
        },
    }


class Recommend(SimpleTestCase):
    def test_fewest_severe_km_beats_everything_else(self):
        rec = recommend([route("fast", severe=5, hours=8), route("safe", severe=0, high=200, avg=2, hours=14)])
        self.assertEqual(rec["route_id"], "safe")
        self.assertEqual(rec["why_not"]["fast"], {"reason": "severe", "value": 5, "best": 0})
        self.assertEqual(rec["headline"]["kind"], "high_only")

    def test_then_fewest_high_km(self):
        rec = recommend([route("a", high=30, hours=8), route("b", high=10, hours=12)])
        self.assertEqual(rec["route_id"], "b")
        self.assertEqual(rec["why_not"]["a"]["reason"], "high")

    def test_then_lowest_average_risk(self):
        rec = recommend([route("a", avg=0.8, hours=8), route("b", avg=0.3, hours=12)])
        self.assertEqual(rec["route_id"], "b")
        self.assertEqual(rec["why_not"]["a"]["reason"], "avg_risk")

    def test_then_shortest_time(self):
        rec = recommend([route("slow", hours=12), route("fast", hours=9)])
        self.assertEqual(rec["route_id"], "fast")
        self.assertEqual(rec["why_not"]["slow"], {"reason": "slower", "value": 3.0, "best": 0})
        self.assertEqual(rec["headline"], {"kind": "clear", "km": 0, "fastest_of_equal": True})

    def test_equivalent_routes(self):
        rec = recommend([route("a"), route("b")])
        self.assertEqual(rec["why_not"]["b"]["reason"], "equivalent")

    def test_float_noise_does_not_decide(self):
        rec = recommend([route("a", severe=10.000001, hours=9), route("b", severe=10.0, hours=10)])
        self.assertEqual(rec["route_id"], "a")
        self.assertEqual(rec["headline"]["kind"], "least_severe")

    def test_no_travel_disqualifies(self):
        rec = recommend([route("blocked", no_travel=3, hours=5), route("ok", severe=40, hours=15)])
        self.assertEqual(rec["route_id"], "ok")
        self.assertEqual(rec["why_not"]["blocked"]["reason"], "no_travel")

    def test_all_routes_blocked(self):
        rec = recommend([route("a", no_travel=3), route("b", no_travel=1)])
        self.assertIsNone(rec["route_id"])
        self.assertEqual(rec["status"], "no_safe_route")
        self.assertEqual(rec["headline"]["kind"], "no_safe_route")

    def test_no_routes(self):
        self.assertEqual(recommend([])["status"], "no_routes")
