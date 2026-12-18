from django.test import SimpleTestCase

from routing.eta import HOUR, capped_duration_s, elapsed_s, stops


class Eta(SimpleTestCase):
    def test_no_breaks_under_8_hours(self):
        self.assertEqual(elapsed_s(7 * HOUR), 7 * HOUR)
        self.assertEqual(elapsed_s(8 * HOUR), 8 * HOUR)

    def test_30_min_break_after_8_hours(self):
        self.assertEqual(elapsed_s(9 * HOUR), 9.5 * HOUR)

    def test_shift_ending_exactly_at_11_hours_has_no_reset(self):
        self.assertEqual(elapsed_s(11 * HOUR), 11.5 * HOUR)

    def test_10_hour_reset_after_11_hours(self):
        # 11 h drive + 0.5 break + 10 rest, then 1 h more.
        self.assertEqual(elapsed_s(12 * HOUR), 22.5 * HOUR)

    def test_hos_off(self):
        self.assertEqual(elapsed_s(12 * HOUR, hos=False), 12 * HOUR)

    def test_stop_counts(self):
        self.assertEqual(stops(12 * HOUR), {"breaks": 1, "resets": 1})
        self.assertEqual(stops(20 * HOUR), {"breaks": 2, "resets": 1})

    def test_truck_speed_cap(self):
        # 100 miles at a car's 80 mph is slowed to 65 mph.
        self.assertAlmostEqual(capped_duration_s(160934.4, 100 / 80 * HOUR), 100 / 65 * HOUR, places=3)
        # Slow segments are untouched.
        self.assertEqual(capped_duration_s(1609.344, 600), 600)
