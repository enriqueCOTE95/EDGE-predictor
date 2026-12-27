import unittest
import json
from datetime import datetime, timezone

from prediction_ledger import build_prediction_ledger, _csv_rows, _csv_text


def history_csv():
    rows = ["ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,ID equipo visitante,Visitante,Estado,Goles local,Goles visitante"]
    # Cinco partidos previos de local A como local.
    for i in range(5):
        rows.append(
            f"H{i},2026-11-{10+i:02d}T18:00:00Z,Liga,LG,10,Club A,{30+i},Rival {i},FINISHED,2,1"
        )
    # Cinco partidos previos de visitante B como visitante.
    for i in range(5):
        rows.append(
            f"A{i},2026-11-{10+i:02d}T20:00:00Z,Liga,LG,{40+i},Rival B{i},20,Club B,FINISHED,1,1"
        )
    return "\n".join(rows) + "\n"


def fixture(status="SCHEDULED", kickoff="2026-12-12T18:00:00Z"):
    return {
        "record_key": "football-data:football:999",
        "source": "football-data",
        "source_match_id": "999",
        "sport": "football",
        "competition_id": "LG",
        "competition": "Liga",
        "kickoff_utc": kickoff,
        "home_team_id": "10",
        "home_team": "Club A",
        "away_team_id": "20",
        "away_team": "Club B",
        "status": status,
        "home_score": "",
        "away_score": "",
    }


