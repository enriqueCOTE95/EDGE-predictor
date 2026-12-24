import unittest

from historical_odds_benchmark import (
    analyze_historical_1x2_snapshot,
    analyze_historical_two_way_snapshot,
    build_historical_1x2_snapshots,
    build_historical_two_way_snapshots,
)


class HistoricalOddsBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        prices = {
            "book-a": {"101": 2.0, "102": 3.5, "103": 4.0},
            "book-b": {"101": 2.1, "102": 3.4, "103": 3.9},
            "book-clone": {"101": 2.0, "102": 3.5, "103": 4.0},
        }
        for book, outcomes in prices.items():
            for outcome, price in outcomes.items():
                self.rows.append({
                    "fixture_id": "fx-1", "market_id": "101",
                    "bookmaker_slug": book, "outcome_id": outcome,
                    "player_id": "0", "created_at_utc": "2026-04-01T11:59:00+00:00",
                    "decimal_price": price, "active": True,
                })
        self.rows.append({
            "fixture_id": "fx-1", "market_id": "101",
            "bookmaker_slug": "book-a", "outcome_id": "101",
            "player_id": "0", "created_at_utc": "2026-04-01T12:01:00+00:00",
            "decimal_price": 1.5, "active": True,
        })

    def build(self, rows=None, max_age=3600):
        return build_historical_1x2_snapshots(
            rows if rows is not None else self.rows,
            fixture_id="fx-1", market_id="101",
            cutoff_utc="2026-04-01T12:00:00Z",
            outcome_ids={"home": "101", "draw": "102", "away": "103"},
            max_age_seconds=max_age,
        )

    def test_uses_last_observation_not_after_cutoff(self):
        result = self.build()
        book_a = next(x for x in result["bookmakers"] if x["name"] == "book-a")
        self.assertEqual(book_a["home"], 2.0)
        self.assertEqual(book_a["ages_seconds"]["home"], 60)

    def test_stale_selection_excludes_entire_bookmaker(self):
        result = self.build(max_age=30)
        self.assertEqual(result["eligible_bookmaker_count"], 0)
        self.assertTrue(any("stale_home" in x["reasons"] for x in result["excluded"]))

    def test_inactive_latest_selection_is_not_replaced_by_older_active_price(self):
        rows = [dict(x) for x in self.rows]
        rows.append({
            "fixture_id": "fx-1", "market_id": "101",
            "bookmaker_slug": "book-b", "outcome_id": "102",
            "player_id": "0", "created_at_utc": "2026-04-01T11:59:30+00:00",
            "decimal_price": 3.3, "active": False,
        })
        result = self.build(rows)
        self.assertTrue(any(
            x["bookmaker"] == "book-b" and "inactive_draw" in x["reasons"]
            for x in result["excluded"]
        ))

    def test_identical_price_vectors_are_deduplicated(self):
        result = self.build()
        self.assertEqual(result["eligible_bookmaker_count"], 2)
        self.assertEqual(len(result["duplicate_price_vectors"]), 1)

    def test_analysis_reports_insufficient_data_without_fabricating_consensus(self):
        result = analyze_historical_1x2_snapshot(self.build(max_age=1))
        self.assertEqual(result["status"], "insufficient_data")

    def test_single_bookmaker_is_not_reported_as_market_consensus(self):
        snapshot = self.build(max_age=1200)
        snapshot["bookmakers"] = snapshot["bookmakers"][:1]
        result = analyze_historical_1x2_snapshot(snapshot)
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["eligible_bookmaker_count"], 1)
        self.assertEqual(result["minimum_bookmakers_required"], 2)

    def test_valid_snapshot_calculates_no_vig_consensus(self):
        result = analyze_historical_1x2_snapshot(self.build())
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["eligible_bookmaker_count"], 2)
        consensus = result["market_analysis"]["consensus_median_no_vig"]
        self.assertAlmostEqual(sum(consensus.values()), 1.0)


class HistoricalTwoWayBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        prices = {
            "book-a": {"201": 1.85, "202": 2.05},
            "book-b": {"201": 1.90, "202": 2.00},
            "book-clone": {"201": 1.85, "202": 2.05},
        }
        for book, outcomes in prices.items():
            for outcome, price in outcomes.items():
                self.rows.append({
                    "fixture_id": "fx-2", "market_id": "116",
                    "bookmaker_slug": book, "outcome_id": outcome,
                    "player_id": "0", "created_at_utc": "2026-04-01T11:59:00+00:00",
                    "decimal_price": price, "active": True,
                })
        self.rows.append({
            "fixture_id": "fx-2", "market_id": "116",
            "bookmaker_slug": "book-a", "outcome_id": "201",
            "player_id": "0", "created_at_utc": "2026-04-01T12:01:00+00:00",
            "decimal_price": 1.6, "active": True,
        })

    def build(self, max_age=3600, rows=None, market_kind="totals"):
        return build_historical_two_way_snapshots(
            rows if rows is not None else self.rows,
            fixture_id="fx-2", market_id="116",
            cutoff_utc="2026-04-01T12:00:00Z",
            outcome_ids={"outcome_a": "201", "outcome_b": "202"},
            max_age_seconds=max_age, player_id="0",
            period="full_game", line_value=2.5, market_kind=market_kind,
        )

    def test_exact_line_context_and_no_future_price(self):
        snapshot = self.build()
        self.assertEqual(snapshot["line_value"], 2.5)
        book_a = next(x for x in snapshot["bookmakers"] if x["name"] == "book-a")
        self.assertEqual(book_a["outcome_a"], 1.85)

    def test_stale_side_excludes_the_whole_bookmaker(self):
        snapshot = self.build(max_age=30)
        self.assertEqual(snapshot["eligible_bookmaker_count"], 0)
        self.assertTrue(any("stale_outcome_a" in x["reasons"] for x in snapshot["excluded"]))

    def test_identical_two_way_vectors_are_deduplicated(self):
        snapshot = self.build()
        self.assertEqual(snapshot["eligible_bookmaker_count"], 2)
        self.assertEqual(len(snapshot["duplicate_price_vectors"]), 1)

    def test_consensus_requires_two_independent_books(self):
        snapshot = self.build()
        snapshot["bookmakers"] = snapshot["bookmakers"][:1]
        result = analyze_historical_two_way_snapshot(snapshot, labels=("over", "under"))
        self.assertEqual(result["status"], "insufficient_data")

    def test_two_way_no_vig_consensus_sums_to_one(self):
        result = analyze_historical_two_way_snapshot(
            self.build(), labels=("over", "under")
        )
        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(
            sum(result["consensus_median_no_vig"].values()), 1.0
        )

    def test_rejects_duplicate_outcome_ids_and_unknown_market_kind(self):
        with self.assertRaises(ValueError):
            build_historical_two_way_snapshots(
                self.rows, "fx-2", "116", "2026-04-01T12:00:00Z",
                {"outcome_a": "201", "outcome_b": "201"}, 3600,
            )
        with self.assertRaises(ValueError):
            self.build(market_kind="asian_handicap")


if __name__ == "__main__":
    unittest.main()
