import unittest

from poisson_engine import (
    derive_result_markets, estimate_expected_goals, predict_from_rates, predict_match,
)


class PoissonEngineTests(unittest.TestCase):
    def test_equal_rates_produce_symmetric_win_probabilities(self):
        result = predict_from_rates(1.4, 1.4)
        self.assertAlmostEqual(result["home_win"], result["away_win"], places=10)
        self.assertGreater(result["draw"], 0)
        self.assertAlmostEqual(
            result["home_win"] + result["draw"] + result["away_win"], 1.0, places=10
        )

    def test_higher_home_rate_increases_home_win_probability(self):
        low = predict_from_rates(0.8, 1.5)
        high = predict_from_rates(2.0, 1.5)
        self.assertGreater(high["home_win"], low["home_win"])

    def test_market_probabilities_are_bounded(self):
        result = predict_from_rates(1.7, 1.1)
        for key in ("home_win", "draw", "away_win", "over_2_5", "under_2_5", "btts_yes", "btts_no"):
            self.assertGreaterEqual(result[key], 0)
            self.assertLessEqual(result[key], 1)
        self.assertAlmostEqual(result["over_2_5"] + result["under_2_5"], 1.0)
        self.assertEqual(
            list(result["total_goals_markets"]),
            ["0.5", "1.0", "1.5", "2.0", "2.5", "3.0", "3.5", "4.0", "4.5", "5.0", "5.5", "6.0", "6.5", "7.0", "7.5"],
        )
        for line, market in result["total_goals_markets"].items():
            self.assertAlmostEqual(market["over"] + market["under"] + market["push"], 1.0)
            if float(line).is_integer():
                self.assertGreater(market["push"], 0)
            else:
                self.assertAlmostEqual(market["push"], 0.0)
        self.assertGreater(
            result["total_goals_markets"]["0.5"]["over"],
            result["total_goals_markets"]["3.5"]["over"],
        )
        self.assertGreater(
            result["total_goals_markets"]["3.5"]["under"],
            result["total_goals_markets"]["0.5"]["under"],
        )

    def test_requires_minimum_venue_sample(self):
        home = {"matches": 4, "gf": 1.8, "ga": 1.0}
        away = {"matches": 8, "gf": 1.2, "ga": 1.5}
        self.assertIsNone(estimate_expected_goals(home, away, 1.5, 1.1))
        self.assertFalse(predict_match(home, away, 1.5, 1.1)["available"])

    def test_estimates_lambdas_from_relative_strength(self):
        home = {"matches": 8, "gf": 2.0, "ga": 1.0}
        away = {"matches": 8, "gf": 1.0, "ga": 2.0}
        rates = estimate_expected_goals(home, away, 1.5, 1.1)
        self.assertAlmostEqual(rates["home_lambda"], 2.0 * 2.0 / 1.5)
        self.assertAlmostEqual(rates["away_lambda"], 1.0 * 1.0 / 1.1)


    def test_double_chance_and_draw_no_bet_probabilities(self):
        markets = derive_result_markets(0.50, 0.25, 0.25)
        self.assertAlmostEqual(markets["double_chance_1x"], 0.75)
        self.assertAlmostEqual(markets["double_chance_x2"], 0.50)
        self.assertAlmostEqual(markets["double_chance_12"], 0.75)
        self.assertAlmostEqual(markets["dnb_home_win"], 0.50)
        self.assertAlmostEqual(markets["dnb_draw_refund"], 0.25)
        self.assertAlmostEqual(markets["dnb_away_loss"], 0.25)
        self.assertAlmostEqual(markets["dnb_home_win_if_decisive"], 2/3)
        self.assertAlmostEqual(markets["dnb_away_win_if_decisive"], 1/3)

    def test_result_markets_are_returned_by_poisson_prediction(self):
        result = predict_from_rates(1.8, 1.0)
        self.assertAlmostEqual(
            result["double_chance_1x"], result["home_win"] + result["draw"]
        )
        self.assertAlmostEqual(
            result["double_chance_x2"], result["draw"] + result["away_win"]
        )
        self.assertAlmostEqual(
            result["double_chance_12"], result["home_win"] + result["away_win"]
        )

    def test_result_markets_reject_invalid_probabilities(self):
        with self.assertRaises(ValueError):
            derive_result_markets(0.6, 0.3, 0.2)

    def test_team_totals_exact_scorelines_and_margins_are_coherent(self):
        result = predict_from_rates(1.6, 1.1)
        for side in ('home', 'away'):
            for market in result['team_goals_markets'][side].values():
                self.assertAlmostEqual(market['over'] + market['under'] + market['push'], 1.0)
        matrix = result['scoreline_matrix']
        self.assertAlmostEqual(sum(item['probability'] for item in matrix), 1.0, places=9)
        matrix_home = sum(item['probability'] for item in matrix if item['home'] > item['away'])
        matrix_draw = sum(item['probability'] for item in matrix if item['home'] == item['away'])
        matrix_away = sum(item['probability'] for item in matrix if item['home'] < item['away'])
        self.assertAlmostEqual(matrix_home, result['home_win'], places=9)
        self.assertAlmostEqual(matrix_draw, result['draw'], places=9)
        self.assertAlmostEqual(matrix_away, result['away_win'], places=9)
        self.assertEqual(len(result['exact_scorelines']), 49)
        margin_total = sum(result['win_margin_markets']['home'].values()) + result['win_margin_markets']['draw'] + sum(result['win_margin_markets']['away'].values())
        self.assertAlmostEqual(margin_total, 1.0, places=9)

    def test_integer_total_lines_separate_over_under_and_push(self):
        result = predict_from_rates(1.4, 1.1)
        for line in ("2.0", "3.0"):
            market = result["total_goals_markets"][line]
            self.assertGreater(market["push"], 0)
            self.assertAlmostEqual(market["over"] + market["under"] + market["push"], 1.0)
        self.assertAlmostEqual(result["total_goals_markets"]["2.5"]["push"], 0.0)

    def test_rejects_invalid_or_extreme_rates(self):
        with self.assertRaises(ValueError):
            predict_from_rates(0, 1.2)
        with self.assertRaises(ValueError):
            predict_from_rates(7.0, 1.2)


    def test_all_markets_are_aggregated_from_one_coherent_score_matrix(self):
        # Cubre expectativas bajas, medias y altas dentro del rango admitido.
        for home_rate, away_rate in ((0.2, 0.3), (0.8, 2.1), (1.5, 1.5), (3.8, 4.5), (5.0, 5.0)):
            with self.subTest(home_rate=home_rate, away_rate=away_rate):
                result = predict_from_rates(home_rate, away_rate)
                matrix = result["scoreline_matrix"]
                self.assertAlmostEqual(sum(x["probability"] for x in matrix), 1.0, places=10)

                p_home = sum(x["probability"] for x in matrix if x["home"] > x["away"])
                p_draw = sum(x["probability"] for x in matrix if x["home"] == x["away"])
                p_away = sum(x["probability"] for x in matrix if x["home"] < x["away"])
                self.assertAlmostEqual(p_home, result["home_win"], places=10)
                self.assertAlmostEqual(p_draw, result["draw"], places=10)
                self.assertAlmostEqual(p_away, result["away_win"], places=10)

                p_btts = sum(x["probability"] for x in matrix if x["home"] > 0 and x["away"] > 0)
                self.assertAlmostEqual(p_btts, result["btts_yes"], places=10)
                self.assertAlmostEqual(result["btts_yes"] + result["btts_no"], 1.0, places=10)

                for line, market in result["total_goals_markets"].items():
                    value = float(line)
                    cutoff = int(value)
                    if value.is_integer():
                        under = sum(x["probability"] for x in matrix if x["home"] + x["away"] < value)
                        push = sum(x["probability"] for x in matrix if x["home"] + x["away"] == value)
                    else:
                        under = sum(x["probability"] for x in matrix if x["home"] + x["away"] <= cutoff)
                        push = 0.0
                    self.assertAlmostEqual(market["under"], under, places=10)
                    self.assertAlmostEqual(market["push"], push, places=10)
                    self.assertAlmostEqual(market["over"] + market["under"] + market["push"], 1.0, places=10)

                for side, field in (("home", "home"), ("away", "away")):
                    for line, market in result["team_goals_markets"][side].items():
                        value = float(line)
                        cutoff = int(value)
                        if value.is_integer():
                            under = sum(x["probability"] for x in matrix if x[field] < value)
                            push = sum(x["probability"] for x in matrix if x[field] == value)
                        else:
                            under = sum(x["probability"] for x in matrix if x[field] <= cutoff)
                            push = 0.0
                        self.assertAlmostEqual(market["under"], under, places=10)
                        self.assertAlmostEqual(market["push"], push, places=10)
                        self.assertAlmostEqual(market["over"] + market["under"] + market["push"], 1.0, places=10)

                self.assertAlmostEqual(
                    result["double_chance_1x"] + result["double_chance_away_win"],
                    1.0, places=10
                ) if "double_chance_away_win" in result else self.assertAlmostEqual(
                    result["double_chance_1x"] + result["double_chance_x2"] - result["draw"],
                    1.0, places=10
                )
                self.assertAlmostEqual(
                    result["double_chance_1x"], result["home_win"] + result["draw"], places=10
                )
                self.assertAlmostEqual(
                    result["double_chance_x2"], result["draw"] + result["away_win"], places=10
                )
                self.assertAlmostEqual(
                    result["double_chance_12"], result["home_win"] + result["away_win"], places=10
                )
                self.assertAlmostEqual(
                    result["dnb_home_win_if_decisive"] + result["dnb_away_win_if_decisive"],
                    1.0, places=10
                )
                self.assertAlmostEqual(
                    result["dnb_home_win_if_decisive"],
                    result["home_win"] / (result["home_win"] + result["away_win"]), places=10
                )
                margin_total = (
                    sum(result["win_margin_markets"]["home"].values())
                    + result["win_margin_markets"]["draw"]
                    + sum(result["win_margin_markets"]["away"].values())
                )
                self.assertAlmostEqual(margin_total, 1.0, places=10)


    def test_goal_shrinkage_pulls_extreme_rates_toward_league_average(self):
        home = {"matches": 5, "gf": 2.8, "ga": 2.6}
        away = {"matches": 5, "gf": 1.7, "ga": 2.6}
        raw = estimate_expected_goals(home, away, 1.5, 1.1)
        smoothed = estimate_expected_goals(
            home, away, 1.5, 1.1, shrinkage_strength=10
        )
        self.assertGreater(raw["home_lambda"], smoothed["home_lambda"])
        self.assertGreater(smoothed["home_lambda"], 1.5)
        self.assertLess(raw["away_lambda"], smoothed["away_lambda"])
        self.assertLess(smoothed["away_lambda"], 1.1)

    def test_zero_goal_shrinkage_preserves_existing_estimate(self):
        home = {"matches": 8, "gf": 2.0, "ga": 1.0}
        away = {"matches": 8, "gf": 1.0, "ga": 2.0}
        old = estimate_expected_goals(home, away, 1.5, 1.1)
        explicit_zero = estimate_expected_goals(
            home, away, 1.5, 1.1, shrinkage_strength=0
        )
        self.assertEqual(old["home_lambda"], explicit_zero["home_lambda"])
        self.assertEqual(old["away_lambda"], explicit_zero["away_lambda"])

    def test_goal_shrinkage_rejects_negative_strength(self):
        home = {"matches": 8, "gf": 2.0, "ga": 1.0}
        away = {"matches": 8, "gf": 1.0, "ga": 2.0}
        with self.assertRaises(ValueError):
            estimate_expected_goals(home, away, 1.5, 1.1, shrinkage_strength=-1)


if __name__ == "__main__":
    unittest.main()