class PredictionLedgerTests(unittest.TestCase):
    def test_creates_pre_match_snapshot_and_preserves_it(self):
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        first = build_prediction_ledger(
            [fixture()], history_csv(), now=now
        )
        rows = _csv_rows(first)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["snapshot_status"], "PENDING")
        self.assertEqual(rows[0]["generated_at_utc"], now.isoformat())
        self.assertEqual(rows[0]["data_cutoff_utc"], "2026-12-12T18:00:00+00:00")
        self.assertEqual(len(json.loads(rows[0]["total_goals_markets_json"])), 15)
        self.assertEqual(len(json.loads(rows[0]["team_goals_markets_json"])), 2)
        self.assertEqual(len(json.loads(rows[0]["win_margin_markets_json"])), 3)
        self.assertEqual(len(json.loads(rows[0]["exact_scorelines_json"])), 49)

        later = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
        second = build_prediction_ledger(
            [fixture()], history_csv(), first, now=later
        )
        self.assertEqual(_csv_rows(second)[0]["generated_at_utc"], now.isoformat())

    def test_never_creates_snapshot_after_kickoff(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        result = build_prediction_ledger(
            [fixture(status="FINISHED", kickoff="2026-12-12T18:00:00Z")],
            history_csv(), now=now
        )
        self.assertEqual(_csv_rows(result), [])

    def test_evaluates_legacy_snapshot_with_empty_optional_fields(self):
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        pending = build_prediction_ledger([fixture()], history_csv(), now=now)
        legacy_rows = _csv_rows(pending)
        optional_fields = (
            "double_chance_1x", "double_chance_x2", "double_chance_12",
            "dnb_home_win", "dnb_draw_refund", "dnb_away_loss",
            "dnb_home_win_if_decisive", "dnb_away_win_if_decisive",
            "team_goals_markets_json", "win_margin_markets_json",
            "exact_scorelines_json",
        )
        for field in optional_fields:
            legacy_rows[0][field] = ""
        legacy_csv = _csv_text(legacy_rows)

        finished = fixture(status="FINISHED")
        finished["home_score"], finished["away_score"] = "2", "1"
        evaluated = build_prediction_ledger(
            [finished], history_csv(), legacy_csv,
            now=datetime(2026, 12, 13, 12, tzinfo=timezone.utc),
        )
        row = _csv_rows(evaluated)[0]
        self.assertEqual(row["snapshot_status"], "EVALUATED")
        result = json.loads(row["evaluation_json"])
        self.assertTrue(result["1X2"]["hit"])
        self.assertIn("double_chance", result)
        self.assertFalse(result["exact_scoreline_hit"])
        self.assertIsInstance(result["top5_scoreline_hit"], bool)

    def test_dnb_draw_is_refund_for_both_sides(self):
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        pending = build_prediction_ledger([fixture()], history_csv(), now=now)
        drawn = fixture(status="FINISHED")
        drawn["home_score"], drawn["away_score"] = "1", "1"
        evaluated = build_prediction_ledger(
            [drawn], history_csv(), pending,
            now=datetime(2026, 12, 13, 12, tzinfo=timezone.utc),
        )
        row = _csv_rows(evaluated)[0]
        self.assertEqual(row["snapshot_status"], "EVALUATED")
        result = json.loads(row["evaluation_json"])
        self.assertEqual(result["DNB"]["home"]["outcome"], "refund")
        self.assertEqual(result["DNB"]["away"]["outcome"], "refund")

    def test_evaluates_finished_match_and_marks_void_fixtures(self):
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        pending = build_prediction_ledger([fixture()], history_csv(), now=now)
        finished = fixture(status="FINISHED")
        finished["home_score"], finished["away_score"] = "2", "1"
        evaluated = build_prediction_ledger(
            [finished], history_csv(), pending,
            now=datetime(2026, 12, 13, 12, tzinfo=timezone.utc),
        )
        row = _csv_rows(evaluated)[0]
        self.assertEqual(row["snapshot_status"], "EVALUATED")
        result = json.loads(row["evaluation_json"])
        self.assertIn("1X2", result)
        self.assertIn("double_chance", result)
        self.assertEqual(set(result["double_chance"]), {"1X", "X2", "12"})
        for market in result["double_chance"].values():
            self.assertIsInstance(market["hit"], bool)
        self.assertIn("DNB", result)
        self.assertIn(result["DNB"]["home"]["outcome"], {"win", "refund", "loss"})
        self.assertIn(result["DNB"]["away"]["outcome"], {"win", "refund", "loss"})
        self.assertAlmostEqual(
            sum(result["DNB"]["home"]["probabilities"].values()), 1.0, places=5
        )
        self.assertIn("totals", result)
        self.assertIn("team_totals", result)
        self.assertIn("winning_margin", result)
        self.assertIsInstance(result["exact_scoreline_hit"], bool)
        self.assertIn(result["BTTS"]["predicted_side"], {"yes", "no"})
        self.assertIsInstance(result["BTTS"]["yes_hit"], bool)
        self.assertIn(result["1X2"]["prediction"], {"home_win", "draw", "away_win"})
        self.assertIsInstance(result["1X2"]["hit"], bool)
        self.assertIsInstance(result["top5_scoreline_hit"], bool)
        self.assertTrue(result["totals"])
        self.assertEqual(result["totals"]["3.0"]["actual_outcome"], "push")
        for market_result in result["totals"].values():
            self.assertIn(market_result["predicted_outcome"], {"over", "under", "push"})
            self.assertIsInstance(market_result["hit"], bool)
            self.assertIn(market_result["actual_outcome"], {"over", "under", "push"})

        pending = build_prediction_ledger([fixture()], history_csv(), now=now)
        postponed = fixture(status="POSTPONED")
        voided = build_prediction_ledger(
            [postponed], history_csv(), pending,
            now=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
        )
        self.assertEqual(_csv_rows(voided)[0]["snapshot_status"], "VOID")



    def test_new_snapshot_is_created_only_when_pre_match_history_changes(self):
        first_time = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        original = build_prediction_ledger([fixture()], history_csv(), now=first_time)
        original_rows = _csv_rows(original)
        self.assertEqual(len(original_rows), 1)
        original_lambda = original_rows[0]["home_lambda"]

        unchanged = build_prediction_ledger(
            [fixture()], history_csv(), original,
            now=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
        )
        self.assertEqual(len(_csv_rows(unchanged)), 1)

        updated_history = history_csv() + (
            "H5,2026-11-15T18:00:00Z,Liga,LG,10,Club A,35,Rival 5,FINISHED,4,1\n"
        )
        refreshed = build_prediction_ledger(
            [fixture()], updated_history, unchanged,
            now=datetime(2026, 12, 11, 12, tzinfo=timezone.utc),
        )
        rows = _csv_rows(refreshed)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["home_lambda"], original_lambda)
        self.assertTrue(rows[1]["record_key"].endswith("|v2"))
        self.assertNotEqual(rows[1]["history_fingerprint"], rows[0]["history_fingerprint"])
        self.assertEqual(rows[0]["snapshot_status"], "VOID")
        self.assertEqual(
            json.loads(rows[0]["evaluation_json"])["reason"],
            "superseded_by_updated_pre_match_data",
        )
        self.assertEqual(rows[1]["snapshot_status"], "PENDING")

if __name__ == "__main__":
    unittest.main()
