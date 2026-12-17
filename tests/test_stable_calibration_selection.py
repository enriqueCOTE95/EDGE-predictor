import unittest

from scripts.run_stable_calibration_selection import (
    FAMILIES, METHODS, WINDOWS, PENALTIES, SWITCH_THRESHOLDS,
)


class StableCalibrationSelectionTests(unittest.TestCase):
    def test_experiment_grid_is_explicit(self):
        self.assertEqual(WINDOWS, (150, 300, 500))
        self.assertEqual(PENALTIES, (0.0, 0.25, 0.5))
        self.assertEqual(SWITCH_THRESHOLDS, (0.0, 0.001, 0.002, 0.005))

    def test_selection_keeps_families_separate(self):
        self.assertEqual(len(FAMILIES), 7)
        self.assertEqual(set(METHODS), {"raw", "joint", "multiobjective", "two_band"})


if __name__ == "__main__":
    unittest.main()
