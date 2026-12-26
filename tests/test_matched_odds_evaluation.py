import unittest

from matched_odds_evaluation import (
    build_matched_1x2_dataset,
    evaluate_matched_1x2_dataset,
)


class MatchedOddsEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.ledger = [{
            "record_key": "ledger-1",
            "kickoff_utc": "2026-04-01T12:00:00Z",
            "generated_at_utc": "2026-04-01T10:00:00Z",
            "model_version": "poisson_baseline_v1",
            "snapshot_status": "EVALUATED",
            "actual_home_score": "2",
            "actual_away_score": "1",
            "home_win": "0.60",
            "draw": "0.25",
            "away_win": "0.15",
        }]
        self.snapshots = [{
            "fixture_id": "odds-fixture-1",
            "cutoff_utc": "2026-04-01T09:59:00Z",
            "status": "ok",
            "eligible_bookmaker_count": 3,
            "market_analysis": {
                "bookmaker_count": 3,
                "consensus_median_no_vig": {
                    "home": 0.55, "draw": 0.27, "away": 0.18,
                },
            },
        }]
        self.mapping = {"odds-fixture-1": "ledger-1"}

    def test_builds_only_exact_explicit_pre_match_pair(self):
        result = build_matched_1x2_dataset(self.ledger, self.snapshots, self.mapping)
        self.assertEqual(result["matched_count"], 1)
        row = result["matched_rows"][0]
        self.assertEqual(row["actual"], "home")
        self.assertEqual(row["market_bookmaker_count"], 3)

    def test_rejects_market_snapshot_after_edge_forecast(self):
        snapshots = [dict(self.snapshots[0], cutoff_utc="2026-04-01T11:00:00Z")]
        result = build_matched_1x2_dataset(self.ledger, snapshots, self.mapping)
        self.assertEqual(result["matched_count"], 0)
        self.assertIn("later than EDGE forecast", result["excluded"][0]["reason"])

    def test_rejects_snapshot_at_or_after_kickoff(self):
        snapshots = [dict(self.snapshots[0], cutoff_utc="2026-04-01T12:00:00Z")]
        result = build_matched_1x2_dataset(self.ledger, snapshots, self.mapping)
        self.assertEqual(result["matched_count"], 0)

    def test_rejects_forecast_at_or_after_kickoff(self):
        ledger = [dict(self.ledger[0], generated_at_utc="2026-04-01T12:00:00Z")]
        result = build_matched_1x2_dataset(ledger, self.snapshots, self.mapping)
        self.assertEqual(result["matched_count"], 0)

    def test_rejects_incomplete_or_non_normalized_probabilities(self):
        snapshots = [{
            **self.snapshots[0],
            "market_analysis": {"consensus_median_no_vig": {"home": 0.5, "draw": 0.2, "away": 0.2}},
        }]
        result = build_matched_1x2_dataset(self.ledger, snapshots, self.mapping)
        self.assertEqual(result["matched_count"], 0)

    def test_requires_explicit_fixture_mapping(self):
        result = build_matched_1x2_dataset(self.ledger, self.snapshots, {})
        self.assertEqual(result["matched_count"], 0)
        self.assertEqual(result["excluded"][0]["reason"], "fixture_not_explicitly_mapped")

    def test_paired_metrics_use_same_sample(self):
        matched = build_matched_1x2_dataset(self.ledger, self.snapshots, self.mapping)["matched_rows"]
        report = evaluate_matched_1x2_dataset(matched)
        self.assertEqual(report["sample_size"], 1)
        self.assertEqual(report["edge"]["sample_size"], report["market"]["sample_size"])
        self.assertLess(report["edge"]["log_loss"], report["market"]["log_loss"])
        self.assertEqual(report["difference_edge_minus_market"]["accuracy"], 0.0)


    def test_uses_actual_kickoff_for_delayed_fixture_closing_snapshot(self):
        ledger = [dict(self.ledger[0],
                       generated_at_utc="2026-04-01T12:01:00Z",
                       kickoff_utc="2026-04-01T12:00:00Z")]
        snapshots = [dict(
            self.snapshots[0],
            cutoff_utc="2026-04-01T12:29:59Z",
            benchmark_kickoff_utc="2026-04-01T12:30:00Z",
        )]
        result = build_matched_1x2_dataset(
            ledger, snapshots, self.mapping,
            require_market_at_or_before_prediction=False,
        )
        self.assertEqual(result["matched_count"], 1)
        self.assertEqual(
            result["matched_rows"][0]["benchmark_kickoff_utc"],
            "2026-04-01T12:30:00+00:00",
        )

    def test_rejects_market_snapshot_at_actual_kickoff(self):
        snapshots = [dict(
            self.snapshots[0],
            cutoff_utc="2026-04-01T12:30:00Z",
            benchmark_kickoff_utc="2026-04-01T12:30:00Z",
        )]
        result = build_matched_1x2_dataset(
            self.ledger, snapshots, self.mapping,
            require_market_at_or_before_prediction=False,
        )
        self.assertEqual(result["matched_count"], 0)
        self.assertIn("actual kickoff", result["excluded"][0]["reason"])


    def test_paired_bootstrap_is_deterministic_and_reports_match_level_intervals(self):
        base = build_matched_1x2_dataset(self.ledger, self.snapshots, self.mapping)["matched_rows"][0]
        rows = []
        for i, actual in enumerate(["home", "draw", "away", "home", "away", "draw"]):
            row = dict(base)
            row["fixture_id"] = f"fixture-{i}"
            row["actual"] = actual
            rows.append(row)
        first = evaluate_matched_1x2_dataset(rows, bootstrap_replicates=500)
        second = evaluate_matched_1x2_dataset(rows, bootstrap_replicates=500)
        self.assertEqual(first["paired_bootstrap_95_ci"], second["paired_bootstrap_95_ci"])
        ci = first["paired_bootstrap_95_ci"]
        self.assertEqual(ci["status"], "exploratory")
        self.assertEqual(ci["resampling_unit"], "match")
        self.assertIn("log_loss", ci["edge_minus_market"])
        self.assertLessEqual(ci["edge_minus_market"]["log_loss"]["lower"],
                             ci["edge_minus_market"]["log_loss"]["upper"])

    def test_single_match_bootstrap_is_marked_insufficient(self):
        matched = build_matched_1x2_dataset(self.ledger, self.snapshots, self.mapping)["matched_rows"]
        report = evaluate_matched_1x2_dataset(matched)
        self.assertEqual(report["paired_bootstrap_95_ci"]["status"], "insufficient_sample")

    def test_bootstrap_requires_at_least_one_hundred_replicates(self):
        matched = build_matched_1x2_dataset(self.ledger, self.snapshots, self.mapping)["matched_rows"]
        with self.assertRaises(ValueError):
            evaluate_matched_1x2_dataset(matched, bootstrap_replicates=99)

    def test_brier_is_multiclass_sum_and_calibration_is_per_class(self):
        matched = build_matched_1x2_dataset(self.ledger, self.snapshots, self.mapping)["matched_rows"]
        report = evaluate_matched_1x2_dataset(matched, calibration_bins=5)
        self.assertAlmostEqual(report["edge"]["brier_score"], 0.245)
        self.assertIn("home", report["calibration"]["edge"])


if __name__ == "__main__":
    unittest.main()
