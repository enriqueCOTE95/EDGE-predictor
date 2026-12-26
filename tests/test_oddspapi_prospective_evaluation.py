import unittest
import json
import math

from scripts.run_oddspapi_prospective_evaluation import build_report


def capture(snapshot_id="snap-1", fixture_key="fixture-1", fixture_id="odds-1", checkpoint="T24"):
    kickoff = "2026-12-27T12:00:00Z" if checkpoint == "T24" else "2026-12-26T13:00:00Z"
    return {
        "snapshot_id": snapshot_id,
        "fixture_record_key": fixture_key,
        "odds_fixture_id": fixture_id,
        "kickoff_utc": kickoff,
        "checkpoint": checkpoint,
        "checkpoint_offset_minutes": "5.0",
        "captured_at_utc": "2026-12-26T12:00:00Z",
        "edge_generated_at_utc": "2026-12-26T12:00:00Z",
        "edge_market_delta_seconds": "0.0",
        "model_version": "poisson_baseline_v1",
        "edge_home": "0.5",
        "edge_draw": "0.25",
        "edge_away": "0.25",
        "market_home": "0.45",
        "market_draw": "0.30",
        "market_away": "0.25",
        "bookmaker_count": "3",
        "status": "CAPTURED",
    }


def evaluated_ledger(fixture_key="fixture-1", home_score="2", away_score="1"):
    return {
        "record_key": fixture_key + "|version-1",
        "fixture_record_key": fixture_key,
        "snapshot_status": "EVALUATED",
        "actual_home_score": home_score,
        "actual_away_score": away_score,
    }


