import json
import unittest

from scripts.oddspapi_market_capture import (
    MARKET_SPECS,
    build_market_records,
    capture_market_prices,
)


def edge_row():
    lines = ("0.5", "1.5", "2.5", "3.5", "4.5", "5.5", "6.5", "7.5")
    total = {line: {"over": 0.6, "under": 0.4, "push": 0.0} for line in lines}
    teams = {
        side: {line: {"over": 0.55, "under": 0.45, "push": 0.0} for line in lines}
        for side in ("home", "away")
    }
    return {
        "btts_yes": "0.57",
        "dnb_home_win_if_decisive": "0.62",
        "dnb_away_win_if_decisive": "0.38",
        "total_goals_markets_json": json.dumps(total),
        "team_goals_markets_json": json.dumps(teams),
    }


def odds_payload(same_prices=False, omit_market=None):
    books = {}
    for index, slug in enumerate(("bet365", "betano.mx")):
        markets = {}
        for key, spec in MARKET_SPECS.items():
            market_id = spec["market_id"]
            if market_id == omit_market:
                continue
            outcomes = {}
            for outcome_index, (label, outcome_id) in enumerate(spec["outcomes"].items()):
                price = 2.0 + outcome_index * 0.2
                if not same_prices:
                    price += index * (0.15 + outcome_index * 0.03)
                outcomes[outcome_id] = {
                    "players": {
                        "0": {
                            "active": True,
                            "price": price,
                            "changedAt": "2026-12-26T17:00:00Z",
                            "bookmakerChangedAt": "2026-12-26T17:00:00Z",
                        }
                    }
                }
            markets[market_id] = {"marketActive": True, "outcomes": outcomes}
        books[slug] = {
            "bookmakerIsActive": True,
            "suspended": False,
            "markets": markets,
        }
    return {"statusId": 0, "hasOdds": True, "bookmakerOdds": books}


class OddsPapiMultiMarketCaptureTests(unittest.TestCase):
    def test_catalogue_specs_cover_edge_markets(self):
        self.assertEqual(MARKET_SPECS["btts"]["market_id"], "104")
        self.assertEqual(MARKET_SPECS["total_2.5"]["market_id"], "1010")
        self.assertEqual(MARKET_SPECS["home_goals_1.5"]["market_id"], "10226")
        self.assertEqual(MARKET_SPECS["away_goals_1.5"]["market_id"], "10242")
        self.assertEqual(MARKET_SPECS["dnb"]["market_id"], "10214")

    def test_captures_no_vig_consensus_and_edge_vectors(self):
        records = build_market_records(edge_row(), odds_payload(), ("bet365", "betano.mx"))
        by_key = {row["market_key"]: row for row in records}
        for key in ("btts", "dnb", "total_2.5", "home_goals_1.5", "away_goals_1.5"):
            self.assertEqual(by_key[key]["status"], "ok")
            self.assertEqual(by_key[key]["bookmaker_count"], 2)
            self.assertAlmostEqual(sum(by_key[key]["market_probabilities"].values()), 1.0, places=10)
        self.assertAlmostEqual(by_key["btts"]["edge_probabilities"]["yes"], 0.57)
        self.assertAlmostEqual(by_key["btts"]["edge_probabilities"]["no"], 0.43)
        self.assertAlmostEqual(by_key["dnb"]["edge_probabilities"]["home"], 0.62)
        self.assertAlmostEqual(by_key["total_2.5"]["edge_probabilities"]["over"], 0.6)

    def test_identical_book_vectors_are_not_counted_as_independent(self):
        result = capture_market_prices(odds_payload(same_prices=True), ("bet365", "betano.mx"))
        self.assertEqual(result["btts"]["bookmaker_count"], 1)
        self.assertEqual(result["btts"]["status"], "insufficient_independent_bookmakers")

    def test_missing_market_is_recorded_without_failing_other_markets(self):
        result = capture_market_prices(odds_payload(omit_market="104"), ("bet365", "betano.mx"))
        self.assertEqual(result["btts"]["status"], "insufficient_independent_bookmakers")
        self.assertEqual(result["total_2.5"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
