from django.test import SimpleTestCase

from routing.eta import EU561, FMCSA, HOUR, RestPolicy, capped_duration_s, elapsed_s, stops


class FmcsaTests(SimpleTestCase):
    def test_no_break_up_to_8_hours(self):
        self.assertEqual(elapsed_s(7 * HOUR, FMCSA), 7 * HOUR)
        self.assertEqual(elapsed_s(8 * HOUR, FMCSA), 8 * HOUR)

    def test_30_min_break_after_8_hours(self):
        self.assertEqual(elapsed_s(9 * HOUR, FMCSA), 9.5 * HOUR)

    def test_shift_ending_exactly_at_the_limit_has_no_rest(self):
        self.assertEqual(elapsed_s(11 * HOUR, FMCSA), 11.5 * HOUR)

    def test_10_hour_rest_after_11_hours(self):
        self.assertEqual(elapsed_s(12 * HOUR, FMCSA), 22.5 * HOUR)


class Eu561Tests(SimpleTestCase):
    def test_45_min_break_after_4_5_hours(self):
        self.assertEqual(elapsed_s(4.5 * HOUR, EU561), 4.5 * HOUR)
        self.assertEqual(elapsed_s(5 * HOUR, EU561), 5.75 * HOUR)

    def test_11_hour_rest_after_9_hours(self):
        # 9 h driving + 0.75 break + 11 h rest, then 1 h more.
        self.assertEqual(elapsed_s(10 * HOUR, EU561), 21.75 * HOUR)

    def test_stop_counts(self):
        self.assertEqual(stops(10 * HOUR, EU561), {"breaks": 1, "rests": 1})
        self.assertEqual(stops(16 * HOUR, EU561), {"breaks": 2, "rests": 1})


class GeneralTests(SimpleTestCase):
    def test_no_policy_means_no_stops(self):
        self.assertEqual(elapsed_s(30 * HOUR, None), 30 * HOUR)
        self.assertEqual(stops(30 * HOUR, None), {"breaks": 0, "rests": 0})
        self.assertEqual(elapsed_s(-5, FMCSA), 0.0)

    def test_policy_is_validated(self):
        with self.assertRaises(ValueError):
            RestPolicy("bad", break_after_h=10, break_h=0.5, shift_driving_h=9, rest_h=11)
        with self.assertRaises(ValueError):
            RestPolicy("bad", break_after_h=4, break_h=0, shift_driving_h=9, rest_h=11)

    def test_truck_speed_cap(self):
        # 100 km at a car's 120 km/h is slowed to 80 km/h.
        self.assertAlmostEqual(capped_duration_s(100_000, 100 / 120 * HOUR, 80), 100 / 80 * HOUR, places=3)
        # Slow segments are untouched.
        self.assertEqual(capped_duration_s(1000, 600, 80), 600)
