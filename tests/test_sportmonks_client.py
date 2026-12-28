import unittest
from unittest.mock import Mock

from sportmonks_client import (
    SportmonksAPIError,
    get_api_token,
    get_my_leagues,
    get_all_seasons,
    normalize_fixture_snapshot,
    summarize_leagues,
    summarize_seasons,
    get_fixtures_by_date,
    summarize_fixtures,
)


class SportmonksClientTests(unittest.TestCase):
    def test_token_is_required_without_revealing_it(self):
        with self.assertRaisesRegex(SportmonksAPIError, "SPORTMONKS_API_TOKEN"):
            get_api_token({})
        self.assertEqual(get_api_token({"SPORTMONKS_API_TOKEN": " secret "}), "secret")

    def test_date_format_is_validated_before_request(self):
        with self.assertRaises(ValueError):
            get_fixtures_by_date("27-12-2026", token="test")

    def test_fixture_request_uses_authorization_header_and_includes(self):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"data": [{"id": 123, "lineups": []}]}
        session = Mock()
        session.get.return_value = response

        fixtures = get_fixtures_by_date("2026-12-27", token="test-token", session=session)

        self.assertEqual(len(fixtures), 1)
        args, kwargs = session.get.call_args
        self.assertTrue(args[0].endswith("/fixtures/date/2026-12-27"))
        self.assertEqual(kwargs["headers"]["Authorization"], "test-token")
        self.assertIn("lineups.player", kwargs["params"]["include"])
        self.assertIn("sidelined.player", kwargs["params"]["include"])
        self.assertNotIn("test-token", str(kwargs["params"]))

    def test_pagination_is_followed(self):
        first = Mock(status_code=200)
        first.json.return_value = {
            "data": [{"id": 1}],
            "pagination": {"has_more": True},
        }
        second = Mock(status_code=200)
        second.json.return_value = {"data": [{"id": 2}], "pagination": {"has_more": False}}
        session = Mock()
        session.get.side_effect = [first, second]

        result = get_fixtures_by_date("2026-12-27", token="test", session=session)
        self.assertEqual([x["id"] for x in result], [1, 2])
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(session.get.call_args_list[1].kwargs["params"]["page"], 2)

    def test_summary_counts_starters_substitutes_and_sidelined(self):
        fixtures = [{
            "league": {"name": "Scottish Premiership"},
            "lineups": [
                {"type_id": 11}, {"type_id": 11}, {"type_id": 12}
            ],
            "sidelined": [{"player_id": 7}],
        }]
        summary = summarize_fixtures(fixtures)
        self.assertEqual(summary["fixtures"], 1)
        self.assertEqual(summary["fixtures_with_lineups"], 1)
        self.assertEqual(summary["starting_players"], 2)
        self.assertEqual(summary["substitutes"], 1)
        self.assertEqual(summary["sidelined_records"], 1)


    def test_my_leagues_uses_subscription_endpoint(self):
        response = Mock(status_code=200)
        response.json.return_value = {
            "data": [
                {"id": 501, "name": "Premiership", "active": True,
                 "country_id": 1161, "type": "league", "sub_type": "domestic"}
            ]
        }
        session = Mock()
        session.get.return_value = response

        leagues = get_my_leagues(token="test-token", session=session)

        self.assertEqual(leagues[0]["id"], 501)
        args, kwargs = session.get.call_args
        self.assertEqual(args[0], "https://api.sportmonks.com/v3/my/leagues")
        self.assertEqual(kwargs["headers"]["Authorization"], "test-token")

    def test_league_summary_counts_active_and_preserves_ids(self):
        summary = summarize_leagues([
            {"id": 501, "name": "Premiership", "active": True, "country_id": 1161},
            {"id": 8, "name": "Premier League", "active": True, "country_id": 462},
            {"id": 99, "name": "Old league", "active": False},
        ])
        self.assertEqual(summary["total_leagues"], 3)
        self.assertEqual(summary["active_leagues"], 2)
        self.assertEqual(summary["leagues"][0]["id"], 501)


    def test_all_seasons_paginates_and_includes_league(self):
        first = Mock(status_code=200)
        first.json.return_value = {
            "data": [{"id": 1, "name": "2024/2025", "league_id": 8,
                      "league": {"id": 8, "name": "Premier League"}}],
            "pagination": {"has_more": True},
        }
        second = Mock(status_code=200)
        second.json.return_value = {
            "data": [{"id": 2, "name": "2025/2026", "league_id": 8,
                      "league": {"id": 8, "name": "Premier League"}, "is_current": True}],
            "pagination": {"has_more": False},
        }
        session = Mock()
        session.get.side_effect = [first, second]

        seasons = get_all_seasons(token="test-token", session=session)

        self.assertEqual(len(seasons), 2)
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(session.get.call_args_list[0].kwargs["params"]["include"], "league")
        self.assertEqual(session.get.call_args_list[1].kwargs["params"]["page"], 2)

    def test_season_summary_groups_by_league(self):
        summary = summarize_seasons([
            {"id": 1, "name": "2024/2025", "league_id": 8,
             "league": {"id": 8, "name": "Premier League"}, "finished": True},
            {"id": 2, "name": "2025/2026", "league_id": 8,
             "league": {"id": 8, "name": "Premier League"}, "is_current": True},
            {"id": 3, "name": "2025", "league_id": 501,
             "league": {"id": 501, "name": "Premiership"}},
        ])
        self.assertEqual(summary["total_seasons"], 3)
        self.assertEqual(summary["leagues_with_seasons"], 2)
        premier = next(x for x in summary["by_league"] if x["league_id"] == 8)
        self.assertEqual(premier["seasons"], 2)
        self.assertEqual(premier["finished_seasons"], 1)
        self.assertEqual(premier["current_seasons"], 1)


    def test_fixture_snapshot_normalizes_roles_without_persisting(self):
        fixture = {
            "id": 123,
            "starting_at": "2026-12-27 15:00:00",
            "state_id": 1,
            "league_id": 8,
            "league": {"name": "Premier League"},
            "season_id": 2026,
            "season": {"name": "2026/2027"},
            "participants": [
                {"id": 10, "name": "Home FC", "meta": {"location": "home"}},
                {"id": 20, "name": "Away FC", "meta": {"location": "away"}},
            ],
            "lineups": [
                {"player_id": 1, "player_name": "Player A", "team_id": 10, "type_id": 11},
                {"player_id": 2, "player_name": "Player B", "team_id": 20, "type_id": 12},
            ],
            "sidelined": [
                {"player_id": 3, "participant_id": 10, "sideline_id": 4,
                 "type_id": 5, "player": {"name": "Player C"},
                 "type": {"name": "Injured"}},
            ],
        }
        snapshot = normalize_fixture_snapshot(fixture, "2026-12-27T12:00:00Z")
        self.assertEqual(snapshot["fixture_id"], 123)
        self.assertEqual(snapshot["teams"][0]["venue_role"], "home")
        self.assertEqual(snapshot["lineups"][0]["participation_type"], "starter")
        self.assertEqual(snapshot["lineups"][0]["team_name"], "Home FC")
        self.assertEqual(snapshot["lineups"][1]["participation_type"], "substitute")
        self.assertEqual(snapshot["sidelined"][0]["status_type"], "Injured")
        self.assertEqual(snapshot["lineup_confirmation"], "unknown")
        self.assertNotIn("raw_response", snapshot)

    def test_fixture_snapshot_requires_observation_timestamp(self):
        with self.assertRaises(ValueError):
            normalize_fixture_snapshot({"id": 1}, "")

    def test_authentication_error_is_clear(self):
        response = Mock(status_code=401)
        session = Mock()
        session.get.return_value = response
        with self.assertRaisesRegex(SportmonksAPIError, "autenticación"):
            get_fixtures_by_date("2026-12-27", token="bad", session=session)


if __name__ == "__main__":
    unittest.main()
