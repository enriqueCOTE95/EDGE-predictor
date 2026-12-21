import unittest
from datetime import date
from live_sync import chunks,date_window,merge_rows,normalize_football_data,read_csv_rows,csv_text,merge_prediction_history

class LiveSyncTests(unittest.TestCase):
    def test_date_window(self):
        self.assertEqual(date_window(date(2026,12,7)),(date(2026,12,4),date(2026,12,17)))
    def test_chunks(self):
        self.assertEqual(list(chunks(date(2026,12,1),date(2026,12,17))),
            [(date(2026,12,1),date(2026,12,10)),(date(2026,12,11),date(2026,12,17))])
    def test_normalization(self):
        row=normalize_football_data({"id":7,"utcDate":"2026-12-08T19:00:00Z","status":"SCHEDULED",
            "competition":{"id":1,"name":"League"},"homeTeam":{"id":10,"name":"Home"},
            "awayTeam":{"id":20,"name":"Away"},"score":{"fullTime":{},"halfTime":{}}})
        self.assertEqual(row["record_key"],"football-data:football:7")
        self.assertEqual(row["home_score"],"")
    def test_merge_updates_fixture_and_preserves_other_source(self):
        old={"record_key":"football-data:football:7","status":"SCHEDULED","home_score":"","retrieved_at":"old"}
        other={"record_key":"api-sports:football:9","status":"NS","retrieved_at":"old"}
        new=dict(old,status="FINISHED",home_score="2",retrieved_at="new")
        rows,added,changed=merge_rows([old,other],[new]); by={x["record_key"]:x for x in rows}
        self.assertEqual((added,changed),(0,1)); self.assertEqual(by[old["record_key"]]["home_score"],"2")
        self.assertEqual(by[other["record_key"]]["status"],"NS")
    def test_csv_round_trip(self):
        self.assertEqual(read_csv_rows(csv_text([{"record_key":"k","sport":"football"}]))[0]["record_key"],"k")


    def test_api_sports_football_normalization(self):
        from live_sync import normalize_apisports_football
        row = normalize_apisports_football({
            "fixture": {"id": 501, "date": "2026-12-08T19:00:00+00:00",
                        "status": {"short": "FT"}, "venue": {"name": "Estadio"}},
            "league": {"id": 2, "name": "Liga", "country": "País", "season": 2026},
            "teams": {"home": {"id": 10, "name": "Local"},
                      "away": {"id": 20, "name": "Visitante"}},
            "goals": {"home": 2, "away": 1},
            "score": {"halftime": {"home": 1, "away": 0}},
        })
        self.assertEqual(row["record_key"], "api-sports:football:501")
        self.assertEqual(row["home_score"], "2")
        self.assertEqual(row["home_halftime_score"], "1")
        self.assertEqual(row["venue"], "Estadio")

    def test_basketball_normalization(self):
        from live_sync import normalize_apisports_basketball
        row = normalize_apisports_basketball({
            "id": 77, "date": "2026-12-08T20:00:00Z",
            "league": {"id": 5, "name": "Basket League", "country": "País", "season": "2026"},
            "teams": {"home": {"id": 1, "name": "Local"},
                      "away": {"id": 2, "name": "Visita"}},
            "scores": {"home": {"total": 90}, "away": {"total": 85}},
            "status": {"short": "FT"}, "arena": "Arena",
        })
        self.assertEqual(row["record_key"], "api-sports:basketball:77")
        self.assertEqual((row["home_score"], row["away_score"]), ("90", "85"))
        self.assertEqual(row["sport"], "basketball")

    def test_merge_is_idempotent_and_source_isolated(self):
        from live_sync import merge_rows
        first = {"record_key": "feed:football:1", "status": "SCHEDULED",
                 "home_score": "", "retrieved_at": "old"}
        duplicate = dict(first, status="FINISHED", home_score="3", retrieved_at="new")
        other_source = dict(first, record_key="other:football:1")
        merged, added, changed = merge_rows([first], [duplicate, other_source])
        self.assertEqual((added, changed), (1, 1))
        self.assertEqual(len(merged), 2)
        merged_again, added_again, changed_again = merge_rows(merged, [duplicate, other_source])
        self.assertEqual((added_again, changed_again), (0, 0))
        updated = next(x for x in merged_again if x["record_key"] == first["record_key"])
        self.assertEqual((updated["status"], updated["home_score"]), ("FINISHED", "3"))

    def test_merge_preserves_existing_scores_when_provider_returns_blanks(self):
        from live_sync import merge_rows
        old = {
            "record_key": "feed:football:44", "status": "FINISHED",
            "home_score": "2", "away_score": "1",
            "home_halftime_score": "1", "away_halftime_score": "0",
            "retrieved_at": "old",
        }
        partial = {
            "record_key": "feed:football:44", "status": "FINISHED",
            "home_score": "", "away_score": "",
            "home_halftime_score": "", "away_halftime_score": "",
            "retrieved_at": "new",
        }
        merged, added, changed = merge_rows([old], [partial])
        self.assertEqual((added, changed), (0, 0))
        self.assertEqual(merged[0]["home_score"], "2")
        self.assertEqual(merged[0]["away_score"], "1")
        self.assertEqual(merged[0]["home_halftime_score"], "1")

    def test_csv_round_trip_preserves_accents_and_all_fields(self):
        from live_sync import csv_text, read_csv_rows, FIELDS
        row = {field: "" for field in FIELDS}
        row.update(record_key="feed:football:9", sport="football",
                   home_team="León", competition="Primera División")
        restored = read_csv_rows(csv_text([row]))
        self.assertEqual(restored[0]["home_team"], "León")
        self.assertEqual(restored[0]["competition"], "Primera División")


    def test_atomic_write_publishes_both_files_in_one_commit(self):
        from unittest.mock import patch, Mock
        import live_sync
        def response(payload, status=200):
            item=Mock()
            item.status_code=status
            item.json.return_value=payload
            item.text=""
            item.raise_for_status.return_value=None
            return item
        with patch.object(live_sync.requests,"get",side_effect=[
            response({"object":{"sha":"parent-sha"}}),
            response({"tree":{"sha":"base-tree"}})
        ]) as get, patch.object(live_sync.requests,"post",side_effect=[
            response({"sha":"blob-csv"}), response({"sha":"blob-state"}),
            response({"sha":"new-tree"}), response({"sha":"new-commit"})
        ]) as post, patch.object(live_sync.requests,"patch",return_value=response({"ok":True})) as patch_ref:
            sha=live_sync.github_write_many(
                {"data/football_live_matches.csv":"a,b\n1,2\n",
                 "data/football_sync_state.json":"{}"},
                "test-token","atomic test"
            )
        self.assertEqual(sha,"new-commit")
        self.assertEqual(post.call_count,4)
        self.assertEqual(patch_ref.call_count,1)
        self.assertEqual(patch_ref.call_args.kwargs["json"]["force"],False)

    def test_provider_registry_allows_football_data_without_api_sports(self):
        from live_sync import configured_providers
        providers = configured_providers({"FOOTBALL_DATA_TOKEN": "fd-test"})
        self.assertEqual([name for name, _ in providers], ["football-data"])

    def test_provider_registry_allows_api_sports_without_football_data(self):
        from live_sync import configured_providers
        providers = configured_providers({
            "API_SPORTS_KEY": "api-test",
            "EDGE_SYNC_API_SPORTS": "true",
        })
        self.assertEqual(
            [name for name, _ in providers],
            ["api-sports-football", "api-sports-basketball"],
        )

    def test_provider_registry_requires_explicit_api_sports_switch(self):
        from live_sync import configured_providers
        providers = configured_providers({"API_SPORTS_KEY": "api-test"})
        self.assertEqual(providers, [])

    def test_provider_registry_can_enable_multiple_independent_sources(self):
        from live_sync import configured_providers
        providers = configured_providers({
            "FOOTBALL_DATA_TOKEN": "fd-test",
            "API_SPORTS_KEY": "api-test",
            "EDGE_SYNC_API_SPORTS": "true",
        })
        self.assertEqual(
            [name for name, _ in providers],
            ["football-data", "api-sports-football", "api-sports-basketball"],
        )


    def test_prediction_history_includes_only_recent_finished_football(self):
        canonical = (
            "ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,"
            "ID equipo visitante,Visitante,Estado,Goles local,Goles visitante\n"
            "old,2026-12-01T18:00:00Z,Liga,LG,1,Alpha,2,Beta,FINISHED,1,0\n"
        )
        live = [
            {"record_key":"fd:football:2","sport":"football","status":"FT",
             "kickoff_utc":"2026-12-18T18:00:00Z","competition":"Liga","competition_id":"LG",
             "home_team_id":"1","home_team":"Alpha","away_team_id":"3","away_team":"Gamma",
             "home_score":"2","away_score":"1"},
            {"record_key":"fd:football:3","sport":"football","status":"SCHEDULED",
             "kickoff_utc":"2026-12-21T18:00:00Z","home_team":"Alpha","away_team":"Delta"},
            {"record_key":"fd:football:4","sport":"football","status":"FINISHED",
             "kickoff_utc":"2026-12-22T18:00:00Z","home_team":"Alpha","away_team":"Future",
             "home_score":"4","away_score":"0"},
            {"record_key":"fd:basketball:5","sport":"basketball","status":"FT",
             "kickoff_utc":"2026-12-18T18:00:00Z","home_team":"Alpha","away_team":"Basket",
             "home_score":"90","away_score":"80"},
        ]
        merged, added, duplicates_removed = merge_prediction_history(
            canonical, live, now=__import__("datetime").datetime(
                2026,12,20,12,tzinfo=__import__("datetime").timezone.utc
            )
        )
        rows = list(__import__("csv").DictReader(__import__("io").StringIO(merged)))
        self.assertEqual(added, 1)
        self.assertEqual(duplicates_removed, 0)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1]["ID partido"], "fd:football:2")
        self.assertEqual(rows[-1]["Estado"], "FINISHED")

    def test_prediction_history_deduplicates_same_match_from_other_provider(self):
        canonical = (
            "ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,"
            "ID equipo visitante,Visitante,Estado,Goles local,Goles visitante\n"
            "canonical,2026-12-18T18:00:00Z,Liga,LG,1,Alpha,2,Beta,FINISHED,1,0\n"
        )
        alternate = {
            "record_key":"api:football:999","sport":"football","status":"FINISHED",
            "kickoff_utc":"2026-12-18T18:00:00+00:00","home_team":"Alpha","away_team":"Beta",
            "home_score":"1","away_score":"0",
        }
        merged, added, duplicates_removed = merge_prediction_history(
            canonical, [alternate], now=__import__("datetime").datetime(
                2026,12,20,12,tzinfo=__import__("datetime").timezone.utc
            )
        )
        self.assertEqual(added, 0)
        self.assertEqual(duplicates_removed, 0)
        self.assertEqual(len(list(__import__("csv").DictReader(__import__("io").StringIO(merged)))), 1)



    def test_prediction_history_removes_duplicate_canonical_fixtures(self):
        canonical = (
            "ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,"
            "ID equipo visitante,Visitante,Estado,Goles local,Goles visitante\n"
            "id-a,2026-12-06T15:30:00Z,Liga,LG,1,Alpha,2,Beta,FINISHED,2,2\n"
            "id-b,2026-12-06T15:30:00Z,Liga,LG,1,Alpha,2,Beta,FINISHED,2,2\n"
        )
        merged, added, duplicates_removed = merge_prediction_history(
            canonical, [], now=__import__("datetime").datetime(
                2026,12,20,12,tzinfo=__import__("datetime").timezone.utc
            )
        )
        rows = list(__import__("csv").DictReader(__import__("io").StringIO(merged)))
        self.assertEqual(added, 0)
        self.assertEqual(duplicates_removed, 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ID partido"], "id-a")

if __name__=="__main__": unittest.main()
