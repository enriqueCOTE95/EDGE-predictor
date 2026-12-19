import csv
import io
import json
import unittest
from datetime import datetime, timezone

from all_market_ledger import build_all_market_ledger, _read


def snapshot():
    row = {
        "record_key": "snap-1",
        "snapshot_status": "PENDING",
        "fixture_record_key": "fd:1",
        "source": "football-data",
        "source_match_id": "1",
        "competition": "Liga",
        "kickoff_utc": "2026-12-20T18:00:00Z",
        "home_team": "Local",
        "away_team": "Visita",
        "generated_at_utc": "2026-12-19T10:00:00+00:00",
        "model_version": "test_v1",
        "home_win": "0.60", "draw": "0.25", "away_win": "0.15",
        "double_chance_1x": "0.85", "double_chance_x2": "0.40",
        "double_chance_12": "0.75",
        "dnb_home_win_if_decisive": "0.80",
        "dnb_away_win_if_decisive": "0.20",
        "btts_yes": "0.55", "btts_no": "0.45",
        "total_goals_markets_json": json.dumps({
            "0.5": {"over": 0.95, "under": 0.05},
            "1.5": {"over": 0.75, "under": 0.25, "push": 0.0},
            "2.0": {"over": 0.40, "under": 0.30, "push": 0.30},
        }),
        "team_goals_markets_json": json.dumps({
            "home": {"0.5": {"over": 0.80, "under": 0.20}},
            "away": {"0.5": {"over": 0.65, "under": 0.35}},
        }),
        "win_margin_markets_json": json.dumps({
            "home": {"1": 0.20, "2": 0.10, "3": 0.05, "4+": 0.05},
            "draw": 0.25,
            "away": {"1": 0.15, "2": 0.08, "3": 0.05, "4+": 0.07},
        }),
        "exact_scorelines_json": json.dumps([
            {"home": 1, "away": 0, "probability": 0.14},
            {"home": 1, "away": 1, "probability": 0.12},
        ]),
    }
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=row.keys())
    writer.writeheader()
    writer.writerow(row)
    return out.getvalue()


def fixture(status="SCHEDULED", home="", away=""):
    return {
        "record_key": "fd:1", "status": status,
        "home_score": home, "away_score": away,
    }


class AllMarketLedgerTests(unittest.TestCase):
    def test_captures_every_market_without_probability_threshold_and_is_idempotent(self):
        now = datetime(2026, 12, 19, 11, tzinfo=timezone.utc)
        first = build_all_market_ledger(snapshot(), [fixture()], now=now)
        rows = _read(first)
        self.assertEqual(len(rows), 3 + 3 + 2 + 2 + 4 + 4 + 12 + 2)
        self.assertIn("50–59.99%", {r["probability_band"] for r in rows})
        self.assertIn("0–49.99%", {r["probability_band"] for r in rows})
        self.assertIn("95–100%", {r["probability_band"] for r in rows})
        second = build_all_market_ledger(snapshot(), [fixture()], first, now=now)
        self.assertEqual(len(_read(second)), len(rows))

    def test_backfills_asian_lines_from_frozen_prediction_lambdas(self):
        rows = list(csv.DictReader(io.StringIO(snapshot())))
        rows[0]["home_lambda"] = "1.4"
        rows[0]["away_lambda"] = "1.1"
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
        result = build_all_market_ledger(
            out.getvalue(), [fixture()],
            now=datetime(2026, 12, 19, 11, tzinfo=timezone.utc),
        )
        records = _read(result)
        push = next(
            row for row in records
            if row["market_group"] == "Total de goles"
            and row["market"] == "Total goles 2.0"
            and row["selection"] == "Push 2.0"
        )
        self.assertGreater(float(push["probability"]), 0.0)
        self.assertEqual(push["status"], "PENDING")

    def test_settles_all_selections_and_voids_dnb_draw(self):
        now = datetime(2026, 12, 19, 11, tzinfo=timezone.utc)
        pending = build_all_market_ledger(snapshot(), [fixture()], now=now)
        final = build_all_market_ledger(
            snapshot(), [fixture("FINISHED", "1", "1")], pending,
            now=datetime(2026, 12, 20, 21, tzinfo=timezone.utc),
        )
        rows = _read(final)
        by_key = {(r["market_group"], r["market"], r["selection"]): r for r in rows}
        self.assertEqual(by_key[("1X2", "Resultado 1X2", "Empate")]["status"], "WON")
        self.assertEqual(by_key[("Doble oportunidad", "Doble oportunidad", "1X")]["status"], "WON")
        self.assertEqual(by_key[("Empate no acción", "DNB local", "Victoria local (empate = devolución)")]["status"], "VOID")
        self.assertEqual(by_key[("Ambos anotan", "Ambos anotan", "Sí")]["status"], "WON")
        self.assertEqual(by_key[("Marcador exacto", "Marcador exacto", "1-1")]["status"], "WON")
        self.assertEqual(by_key[("Total de goles", "Total goles 2.0", "Push 2.0")]["status"], "WON")
        self.assertEqual(by_key[("Total de goles", "Total goles 2.0", "Over 2.0")]["status"], "VOID")
        self.assertEqual(by_key[("Total de goles", "Total goles 2.0", "Under 2.0")]["status"], "VOID")
        self.assertTrue(all(r["status"] != "PENDING" for r in rows))
        settled_at = by_key[("1X2", "Resultado 1X2", "Empate")]["settled_at_utc"]
        repeated = build_all_market_ledger(
            snapshot(), [fixture("FINISHED", "1", "1")], final,
            now=datetime(2026, 12, 21, 21, tzinfo=timezone.utc),
        )
        repeated_by_key = {
            (r["market_group"], r["market"], r["selection"]): r for r in _read(repeated)
        }
        self.assertEqual(
            repeated_by_key[("1X2", "Resultado 1X2", "Empate")]["settled_at_utc"],
            settled_at,
        )


    def test_void_snapshot_stays_void_even_if_fixture_later_finishes(self):
        void_snapshot = snapshot().replace("PENDING", "VOID", 1)
        result = build_all_market_ledger(
            void_snapshot, [fixture("FINISHED", "3", "1")],
            now=datetime(2026, 12, 21, 21, tzinfo=timezone.utc),
        )
        self.assertTrue(all(r["status"] == "VOID" for r in _read(result)))

    def test_postponed_fixture_marks_records_void(self):
        result = build_all_market_ledger(
            snapshot(), [fixture("POSTPONED")],
            now=datetime(2026, 12, 19, 11, tzinfo=timezone.utc),
        )
        self.assertTrue(all(r["status"] == "VOID" for r in _read(result)))


if __name__ == "__main__":
    unittest.main()
