import unittest

from odds_analysis import analyze_two_way_market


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

    def test_probability_and_odds_validation(self):
        for p in (-0.1, 1.1):
            with self.assertRaises(ValueError):
                analyze_two_way_market(p, 1.9, 1.9)
        for odds in (1.0, 0.9, "bad"):
            with self.assertRaises(ValueError):
                analyze_two_way_market(0.5, odds, 2.0)


if __name__ == "__main__":
    unittest.main()
