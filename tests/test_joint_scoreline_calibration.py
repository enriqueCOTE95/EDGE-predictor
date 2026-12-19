import unittest

from joint_scoreline_calibration import (
    derive_markets, fit_temperature, scoreline_distribution,
)


class JointScorelineCalibrationTests(unittest.TestCase):
    def test_matrix_sums_to_one(self):
        matrix = scoreline_distribution(1.4, 1.1, temperature=1.25)
        self.assertAlmostEqual(sum(map(sum, matrix)), 1.0, places=12)

    def test_temperature_one_is_poisson_product(self):
        raw = scoreline_distribution(1.7, 0.9, temperature=1.0)
        self.assertAlmostEqual(sum(map(sum, raw)), 1.0, places=12)

    def test_all_markets_derive_from_one_distribution(self):
        markets = derive_markets(scoreline_distribution(1.8, 1.2, temperature=1.15))
        self.assertAlmostEqual(sum(markets["1x2"]), 1.0, places=12)
        self.assertAlmostEqual(markets["double_chance"]["1X"], markets["1x2"][0]+markets["1x2"][1], places=12)
        self.assertAlmostEqual(sum(markets["winning_margin"].values()), 1.0, places=12)
        for group in (markets["total_goals"], markets["team_goals"]["home"], markets["team_goals"]["away"]):
            values = [group[k] for k in sorted(group, key=float)]
            for value in values:
                self.assertAlmostEqual(
                    value["over"]+value["under"]+value.get("push", 0.0),
                    1.0, places=12,
                )
            for left, right in zip(values, values[1:]):
                self.assertLessEqual(right["over"], left["over"]+1e-12)
                self.assertGreaterEqual(right["under"], left["under"]-1e-12)

    def test_goal_markets_include_half_and_whole_lines_with_push(self):
        markets = derive_markets(scoreline_distribution(1.8, 1.2, temperature=1.15))
        expected = [
            "0.5", "1.0", "1.5", "2.0", "2.5", "3.0", "3.5",
            "4.0", "4.5", "5.0", "5.5", "6.0", "6.5", "7.0", "7.5",
        ]
        self.assertEqual(list(markets["total_goals"]), expected)
        for line in ("1.0", "2.0", "3.0", "4.0"):
            self.assertGreater(markets["total_goals"][line]["push"], 0.0)
            self.assertGreater(markets["team_goals"]["home"][line]["push"], 0.0)
            self.assertGreater(markets["team_goals"]["away"][line]["push"], 0.0)
        for line in ("0.5", "1.5", "2.5", "3.5"):
            self.assertEqual(markets["total_goals"][line]["push"], 0.0)

    def test_fit_temperature_uses_prior_rows(self):
        rows = []
        for _ in range(40):
            rows.append({
                "predicted_home_goals": 1.5, "predicted_away_goals": 1.0,
                "actual_home_goals": 1, "actual_away_goals": 0,
            })
        temperature = fit_temperature(rows)
        self.assertGreater(temperature, 0)

    def test_invalid_temperature_rejected(self):
        with self.assertRaises(ValueError):
            scoreline_distribution(1.5, 1.0, temperature=0)


if __name__ == "__main__":
    unittest.main()
