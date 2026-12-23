import unittest

from odds_store import (
    is_eligible_current_price,
    market_match_key,
    normalize_odds_payload,
    normalize_historical_odds_payload,
    select_historical_observation_at_or_before,
)


class OddsStoreNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "fixtureId": "fixture-123",
            "sportId": 10,
            "tournamentId": 99,
            "startTime": "2027-01-09T01:00:00Z",
            "participant1Id": 1,
            "participant2Id": 2,
            "participant1Name": "Home",
            "participant2Name": "Away",
            "bookmakerOdds": {
                "book-a": {
                    "bookmakerIsActive": True,
                    "suspended": False,
                    "bookmakerFixtureId": "abc",
                    "markets": {
                        "101": {
                            "bookmakerMarketId": "m-1",
                            "marketActive": True,
                            "outcomes": {
                                "101": {"players": {
                                    "0": {
                                        "active": True, "price": 2.2,
                                        "mainLine": True,
                                        "changedAt": "2026-12-23T12:00:00Z",
                                        "bookmakerChangedAt": None,
                                        "bookmakerOutcomeId": "home"
                                    }
                                }},
                                "102": {"players": {
                                    "0": {"active": True, "price": 3.4, "mainLine": True}
                                }},
                            },
                        }
                    },
                }
            },
        }

    def test_flattening_preserves_fixture_and_two_outcomes(self):
        rows = normalize_odds_payload(
            self.payload, "2026-12-23T13:00:00-06:00"
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["fixture_id"], "fixture-123")
        self.assertEqual(rows[0]["captured_at_utc"], "2026-12-23T19:00:00+00:00")
        self.assertEqual(rows[0]["changed_at_utc"], "2026-12-23T12:00:00+00:00")
        self.assertEqual(rows[0]["decimal_price"], 2.2)

    def test_eligibility_excludes_inactive_and_non_mainline(self):
        row = normalize_odds_payload(
            self.payload, "2026-12-23T19:00:00Z"
        )[0]
        self.assertTrue(is_eligible_current_price(row))
        row["active"] = False
        self.assertFalse(is_eligible_current_price(row))

    def test_market_key_does_not_guess_period_or_line(self):
        rows = normalize_odds_payload(
            self.payload, "2026-12-23T19:00:00Z"
        )
        self.assertIsNone(rows[0]["period"])
        self.assertIsNone(rows[0]["line_value"])
        self.assertEqual(market_match_key(rows[0])[3:5], (None, None))

    def test_invalid_prices_are_ignored(self):
        self.payload["bookmakerOdds"]["book-a"]["markets"]["101"]["outcomes"]["101"]["players"]["0"]["price"] = 1
        rows = normalize_odds_payload(
            self.payload, "2026-12-23T19:00:00Z"
        )
        self.assertEqual(len(rows), 1)

    def test_naive_timestamp_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_odds_payload(self.payload, "2026-12-23T19:00:00")


if __name__ == "__main__":
    unittest.main()


class HistoricalOddsTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "fixtureId": "settled-1",
            "bookmakers": {
                "bet365": {
                    "markets": {
                        "101": {
                            "outcomes": {
                                "101": {
                                    "players": {
                                        "0": [
                                            {"createdAt": "2026-04-01T10:00:00Z", "price": 2.1, "active": True},
                                            {"createdAt": "2026-04-01T12:00:00Z", "price": 2.2, "active": False},
                                            {"createdAt": "2026-04-01T14:00:00Z", "price": 2.3, "active": True},
                                        ]
                                    }
                                }
                            }
                        }
                    }
                }
            },
        }

    def test_historical_player_arrays_are_flattened(self):
        rows = normalize_historical_odds_payload(self.payload)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["fixture_id"], "settled-1")
        self.assertEqual(rows[0]["created_at_utc"], "2026-04-01T10:00:00+00:00")

    def test_snapshot_selects_latest_price_not_after_cutoff(self):
        rows = normalize_historical_odds_payload(self.payload)
        selected = select_historical_observation_at_or_before(
            rows, "2026-04-01T13:00:00Z"
        )
        self.assertEqual(selected["decimal_price"], 2.2)
        self.assertEqual(selected["snapshot_age_seconds"], 3600)

    def test_future_observation_is_never_selected(self):
        rows = normalize_historical_odds_payload(self.payload)
        selected = select_historical_observation_at_or_before(
            rows, "2026-04-01T09:00:00Z"
        )
        self.assertIsNone(selected)

    def test_stale_snapshot_is_flagged_not_silently_discarded(self):
        rows = normalize_historical_odds_payload(self.payload)
        selected = select_historical_observation_at_or_before(
            rows, "2026-04-01T13:00:00Z", max_age_seconds=1800
        )
        self.assertFalse(selected["snapshot_within_max_age"])
        self.assertEqual(selected["decimal_price"], 2.2)
