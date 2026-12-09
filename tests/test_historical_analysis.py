import unittest
import pandas as pd
from historical_analysis import parse_history_csv, team_history, summarize_team, competition_goal_average, competition_goal_averages

CSV = """ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,ID equipo visitante,Visitante,Estado,Goles local,Goles visitante
1,2026-12-01T18:00:00Z,Liga,LG,10,Club A,20,Club B,FINISHED,2,1
2,2026-12-03T18:00:00Z,Liga,LG,10,Club A,30,Club C,FINISHED,1,1
3,2026-12-06T18:00:00Z,Liga,LG,20,Club B,10,Club A,FINISHED,4,0
4,2026-12-08T18:00:00Z,Liga,LG,10,Club A,20,Club B,CANCELLED,0,0
"""

class HistoricalAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.frame = parse_history_csv(CSV)

    def test_excludes_future_and_non_finished(self):
        matches = team_history(self.frame, "10", "Club A", "2026-12-05T00:00:00Z")
        self.assertEqual(len(matches), 2)
        self.assertTrue((matches["kickoff_dt"] < pd.Timestamp("2026-12-05", tz="UTC")).all())

    def test_venue_split(self):
        home = team_history(self.frame, "10", "Club A", "2026-12-05T00:00:00Z", venue="home")
        away = team_history(self.frame, "10", "Club A", "2026-12-05T00:00:00Z", venue="away")
        self.assertEqual(len(home), 2)
        self.assertEqual(len(away), 0)

    def test_summary_and_competition_average(self):
        summary = summarize_team(team_history(self.frame, "10", "Club A", "2026-12-05T00:00:00Z"))
        self.assertEqual(summary["matches"], 2)
        self.assertEqual(summary["gf"], 1.5)
        avg, count = competition_goal_average(self.frame, "Liga", "2026-12-05T00:00:00Z", "LG")
        self.assertEqual(count, 2)
        self.assertEqual(avg, 1.25)
        home_avg, away_avg, split_count = competition_goal_averages(self.frame, "Liga", "2026-12-05T00:00:00Z", "LG")
        self.assertEqual(split_count, 2)
        self.assertEqual(home_avg, 1.5)
        self.assertEqual(away_avg, 1.0)

if __name__ == "__main__":
    unittest.main()
