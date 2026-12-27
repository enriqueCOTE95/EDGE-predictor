import unittest
import pandas as pd

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest, _binary_metrics


class WalkForwardTests(unittest.TestCase):
    def test_only_scores_after_minimum_prior_sample(self):
        rows = [
            "ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,ID equipo visitante,Visitante,Estado,Goles local,Goles visitante"
        ]
        for i in range(6):
            rows.append(
                f"{i+1},2026-01-{i+1:02d}T12:00:00Z,Liga,LG,10,A,20,B,FINISHED,2,1"
            )
        rows.append("7,2026-01-07T12:00:00Z,Liga,LG,10,A,20,B,FINISHED,1,0")
        frame = parse_history_csv("\n".join(rows))
        result = walk_forward_backtest(frame, min_team_matches=5, min_competition_matches=5)
        self.assertEqual(result["matches_evaluated"], 2)
        self.assertEqual(result["rows_with_valid_date_and_score"], 7)
        self.assertEqual(result["matches_not_evaluated"], 5)
        self.assertEqual(
            result["skipped_reasons"]["insufficient_prior_competition_matches"], 5
        )
        self.assertEqual(result["method"], "strict_chronological_walk_forward")
        summary_only = walk_forward_backtest(
            frame, min_team_matches=5, min_competition_matches=5,
            include_predictions=False,
        )
        self.assertNotIn("predictions", summary_only)
        self.assertEqual(summary_only["matches_evaluated"], result["matches_evaluated"])
        self.assertLess(result["first_test_kickoff"], result["last_test_kickoff"])
        self.assertIn("scorelines", result)
        self.assertIn("markets", result)
        first_prediction = result["predictions"][0]
        self.assertAlmostEqual(first_prediction["home_rest_days"], 1.0)
        self.assertAlmostEqual(first_prediction["away_rest_days"], 1.0)
        self.assertEqual(first_prediction["home_matches_7d"], 5)
        self.assertEqual(first_prediction["away_matches_14d"], 5)
        self.assertIn("result_markets", result)
        self.assertIn("rolling_calibration", result)
        self.assertEqual(set(result["rolling_calibration"]["match_result_one_vs_rest"]), {"local", "empate", "visitante"})
        self.assertEqual(set(result["rolling_calibration"]["double_chance"]), {"1X", "X2", "12"})
        self.assertEqual(set(result["rolling_calibration"]["draw_no_bet_decisive"]), {"home", "away"})
        self.assertEqual(len(result["rolling_calibration"]["winning_margin"]), 9)
        self.assertEqual(set(result["result_markets"]["match_result"]), {"local", "empate", "visitante"})
        for outcome in result["result_markets"]["match_result"].values():
            self.assertIsNotNone(outcome["log_loss"])
            self.assertIsNotNone(outcome["brier"])
        self.assertEqual(set(result["result_markets"]["double_chance"]), {"1X", "X2", "12"})
        for market in result["result_markets"]["double_chance"].values():
            self.assertIsNotNone(market["log_loss"])
            self.assertIsNotNone(market["brier"])
        self.assertEqual(set(result["result_markets"]["draw_no_bet"]), {"home", "away"})
        for side in result["result_markets"]["draw_no_bet"].values():
            self.assertIsNotNone(side["settlement_3way"]["log_loss"])
            self.assertIsNotNone(side["settlement_3way"]["brier"])
            self.assertIsNotNone(side["decisive_only"]["log_loss"])
            self.assertIsNotNone(side["decisive_only"]["brier"])
        self.assertEqual(
            list(result["markets"]["total_goals"]),
            ["0.5", "1.0", "1.5", "2.0", "2.5", "3.0", "3.5", "4.0", "4.5", "5.0", "5.5", "6.0", "6.5", "7.0", "7.5"],
        )
        for line_key, line in result["markets"]["total_goals"].items():
            self.assertIsNotNone(line["over"]["log_loss"])
            self.assertIsNotNone(line["under"]["brier"])
            self.assertIsNotNone(line["push"]["log_loss"])
            self.assertEqual(
                sum(bucket["matches"] for bucket in line["over"]["calibration"]),
                sum(
                    not item["total_goal_markets"][line_key]["actual_push"]
                    for item in result["predictions"]
                ),
            )
        self.assertEqual(set(result["markets"]["team_goals"]), {"home", "away"})
        for side_name, side in result["markets"]["team_goals"].items():
            self.assertEqual(set(side), {
                "0.5", "1.0", "1.5", "2.0", "2.5", "3.0", "3.5",
                "4.0", "4.5", "5.0", "5.5", "6.0", "6.5", "7.0", "7.5"
            })
            for line_key, line in side.items():
                self.assertIsNotNone(line["push"]["brier"])
                self.assertIsNotNone(line["over"]["brier"])
                self.assertIsNotNone(line["under"]["log_loss"])
                decisive_matches = sum(
                    not item["team_goal_markets"][side_name][line_key]["actual_push"]
                    for item in result["predictions"]
                )
                self.assertEqual(
                    sum(bucket["matches"] for bucket in line["over"]["calibration"]),
                    decisive_matches,
                )
        self.assertEqual(
            set(result["markets"]["winning_margin"]),
            {"home_1", "home_2", "home_3", "home_4+", "draw", "away_1", "away_2", "away_3", "away_4+"},
        )
        for margin in result["markets"]["winning_margin"].values():
            self.assertEqual(sum(bucket["matches"] for bucket in margin["calibration"]), result["matches_evaluated"])
            self.assertIsNotNone(margin["brier"])
        self.assertIn("competition_breakdown_min_30", result)
        self.assertGreaterEqual(result["scorelines"]["top5_hit_rate"], 0)
        self.assertLessEqual(result["scorelines"]["top5_hit_rate"], 1)

    def test_simultaneous_matches_do_not_train_each_other(self):
        rows = [
            "ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,ID equipo visitante,Visitante,Estado,Goles local,Goles visitante"
        ]
        for i in range(5):
            rows.append(
                f"{i+1},2026-01-{i+1:02d}T12:00:00Z,Liga,LG,10,A,20,B,FINISHED,2,1"
            )
        rows.extend([
            "6,2026-01-06T12:00:00Z,Liga,LG,10,A,20,B,FINISHED,2,0",
            "7,2026-01-06T12:00:00Z,Liga,LG,10,A,20,B,FINISHED,0,0",
        ])
        frame = parse_history_csv("\n".join(rows))
        result = walk_forward_backtest(frame, min_team_matches=5, min_competition_matches=5)
        self.assertEqual(result["matches_evaluated"], 2)


    def test_recency_weighted_summary_gives_more_weight_to_recent_matches(self):
        from model_validation import _summary
        rows = [(0, 0)] * 9 + [(4, 2)]
        plain = _summary(rows, limit=10)
        weighted = _summary(rows, limit=10, recency_half_life=2)
        self.assertAlmostEqual(plain["gf"], 0.4)
        self.assertAlmostEqual(plain["ga"], 0.2)
        self.assertGreater(weighted["gf"], plain["gf"])
        self.assertGreater(weighted["ga"], plain["ga"])
        self.assertEqual(weighted["matches"], 10)

    def test_recency_weighted_summary_rejects_invalid_half_life(self):
        from model_validation import _summary
        with self.assertRaises(ValueError):
            _summary([(1, 0)] * 5, recency_half_life=0)

    def test_insufficient_history_returns_clear_reason(self):
        rows = [
            "ID partido,Fecha UTC,Competición,Código competición,ID equipo local,Local,ID equipo visitante,Visitante,Estado,Goles local,Goles visitante",
            "1,2026-01-01T12:00:00Z,Liga,LG,10,A,20,B,FINISHED,1,0",
        ]
        result = walk_forward_backtest(parse_history_csv("\n".join(rows)))
        self.assertEqual(result["matches_evaluated"], 0)
        self.assertIn("No hubo", result["reason"])

    def test_rolling_calibration_uses_only_prior_results(self):
        from model_validation import _rolling_calibrated_items
        rows = [{"p": 0.8, "y": 0} for _ in range(31)]
        calibrated = _rolling_calibrated_items(
            rows, "p", "y", min_bin_samples=30, prior_strength=50
        )
        # Los primeros 30 partidos no pueden usar su propio resultado ni el futuro.
        self.assertAlmostEqual(calibrated[0]["p"], 0.8)
        self.assertAlmostEqual(calibrated[29]["p"], 0.8)
        # El partido 31 usa únicamente los 30 resultados anteriores.
        self.assertAlmostEqual(calibrated[30]["p"], 0.5)

    def test_rolling_calibration_comparison_reports_out_of_sample_deltas(self):
        from model_validation import _rolling_calibration_comparison
        rows = [{"p": 0.8, "y": 0} for _ in range(40)]
        report = _rolling_calibration_comparison(rows, min_bin_samples=5, prior_strength=0)
        self.assertEqual(report["raw"]["accuracy"], 0.0)
        self.assertLess(report["rolling_calibrated"]["brier"], report["raw"]["brier"])
        self.assertLess(report["delta_brier"], 0)
        self.assertEqual(report["min_bin_samples"], 5)

    def test_binary_metrics_include_calibration_bins(self):
        rows = [
            {"p": 0.82, "y": 1},
            {"p": 0.78, "y": 0},
            {"p": 0.22, "y": 0},
            {"p": 0.18, "y": 0},
        ]
        result = _binary_metrics(rows, "p", "y")
        self.assertEqual(result["accuracy"], 0.75)
        self.assertEqual(sum(x["matches"] for x in result["calibration"]), 4)
        high = next(x for x in result["calibration"] if x["range"] == "75-80%")
        self.assertEqual(high["matches"], 1)
        self.assertEqual(high["observed_frequency"], 0.0)
        self.assertAlmostEqual(high["mean_probability"], 0.78)
        self.assertAlmostEqual(high["calibration_gap"], -0.78)
        self.assertEqual(sum(x["matches"] for x in result["calibration"]), 4)


if __name__ == "__main__":
    unittest.main()
