from django.test import SimpleTestCase

from routing import regions
from routing.risk import Bands, LoadRule, Risk, assess, intensity
from routing.tests.factories import calm

PK = regions.PAKISTAN
GCC = regions.UAE
HEAVY = 40.0
LIGHT = 8.0


class BandsTests(SimpleTestCase):
    def test_lower_edge_belongs_to_the_more_severe_band(self):
        b = Bands(10, 20, 30, no_travel=40)
        cases = [(0, Risk.LOW), (9.9, Risk.LOW), (10, Risk.MODERATE), (20, Risk.HIGH), (30, Risk.SEVERE)]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(b.level(value), expected)

    def test_no_travel_edge_is_strict_unless_inclusive(self):
        self.assertEqual(Bands(10, 20, 30, no_travel=40).level(40), Risk.SEVERE)
        self.assertEqual(Bands(10, 20, 30, no_travel=40).level(40.1), Risk.NO_TRAVEL)
        self.assertEqual(Bands(10, 20, 30, no_travel=40, top_inclusive=True).level(40), Risk.NO_TRAVEL)

    def test_without_no_travel_edge_the_factor_tops_out_at_severe(self):
        self.assertEqual(Bands(10, 20, 30).level(10_000), Risk.SEVERE)

    def test_descending_bands_for_visibility(self):
        v = Bands(1000, 500, 200, no_travel=50, descending=True)
        cases = [
            (20_000, Risk.LOW),
            (1001, Risk.LOW),
            (1000, Risk.MODERATE),
            (500, Risk.HIGH),
            (200, Risk.SEVERE),
            (50, Risk.SEVERE),
            (49, Risk.NO_TRAVEL),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(v.level(value), expected)

    def test_missing_reading_is_low_not_zero(self):
        # A visibility of None must never read as 0 m (No Travel).
        self.assertEqual(Bands(1000, 500, 200, no_travel=50, descending=True).level(None), Risk.LOW)

    def test_rejects_unordered_edges(self):
        with self.assertRaises(ValueError):
            Bands(10, 5, 30)
        with self.assertRaises(ValueError):
            Bands(100, 200, 300, descending=True)
        with self.assertRaises(ValueError):
            Bands(10, 10, 30)
        with self.assertRaises(ValueError):
            Bands(40, 45, 48, floor=45)

    def test_continuous_shading_stays_inside_bands(self):
        b = Bands(10, 20, 30, no_travel=40)
        self.assertEqual(b.continuous(0), 0.0)
        self.assertAlmostEqual(b.continuous(15), 1.5)
        self.assertEqual(b.continuous(100), 4.0)
        self.assertEqual(Bands(10, 20, 30).continuous(1000), 3.99)
        heat = Bands(42, 45, 48, floor=30)
        self.assertEqual(heat.continuous(25), 0.0, "a normal day is unshaded")


class AssessTests(SimpleTestCase):
    def test_calm_weather_is_low_with_no_drivers(self):
        a = assess(calm(), HEAVY, PK)
        self.assertEqual(a.level, Risk.LOW)
        self.assertEqual(a.drivers, ())
        self.assertEqual(set(a.factors), {"wind", "rain", "snow", "visibility", "heat", "dust", "flood"})

    def test_worst_factor_sets_the_level_and_is_named(self):
        a = assess(calm(visibility_m=150, temp_c=46), HEAVY, PK)
        self.assertEqual(a.level, Risk.SEVERE)
        self.assertEqual(a.drivers, ("visibility",))
        self.assertEqual(a.factors["heat"], Risk.HIGH)

    def test_ties_name_every_driver(self):
        a = assess(calm(rain_mm_hr=9, temp_c=45.5), HEAVY, PK)
        self.assertEqual(a.level, Risk.HIGH)
        self.assertEqual(a.drivers, ("rain", "heat"))

    def test_dense_fog_is_no_travel(self):
        self.assertEqual(assess(calm(visibility_m=30), HEAVY, PK).level, Risk.NO_TRAVEL)

    def test_fog_code_without_visibility_counts_as_moderate(self):
        a = assess(calm(visibility_m=None, code=45), HEAVY, PK)
        self.assertEqual(a.factors["visibility"], Risk.MODERATE)

    def test_gusts_raise_wind(self):
        self.assertEqual(assess(calm(wind_kmh=20, gust_kmh=80), HEAVY, PK).factors["wind"], Risk.HIGH)

    def test_gcc_heat_thresholds_are_higher_than_pakistan(self):
        wx = calm(temp_c=47)
        self.assertEqual(assess(wx, HEAVY, PK).factors["heat"], Risk.HIGH)
        self.assertEqual(assess(wx, HEAVY, GCC).factors["heat"], Risk.MODERATE)

    def test_gcc_flags_flash_flood_rain_earlier(self):
        wx = calm(flood_mm_6h=32)
        self.assertEqual(assess(wx, HEAVY, PK).factors["flood"], Risk.MODERATE)
        self.assertEqual(assess(wx, HEAVY, GCC).factors["flood"], Risk.HIGH)

    def test_dust_storm(self):
        self.assertEqual(assess(calm(dust_ugm3=2500), HEAVY, GCC).level, Risk.NO_TRAVEL)
        self.assertEqual(assess(calm(dust_ugm3=None), HEAVY, GCC).factors["dust"], Risk.LOW)


class LoadRuleTests(SimpleTestCase):
    def test_light_vehicle_in_high_wind_becomes_severe(self):
        wx = calm(wind_kmh=60)
        heavy, light = assess(wx, HEAVY, PK), assess(wx, LIGHT, PK)
        self.assertEqual(heavy.factors["wind"], Risk.HIGH)
        self.assertFalse(heavy.load_adjusted)
        self.assertEqual(light.factors["wind"], Risk.SEVERE)
        self.assertTrue(light.load_adjusted)

    def test_light_vehicle_in_severe_wind_is_no_travel(self):
        self.assertEqual(assess(calm(wind_kmh=75), LIGHT, PK).level, Risk.NO_TRAVEL)

    def test_weight_limit_is_inclusive(self):
        self.assertTrue(assess(calm(wind_kmh=60), regions.LIGHT_VEHICLE_T, PK).load_adjusted)
        self.assertFalse(assess(calm(wind_kmh=60), regions.LIGHT_VEHICLE_T + 0.1, PK).load_adjusted)

    def test_min_weight_rule(self):
        rule = LoadRule(at=Risk.HIGH, raise_to=Risk.SEVERE, min_gross_t=20)
        self.assertTrue(rule.applies(Risk.HIGH, 25))
        self.assertFalse(rule.applies(Risk.HIGH, 20))
        self.assertFalse(rule.applies(Risk.MODERATE, 25))


class IntensityTests(SimpleTestCase):
    def test_intensity_stays_inside_the_classified_band(self):
        for wx, gross in [(calm(), HEAVY), (calm(wind_kmh=60), LIGHT), (calm(visibility_m=120), HEAVY)]:
            level = int(assess(wx, gross, PK).level)
            value = intensity(wx, gross, PK)
            with self.subTest(wx=wx, gross=gross):
                self.assertGreaterEqual(value, level)
                self.assertLess(value, level + 1)


class FogFromHumidityTests(SimpleTestCase):
    """Radiation fog read from temperature, dew point and wind when the model's visibility misses it."""

    def score(self, **wx):
        return assess(calm(visibility_m=24_140.0, **wx), 40.0, regions.PAKISTAN).factors["visibility"]

    def test_saturated_still_night_is_fog(self):
        self.assertEqual(self.score(temp_c=6.3, dew_point_c=6.1, wind_kmh=5.0), Risk.MODERATE)

    def test_not_saturated_or_windy_or_raining(self):
        self.assertEqual(self.score(temp_c=14.3, dew_point_c=10.5, wind_kmh=5.0), Risk.LOW)
        self.assertEqual(self.score(temp_c=6.3, dew_point_c=6.1, wind_kmh=18.0), Risk.LOW)
        self.assertEqual(self.score(temp_c=6.3, dew_point_c=6.1, wind_kmh=5.0, rain_mm_hr=0.4), Risk.LOW)

    def test_no_dew_point_no_guess(self):
        self.assertEqual(self.score(temp_c=6.3, wind_kmh=5.0), Risk.LOW)

    def test_model_fog_figure_still_wins(self):
        wx = calm(visibility_m=150.0, temp_c=6.3, dew_point_c=6.1, wind_kmh=5.0)
        self.assertEqual(assess(wx, 40.0, regions.PAKISTAN).factors["visibility"], Risk.SEVERE)
