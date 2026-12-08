import unittest
from unittest.mock import patch, Mock
from live_data import load_live_matches, load_sync_state, _read_file


class LiveDataTests(unittest.TestCase):
    def test_branch_guard(self):
        with self.assertRaises(RuntimeError):
            _read_file("data/football_live_matches.csv", "token", "main")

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
