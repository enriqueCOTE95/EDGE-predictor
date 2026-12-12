import unittest

from competition_market_audit import build_competition_market_audit


class CompetitionMarketAuditTests(unittest.TestCase):
    def _prediction(self, competition, code, probability=0.95, actual=1):
        return {
            "competition": competition,
            "competition_code": code,
            "probabilities": [0.91, 0.04, 0.05],
            "actual_1x2": 0,
            "double_chance": {
                "1X": {"p": 0.95, "y": 1},
                "X2": {"p": 0.09, "y": 0},
                "12": {"p": 0.96, "y": 1},
            },
            "predicted_btts_yes": probability,
            "actual_btts_yes": actual,
            "total_goal_markets": {
                "5.5": {
                    "over_probability": 1.0 - probability,
                    "under_probability": probability,
                    "actual_over": 1 - actual,
                    "actual_under": actual,
                }
            },
            "team_goal_markets": {},
            "winning_margin_markets": {},
        }

    def test_reports_high_confidence_bins_by_competition(self):
        predictions = (
            [self._prediction("Liga A", "A") for _ in range(35)]
            + [self._prediction("Liga B", "B", probability=0.94) for _ in range(35)]
        )
        report = build_competition_market_audit(predictions)
        self.assertEqual(report["matches_evaluated"], 70)
        market = report["markets"]["Under total 5.5"]
        self.assertEqual(market["overall"]["matches"], 70)
        self.assertEqual(len(market["by_competition"]), 2)
        first = market["by_competition"][0]
        self.assertEqual(first["competition"], "Liga A")
        self.assertEqual(first["confidence_bins"][0]["range"], "95-100%")
        self.assertEqual(first["confidence_bins"][0]["matches"], 35)
        self.assertTrue(first["confidence_bins"][0]["sample_reliable"])
        self.assertAlmostEqual(first["confidence_bins"][0]["observed_frequency"], 1.0)

    def test_marks_small_bins_as_exploratory(self):
        predictions = [self._prediction("Liga A", "A") for _ in range(12)]
        report = build_competition_market_audit(predictions, minimum_reliable_n=30)
        bucket = report["markets"]["Under total 5.5"]["by_competition"][0]["confidence_bins"][0]
        self.assertFalse(bucket["sample_reliable"])
        self.assertEqual(bucket["matches"], 12)

    def test_ignores_invalid_probability_rows(self):
        prediction = self._prediction("Liga A", "A", probability=1.2)
        report = build_competition_market_audit([prediction])
        self.assertNotIn("BTTS Sí", report["markets"])


if __name__ == "__main__":
    unittest.main()
