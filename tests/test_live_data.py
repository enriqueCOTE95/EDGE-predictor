import unittest
from unittest.mock import patch, Mock
from live_data import load_live_matches, load_sync_state, load_historical_csv, _read_file, has_confirmed_final_score


class LiveDataTests(unittest.TestCase):
    def test_only_confirmed_final_statuses_allow_scores(self):
        for status in ("FINISHED", "AWARDED", "FT", "AET", "PEN", "AOT", "AWD", "WO"):
            with self.subTest(status=status):
                self.assertTrue(has_confirmed_final_score(status))

    def test_cancelled_postponed_and_unknown_statuses_do_not_allow_scores(self):
        for status in ("CANCELLED", "POSTPONED", "SCHEDULED", "TIMED", "LIVE", "", None, "UNKNOWN"):
            with self.subTest(status=status):
                self.assertFalse(has_confirmed_final_score(status))

    def test_branch_guard(self):
        with self.assertRaises(RuntimeError):
            _read_file("data/football_live_matches.csv", "token", "main")


    @patch("live_data.requests.get")
    def test_historical_csv_is_read_from_main(self, get):
        import base64
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "content": base64.b64encode(b"ID partido,Fecha UTC\\n1,2026-12-14T12:00:00Z\\n").decode(),
            "encoding": "base64",
        }
        get.return_value = response
        content = load_historical_csv("token", branch="edge-v2-development")
        self.assertIn("2026-12-14", content)
        self.assertEqual(get.call_args.kwargs["params"]["ref"], "main")

    @patch("live_data.requests.get")
    def test_load_csv_rows(self, get):
        content = "record_key,sport,home_team\nsource:football:1,football,Local\n"
        import base64
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"content": base64.b64encode(content.encode()).decode(), "encoding": "base64"}
        get.return_value = response
        rows = load_live_matches("token")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["home_team"], "Local")

    @patch("live_data.requests.get")
    def test_missing_file_is_empty(self, get):
        response = Mock()
        response.status_code = 404
        get.return_value = response
        self.assertEqual(load_live_matches("token"), [])

    @patch("live_data.requests.get")
    def test_state_json(self, get):
        import base64
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"content": base64.b64encode(b'{"records_total": 3}').decode(), "encoding": "base64"}
        get.return_value = response
        self.assertEqual(load_sync_state("token")["records_total"], 3)


if __name__ == "__main__":
    unittest.main()
