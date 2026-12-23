import unittest

from odds_store import is_eligible_current_price, market_match_key, normalize_odds_payload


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
