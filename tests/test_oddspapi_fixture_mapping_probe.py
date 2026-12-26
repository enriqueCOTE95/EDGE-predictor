import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.oddspapi_fixture_mapping_probe import (
    build_mapping,
    build_market_windows,
    fetch_fixture_window,
    fetch_1x2_catalog,
    load_latest_evaluated_ledger,
    normalize_team,
)


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, response):
        self.response = response

    def get(self, *args, **kwargs):
        return self.response


class OddsPapiFixtureMappingTests(unittest.TestCase):
    def test_404_fixture_window_is_a_valid_empty_window(self):
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        end = datetime(2026, 12, 8, tzinfo=timezone.utc)
        self.assertEqual(fetch_fixture_window(FakeSession(FakeResponse(404)), "key", start, end), [])

    def test_market_catalog_resolves_fulltime_1x2_and_ignores_first_half(self):
        catalog = [
            {"marketId": 101, "marketName": "Full Time Result", "sportId": 10,
             "marketType": "1x2", "period": "fulltime", "handicap": 0,
             "playerProp": False, "outcomes": [
                 {"outcomeId": 101, "outcomeName": "1"},
                 {"outcomeId": 102, "outcomeName": "X"},
                 {"outcomeId": 103, "outcomeName": "2"}]},
            {"marketId": 201, "marketName": "First Half Result", "sportId": 10,
             "marketType": "1x2", "period": "p1", "handicap": 0,
             "playerProp": False, "outcomes": [
                 {"outcomeId": 201, "outcomeName": "1"},
                 {"outcomeId": 202, "outcomeName": "X"},
                 {"outcomeId": 203, "outcomeName": "2"}]},
        ]
        result = fetch_1x2_catalog(FakeSession(FakeResponse(200, catalog)), "key")
        self.assertEqual(result["market_id"], "101")
        self.assertEqual(result["outcome_ids"], {"home": "101", "draw": "102", "away": "103"})

    def test_selects_latest_evaluated_snapshot_and_flags_score_conflicts(self):
        csv_text = (
            "record_key,fixture_record_key,source_match_id,competition,kickoff_utc,home_team,away_team,generated_at_utc,model_version,snapshot_status,actual_home_score,actual_away_score,home_win,draw,away_win\n"
            "r1,f1,10,League,2026-12-10T12:00:00Z,Home FC,Away FC,2026-12-09T10:00:00Z,v1,EVALUATED,1,0,0.6,0.2,0.2\n"
            "r2,f1,10,League,2026-12-10T12:00:00Z,Home FC,Away FC,2026-12-09T11:00:00Z,v1,EVALUATED,1,0,0.6,0.2,0.2\n"
            "r3,f2,11,League,2026-12-11T12:00:00Z,Other FC,Team FC,2026-12-10T10:00:00Z,v1,EVALUATED,0,1,0.2,0.2,0.6\n"
            "r4,f2,11,League,2026-12-11T12:00:00Z,Other FC,Team FC,2026-12-10T11:00:00Z,v1,EVALUATED,2,1,0.6,0.2,0.2\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ledger.csv"
            path.write_text(csv_text, encoding="utf-8")
            records, counts = load_latest_evaluated_ledger(path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["record_key"], "r2")
        self.assertEqual(records[0]["home_win"], 0.6)
        self.assertEqual(counts["conflicting_result_fixtures"], 1)

    def test_generic_club_labels_are_removed_without_fuzzy_matching(self):
        self.assertEqual(normalize_team("Hull City AFC"), normalize_team("Hull City"))
        self.assertEqual(normalize_team("Liverpool FC"), normalize_team("Liverpool"))
        self.assertEqual(normalize_team("FC Barcelona"), normalize_team("Barcelona"))
        self.assertNotEqual(normalize_team("Manchester City"), normalize_team("Manchester United"))

    def test_only_exact_names_and_close_kickoff_auto_map(self):
        records = [{
            "fixture_record_key": "f1", "record_key": "r1", "source_match_id": "1",
            "competition": "League", "kickoff_utc": "2026-12-10T12:00:00+00:00",
            "home_team": "Liverpool FC", "away_team": "Manchester United",
            "generated_at_utc": "2026-12-09T10:00:00+00:00",
            "actual_home_score": 2, "actual_away_score": 1, "model_version": "v1",
        }]
        provider = [{
            "fixtureId": "odds-1", "participant1Name": "Liverpool FC",
            "participant2Name": "Manchester United",
            "startTime": "2026-12-10T12:00:30Z", "tournamentId": 17,
            "seasonId": 1, "statusId": 2,
        }]
        result = build_mapping(records, provider)
        self.assertEqual(result[0]["mapping_status"], "matched_exact")
        self.assertEqual(result[0]["odds_fixture_id"], "odds-1")

    def test_team_order_mismatch_is_not_auto_matched(self):
        records = [{
            "fixture_record_key": "f1", "record_key": "r1", "source_match_id": "1",
            "competition": "League", "kickoff_utc": "2026-12-10T12:00:00+00:00",
            "home_team": "Liverpool FC", "away_team": "Manchester United",
            "generated_at_utc": "2026-12-09T10:00:00+00:00",
            "actual_home_score": 2, "actual_away_score": 1, "model_version": "v1",
        }]
        provider = [{
            "fixtureId": "odds-1", "participant1Name": "Manchester United",
            "participant2Name": "Liverpool FC",
            "startTime": "2026-12-10T12:00:00Z", "statusId": 2,
        }]
        result = build_mapping(records, provider)
        self.assertEqual(result[0]["mapping_status"], "unmatched")

    def test_as_of_freshness_sensitivity_is_coverage_only(self):
        from scripts.oddspapi_fixture_mapping_probe import build_as_of_edge_freshness_sensitivity

        record = {
            "generated_at_utc": "2026-12-09T10:00:00+00:00",
            "odds_fixture_id": "odds-1",
        }
        catalog = {
            "market_id": "101",
            "outcome_ids": {"home": "101", "draw": "102", "away": "103"},
        }
        rows = []
        for bookmaker, prices in {
            "book-a": {"101": 1.8, "102": 3.5, "103": 4.5},
            "book-b": {"101": 1.9, "102": 3.4, "103": 4.4},
        }.items():
            for outcome_id, price in prices.items():
                rows.append({
                    "fixture_id": "odds-1",
                    "bookmaker_slug": bookmaker,
                    "market_id": "101",
                    "outcome_id": outcome_id,
                    "player_id": "0",
                    "created_at_utc": "2026-12-09T08:30:00Z",
                    "decimal_price": price,
                    "active": True,
                })
        result = build_as_of_edge_freshness_sensitivity(record, rows, catalog)
        self.assertEqual(result["1h"]["eligible_bookmaker_count"], 0)
        self.assertEqual(result["2h"]["eligible_bookmaker_count"], 2)
        self.assertEqual(result["4h"]["eligible_bookmaker_count"], 2)
        self.assertEqual(result["6h"]["eligible_bookmaker_count"], 2)
        self.assertIn("status", result["2h"])

    def test_market_windows_return_direct_consensus_for_paired_evaluator(self):
        record = {
            "fixture_record_key": "f1", "record_key": "r1",
            "kickoff_utc": "2026-12-10T12:00:00+00:00",
            "generated_at_utc": "2026-12-09T10:00:00+00:00",
            "odds_fixture_id": "odds-1",
            "odds_kickoff_utc": "2026-12-10T12:00:00+00:00",
            "odds_true_start_time_utc": None,
        }
        catalog = {"market_id": "101", "outcome_ids": {"home": "101", "draw": "102", "away": "103"}}
        rows = []
        cutoffs = [
            "2026-12-09T09:59:00Z", "2026-12-09T11:59:00Z",
            "2026-12-10T10:59:00Z", "2026-12-10T11:59:00Z",
        ]
        prices = {
            "book-a": {"101": 1.80, "102": 3.50, "103": 4.50},
            "book-b": {"101": 1.90, "102": 3.40, "103": 4.40},
        }
        for bookmaker, outcomes in prices.items():
            for cutoff in cutoffs:
                for outcome_id, price in outcomes.items():
                    rows.append({
                        "fixture_id": "odds-1", "bookmaker_slug": bookmaker,
                        "market_id": "101", "outcome_id": outcome_id, "player_id": "0",
                        "created_at_utc": cutoff, "decimal_price": price, "active": True,
                    })
        windows = build_market_windows(record, rows, catalog)
        edge_snapshot = windows["as_of_edge_forecast"]
        self.assertEqual(edge_snapshot["status"], "ok")
        self.assertEqual(windows["closing"]["cutoff_utc"], "2026-12-10T11:59:59Z")
        self.assertEqual(windows["closing"]["benchmark_kickoff_utc"], "2026-12-10T12:00:00Z")
        self.assertEqual(edge_snapshot["market_analysis"]["bookmaker_count"], 2)
        self.assertEqual(set(edge_snapshot["market_analysis"]["consensus_median_no_vig"]),
                         {"home", "draw", "away"})


if __name__ == "__main__":
    unittest.main()
