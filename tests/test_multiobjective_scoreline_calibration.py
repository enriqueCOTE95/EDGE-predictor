import unittest

from joint_scoreline_calibration import scoreline_distribution
from multiobjective_scoreline_calibration import (
    _family_losses, fit_multiobjective_temperature,
)


class MultiobjectiveCalibrationTests(unittest.TestCase):
    def test_family_losses_are_finite(self):
        matrix = scoreline_distribution(1.45, 1.10, temperature=1.2)
        import numpy as np
        values = _family_losses(np.asarray([matrix]), np.asarray([2]), np.asarray([1]))
        self.assertEqual(set(values), {
            "1x2", "double_chance", "dnb", "total_goals",
            "team_goals", "btts", "winning_margin",
        })
        self.assertTrue(all(np.isfinite(v) and v > 0 for v in values.values()))

    def test_fit_returns_candidate_and_seven_families(self):
        rows = [
            {"predicted_home_goals": 1.5, "predicted_away_goals": 1.0,
             "actual_home_goals": 2, "actual_away_goals": 0},
            {"predicted_home_goals": 1.1, "predicted_away_goals": 1.3,
             "actual_home_goals": 1, "actual_away_goals": 2},
            {"predicted_home_goals": 1.8, "predicted_away_goals": 0.8,
             "actual_home_goals": 3, "actual_away_goals": 1},
        ]
        result = fit_multiobjective_temperature(rows, candidates=[0.9, 1.0, 1.1])
        self.assertIn(result["temperature"], [0.9, 1.0, 1.1])
        self.assertEqual(len(result["family_log_losses"]), 7)
        self.assertGreater(result["objective_log_loss"], 0)

    def test_rejects_empty_history(self):
        with self.assertRaises(ValueError):
            fit_multiobjective_temperature([])


if __name__ == "__main__":
    unittest.main()
