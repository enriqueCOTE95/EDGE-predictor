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
    def test_top_ten_per_target_day_and_idempotent_daily_capture(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        first = build_featured_recommendations(predictions(), [fixture()], now=now)
        rows = _rows(first)
        self.assertEqual(len(rows), 9)
        self.assertEqual({r["target_match_date_local"] for r in rows}, {"2026-12-15"})
        self.assertTrue(all(r["status"] == "PENDING" for r in rows))
        self.assertTrue(all(r["odds_decimal"] == "" for r in rows))
        second = build_featured_recommendations(predictions(), [fixture()], first,
            now=datetime(2026, 12, 13, 18, tzinfo=timezone.utc))
        self.assertEqual(len(_rows(second)), len(rows))
        self.assertEqual(_rows(second)[0]["captured_at_utc"], rows[0]["captured_at_utc"])

    def test_settles_won_lost_and_void_without_odds(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        first = build_featured_recommendations(predictions(), [fixture()], now=now)
        finished = fixture("FINISHED", "2", "1")
        settled = build_featured_recommendations(predictions(), [finished], first,
            now=datetime(2026, 12, 15, 22, tzinfo=timezone.utc))
        rows = _rows(settled)
        by_market = {r["market"]: r for r in rows}
        self.assertEqual(by_market["Victoria local"]["status"], "WON")
        self.assertEqual(by_market["Empate"]["status"], "LOST")
        self.assertEqual(by_market["Victoria visitante"]["status"], "LOST")
        self.assertTrue(all(r["odds_decimal"] == "" for r in rows))

    def test_postponed_fixture_remains_pending(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        first = build_featured_recommendations(predictions(), [fixture()], now=now)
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


if __name__ == "__main__":
    unittest.main()
