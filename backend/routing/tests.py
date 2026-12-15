from django.test import SimpleTestCase

from .risk import classify, recommend, LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL
from .services import sample_checkpoints


class RiskThresholdTests(SimpleTestCase):
    def test_wind_boundaries(self):
        cases = [(0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE),
                 (35, HIGH), (44.9, HIGH), (45, SEVERE), (54.9, SEVERE),
                 (55, NO_TRAVEL), (80, NO_TRAVEL)]
        for wind, expected in cases:
            self.assertEqual(classify(wind, 0, 0, 0).level, expected, wind)

    def test_rain_boundaries(self):
        cases = [(0.09, LOW), (0.10, MODERATE), (0.24, MODERATE),
                 (0.25, HIGH), (0.49, HIGH), (0.50, SEVERE),
                 (1.00, SEVERE), (1.01, NO_TRAVEL)]
        for rain, expected in cases:
            self.assertEqual(classify(0, rain, 0, 0).level, expected, rain)

    def test_snow_boundaries(self):
        cases = [(0.4, LOW), (0.5, MODERATE), (0.9, MODERATE),
                 (1.0, HIGH), (1.9, HIGH), (2.0, SEVERE),
                 (3.0, SEVERE), (3.1, NO_TRAVEL)]
        for snow, expected in cases:
            self.assertEqual(classify(0, 0, snow, 0).level, expected, snow)

    def test_worst_condition_wins(self):
        self.assertEqual(classify(10, 0.6, 0, 0).level, SEVERE)
        self.assertEqual(classify(40, 0, 0.2, 0).level, HIGH)

    def test_load_rules(self):
        # 45-54 mph + >30,000 lb -> No Travel; at exactly 30,000 stays Severe
        self.assertEqual(classify(50, 0, 0, 30_001).level, NO_TRAVEL)
        self.assertEqual(classify(50, 0, 0, 30_000).level, SEVERE)
        # 35-44 mph + >40,000 lb -> Severe; at exactly 40,000 stays High
        self.assertEqual(classify(40, 0, 0, 40_001).level, SEVERE)
        self.assertEqual(classify(40, 0, 0, 40_000).level, HIGH)
        # >=55 mph -> No Travel for any load, even empty
        self.assertEqual(classify(55, 0, 0, 0).level, NO_TRAVEL)
        # Load never downgrades a worse weather risk
        self.assertEqual(classify(40, 2.0, 0, 50_000).level, NO_TRAVEL)


def _route(severe, high, avg, duration, no_travel=0):
    return {"duration_seconds": duration,
            "summary": {"severe_miles": severe, "high_miles": high,
                        "avg_risk": avg, "no_travel_miles": no_travel}}


class RecommendTests(SimpleTestCase):
    def test_fewest_severe_miles_wins(self):
        routes = [_route(10, 0, 0.5, 100), _route(0, 50, 2.0, 200)]
        self.assertEqual(recommend(routes), 1)

    def test_no_travel_counts_with_severe(self):
        routes = [_route(0, 0, 0.1, 100, no_travel=5), _route(3, 0, 1.0, 200)]
        self.assertEqual(recommend(routes), 1)

    def test_tiebreakers_high_then_avg_then_time(self):
        self.assertEqual(recommend([_route(0, 9, 0.1, 100),
                                    _route(0, 2, 2.0, 200)]), 1)
        self.assertEqual(recommend([_route(0, 2, 1.5, 100),
                                    _route(0, 2, 0.5, 200)]), 1)
        self.assertEqual(recommend([_route(0, 2, 0.5, 300),
                                    _route(0, 2, 0.5, 200)]), 1)


class SamplingTests(SimpleTestCase):
    def test_checkpoints_spacing_and_endpoints(self):
        # ~69 miles of latitude (1 degree), spacing 25 -> 0,25,50,69
        coords = [[-87.0, 41.0], [-87.0, 42.0]]
        pts = sample_checkpoints(coords, 25, 69.0)
        self.assertEqual([p["mile"] for p in pts], [0.0, 25.0, 50.0, 69.0])
        self.assertAlmostEqual(pts[-1]["lat"], 42.0)
