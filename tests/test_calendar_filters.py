import unittest
import pandas as pd

from calendar_filters import filter_calendar_matches


class CalendarFilterTests(unittest.TestCase):
    def setUp(self):
        self.now = pd.Timestamp("2026-12-10T14:00:00Z")
        self.frame = pd.DataFrame([
            {"record_key": "old", "status": "TIMED", "kickoff_dt": "2026-12-09T18:00:00Z"},
            {"record_key": "future", "status": "TIMED", "kickoff_dt": "2026-12-10T18:00:00Z"},
            {"record_key": "scheduled", "status": "SCHEDULED", "kickoff_dt": "2026-12-11T18:00:00Z"},
            {"record_key": "live", "status": "IN_PLAY", "kickoff_dt": "2026-12-10T13:30:00Z"},
            {"record_key": "paused", "status": "PAUSED", "kickoff_dt": "2026-12-10T13:00:00Z"},
            {"record_key": "final", "status": "FINISHED", "kickoff_dt": "2026-12-09T20:00:00Z"},
            {"record_key": "postponed", "status": "POSTPONED", "kickoff_dt": "2026-12-10T16:00:00Z"},
        ])

    def test_upcoming_excludes_old_timed_matches(self):
        result = filter_calendar_matches(self.frame, "Próximos", self.now)
        self.assertEqual(set(result["record_key"]), {"future", "scheduled"})

    def test_live_only_uses_provider_live_status(self):
        result = filter_calendar_matches(self.frame, "En vivo", self.now)
        self.assertEqual(set(result["record_key"]), {"live", "paused"})

    def test_results_only_contains_final_matches(self):
        result = filter_calendar_matches(self.frame, "Resultados", self.now)
        self.assertEqual(set(result["record_key"]), {"final"})

    def test_all_keeps_every_match(self):
        result = filter_calendar_matches(self.frame, "Todos", self.now)
        self.assertEqual(len(result), len(self.frame))


if __name__ == "__main__":
    unittest.main()
