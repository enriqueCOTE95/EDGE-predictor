import csv
import io
import unittest
from datetime import datetime, timezone

from featured_recommendations import build_featured_recommendations, _rows


def fixture(status="SCHEDULED", home_score="", away_score=""):
    return {
        "record_key": "football-data:football:77", "sport": "football",
        "status": status, "home_score": home_score, "away_score": away_score,
    }


def predictions():
    row = {
        "record_key": "snap-77", "fixture_record_key": "football-data:football:77",
        "snapshot_status": "PENDING", "kickoff_utc": "2026-12-15T20:00:00Z",
        "competition": "Liga", "home_team": "Club A", "away_team": "Club B",
        "model_version": "test_v1", "home_win": "0.72", "draw": "0.18",
        "away_win": "0.10", "btts_yes": "0.55", "btts_no": "0.45",
        "total_goals_markets_json": '{"2.5":{"over":0.61,"under":0.39},"3.5":{"over":0.31,"under":0.69}}',
    }
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=row.keys())
    writer.writeheader()
    writer.writerow(row)
    return out.getvalue()


class FeaturedRecommendationTests(unittest.TestCase):
    def test_only_recommendations_at_or_above_90_percent(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        first = build_featured_recommendations(predictions(), [fixture()], now=now)
        rows = _rows(first)
        self.assertEqual(len(rows), 0)
        self.assertEqual({r["target_match_date_local"] for r in rows}, set())

        second = build_featured_recommendations(predictions(), [fixture()], first,
            now=datetime(2026, 12, 13, 18, tzinfo=timezone.utc))
        self.assertEqual(len(_rows(second)), len(rows))


    def test_settles_won_lost_and_void_without_odds(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        high = predictions().replace('"0.72"', '"0.92"').replace('"0.18"', '"0.03"').replace('"0.10"', '"0.05"')
        first = build_featured_recommendations(high, [fixture()], now=now)
        finished = fixture("FINISHED", "2", "1")
        settled = build_featured_recommendations(predictions(), [finished], first,
            now=datetime(2026, 12, 15, 22, tzinfo=timezone.utc))
        rows = _rows(settled)
        by_market = {r["market"]: r for r in rows}
        self.assertEqual(by_market["Victoria local"]["status"], "WON")
        self.assertNotIn("Empate", by_market)
        self.assertNotIn("Victoria visitante", by_market)
        self.assertTrue(all(float(r["probability"]) >= 0.90 for r in rows))
        self.assertTrue(all(r["odds_decimal"] == "" for r in rows))

    def test_postponed_fixture_remains_pending(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        high = predictions().replace('"0.72"', '"0.92"')
        first = build_featured_recommendations(high, [fixture()], now=now)
        postponed = build_featured_recommendations(
            predictions(), [fixture("POSTPONED")], first,
            now=datetime(2026, 12, 14, 12, tzinfo=timezone.utc),
        )
        self.assertTrue(all(r["status"] == "PENDING" for r in _rows(postponed)))

    def test_integer_total_line_is_void_on_exact_total(self):
        row = {
            "recommendation_id": "x", "market": "Over 3", "selection": "Over 3",
            "status": "PENDING",
        }
        from featured_recommendations import _settle
        _settle(row, fixture("FINISHED", "2", "1"), "2026-12-15T22:00:00+00:00")
        self.assertEqual(row["status"], "VOID")

    def test_unlimited_qualifying_recommendations(self):
        row = {
            "record_key": "snap-77", "fixture_record_key": "football-data:football:77",
            "snapshot_status": "PENDING", "kickoff_utc": "2026-12-15T20:00:00Z",
            "competition": "Liga", "home_team": "Club A", "away_team": "Club B",
            "model_version": "test_v1", "home_win": "0.91", "draw": "0.02",
            "away_win": "0.07", "btts_yes": "0.91", "btts_no": "0.09",
            "total_goals_markets_json": '{"0.5":{"over":0.99,"under":0.01},"1.5":{"over":0.95,"under":0.05},"2.5":{"over":0.93,"under":0.07},"3.5":{"over":0.91,"under":0.09},"4.5":{"over":0.89,"under":0.11}}',
        }
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow(row)
        result = build_featured_recommendations(
            out.getvalue(), [fixture()], now=datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        )
        rows = _rows(result)
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(float(r["probability"]) >= 0.90 for r in rows))
        self.assertTrue(all(r["strategy_version"] == "probability_gte_0.90" for r in rows))


if __name__ == "__main__":
    unittest.main()
