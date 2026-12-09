"""Validación walk-forward cronológica del modelo de fútbol."""
from __future__ import annotations

import math
from collections import defaultdict

import pandas as pd

from poisson_engine import predict_match


def _summary(rows, limit=10):
    sample = rows[-limit:]
    if not sample:
        return {"matches": 0, "gf": None, "ga": None}
    return {
        "matches": len(sample),
        "gf": sum(x[0] for x in sample) / len(sample),
        "ga": sum(x[1] for x in sample) / len(sample),
    }


def walk_forward_backtest(frame, *, min_team_matches=5, max_team_matches=10,
                          min_competition_matches=5):
    """Predice cada partido usando únicamente partidos con kickoff anterior.

    Partidos con el mismo kickoff se predicen antes de añadir cualquiera de ellos
    al historial, evitando contaminación entre encuentros simultáneos.
    """
    required = {
        "kickoff_dt", "home_goals", "away_goals", "ID equipo local",
        "ID equipo visitante", "Competición", "Código competición",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError("Faltan columnas para backtest: " + ", ".join(sorted(missing)))

    data = frame.dropna(subset=["kickoff_dt", "home_goals", "away_goals"]).copy()
    data = data.sort_values("kickoff_dt")
    team_home = defaultdict(list)
    team_away = defaultdict(list)
    comp_history = defaultdict(list)
    evaluated = []

    for kickoff, group in data.groupby("kickoff_dt", sort=True):
        pending_updates = []
        for _, row in group.iterrows():
            home_id = str(row["ID equipo local"]).strip()
            away_id = str(row["ID equipo visitante"]).strip()
            comp_code = str(row["Código competición"]).strip()
            comp_name = str(row["Competición"]).strip()
            comp_key = comp_code or comp_name
            if not home_id or not away_id or not comp_key:
                pending_updates.append(row)
                continue

            home_rows = team_home[home_id]
            away_rows = team_away[away_id]
            league_rows = comp_history[comp_key]
            if len(league_rows) >= min_competition_matches:
                league_home = sum(x[0] for x in league_rows) / len(league_rows)
                league_away = sum(x[1] for x in league_rows) / len(league_rows)
                prediction = predict_match(
                    _summary(home_rows, max_team_matches),
                    _summary(away_rows, max_team_matches),
                    league_home,
                    league_away,
                    min_team_matches=min_team_matches,
                )
                if prediction.get("available"):
                    hg, ag = int(row["home_goals"]), int(row["away_goals"])
                    actual = 0 if hg > ag else 1 if hg == ag else 2
                    probabilities = [
                        prediction["home_win"], prediction["draw"], prediction["away_win"]
                    ]
                    evaluated.append({
                        "kickoff": kickoff,
                        "actual_home_goals": hg,
                        "actual_away_goals": ag,
                        "predicted_home_goals": prediction["home_lambda"],
                        "predicted_away_goals": prediction["away_lambda"],
                        "probabilities": probabilities,
                        "actual_1x2": actual,
                    })
            pending_updates.append(row)

        # Aplicar resultados después de predecir todo el bloque temporal.
        for row in pending_updates:
            home_id = str(row["ID equipo local"]).strip()
            away_id = str(row["ID equipo visitante"]).strip()
            comp_code = str(row["Código competición"]).strip()
            comp_name = str(row["Competición"]).strip()
            comp_key = comp_code or comp_name
            if not home_id or not away_id or not comp_key:
                continue
            hg, ag = int(row["home_goals"]), int(row["away_goals"])
            team_home[home_id].append((hg, ag))
            team_away[away_id].append((ag, hg))
            comp_history[comp_key].append((hg, ag))

    if not evaluated:
        return {
            "matches_evaluated": 0,
            "reason": "No hubo partidos con muestra histórica mínima suficiente.",
        }

    eps = 1e-15
    log_losses, brier_scores, home_errors, away_errors = [], [], [], []
    correct, over_correct, btts_correct = 0, 0, 0
    for item in evaluated:
        probs = item["probabilities"]
        actual = item["actual_1x2"]
        log_losses.append(-math.log(max(eps, probs[actual])))
        brier_scores.append(sum((p - (1.0 if i == actual else 0.0)) ** 2
                                for i, p in enumerate(probs)))
        correct += int(max(range(3), key=lambda i: probs[i]) == actual)
        hg, ag = item["actual_home_goals"], item["actual_away_goals"]
        home_errors.append(abs(item["predicted_home_goals"] - hg))
        away_errors.append(abs(item["predicted_away_goals"] - ag))
        over_correct += int((item["predicted_home_goals"] + item["predicted_away_goals"] > 2.5)
                            == (hg + ag > 2.5))
        btts_correct += int((item["predicted_home_goals"] > 0 and item["predicted_away_goals"] > 0)
                            == (hg > 0 and ag > 0))

    n = len(evaluated)
    return {
        "matches_evaluated": n,
        "first_test_kickoff": str(evaluated[0]["kickoff"]),
        "last_test_kickoff": str(evaluated[-1]["kickoff"]),
        "log_loss_1x2": sum(log_losses) / n,
        "brier_1x2": sum(brier_scores) / n,
        "accuracy_1x2": correct / n,
        "mae_home_goals": sum(home_errors) / n,
        "mae_away_goals": sum(away_errors) / n,
        "accuracy_over_under_2_5_by_lambda": over_correct / n,
        "accuracy_btts_by_lambda": btts_correct / n,
        "predictions": evaluated,
        "method": "strict_chronological_walk_forward",
    }
