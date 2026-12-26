import tempfile
import unittest
from pathlib import Path

from scripts.oddspapi_fixture_mapping_probe import (
    build_mapping,
    load_latest_evaluated_ledger,
    normalize_team,
)


class OddsPapiFixtureMappingTests(unittest.TestCase):
    def test_normalizes_case_accents_and_punctuation_only(self):
        self.assertEqual(normalize_team("Vitória S.C."), "vitoriasc")
        self.assertNotEqual(normalize_team("Man Utd"), normalize_team("Manchester United"))

    def test_selects_latest_evaluated_snapshot_and_flags_score_conflicts(self):
        csv_text = (
            "record_key,fixture_record_key,source_match_id,competition,kickoff_utc,home_team,away_team,generated_at_utc,model_version,snapshot_status,actual_home_score,actual_away_score\n"
            "r1,f1,10,League,2026-12-10T12:00:00Z,Home FC,Away FC,2026-12-09T10:00:00Z,v1,EVALUATED,1,0\n"
            "r2,f1,10,League,2026-12-10T12:00:00Z,Home FC,Away FC,2026-12-09T11:00:00Z,v1,EVALUATED,1,0\n"
            "r3,f2,11,League,2026-12-11T12:00:00Z,Other FC,Team FC,2026-12-10T10:00:00Z,v1,EVALUATED,0,1\n"
            "r4,f2,11,League,2026-12-11T12:00:00Z,Other FC,Team FC,2026-12-10T11:00:00Z,v1,EVALUATED,2,1\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ledger.csv"
            path.write_text(csv_text, encoding="utf-8")
            records, counts = load_latest_evaluated_ledger(path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["record_key"], "r2")
        self.assertEqual(counts["conflicting_result_fixtures"], 1)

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
            "seasonId": 1, "hasOdds": True,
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
            "startTime": "2026-12-10T12:00:00Z", "hasOdds": True,
        }]
        result = build_mapping(records, provider)
        self.assertEqual(result[0]["mapping_status"], "unmatched")


if __name__ == "__main__":
    unittest.main()
