from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CALIBRATION_SCRIPTS = (
    "scripts/run_joint_scoreline_calibration.py",
    "scripts/run_multiobjective_scoreline_calibration.py",
    "scripts/run_two_band_scoreline_calibration.py",
    "scripts/run_nested_calibration_selection.py",
    "scripts/run_stable_calibration_selection.py",
)


def test_calibration_audits_share_window_and_shrinkage_configuration():
    for relative_path in CALIBRATION_SCRIPTS:
        source = (ROOT / relative_path).read_text(encoding="utf-8")
        assert "max_team_matches=50" in source, relative_path
        assert "goal_shrinkage_strength=5" in source, relative_path
        assert "include_predictions=True" in source, relative_path
        assert '"team_history_window": 50' in source, relative_path
        assert '"goal_shrinkage_strength": 5.0' in source, relative_path
        assert "max_team_matches=10" not in source, relative_path
