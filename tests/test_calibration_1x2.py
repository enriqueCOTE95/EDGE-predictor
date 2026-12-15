import unittest

from calibration_1x2 import (
    apply_temperature, fit_temperature, prequential_temperature_calibration,
)


class JointCalibrationTests(unittest.TestCase):
    def test_temperature_preserves_simplex_and_order(self):
        raw = [0.70, 0.20, 0.10]
        calibrated = apply_temperature(raw, 1.4)
        self.assertAlmostEqual(sum(calibrated), 1.0, places=12)
        self.assertGreater(calibrated[0], calibrated[1])
        self.assertGreater(calibrated[1], calibrated[2])

    def test_temperature_one_is_identity(self):
        raw = [0.55, 0.25, 0.20]
        calibrated = apply_temperature(raw, 1.0)
        for actual, expected in zip(calibrated, raw):
            self.assertAlmostEqual(actual, expected)

    def test_invalid_temperature_rejected(self):
        with self.assertRaises(ValueError):
            apply_temperature([0.4, 0.3, 0.3], 0)

    def test_temperature_fit_reduces_overconfidence_on_synthetic_sample(self):
        rows = [([0.80, 0.15, 0.05], 1) for _ in range(80)]
        temperature = fit_temperature(rows)
        self.assertGreater(temperature, 1.0)

    def test_prequential_calibration_never_uses_current_block_outcome(self):
        rows = []
        for i in range(12):
            rows.append({
                "kickoff": i,
                "probabilities": [0.80, 0.15, 0.05],
                "actual_1x2": 1,
            })
        report = prequential_temperature_calibration(rows, min_history=4, block_size=2)
        self.assertEqual(report["excluded_warmup_predictions"], 4)
        self.assertEqual(report["calibrated_predictions"], 8)
        self.assertEqual(report["temperature_blocks"][0]["history_matches"], 4)
        self.assertAlmostEqual(report["probability_sum_max_abs_error"], 0.0, places=12)
        self.assertFalse(report["production_activated"])


if __name__ == "__main__":
    unittest.main()
