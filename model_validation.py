"""Validación walk-forward cronológica, métricas probabilísticas y auditoría."""
from __future__ import annotations

import math
from collections import defaultdict

import pandas as pd

from poisson_engine import predict_match


def _summary(rows, limit=10, recency_half_life=None):
    sample = rows[-limit:]
    if not sample:
        return {"matches": 0, "gf": None, "ga": None}
    if recency_half_life is None:
        weights = [1.0] * len(sample)
    else:
        if not math.isfinite(float(recency_half_life)) or recency_half_life <= 0:
            raise ValueError("recency_half_life debe ser positivo o None.")
        # La observación más reciente pesa 1; cada half-life de antigüedad reduce el peso a la mitad.
        weights = [2.0 ** (-age / float(recency_half_life))
                   for age in range(len(sample) - 1, -1, -1)]
    total_weight = sum(weights)
    return {
        "matches": len(sample),
        "gf": sum(x[0] * w for x, w in zip(sample, weights)) / total_weight,
        "ga": sum(x[1] * w for x, w in zip(sample, weights)) / total_weight,
    }


def _scores(probabilities, actual):
    eps = 1e-15
    return (
        -math.log(max(eps, probabilities[actual])),
        sum((p - (1.0 if i == actual else 0.0)) ** 2
            for i, p in enumerate(probabilities)),
        int(max(range(3), key=lambda i: probabilities[i]) == actual),
    )


def _binary_metrics(items, probability_key, actual_key):
    if not items:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None, "calibration": []}
    eps = 1e-15
    losses, briers, correct = [], [], 0
    bins = defaultdict(list)
    for item in items:
        p = min(1 - eps, max(eps, float(item[probability_key])))
        y = int(item[actual_key])
        losses.append(-(y * math.log(p) + (1 - y) * math.log(1 - p)))
        briers.append((p - y) ** 2)
        correct += int((p >= 0.5) == bool(y))
        bucket = min(19, int(p * 20))
        bins[bucket].append((p, y))
    calibration = []
    for bucket in range(20):
        values = bins.get(bucket, [])
        if values:
            mean_probability = sum(x[0] for x in values) / len(values)
            observed_frequency = sum(x[1] for x in values) / len(values)
            calibration.append({
                "range": f"{bucket * 5}-{(bucket + 1) * 5}%",
                "lower_bound": bucket * 0.05,
                "upper_bound": (bucket + 1) * 0.05,
                "matches": len(values),
                "mean_probability": mean_probability,
                "observed_frequency": observed_frequency,
                "calibration_gap": observed_frequency - mean_probability,
                "absolute_calibration_error": abs(observed_frequency - mean_probability),
            })
    n = len(items)
    return {
        "matches": n,
        "log_loss": sum(losses) / n,
        "brier": sum(briers) / n,
        "accuracy": correct / n,
        "calibration": calibration,
    }


def _multiclass_metrics(items, probability_key, actual_key):
    """Métricas para mercados con tres desenlaces mutuamente excluyentes."""
    if not items:
        return {"log_loss": None, "brier": None, "accuracy": None}
    eps = 1e-15
    losses, briers, correct = [], [], 0
    for item in items:
        probabilities = [max(eps, float(x)) for x in item[probability_key]]
        total = sum(probabilities)
        probabilities = [x / total for x in probabilities]
        actual = int(item[actual_key])
        losses.append(-math.log(probabilities[actual]))
        briers.append(sum(
            (p - (1.0 if i == actual else 0.0)) ** 2
            for i, p in enumerate(probabilities)
        ))
        correct += int(max(range(len(probabilities)), key=lambda i: probabilities[i]) == actual)
    n = len(items)
    return {
        "log_loss": sum(losses) / n,
        "brier": sum(briers) / n,
        "accuracy": correct / n,
    }


