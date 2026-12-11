import unittest

from lineup_data_audit import extract_season_coverage


class LineupDataAuditTests(unittest.TestCase):
    def test_extracts_lineup_and_injury_coverage_by_season(self):
        payload = {
            "response": [{
                "league": {"id": 39, "name": "Premier League"},
                "seasons": [{
                    "year": 2025,
                    "start": "2025-08-01",
                    "end": "2026-05-31",
                    "current": True,
                    "coverage": {
                        "fixtures": {"lineups": True, "events": True},
                        "injuries": True,
                        "players": True,
                    },
                }],
            }]
        }
        rows = extract_season_coverage(payload, "PL")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["season"], 2025)
        self.assertTrue(rows[0]["lineups"])
        self.assertTrue(rows[0]["injuries"])
        self.assertFalse(rows[0]["statistics_fixtures"])

    def test_empty_response_returns_no_rows(self):
        self.assertEqual(extract_season_coverage({"response": []}, "PL"), [])

    def test_missing_coverage_defaults_to_false(self):
        rows = extract_season_coverage(
            {"response": [{"league": {"id": 39}, "seasons": [{"year": 2024}]}]},
            "PL",
        )
        self.assertFalse(rows[0]["lineups"])
        self.assertFalse(rows[0]["injuries"])


if __name__ == "__main__":
    unittest.main()

# Keep this parser test independent from the Streamlit runtime.
