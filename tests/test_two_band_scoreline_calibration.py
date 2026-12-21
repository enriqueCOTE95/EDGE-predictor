import unittest
import numpy as np
from two_band_scoreline_calibration import fit_two_band_temperature, scoreline_distribution_two_band
from joint_scoreline_calibration import derive_markets

class TwoBandCalibrationTests(unittest.TestCase):
    def test_matrix_normalized(self):
        m = scoreline_distribution_two_band(1.5, 1.1, 1.2, 1.4)
        self.assertAlmostEqual(float(m.sum()), 1.0, places=12)
        self.assertTrue(np.all(m >= 0))

    def test_temperature_one_identity(self):
        from joint_scoreline_calibration import poisson_pmf
        expected = np.outer(poisson_pmf(1.5, 10), poisson_pmf(1.1, 10))
        actual = scoreline_distribution_two_band(1.5, 1.1, 1.0, 1.0)
        np.testing.assert_allclose(actual, expected / expected.sum(), atol=1e-12)

    def test_fit_and_seven_families(self):
        rows = [
            {"predicted_home_goals":1.5,"predicted_away_goals":1.0,"actual_home_goals":2,"actual_away_goals":0},
            {"predicted_home_goals":1.1,"predicted_away_goals":1.3,"actual_home_goals":1,"actual_away_goals":2},
            {"predicted_home_goals":1.8,"predicted_away_goals":0.8,"actual_home_goals":3,"actual_away_goals":1}]
        r = fit_two_band_temperature(rows, candidates=[0.9,1.0,1.1])
        self.assertIn(r["temperature_low"], [0.9,1.0,1.1])
        self.assertIn(r["temperature_high"], [0.9,1.0,1.1])
        self.assertEqual(len(r["family_log_losses"]), 7)
        self.assertTrue(all(np.isfinite(v) for v in r["family_log_losses"].values()))

    def test_goal_market_probabilities_include_push_on_integer_lines(self):
        matrix = scoreline_distribution_two_band(1.5, 1.1, 1.2, 1.4)
        markets = derive_markets(matrix)
        families = [markets["total_goals"], markets["team_goals"]["home"], markets["team_goals"]["away"]]
        for family in families:
            for line, probabilities in family.items():
                self.assertAlmostEqual(probabilities["over"] + probabilities["under"] + probabilities["push"], 1.0, places=10, msg=f"Identidad incorrecta en línea {line}")
                if not float(line).is_integer():
                    self.assertAlmostEqual(probabilities["push"], 0.0, places=12)
    def test_empty_history(self):
        with self.assertRaises(ValueError):
            fit_two_band_temperature([])

if __name__ == "__main__":
    unittest.main()
