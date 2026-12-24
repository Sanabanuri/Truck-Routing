from django.test import SimpleTestCase

from routing import regions

INSIDE = {
    "pk": {
        "Karachi": (67.00, 24.86),
        "Lahore": (74.35, 31.55),
        "Islamabad": (73.05, 33.70),
        "Peshawar": (71.58, 34.00),
        "Quetta": (67.00, 30.18),
        "Gwadar": (62.33, 25.13),
        "Gilgit": (74.30, 35.92),
        "Sialkot": (74.53, 32.49),
        "Sukkur": (68.86, 27.70),
    },
    "ae": {
        "Dubai": (55.27, 25.20),
        "Abu Dhabi": (54.37, 24.45),
        "Al Ain": (55.75, 24.20),
        "Fujairah": (56.33, 25.12),
        "Ras al Khaimah": (55.94, 25.80),
    },
    "sa": {
        "Riyadh": (46.70, 24.70),
        "Jeddah": (39.20, 21.50),
        "Dammam": (50.10, 26.40),
        "Tabuk": (36.57, 28.38),
        "Abha": (42.50, 18.20),
        "Jizan": (42.55, 16.90),
    },
    "intl": {
        "Delhi": (77.20, 28.60),
        "Amritsar": (74.87, 31.63),
        "Kabul": (69.17, 34.53),
        "Zahedan": (60.86, 29.50),
        "Doha": (51.53, 25.29),
        "Manama": (50.58, 26.22),
        "Kuwait City": (47.98, 29.37),
        "Muscat": (58.40, 23.60),
        "Amman": (35.90, 31.95),
    },
}


class DetectTests(SimpleTestCase):
    def test_cities_resolve_to_their_country_profile(self):
        for code, cities in INSIDE.items():
            for name, point in cities.items():
                with self.subTest(city=name):
                    self.assertEqual(regions.detect(point).code, code)


class LookupTests(SimpleTestCase):
    def test_get_falls_back_to_default(self):
        self.assertIs(regions.get("PK"), regions.PAKISTAN)
        self.assertIs(regions.get("zz"), regions.DEFAULT)
        self.assertIs(regions.get(None), regions.DEFAULT)

    def test_for_country(self):
        self.assertIs(regions.for_country("ae"), regions.UAE)
        self.assertIs(regions.for_country("SA"), regions.SAUDI_ARABIA)
        self.assertIs(regions.for_country("QA"), regions.DEFAULT)

    def test_profiles_serialise(self):
        for profile in regions.PROFILES.values():
            d = profile.as_dict()
            with self.subTest(profile=profile.code):
                self.assertEqual(d["code"], profile.code)
                self.assertEqual(
                    set(d["factors"]), {"wind", "gust", "rain", "snow", "visibility", "heat", "dust", "flood"}
                )
                self.assertGreater(d["truck_max_kmh"], 0)
                self.assertIn(d["rest"]["code"], {"fmcsa", "eu561"})
