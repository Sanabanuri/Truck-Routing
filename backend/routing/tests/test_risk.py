from django.test import SimpleTestCase

from routing.risk import Risk, assess, intensity, rain_risk, snow_risk, wind_risk

LIGHT = 10_000
HEAVY_30 = 35_000  # > 30,000 lb
HEAVY_40 = 45_000  # > 40,000 lb


class WindBands(SimpleTestCase):
    def test_bands_match_brief(self):
        cases = [
            (0, Risk.LOW),
            (24.9, Risk.LOW),
            (25, Risk.MODERATE),
            (34.9, Risk.MODERATE),
            (35, Risk.HIGH),
            (44.9, Risk.HIGH),
            (45, Risk.SEVERE),
            (54.9, Risk.SEVERE),
            (55, Risk.NO_TRAVEL),
            (70, Risk.NO_TRAVEL),
        ]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(wind_risk(mph, LIGHT), expected)


class LoadRules(SimpleTestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        for load in (0, LIGHT, HEAVY_40):
            self.assertEqual(wind_risk(55, load), Risk.NO_TRAVEL)

    def test_45_54_over_30k_is_no_travel(self):
        self.assertEqual(wind_risk(45, 30_001), Risk.NO_TRAVEL)
        self.assertEqual(wind_risk(54.9, HEAVY_30), Risk.NO_TRAVEL)

    def test_45_54_at_exactly_30k_stays_severe(self):
        self.assertEqual(wind_risk(50, 30_000), Risk.SEVERE)

    def test_35_44_over_40k_is_severe(self):
        self.assertEqual(wind_risk(35, 40_001), Risk.SEVERE)
        self.assertEqual(wind_risk(44.9, HEAVY_40), Risk.SEVERE)

    def test_35_44_between_30k_and_40k_stays_high(self):
        self.assertEqual(wind_risk(40, HEAVY_30), Risk.HIGH)
        self.assertEqual(wind_risk(40, 40_000), Risk.HIGH)

    def test_load_does_not_change_lower_bands(self):
        self.assertEqual(wind_risk(30, 80_000), Risk.MODERATE)


class PrecipBands(SimpleTestCase):
    def test_rain_shared_edges_go_to_more_severe_band(self):
        cases = [
            (0.09, Risk.LOW),
            (0.10, Risk.MODERATE),
            (0.25, Risk.HIGH),
            (0.50, Risk.SEVERE),
            (1.00, Risk.SEVERE),
            (1.01, Risk.NO_TRAVEL),
        ]
        for v, expected in cases:
            with self.subTest(rain=v):
                self.assertEqual(rain_risk(v), expected)

    def test_snow(self):
        cases = [
            (0.49, Risk.LOW),
            (0.5, Risk.MODERATE),
            (1.0, Risk.HIGH),
            (2.0, Risk.SEVERE),
            (3.0, Risk.SEVERE),
            (3.01, Risk.NO_TRAVEL),
        ]
        for v, expected in cases:
            with self.subTest(snow=v):
                self.assertEqual(snow_risk(v), expected)


class Assess(SimpleTestCase):
    def test_worst_condition_wins_and_is_named(self):
        a = assess(wind_mph=10, rain_in_hr=0.3, snow_in_hr=0.6, load_lb=LIGHT)
        self.assertEqual(a.level, Risk.HIGH)
        self.assertEqual(a.drivers, ("rain",))

    def test_load_adjustment_is_flagged(self):
        a = assess(wind_mph=40, rain_in_hr=0, snow_in_hr=0, load_lb=HEAVY_40)
        self.assertEqual(a.level, Risk.SEVERE)
        self.assertTrue(a.load_adjusted)

    def test_calm_has_no_drivers(self):
        self.assertEqual(assess(5, 0, 0, LIGHT).drivers, ())

    def test_intensity_stays_inside_classified_band(self):
        for wind, rain, snow, load in [(40, 0, 0, HEAVY_40), (10, 0.3, 0, LIGHT), (0, 1.0, 0, LIGHT), (60, 0, 0, 0)]:
            level = assess(wind, rain, snow, load).level
            v = intensity(wind, rain, snow, load)
            self.assertGreaterEqual(v, level)
            self.assertLess(v, level + 1)