def _rolling_calibrated_items(items, probability_key, actual_key, *,
                             min_bin_samples=30, prior_strength=50.0):
    """Calibra en secuencia: cada partido usa únicamente errores anteriores.

    Agrupa probabilidades por deciles y aplica suavizado hacia la probabilidad
    original para evitar ajustes extremos con muestras pequeñas.
    """
    if min_bin_samples < 1 or prior_strength < 0:
        raise ValueError("Parámetros de calibración inválidos.")
    bins = defaultdict(list)
    calibrated = []
    for item in items:
        raw_p = min(1.0, max(0.0, float(item[probability_key])))
        actual = int(item[actual_key])
        bucket = min(9, int(raw_p * 10))
        prior = bins[bucket]
        if len(prior) >= min_bin_samples:
            successes = sum(prior)
            adjusted = (successes + prior_strength * raw_p) / (
                len(prior) + prior_strength
            )
        else:
            adjusted = raw_p
        calibrated.append({"p": adjusted, "y": actual})
        # El resultado actual se incorpora después de calibrar este partido.
        bins[bucket].append(actual)
    return calibrated



def _rolling_calibration_comparison(items, probability_key="p", actual_key="y", *,
                                   min_bin_samples=30, prior_strength=50.0):
    """Compara probabilidades originales contra calibración estrictamente online."""
    raw = _binary_metrics(items, probability_key, actual_key)
    calibrated_items = _rolling_calibrated_items(
        items, probability_key, actual_key,
        min_bin_samples=min_bin_samples, prior_strength=prior_strength,
    )
    calibrated = _binary_metrics(calibrated_items, "p", "y")
    return {
        "raw": raw,
        "rolling_calibrated": calibrated,
        "delta_log_loss": (calibrated["log_loss"] - raw["log_loss"]
                           if raw["log_loss"] is not None else None),
        "delta_brier": (calibrated["brier"] - raw["brier"]
                        if raw["brier"] is not None else None),
        "delta_accuracy": (calibrated["accuracy"] - raw["accuracy"]
                           if raw["accuracy"] is not None else None),
        "min_bin_samples": min_bin_samples,
        "prior_strength": prior_strength,
    }

def _competition_metrics(items):
    groups = defaultdict(list)
    for item in items:
        groups[(item["competition_code"], item["competition"])].append(item)
    report = []
    for (code, name), rows in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        n = len(rows)
        if n < 30:
            continue
        ll, bs, correct = [], [], 0
        for item in rows:
            score = _scores(item["probabilities"], item["actual_1x2"])
            ll.append(score[0])
            bs.append(score[1])
            correct += score[2]
        report.append({
            "competition_code": code,
            "competition": name,
            "matches": n,
            "accuracy_1x2": correct / n,
            "log_loss_1x2": sum(ll) / n,
            "top_scoreline_hit_rate": sum(x["top5_scoreline_hit"] for x in rows) / n,
        })
    return report


