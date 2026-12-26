import unittest
from datetime import datetime, timedelta, timezone

from scripts.oddspapi_prospective_capture import (
    checkpoint_for,
    local_targets,
    map_exact_fixture,
    near_kickoff_candidates,
    normalize_team,
    parse_current_1x2,
)


class OddsPapiProspectiveCaptureTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)

    def test_checkpoint_windows_and_offsets(self):
        t24 = checkpoint_for(self.now + timedelta(hours=24, minutes=10), self.now)
        t60 = checkpoint_for(self.now + timedelta(minutes=50), self.now)
        outside = checkpoint_for(self.now + timedelta(hours=23, minutes=30), self.now)
        self.assertEqual(t24[0], "T24")
        self.assertEqual(t24[1], 10.0)
        self.assertEqual(t60[0], "T60")
        self.assertEqual(t60[1], -10.0)
        self.assertIsNone(outside)

    def test_local_targets_skip_existing_snapshot_ids(self):
        rows = [{
            "record_key": "fixture-1",
            "sport": "football",
            "status": "SCHEDULED",
            "kickoff_utc": "2026-12-27T12:10:00Z",
            "home_team": "Home FC",
            "away_team": "Away FC",
        }]
        targets = local_targets(rows, self.now, set())
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0]["checkpoint"], "T24")
        self.assertEqual(local_targets(rows, self.now, {"fixture-1|T24"}), [])

    def test_fixture_mapping_requires_exact_teams_and_kickoff(self):
        target = {
            "live_row": {"home_team": "Home FC", "away_team": "Away FC"},
            "kickoff": self.now + timedelta(hours=24),
        }
        fixture = {
            "fixtureId": "odds-1",
            "participant1Name": "Home FC",
            "participant2Name": "Away FC",
            "startTime": "2026-12-27T12:00:30Z",
            "statusId": 0,
        }
        self.assertEqual(map_exact_fixture(target, [fixture])["fixtureId"], "odds-1")
        reversed_fixture = dict(fixture, participant1Name="Away FC", participant2Name="Home FC")
        self.assertIsNone(map_exact_fixture(target, [reversed_fixture]))

    def test_normalizes_only_generic_club_prefixes_and_suffixes(self):
        self.assertEqual(normalize_team("Hull City AFC"), normalize_team("Hull City"))
        self.assertEqual(normalize_team("Manchester United FC"), normalize_team("Manchester United"))
        self.assertEqual(normalize_team("FC Barcelona"), normalize_team("Barcelona"))

    def test_canonical_team_match_is_exact_but_near_kickoff_is_review_only(self):
        target = {
            "live_row": {"home_team": "Hull City AFC", "away_team": "Liverpool FC"},
            "kickoff": self.now + timedelta(hours=24),
        }
        provider = {
            "fixtureId": "odds-hull-liverpool",
            "participant1Name": "Hull City",
            "participant2Name": "Liverpool",
            "startTime": "2026-12-27T12:00:30Z",
            "statusId": 0,
        }
        self.assertEqual(map_exact_fixture(target, [provider])["fixtureId"], "odds-hull-liverpool")

        unrelated = dict(
            provider,
            fixtureId="odds-unrelated",
            participant1Name="Different Home",
            participant2Name="Different Away",
        )
        self.assertIsNone(map_exact_fixture(target, [unrelated]))
        review = near_kickoff_candidates(target, [unrelated])
        self.assertEqual(review[0]["fixture_id"], "odds-unrelated")

    @staticmethod
    def bookmaker(price_home, price_draw, price_away, active=True):
        return {
            "bookmakerIsActive": True,
            "suspended": False,
            "markets": {
                "101": {
                    "marketActive": True,
                    "outcomes": {
                        "101": {"players": {"0": {"active": active, "price": price_home, "changedAt": "2026-12-26T11:59:00Z"}}},
                        "102": {"players": {"0": {"active": True, "price": price_draw, "changedAt": "2026-12-26T11:59:00Z"}}},
                        "103": {"players": {"0": {"active": True, "price": price_away, "changedAt": "2026-12-26T11:59:00Z"}}},
                    },
                }
            },
        }

    def test_current_market_requires_two_distinct_active_bookmakers(self):
        payload = {
            "statusId": 0,
            "hasOdds": True,
            "bookmakerOdds": {
                "bet365": self.bookmaker(1.8, 3.5, 4.5),
                "betano.mx": self.bookmaker(1.9, 3.4, 4.4),
                "winpot.mx": self.bookmaker(1.8, 3.5, 4.5),
            },
        }
        result = parse_current_1x2(payload)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["books"]), 2)
        self.assertAlmostEqual(
            sum(result["consensus"].values()), 1.0, places=12
        )

    def test_current_market_rejects_inactive_bookmaker_or_incomplete_market(self):
        payload = {
            "statusId": 0,
            "hasOdds": True,
            "bookmakerOdds": {
                "bet365": self.bookmaker(1.8, 3.5, 4.5),
                "betano.mx": self.bookmaker(1.9, 3.4, 4.4, active=False),
            },
        }
        result = parse_current_1x2(payload)
        self.assertEqual(result["status"], "insufficient_independent_bookmakers")
        self.assertIsNone(result["consensus"])

    def test_current_market_rejects_live_or_missing_odds_fixtures(self):
        result = parse_current_1x2({"statusId": 1, "hasOdds": True, "bookmakerOdds": {}})
        self.assertEqual(result["status"], "fixture_not_upcoming_with_odds")


if __name__ == "__main__":
    unittest.main()
