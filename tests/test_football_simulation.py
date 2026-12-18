import unittest

from football_simulation import exact_distribution, simulate_scoreline_matrix


MATRIX = [
    {"home": 0, "away": 0, "probability": 0.10},
    {"home": 1, "away": 0, "probability": 0.20},
    {"home": 0, "away": 1, "probability": 0.10},
    {"home": 1, "away": 1, "probability": 0.25},
    {"home": 2, "away": 1, "probability": 0.20},
    {"home": 1, "away": 2, "probability": 0.15},
]


class FootballSimulationTests(unittest.TestCase):
    def test_exact_distribution_is_coherent(self):
        result = exact_distribution(MATRIX)
        self.assertAlmostEqual(result["home_win"], 0.40)
        self.assertAlmostEqual(result["draw"], 0.35)
        self.assertAlmostEqual(result["away_win"], 0.25)
        self.assertAlmostEqual(result["home_win"] + result["draw"] + result["away_win"], 1.0)
        self.assertAlmostEqual(result["btts_yes"] + result["btts_no"], 1.0)
        self.assertAlmostEqual(result["over_2_5"] + result["under_2_5"], 1.0)
        self.assertEqual(result["top_scorelines"][0]["home"], 1)
        self.assertEqual(result["top_scorelines"][0]["away"], 1)

    def test_seed_makes_simulation_reproducible(self):
        first = simulate_scoreline_matrix(MATRIX, simulations=5000, seed=42)
        second = simulate_scoreline_matrix(MATRIX, simulations=5000, seed=42)
        self.assertEqual(first, second)

    def test_simulation_converges_toward_exact_probabilities(self):
        result = simulate_scoreline_matrix(MATRIX, simulations=100_000, seed=7)
        mc = result["monte_carlo"]
        exact = result["exact"]
        self.assertLess(abs(mc["home_win"]["probability"] - exact["home_win"]), 0.01)
        self.assertLess(abs(mc["draw"]["probability"] - exact["draw"]), 0.01)
        self.assertLess(abs(mc["away_win"]["probability"] - exact["away_win"]), 0.01)
        self.assertLess(abs(mc["btts_yes"]["probability"] - exact["btts_yes"]), 0.01)
        frequencies = mc["scoreline_frequencies"]
        self.assertEqual(sum(item["count"] for item in frequencies.values()), 100_000)
        self.assertAlmostEqual(sum(item["frequency"] for item in frequencies.values()), 1.0)

    def test_rejects_invalid_distribution(self):
        with self.assertRaises(ValueError):
            exact_distribution([{"home": 0, "away": 0, "probability": 0.8}])
        with self.assertRaises(ValueError):
            simulate_scoreline_matrix(MATRIX, simulations=0)


if __name__ == "__main__":
    unittest.main()
