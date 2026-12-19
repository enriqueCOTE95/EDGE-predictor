import unittest
from io import BytesIO

from openpyxl import load_workbook

from match_export import build_match_excel, build_match_pdf


class MatchExportTests(unittest.TestCase):
    def setUp(self):
        self.metadata = {
            "home_team": "Atalanta", "away_team": "Inter",
            "competition": "Serie A", "country": "Italia",
            "kickoff_mexico": "14/12/2026 12:00", "status": "SCHEDULED",
            "model_version": "Poisson experimental",
            "generated_at": "14/12/2026 11:00:00",
        }
        self.prediction = {
            "home_win": 0.4, "draw": 0.3, "away_win": 0.3,
            "double_chance_1x": 0.7, "double_chance_x2": 0.6,
            "double_chance_12": 0.7, "dnb_home_win_if_decisive": 0.57,
            "dnb_away_win_if_decisive": 0.43, "dnb_draw_refund": 0.3,
            "btts_yes": 0.55, "btts_no": 0.45,
            "home_lambda": 1.4, "away_lambda": 1.1, "expected_total": 2.5,
            "total_goals_markets": {
                "2.0": {"over": 0.40, "under": 0.30, "push": 0.30},
                "2.5": {"over": 0.45, "under": 0.55, "push": 0.0},
            },
            "team_goals_markets": {
                "home": {"0.5": {"over": 0.75, "under": 0.25}},
                "away": {"0.5": {"over": 0.65, "under": 0.35}},
            },
            "win_margin_markets": {
                "home": {"1": 0.2, "2": 0.1, "3": 0.05, "4+": 0.05},
                "draw": 0.3,
                "away": {"1": 0.15, "2": 0.1, "3": 0.03, "4+": 0.02},
            },
            "top_scorelines": [{"home": 1, "away": 1, "probability": 0.12}],
            "scoreline_matrix": [
                {"home": h, "away": a, "probability": 0.01}
                for h in range(7) for a in range(7)
            ],
        }

    def test_excel_contains_all_markets_and_compact_sheets(self):
        data = build_match_excel(self.metadata, self.prediction)
        workbook = load_workbook(BytesIO(data), read_only=False)
        self.assertEqual(workbook.sheetnames, ["Resumen", "Mercados", "Marcadores", "Matriz 0-6"])
        markets = list(workbook["Mercados"].values)
        self.assertTrue(any(row[0] == "Goles totales" for row in markets))
        self.assertTrue(any(row[1] == "Push / devolución 2.0" for row in markets))
        self.assertTrue(any(row[0] == "Margen" for row in markets))
        self.assertFalse(workbook["Mercados"].sheet_view.showGridLines)
        self.assertLessEqual(workbook["Mercados"].row_dimensions[2].height, 16)
        self.assertEqual(workbook["Resumen"].sheet_view.zoomScale, 90)

    def test_pdf_is_valid_and_compact_pdf_payload(self):
        data = build_match_pdf(self.metadata, self.prediction)
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreater(len(data), 1000)
        self.assertLess(len(data), 100000)


if __name__ == "__main__":
    unittest.main()