class ProspectiveOddsPapiEvaluationTests(unittest.TestCase):
    def test_pending_match_is_not_scored(self):
        report = build_report([capture()], [])
        self.assertEqual(report["status"], "awaiting_results")
        self.assertEqual(report["checkpoints"]["T24"]["pending_results"], 1)
        self.assertIsNone(report["checkpoints"]["T24"]["metrics"])

    def test_evaluated_match_uses_frozen_edge_and_market_probabilities(self):
        report = build_report([capture()], [evaluated_ledger()])
        t24 = report["checkpoints"]["T24"]
        self.assertEqual(report["status"], "evaluated")
        self.assertEqual(t24["matched_count"], 1)
        self.assertEqual(t24["matched_rows"][0]["actual"], "home")
        self.assertEqual(t24["metrics"]["edge"]["sample_size"], 1)
        self.assertEqual(t24["metrics"]["market"]["sample_size"], 1)
        self.assertEqual(t24["metrics"]["paired_bootstrap_95_ci"]["status"], "insufficient_sample")

    def test_t24_and_t60_are_evaluated_separately(self):
        rows = [
            capture("snap-t24", "fixture-t24", "odds-t24", "T24"),
            capture("snap-t60", "fixture-t60", "odds-t60", "T60"),
        ]
        ledger = [
            evaluated_ledger("fixture-t24", "1", "0"),
            evaluated_ledger("fixture-t60", "0", "1"),
        ]
        report = build_report(rows, ledger)
        self.assertEqual(report["matched_total"], 2)
        self.assertEqual(report["checkpoints"]["T24"]["matched_count"], 1)
        self.assertEqual(report["checkpoints"]["T60"]["matched_count"], 1)

    def test_conflicting_final_scores_are_excluded(self):
        report = build_report(
            [capture()],
            [evaluated_ledger("fixture-1", "2", "1"), evaluated_ledger("fixture-1", "0", "0")],
        )
        t24 = report["checkpoints"]["T24"]
        self.assertEqual(t24["matched_count"], 0)
        self.assertEqual(t24["conflicting_results"], 1)
        self.assertEqual(t24["excluded"][0]["reason"], "conflicting_final_scores_in_prediction_ledger")

    def test_capture_outside_checkpoint_tolerance_is_excluded(self):
        row = capture()
        row["checkpoint_offset_minutes"] = "22"
        report = build_report([row], [evaluated_ledger()])
        t24 = report["checkpoints"]["T24"]
        self.assertEqual(t24["matched_count"], 0)
        self.assertEqual(t24["invalid_captures"], 1)


    def test_close_uses_latest_valid_snapshot_before_kickoff(self):
        older = capture("snap-close-older", "fixture-close", "odds-close", "CLOSE")
        older.update({
            "kickoff_utc": "2026-12-26T12:20:00Z",
            "captured_at_utc": "2026-12-26T11:55:00Z",
            "edge_generated_at_utc": "2026-12-26T11:55:00Z",
            "checkpoint_offset_minutes": "25.0",
        })
        latest = capture("snap-close-latest", "fixture-close", "odds-close", "CLOSE")
        latest.update({
            "kickoff_utc": "2026-12-26T12:20:00Z",
            "captured_at_utc": "2026-12-26T12:10:00Z",
            "edge_generated_at_utc": "2026-12-26T12:10:00Z",
            "checkpoint_offset_minutes": "10.0",
        })
        report = build_report([older, latest], [evaluated_ledger("fixture-close")])
        close = report["checkpoints"]["CLOSE"]
        self.assertEqual(close["matched_count"], 1)
        self.assertEqual(close["matched_rows"][0]["record_key"], "snap-close-latest")

    def test_close_snapshot_after_kickoff_is_excluded(self):
        row = capture("snap-close-late", "fixture-close", "odds-close", "CLOSE")
        row.update({
            "kickoff_utc": "2026-12-26T12:00:00Z",
            "captured_at_utc": "2026-12-26T12:01:00Z",
            "edge_generated_at_utc": "2026-12-26T12:01:00Z",
            "checkpoint_offset_minutes": "-1.0",
        })
        report = build_report([row], [evaluated_ledger("fixture-close")])
        close = report["checkpoints"]["CLOSE"]
        self.assertEqual(close["matched_count"], 0)
        self.assertEqual(close["invalid_captures"], 1)


    def test_favorite_agreement_and_market_favorite_accuracy_are_reported(self):
        row = capture()
        row.update({
            "market_home": "0.25",
            "market_draw": "0.25",
            "market_away": "0.50",
        })
        report = build_report([row], [evaluated_ledger("fixture-1", "0", "1")])
        favorite = report["checkpoints"]["T24"]["favorite_comparison"]
        self.assertEqual(favorite["sample_size"], 1)
        self.assertEqual(favorite["agreement_count"], 0)
        self.assertEqual(favorite["agreement_rate"], 0.0)
        self.assertEqual(favorite["edge_favorite_accuracy"], 0.0)
        self.assertEqual(favorite["market_favorite_accuracy"], 1.0)
        self.assertEqual(favorite["disagreements"][0]["edge_favorite"], "home")
        self.assertEqual(favorite["disagreements"][0]["market_favorite"], "away")


    def test_multimarket_evaluation_compares_probabilities_and_best_price(self):
        row = capture()
        row["markets_json"] = json.dumps([{
            "market_key": "btts",
            "market_id": "104",
            "kind": "btts",
            "status": "ok",
            "edge_probabilities": {"yes": 0.7, "no": 0.3},
            "market_probabilities": {"yes": 0.6, "no": 0.4},
            "bookmaker_count": 2,
            "bookmakers": [
                {"bookmaker": "book-a", "prices": {"yes": 1.8, "no": 2.0}},
                {"bookmaker": "book-b", "prices": {"yes": 1.75, "no": 2.05}},
            ],
        }])
        report = build_report([row], [evaluated_ledger("fixture-1", "2", "1")])
        market = report["checkpoints"]["T24"]["multi_market_comparison"]["btts"]
        self.assertEqual(market["sample_size"], 1)
        self.assertEqual(market["favorite_comparison"]["agreement_rate"], 1.0)
        self.assertAlmostEqual(market["edge"]["log_loss"], -math.log(0.7))
        self.assertAlmostEqual(
            market["edge_pick_best_price_diagnostic"]["mean_expected_value"],
            0.7 * 1.8 - 1.0,
        )
        self.assertAlmostEqual(
            market["edge_pick_best_price_diagnostic"]["hypothetical_flat_stake_roi"],
            0.8,
        )

    def test_draw_is_voided_for_dnb_market_comparison(self):
        row = capture()
        row["markets_json"] = json.dumps([{
            "market_key": "dnb",
            "market_id": "10214",
            "kind": "dnb",
            "status": "ok",
            "edge_probabilities": {"home": 0.6, "away": 0.4},
            "market_probabilities": {"home": 0.55, "away": 0.45},
            "bookmaker_count": 2,
            "bookmakers": [
                {"bookmaker": "book-a", "prices": {"home": 1.8, "away": 2.0}},
                {"bookmaker": "book-b", "prices": {"home": 1.85, "away": 1.95}},
            ],
        }])
        report = build_report([row], [evaluated_ledger("fixture-1", "1", "1")])
        self.assertNotIn("dnb", report["checkpoints"]["T24"]["multi_market_comparison"])


if __name__ == "__main__":
    unittest.main()
