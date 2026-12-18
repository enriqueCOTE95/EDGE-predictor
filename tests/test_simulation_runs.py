import unittest

from simulation_runs import append_simulation_run, next_run_position


class SimulationRunsTests(unittest.TestCase):
    def test_five_runs_are_kept_in_one_cycle(self):
        doc = {"schema_version": 1, "sessions": {}}
        key = "fixture|poisson_raw|100000"
        for index in range(1, 6):
            self.assertEqual(next_run_position(doc, key), (1, index))
            doc = append_simulation_run(doc, key, {"seed": index})
        session = doc["sessions"][key]
        self.assertEqual(len(session["runs"]), 5)
        self.assertEqual([r["run_number"] for r in session["runs"]], [1, 2, 3, 4, 5])
        self.assertEqual(session["archives"], [])

    def test_sixth_run_archives_first_cycle_and_starts_again(self):
        doc = {"schema_version": 1, "sessions": {}}
        key = "fixture|two_band|100000"
        for index in range(1, 7):
            cycle, slot = next_run_position(doc, key)
            self.assertEqual((cycle, slot), (1, index) if index <= 5 else (2, 1))
            doc = append_simulation_run(doc, key, {"seed": index})
        session = doc["sessions"][key]
        self.assertEqual(session["cycle"], 2)
        self.assertEqual([r["run_number"] for r in session["runs"]], [1])
        self.assertEqual(len(session["archives"]), 1)
        self.assertEqual(len(session["archives"][0]["runs"]), 5)
        self.assertEqual([r["seed"] for r in session["archives"][0]["runs"]], [1, 2, 3, 4, 5])

    def test_different_fixture_model_and_simulation_count_are_separate(self):
        doc = {"schema_version": 1, "sessions": {}}
        doc = append_simulation_run(doc, "fixture|poisson_raw|100000", {"seed": 1})
        doc = append_simulation_run(doc, "fixture|two_band|100000", {"seed": 2})
        doc = append_simulation_run(doc, "fixture|poisson_raw|250000", {"seed": 3})
        self.assertEqual(len(doc["sessions"]), 3)

    def test_append_does_not_mutate_original_document(self):
        original = {"schema_version": 1, "sessions": {}}
        updated = append_simulation_run(original, "key", {"seed": 42})
        self.assertEqual(original["sessions"], {})
        self.assertEqual(len(updated["sessions"]["key"]["runs"]), 1)


if __name__ == "__main__":
    unittest.main()
