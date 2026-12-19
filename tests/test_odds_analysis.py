import unittest

from odds_analysis import analyze_1x2_market, analyze_two_way_market


class OddsAnalysisTests(unittest.TestCase):
    def test_removes_two_way_bookmaker_margin(self):
        result = analyze_two_way_market(0.60, 1.80, 2.10)
        self.assertGreater(result["market"]["overround"], 0)
        self.assertAlmostEqual(
            result["market"]["over_probability_no_vig"]
            + result["market"]["under_probability_no_vig"],
            1.0,
        )

    def test_calculates_edge_fair_odds_and_expected_value(self):
        result = analyze_two_way_market(0.60, 1.80, 2.10)
        self.assertAlmostEqual(result["over"]["fair_odds"], 1 / 0.60)
        self.assertAlmostEqual(result["over"]["expected_value_per_unit"], 0.08)
        self.assertGreater(result["over"]["edge_percentage_points"], 0)

    def test_1x2_removes_margin_per_bookmaker_and_normalizes_median(self):
        result = analyze_1x2_market([
            {"name": "A", "home": 2.90, "draw": 4.00, "away": 2.20},
            {"name": "B", "home": 3.00, "draw": 3.90, "away": 2.15},
            {"name": "C", "home": 2.85, "draw": 4.10, "away": 2.25},
        ])
        self.assertEqual(result["bookmaker_count"], 3)
        self.assertAlmostEqual(sum(result["consensus_median_no_vig"].values()), 1.0)
        self.assertEqual(result["favorite"], "away")
        self.assertTrue(all(row["overround"] > 0 for row in result["bookmakers"]))

    def test_1x2_requires_complete_valid_prices(self):
        with self.assertRaises(ValueError):
            analyze_1x2_market([])
        with self.assertRaises(ValueError):
            analyze_1x2_market([{"name": "A", "home": 2.0, "draw": 3.0}])
        with self.assertRaises(ValueError):
            analyze_1x2_market([{"name": "A", "home": 2.0, "draw": 3.0, "away": 1.0}])

    def test_probability_and_odds_validation(self):
        for p in (-0.1, 1.1):
            with self.assertRaises(ValueError):
                analyze_two_way_market(p, 1.9, 1.9)
        for odds in (1.0, 0.9, "bad"):
            with self.assertRaises(ValueError):
                analyze_two_way_market(0.5, odds, 2.0)


if __name__ == "__main__":
    unittest.main()