def walk_forward_backtest(frame, *, min_team_matches=5, max_team_matches=10,
                          min_competition_matches=5, baseline_alpha=1.0,
                          max_goals=10, team_recency_half_life=None,
                          goal_shrinkage_strength=0.0, evaluation_match_keys=None,
                          include_predictions=False):
    """Predice cada partido solo con partidos anteriores.

    Los partidos simultáneos se predicen antes de actualizar el historial.
    Las probabilidades exactas de marcador se calculan con Poisson sin truncar.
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
    # Historial cronológico global por equipo para variables de descanso y congestión.
    team_match_times = defaultdict(list)
    comp_history = defaultdict(list)
    comp_outcomes = defaultdict(lambda: [0, 0, 0])
    evaluated = []
    skipped = defaultdict(int)

    for kickoff, group in data.groupby("kickoff_dt", sort=True):
        pending_updates = []
        for _, row in group.iterrows():
            home_id = str(row["ID equipo local"]).strip()
            away_id = str(row["ID equipo visitante"]).strip()
            comp_code = str(row["Código competición"]).strip()
            comp_name = str(row["Competición"]).strip()
            comp_key = comp_code or comp_name
            if not home_id or not away_id:
                skipped["missing_team_id"] += 1
                pending_updates.append(row)
                continue
            if not comp_key:
                skipped["missing_competition_id_or_name"] += 1
                pending_updates.append(row)
                continue

            hg, ag = int(row["home_goals"]), int(row["away_goals"])
            # Solo se consultan encuentros estrictamente anteriores al kickoff actual.
            def _load_context(team_id):
                previous = team_match_times[team_id]
                elapsed_days = [
                    (kickoff - prior).total_seconds() / 86400.0
                    for prior in previous
                    if prior < kickoff
                ]
                return {
                    "rest_days": min(elapsed_days) if elapsed_days else None,
                    "matches_7d": sum(days <= 7 for days in elapsed_days),
                    "matches_14d": sum(days <= 14 for days in elapsed_days),
                    "matches_30d": sum(days <= 30 for days in elapsed_days),
                }
            home_load = _load_context(home_id)
            away_load = _load_context(away_id)
            actual = 0 if hg > ag else 1 if hg == ag else 2
            counts = comp_outcomes[comp_key]
            baseline_probs = [
                (counts[i] + baseline_alpha) / (sum(counts) + 3 * baseline_alpha)
                for i in range(3)
            ]
            league_rows = comp_history[comp_key]
            if len(league_rows) < min_competition_matches:
                skipped["insufficient_prior_competition_matches"] += 1
            elif len(team_home[home_id]) < min_team_matches:
                skipped["insufficient_prior_home_team_matches"] += 1
            elif len(team_away[away_id]) < min_team_matches:
                skipped["insufficient_prior_away_team_matches"] += 1
            else:
                league_home = sum(x[0] for x in league_rows) / len(league_rows)
                league_away = sum(x[1] for x in league_rows) / len(league_rows)
                prediction = predict_match(
                    _summary(team_home[home_id], max_team_matches, team_recency_half_life),
                    _summary(team_away[away_id], max_team_matches, team_recency_half_life),
                    league_home, league_away,
                    min_team_matches=min_team_matches,
                    max_goals=max_goals,
                    goal_shrinkage_strength=goal_shrinkage_strength,
                )
                match_key = (str(kickoff), home_id, away_id, comp_code or comp_name)
                if prediction.get("available") and (
                    evaluation_match_keys is None or match_key in evaluation_match_keys
                ):
                    probabilities = [
                        prediction["home_win"], prediction["draw"], prediction["away_win"]
                    ]
                    lam_h, lam_a = prediction["home_lambda"], prediction["away_lambda"]
                    exact_probability = (
                        math.exp(-lam_h) * lam_h ** hg / math.factorial(hg)
                        * math.exp(-lam_a) * lam_a ** ag / math.factorial(ag)
                    )
                    top_scores = prediction["top_scorelines"]
                    top5_hit = any(s["home"] == hg and s["away"] == ag for s in top_scores)
                    top1 = top_scores[0]
                    evaluated.append({
                        "kickoff": kickoff,
                        "home_team_id": home_id,
                        "away_team_id": away_id,
                        "competition_code": comp_code,
                        "competition": comp_name,
                        "home_rest_days": home_load["rest_days"],
                        "away_rest_days": away_load["rest_days"],
                        "home_matches_7d": home_load["matches_7d"],
                        "away_matches_7d": away_load["matches_7d"],
                        "home_matches_14d": home_load["matches_14d"],
                        "away_matches_14d": away_load["matches_14d"],
                        "home_matches_30d": home_load["matches_30d"],
                        "away_matches_30d": away_load["matches_30d"],
                        "actual_home_goals": hg,
                        "actual_away_goals": ag,
                        "predicted_home_goals": lam_h,
                        "predicted_away_goals": lam_a,
                        "probabilities": probabilities,
                        "double_chance": {
                            "1X": {"p": probabilities[0] + probabilities[1], "y": int(actual in (0, 1))},
                            "X2": {"p": probabilities[1] + probabilities[2], "y": int(actual in (1, 2))},
                            "12": {"p": probabilities[0] + probabilities[2], "y": int(actual in (0, 2))},
                        },
                        "dnb": {
                            "home": {
                                "probabilities": probabilities,
                                "actual": 0 if actual == 0 else 1 if actual == 1 else 2,
                            },
                            "away": {
                                "probabilities": [probabilities[2], probabilities[1], probabilities[0]],
                                "actual": 0 if actual == 2 else 1 if actual == 1 else 2,
                            },
                        },
                        "baseline_probabilities": baseline_probs,
                        "predicted_over_2_5": prediction["over_2_5"],
                        "actual_over_2_5": int(hg + ag >= 3),
                        "predicted_btts_yes": prediction["btts_yes"],
                        "actual_btts_yes": int(hg > 0 and ag > 0),
                        "total_goal_markets": {
                            line: {
                                "over_win_probability": values["over"],
                                "under_win_probability": values["under"],
                                "over_probability": (
                                    values["over"] / max(1e-15, values["over"] + values["under"])
                                    if float(line).is_integer() else values["over"]
                                ),
                                "under_probability": (
                                    values["under"] / max(1e-15, values["over"] + values["under"])
                                    if float(line).is_integer() else values["under"]
                                ),
                                "push_probability": values.get("push", 0.0),
                                "actual_over": int(hg + ag > float(line)),
                                "actual_under": int(hg + ag < float(line)),
                                "actual_push": int(float(line).is_integer() and hg + ag == int(float(line))),
                            }
                            for line, values in prediction["total_goals_markets"].items()
                        },
                        "team_goal_markets": {
                            side: {
                                line: {
                                    "over_win_probability": values["over"],
                                    "under_win_probability": values["under"],
                                    "over_probability": (
                                        values["over"] / max(1e-15, values["over"] + values["under"])
                                        if float(line).is_integer() else values["over"]
                                    ),
                                    "under_probability": (
                                        values["under"] / max(1e-15, values["over"] + values["under"])
                                        if float(line).is_integer() else values["under"]
                                    ),
                                    "push_probability": values.get("push", 0.0),
                                    "actual_over": int((hg if side == "home" else ag) > float(line)),
                                    "actual_under": int((hg if side == "home" else ag) < float(line)),
                                    "actual_push": int(
                                        float(line).is_integer()
                                        and (hg if side == "home" else ag) == int(float(line))
                                    ),
                                }
                                for line, values in prediction["team_goals_markets"][side].items()
                            }
                            for side in ("home", "away")
                        },
                        "winning_margin_markets": {
                            "home_1": {"p": prediction["win_margin_markets"]["home"]["1"], "y": int(hg - ag == 1)},
                            "home_2": {"p": prediction["win_margin_markets"]["home"]["2"], "y": int(hg - ag == 2)},
                            "home_3": {"p": prediction["win_margin_markets"]["home"]["3"], "y": int(hg - ag == 3)},
                            "home_4+": {"p": prediction["win_margin_markets"]["home"]["4+"], "y": int(hg - ag >= 4)},
                            "draw": {"p": prediction["win_margin_markets"]["draw"], "y": int(hg == ag)},
                            "away_1": {"p": prediction["win_margin_markets"]["away"]["1"], "y": int(ag - hg == 1)},
                            "away_2": {"p": prediction["win_margin_markets"]["away"]["2"], "y": int(ag - hg == 2)},
                            "away_3": {"p": prediction["win_margin_markets"]["away"]["3"], "y": int(ag - hg == 3)},
                            "away_4+": {"p": prediction["win_margin_markets"]["away"]["4+"], "y": int(ag - hg >= 4)},
                        },
                        "actual_1x2": actual,
                        "actual_scoreline_probability": exact_probability,
                        "top5_scoreline_hit": int(top5_hit),
                        "top1_scoreline_hit": int(top1["home"] == hg and top1["away"] == ag),
                        "top1_scoreline": f'{top1["home"]}-{top1["away"]}',
                    })
                else:
                    skipped["model_rates_unavailable"] += 1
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
            team_match_times[home_id].append(kickoff)
            team_match_times[away_id].append(kickoff)
            comp_history[comp_key].append((hg, ag))
            comp_outcomes[comp_key][outcome] += 1

    if not evaluated:
        empty_result = {
            "matches_evaluated": 0,
            "reason": "No hubo partidos con muestra histórica mínima suficiente.",
            "method": "strict_chronological_walk_forward",
        "team_recency_half_life": team_recency_half_life,
        "goal_shrinkage_strength": goal_shrinkage_strength,
        "max_team_matches": max_team_matches,
        }
        if include_predictions:
            empty_result["predictions"] = []
        return empty_result

    model_ll, model_brier, model_correct = [], [], 0
    base_ll, base_brier, base_correct = [], [], 0
    home_errors, away_errors = [], []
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
        home_errors.append(abs(item["predicted_home_goals"] - item["actual_home_goals"]))
        away_errors.append(abs(item["predicted_away_goals"] - item["actual_away_goals"]))

    n = len(evaluated)
    return {
        "matches_evaluated": n,
        **({"predictions": evaluated} if include_predictions else {}),
        "max_team_matches": max_team_matches,
        "team_recency_half_life": team_recency_half_life,
        "rows_with_valid_date_and_score": int(len(data)),
        "matches_not_evaluated": int(len(data) - n),
        "skipped_reasons": dict(skipped),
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
        "result_markets": {
            "match_result": {
                outcome: _binary_metrics(
                    [{"p": item["probabilities"][index],
                      "y": int(item["actual_1x2"] == index)} for item in evaluated],
                    "p", "y",
                )
                for index, outcome in enumerate(("local", "empate", "visitante"))
            },
            "double_chance": {
                market: _binary_metrics(
                    [{"p": item["double_chance"][market]["p"], "y": item["double_chance"][market]["y"]}
                     for item in evaluated],
                    "p", "y",
                )
                for market in ("1X", "X2", "12")
            },
            "draw_no_bet": {
                side: {
                    "settlement_3way": _multiclass_metrics(
                        [{"probabilities": item["dnb"][side]["probabilities"],
                          "actual": item["dnb"][side]["actual"]} for item in evaluated],
                        "probabilities", "actual",
                    ),
                    "decisive_only": _binary_metrics(
                        [{
                            "p": item["dnb"][side]["probabilities"][0] /
                                 (item["dnb"][side]["probabilities"][0] +
                                  item["dnb"][side]["probabilities"][2]),
                            "y": int(item["dnb"][side]["actual"] == 0),
                        } for item in evaluated if item["dnb"][side]["actual"] != 1],
                        "p", "y",
                    ),
                    "decisive_matches": sum(
                        item["dnb"][side]["actual"] != 1 for item in evaluated
                    ),
                    "draw_refunds": sum(
                        item["dnb"][side]["actual"] == 1 for item in evaluated
                    ),
                }
                for side in ("home", "away")
            },
        },
        "rolling_calibration": {
            # Diagnóstico one-vs-rest: estos tres ajustes NO forman un vector 1X2
            # que sume 100%; no deben alimentar directamente el pronóstico.
            "match_result_one_vs_rest": {
                outcome: _rolling_calibration_comparison([
                    {"p": item["probabilities"][index],
                     "y": int(item["actual_1x2"] == index)} for item in evaluated
                ]) for index, outcome in enumerate(("local", "empate", "visitante"))
            },
            "double_chance": {
                market: _rolling_calibration_comparison(
                    [{"p": item["double_chance"][market]["p"],
                      "y": item["double_chance"][market]["y"]} for item in evaluated]
                ) for market in ("1X", "X2", "12")
            },
            "draw_no_bet_decisive": {
                side: _rolling_calibration_comparison([
                    {"p": item["dnb"][side]["probabilities"][0] /
                          (item["dnb"][side]["probabilities"][0] + item["dnb"][side]["probabilities"][2]),
                     "y": int(item["dnb"][side]["actual"] == 0)}
                    for item in evaluated if item["dnb"][side]["actual"] != 1
                ]) for side in ("home", "away")
            },
            "total_goals": {
                line: {
                    **_rolling_calibration_comparison(
                        [{"p": item["total_goal_markets"][line]["over_probability"],
                          "y": item["total_goal_markets"][line]["actual_over"]} for item in evaluated
                         if not item["total_goal_markets"][line]["actual_push"]]
                    ),
                    "push": _rolling_calibration_comparison(
                        [{"p": item["total_goal_markets"][line]["push_probability"],
                          "y": item["total_goal_markets"][line]["actual_push"]} for item in evaluated]
                    ),
                } for line in evaluated[0]["total_goal_markets"]
            },
            "btts_yes": _rolling_calibration_comparison(
                [{"p": item["predicted_btts_yes"], "y": item["actual_btts_yes"]}
                 for item in evaluated]
            ),
            "team_goals": {
                side: {
                    line: {
                        **_rolling_calibration_comparison([
                            {"p": item["team_goal_markets"][side][line]["over_probability"],
                             "y": item["team_goal_markets"][side][line]["actual_over"]}
                            for item in evaluated
                            if not item["team_goal_markets"][side][line]["actual_push"]
                        ]),
                        "push": _rolling_calibration_comparison([
                            {"p": item["team_goal_markets"][side][line]["push_probability"],
                             "y": item["team_goal_markets"][side][line]["actual_push"]}
                            for item in evaluated
                        ]),
                    } for line in evaluated[0]["team_goal_markets"][side]
                } for side in ("home", "away")
            },
            "winning_margin": {
                outcome: _rolling_calibration_comparison(
                    [item["winning_margin_markets"][outcome] for item in evaluated]
                ) for outcome in evaluated[0]["winning_margin_markets"]
            },
        },
        "markets": {
            "total_goals": {
                line: {
                    "over": _binary_metrics(
                        [{"p": x["total_goal_markets"][line]["over_probability"],
                          "y": x["total_goal_markets"][line]["actual_over"]} for x in evaluated
                         if not x["total_goal_markets"][line]["actual_push"]],
                        "p", "y",
                    ),
                    "under": _binary_metrics(
                        [{"p": x["total_goal_markets"][line]["under_probability"],
                          "y": x["total_goal_markets"][line]["actual_under"]} for x in evaluated
                         if not x["total_goal_markets"][line]["actual_push"]],
                        "p", "y",
                    ),
                    "push": _binary_metrics(
                        [{"p": x["total_goal_markets"][line]["push_probability"],
                          "y": x["total_goal_markets"][line]["actual_push"]} for x in evaluated],
                        "p", "y",
                    ),
                    "over_rolling_calibrated": _binary_metrics(
                        _rolling_calibrated_items(
                            [{"p": x["total_goal_markets"][line]["over_probability"],
                              "y": x["total_goal_markets"][line]["actual_over"]} for x in evaluated
                             if not x["total_goal_markets"][line]["actual_push"]],
                            "p", "y",
                        ),
                        "p", "y",
                    ),
                    "under_rolling_calibrated": _binary_metrics(
                        [{"p": 1.0 - item["p"], "y": 1 - item["y"]}
                         for item in _rolling_calibrated_items(
                             [{"p": x["total_goal_markets"][line]["over_probability"],
                               "y": x["total_goal_markets"][line]["actual_over"]} for x in evaluated
                              if not x["total_goal_markets"][line]["actual_push"]],
                             "p", "y",
                         )],
                        "p", "y",
                    ),
                }
                for line in evaluated[0]["total_goal_markets"]
            },
            "btts_yes": _binary_metrics(evaluated, "predicted_btts_yes", "actual_btts_yes"),
            "btts_yes_rolling_calibrated": _binary_metrics(
                _rolling_calibrated_items(evaluated, "predicted_btts_yes", "actual_btts_yes"),
                "p", "y",
            ),
            "team_goals": {
                side: {
                    line: {
                        "over": _binary_metrics(
                            [{"p": item["team_goal_markets"][side][line]["over_probability"],
                              "y": item["team_goal_markets"][side][line]["actual_over"]} for item in evaluated
                             if not item["team_goal_markets"][side][line]["actual_push"]],
                            "p", "y",
                        ),
                        "under": _binary_metrics(
                            [{"p": item["team_goal_markets"][side][line]["under_probability"],
                              "y": item["team_goal_markets"][side][line]["actual_under"]} for item in evaluated
                             if not item["team_goal_markets"][side][line]["actual_push"]],
                            "p", "y",
                        ),
                        "push": _binary_metrics(
                            [{"p": item["team_goal_markets"][side][line]["push_probability"],
                              "y": item["team_goal_markets"][side][line]["actual_push"]} for item in evaluated],
                            "p", "y",
                        ),
                    }
                    for line in evaluated[0]["team_goal_markets"][side]
                }
                for side in ("home", "away")
            },
            "winning_margin": {
                outcome: _binary_metrics(
                    [item["winning_margin_markets"][outcome] for item in evaluated],
                    "p", "y",
                )
                for outcome in evaluated[0]["winning_margin_markets"]
            },
        },
        "scorelines": {
            "top1_hit_rate": sum(x["top1_scoreline_hit"] for x in evaluated) / n,
            "top5_hit_rate": sum(x["top5_scoreline_hit"] for x in evaluated) / n,
            "mean_exact_score_probability": sum(x["actual_scoreline_probability"] for x in evaluated) / n,
            "exact_score_log_loss": sum(
                -math.log(max(1e-15, x["actual_scoreline_probability"])) for x in evaluated
            ) / n,
        },
        "competition_breakdown_min_30": _competition_metrics(evaluated),
        "mae_home_goals": sum(home_errors) / n,
        "mae_away_goals": sum(away_errors) / n,
        "predictions": evaluated,
        "method": "strict_chronological_walk_forward",
    }
