"""Validación walk-forward cronológica y sin fuga de información."""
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


def _scores(probabilities, actual):
    eps = 1e-15
    return (
        -math.log(max(eps, probabilities[actual])),
        sum((p - (1.0 if i == actual else 0.0)) ** 2
            for i, p in enumerate(probabilities)),
        int(max(range(3), key=lambda i: probabilities[i]) == actual),
    )


def walk_forward_backtest(frame, *, min_team_matches=5, max_team_matches=10,
                          min_competition_matches=5, baseline_alpha=1.0):
    """Predice cada partido solo con partidos anteriores.

    El baseline es la frecuencia histórica 1X2 de la competición, suavizada
    con Laplace. Los partidos simultáneos se predicen antes de actualizar
    cualquier historial del mismo kickoff.
    """
    required = {
        "kickoff_dt", "home_goals", "away_goals", "ID equipo local",
        "ID equipo visitante", "Competición", "Código competición",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError("Faltan columnas para backtest: " + ", ".join(sorted(missing)))
    if baseline_alpha <= 0:
        raise ValueError("baseline_alpha debe ser positivo.")

    data = frame.dropna(subset=["kickoff_dt", "home_goals", "away_goals"]).copy()
    data = data.sort_values("kickoff_dt")
    team_home, team_away = defaultdict(list), defaultdict(list)
    comp_history = defaultdict(list)
    comp_outcomes = defaultdict(lambda: [0, 0, 0])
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

            hg, ag = int(row["home_goals"]), int(row["away_goals"])
            actual = 0 if hg > ag else 1 if hg == ag else 2
            counts = comp_outcomes[comp_key]
            alpha = baseline_alpha
            baseline_probs = [
                (counts[i] + alpha) / (sum(counts) + 3 * alpha)
                for i in range(3)
            ]
            league_rows = comp_history[comp_key]
            if (len(league_rows) >= min_competition_matches
                    and len(team_home[home_id]) >= min_team_matches
                    and len(team_away[away_id]) >= min_team_matches):
                league_home = sum(x[0] for x in league_rows) / len(league_rows)
                league_away = sum(x[1] for x in league_rows) / len(league_rows)
                prediction = predict_match(
                    _summary(team_home[home_id], max_team_matches),
                    _summary(team_away[away_id], max_team_matches),
                    league_home, league_away,
                    min_team_matches=min_team_matches,
                )
                if prediction.get("available"):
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
                        "baseline_probabilities": baseline_probs,
                        "predicted_over_2_5": prediction["over_2_5"],
                        "predicted_btts_yes": prediction["btts_yes"],
                        "actual_1x2": actual,
                    })
            pending_updates.append(row)

        # No entrenar con otro partido que comparte el mismo kickoff.
        for row in pending_updates:
            home_id = str(row["ID equipo local"]).strip()
            away_id = str(row["ID equipo visitante"]).strip()
            comp_code = str(row["Código competición"]).strip()
            comp_name = str(row["Competición"]).strip()
            comp_key = comp_code or comp_name
            if not home_id or not away_id or not comp_key:
                continue
            hg, ag = int(row["home_goals"]), int(row["away_goals"])
            outcome = 0 if hg > ag else 1 if hg == ag else 2
            team_home[home_id].append((hg, ag))
            team_away[away_id].append((ag, hg))
            comp_history[comp_key].append((hg, ag))
            comp_outcomes[comp_key][outcome] += 1

    if not evaluated:
        return {
            "matches_evaluated": 0,
            "reason": "No hubo partidos con muestra histórica mínima suficiente.",
            "method": "strict_chronological_walk_forward",
        }

    model_ll, model_brier, model_correct = [], [], 0
    base_ll, base_brier, base_correct = [], [], 0
    home_errors, away_errors, over_correct, btts_correct = [], [], 0, 0
    for item in evaluated:
        actual = item["actual_1x2"]
        ll, bs, correct = _scores(item["probabilities"], actual)
        model_ll.append(ll)
        model_brier.append(bs)
        model_correct += correct
        ll, bs, correct = _scores(item["baseline_probabilities"], actual)
        base_ll.append(ll)
        base_brier.append(bs)
        base_correct += correct

        hg, ag = item["actual_home_goals"], item["actual_away_goals"]
        home_errors.append(abs(item["predicted_home_goals"] - hg))
        away_errors.append(abs(item["predicted_away_goals"] - ag))
        over_correct += int((item["predicted_over_2_5"] >= 0.5) == (hg + ag > 2.5))
        btts_correct += int((item["predicted_btts_yes"] >= 0.5) == (hg > 0 and ag > 0))

    n = len(evaluated)
    return {
        "matches_evaluated": n,
        "first_test_kickoff": str(evaluated[0]["kickoff"]),
        "last_test_kickoff": str(evaluated[-1]["kickoff"]),
        "model_1x2": {
            "log_loss": sum(model_ll) / n,
            "brier": sum(model_brier) / n,
            "accuracy": model_correct / n,
        },
        "baseline_1x2": {
            "log_loss": sum(base_ll) / n,
            "brier": sum(base_brier) / n,
            "accuracy": base_correct / n,
            "description": "Frecuencia 1X2 previa de la competición con suavizado Laplace.",
        },
        "mae_home_goals": sum(home_errors) / n,
        "mae_away_goals": sum(away_errors) / n,
        "accuracy_over_under_2_5": over_correct / n,
        "accuracy_btts": btts_correct / n,
        "predictions": evaluated,
        "method": "strict_chronological_walk_forward",
    }
