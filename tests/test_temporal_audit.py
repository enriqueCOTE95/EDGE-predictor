import unittest
from temporal_audit import build_temporal_audit, _fit_bins, _apply


class TemporalAuditTests(unittest.TestCase):
    def _rows(self, n=200):
        rows=[]
        for i in range(n):
            rows.append({
                "kickoff": f"{2020+i//100}-01-{(i%28)+1:02d}T12:00:00+00:00",
                "competition": "Liga A" if i%2 else "Liga B",
                "probabilities": [0.55, 0.25, 0.20],
                "actual_1x2": 0 if i%3 else 1,
                "double_chance": {m: {"p": 0.8, "y": int(i%4 != 0)} for m in ("1X","X2","12")},
                "predicted_btts_yes": 0.6, "actual_btts_yes": int(i%2 == 0),
                "total_goal_markets": {"2.5": {"over_probability": 0.55, "actual_over": int(i%2 == 0)}},
                "team_goal_markets": {s: {"0.5": {"over_probability": 0.7, "actual_over": int(i%3 != 0)}} for s in ("home","away")},
                "winning_margin_markets": {"draw": {"p": 0.25, "y": int(i%3 == 0)}},
                "dnb": {s: {"actual": 1 if i%3 == 0 else 0, "probabilities": [0.6,0.25,0.15]} for s in ("home","away")},
            })
        return rows

    def test_split_is_chronological_and_test_is_separate(self):
        result = build_temporal_audit(self._rows())
        self.assertEqual(result["status"], "completed")
        total = result["matches"]
        self.assertGreaterEqual(result["train"]["matches"] / total, 0.55)
        self.assertLessEqual(result["train"]["matches"] / total, 0.65)
        self.assertGreaterEqual(result["validation"]["matches"] / total, 0.15)
        self.assertLessEqual(result["validation"]["matches"] / total, 0.25)
        self.assertGreaterEqual(result["test"]["matches"] / total, 0.15)
        self.assertLessEqual(result["test"]["matches"] / total, 0.25)
        self.assertLess(result["train"]["last"], result["validation"]["first"])
        self.assertLess(result["validation"]["last"], result["test"]["first"])
        self.assertIn("BTTS Sí", result["markets"])
        btts = result["markets"]["BTTS Sí"]
        self.assertEqual(btts["train_matches"], result["train"]["matches"])
        self.assertEqual(btts["validation_matches"], result["validation"]["matches"])
        self.assertEqual(btts["test_matches"], result["test"]["matches"])
        self.assertIsNotNone(btts["raw_test"]["log_loss"])
        self.assertIsNotNone(btts["frozen_calibrated_test"]["log_loss"])
        self.assertTrue(btts["raw_test_deciles"])
        self.assertTrue(btts["frozen_calibrated_test_deciles"])
        btts = result["markets"]["BTTS Sí"]
        self.assertEqual(btts["train_matches"], 120)
        self.assertEqual(btts["validation_matches"], 40)
        self.assertEqual(btts["test_matches"], 40)
        self.assertIsNotNone(btts["raw_test"]["log_loss"])
        self.assertIsNotNone(btts["frozen_calibrated_test"]["log_loss"])
        self.assertIsNotNone(btts["delta_brier"])

    def test_frozen_mapping_does_not_learn_from_test(self):
        train = [(0.8, 0)] * 40
        fitted = _fit_bins(train)
        test = [(0.8, 1)]
        before = _apply(test, fitted, 50)
        # Altering the test outcome cannot change the already-fitted mapping.
        changed_test = [(0.8, 0)]
        after = _apply(changed_test, fitted, 50)
        self.assertEqual(before[0][0], after[0][0])
        self.assertEqual(before[0][0], 0.8*50/90)

    def test_small_sample_is_not_overinterpreted(self):
        result = build_temporal_audit(self._rows(50))
        self.assertEqual(result["status"], "insufficient_sample")


if __name__ == "__main__":
    unittest.main()
