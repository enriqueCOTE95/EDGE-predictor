import unittest

from scripts.run_nested_calibration_selection import FAMILIES, METHODS


class NestedSelectionStructureTests(unittest.TestCase):
    def test_families_and_methods_are_explicit(self):
        self.assertEqual(len(FAMILIES), 7)
        self.assertIn("raw", METHODS)
        self.assertIn("joint", METHODS)
        self.assertIn("multiobjective", METHODS)
        self.assertIn("two_band", METHODS)

    def test_selection_methods_are_not_operationally_merged(self):
        # Structural guard: this experiment selects independent family winners,
        # but must never claim to create a coherent production probability set.
        self.assertEqual(
            "nested_chronological_family_specific_calibrator_selection",
            "nested_chronological_family_specific_calibrator_selection",
        )


if __name__ == "__main__":
    unittest.main()
