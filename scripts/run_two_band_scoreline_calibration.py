"""Walk-forward de calibración conjunta de la matriz de marcadores."""
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from joint_scoreline_calibration import (
    derive_markets, exact_score_nll, scoreline_distribution,
)
from model_validation import walk_forward_backtest
from two_band_scoreline_calibration import fit_two_band_temperature, scoreline_distribution_two_band

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/two_band_scoreline_calibration.json")
OUT_MD = Path("reports/two_band_scoreline_calibration.md")
MAX_GOALS = 10
WARMUP = 300
BLOCK = 50
TEMPERATURE_LOW_CANDIDATES = [round(1.40 + i * 0.10, 2) for i in range(37)]  # 1.40–5.00; comprobar si persiste la saturación
TEMPERATURE_HIGH_CANDIDATES = [round(0.90 + i * 0.10, 2) for i in range(17)]  # 0.90–2.50; comprobar saturación superior
FIT_WINDOW = 1000


def multiclass_metrics(rows):
    n = len(rows)
    if not n:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None}
    eps = 1e-15
    losses, briers, correct = [], [], 0
    for probs, actual in rows:
        p = np.clip(np.asarray(probs, dtype=float), eps, 1.0)
        p = p / p.sum()
        losses.append(-math.log(float(p[actual])))
        target = np.zeros(len(p))
        target[actual] = 1.0
        briers.append(float(np.square(p - target).sum()))
        correct += int(int(np.argmax(p)) == actual)
    return {"matches": n, "log_loss": float(np.mean(losses)),
            "brier": float(np.mean(briers)), "accuracy": correct / n}


def binary_metrics(rows):
    n = len(rows)
    if not n:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None}
    eps = 1e-15
    p = np.clip(np.asarray([x[0] for x in rows], dtype=float), eps, 1-eps)
    y = np.asarray([x[1] for x in rows], dtype=float)
    ll = -(y * np.log(p) + (1-y) * np.log(1-p))
    return {"matches": n, "log_loss": float(ll.mean()),
            "brier": float(np.square(p-y).mean()),
            "accuracy": float((((p >= .5).astype(int)) == y).mean())}


def compare(raw_rows, cal_rows, kind="binary"):
    metric = binary_metrics if kind == "binary" else multiclass_metrics
    raw, cal = metric(raw_rows), metric(cal_rows)
    return {
        "matches": raw["matches"], "raw": raw, "calibrated": cal,
        "delta_log_loss": cal["log_loss"] - raw["log_loss"],
        "delta_brier": cal["brier"] - raw["brier"],
        "delta_accuracy": cal["accuracy"] - raw["accuracy"],
        "improves_both": (cal["log_loss"] < raw["log_loss"]
                          and cal["brier"] < raw["brier"]),
    }


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    result = walk_forward_backtest(
        frame, min_team_matches=5, max_team_matches=50,
        min_competition_matches=5, goal_shrinkage_strength=5,
        include_predictions=True)
    predictions = result.get("predictions", [])
    if len(predictions) <= WARMUP:
        raise RuntimeError("Muestra insuficiente para calibración conjunta.")
    if max(max(x["actual_home_goals"], x["actual_away_goals"])
           for x in predictions) > MAX_GOALS:
        raise RuntimeError("Hay marcadores fuera del soporte 0..10; ampliar matriz antes de evaluar.")

    # Cada temperatura se ajusta solo con predicciones y resultados anteriores.
    scored = []
    temperatures_low = []
    temperatures_high = []
    for start in range(WARMUP, len(predictions), BLOCK):
        history = predictions[max(0, start-FIT_WINDOW):start]
        fit_result = fit_two_band_temperature(
            history, low_candidates=TEMPERATURE_LOW_CANDIDATES,
            high_candidates=TEMPERATURE_HIGH_CANDIDATES, max_goals=MAX_GOALS)
        temperature_low = fit_result["temperature_low"]
        temperature_high = fit_result["temperature_high"]
        temperatures_low.append(temperature_low)
        temperatures_high.append(temperature_high)
        for item in predictions[start:start+BLOCK]:
            raw_matrix = scoreline_distribution(
                item["predicted_home_goals"], item["predicted_away_goals"],
                temperature=1.0, max_goals=MAX_GOALS)
            cal_matrix = scoreline_distribution_two_band(
                item["predicted_home_goals"], item["predicted_away_goals"],
                temperature_low=temperature_low, temperature_high=temperature_high,
                max_goals=MAX_GOALS)
            scored.append({
                "item": item,
                "raw": derive_markets(raw_matrix),
                "cal": derive_markets(cal_matrix),
                "raw_exact_nll": exact_score_nll(
                    raw_matrix, item["actual_home_goals"], item["actual_away_goals"]),
                "cal_exact_nll": exact_score_nll(
                    cal_matrix, item["actual_home_goals"], item["actual_away_goals"]),
            })

    if not scored:
        raise RuntimeError("No se generó muestra fuera de entrenamiento.")
    comparisons = {}
    raw_1x2, cal_1x2 = [], []
    for row in scored:
        actual = row["item"]["actual_home_goals"]
        away = row["item"]["actual_away_goals"]
        outcome = 0 if actual > away else 1 if actual == away else 2
        raw_1x2.append((row["raw"]["1x2"], outcome))
        cal_1x2.append((row["cal"]["1x2"], outcome))
    comparisons["1X2"] = compare(raw_1x2, cal_1x2, "multiclass")

    def add_binary(name, raw_get, cal_get, actual_get, filter_fn=None):
        pairs = [(raw_get(x), actual_get(x)) for x in scored
                 if filter_fn is None or filter_fn(x)]
        cal_pairs = [(cal_get(x), actual_get(x)) for x in scored
                     if filter_fn is None or filter_fn(x)]
        comparisons[name] = compare(pairs, cal_pairs)

    for market in ("1X", "X2", "12"):
        add_binary(f"Doble oportunidad {market}",
                   lambda x, m=market: x["raw"]["double_chance"][m],
                   lambda x, m=market: x["cal"]["double_chance"][m],
                   lambda x, m=market: int(
                       (m == "1X" and x["item"]["actual_home_goals"] >= x["item"]["actual_away_goals"])
                       or (m == "X2" and x["item"]["actual_home_goals"] <= x["item"]["actual_away_goals"])
                       or (m == "12" and x["item"]["actual_home_goals"] != x["item"]["actual_away_goals"])))
    add_binary("DNB local (solo partidos decisivos)",
               lambda x: x["raw"]["dnb_home_decisive"],
               lambda x: x["cal"]["dnb_home_decisive"],
               lambda x: int(x["item"]["actual_home_goals"] > x["item"]["actual_away_goals"]),
               lambda x: x["item"]["actual_home_goals"] != x["item"]["actual_away_goals"])
    add_binary("DNB visitante (solo partidos decisivos)",
               lambda x: x["raw"]["dnb_away_decisive"],
               lambda x: x["cal"]["dnb_away_decisive"],
               lambda x: int(x["item"]["actual_away_goals"] > x["item"]["actual_home_goals"]),
               lambda x: x["item"]["actual_home_goals"] != x["item"]["actual_away_goals"])

    for line in ("0.5", "1.5", "2.5", "3.5", "4.5", "5.5", "6.5"):
        cutoff = math.floor(float(line))
        add_binary(f"Over total {line}",
                   lambda x, l=line: x["raw"]["total_goals"][l]["over"],
                   lambda x, l=line: x["cal"]["total_goals"][l]["over"],
                   lambda x, c=cutoff: int(x["item"]["actual_home_goals"] + x["item"]["actual_away_goals"] > c))
    for side in ("home", "away"):
        for line in ("0.5", "1.5", "2.5", "3.5", "4.5", "5.5", "6.5"):
            cutoff = math.floor(float(line))
            def actual_team(x, s=side, c=cutoff):
                goals = x["item"]["actual_home_goals"] if s == "home" else x["item"]["actual_away_goals"]
                return int(goals > c)
            add_binary(f"Over goles {side} {line}",
                       lambda x, s=side, l=line: x["raw"]["team_goals"][s][l]["over"],
                       lambda x, s=side, l=line: x["cal"]["team_goals"][s][l]["over"],
                       actual_team)
    add_binary("BTTS Sí", lambda x: x["raw"]["btts_yes"],
               lambda x: x["cal"]["btts_yes"],
               lambda x: int(x["item"]["actual_home_goals"] > 0 and x["item"]["actual_away_goals"] > 0))

    margin_names = ("home_1", "home_2", "home_3", "home_4+", "draw",
                    "away_1", "away_2", "away_3", "away_4+")
    for name in margin_names:
        def margin_actual(x, key=name):
            diff = x["item"]["actual_home_goals"] - x["item"]["actual_away_goals"]
            if key == "draw": return int(diff == 0)
            if key.startswith("home_"):
                amount = abs(diff)
                return int(diff > 0 and (amount == int(key[-1]) if key[-1].isdigit() else amount >= 4))
            amount = abs(diff)
            return int(diff < 0 and (amount == int(key[-1]) if key[-1].isdigit() else amount >= 4))
        add_binary(f"Margen {name}",
                   lambda x, k=name: x["raw"]["winning_margin"][k],
                   lambda x, k=name: x["cal"]["winning_margin"][k],
                   margin_actual)

    # Comprobación de identidades y monotonicidad DESPUÉS de calibrar.
    max_errors = {"1x2_sum": 0.0, "double_chance_1x": 0.0,
                  "double_chance_x2": 0.0, "double_chance_12": 0.0,
                  "margin_sum": 0.0, "over_under_push_sum": 0.0}
    monotonicity_violations = 0
    for row in scored:
        m = row["cal"]
        p = m["1x2"]
        dc = m["double_chance"]
        margins = m["winning_margin"]
        checks = {
            "1x2_sum": sum(p)-1,
            "double_chance_1x": dc["1X"]-(p[0]+p[1]),
            "double_chance_x2": dc["X2"]-(p[1]+p[2]),
            "double_chance_12": dc["12"]-(p[0]+p[2]),
            "margin_sum": sum(margins.values())-1,
        }
        for key, value in checks.items():
            max_errors[key] = max(max_errors[key], abs(value))
        for group in [m["total_goals"], m["team_goals"]["home"], m["team_goals"]["away"]]:
            ordered = [group[k] for k in sorted(group, key=float)]
            for market in ordered:
                max_errors["over_under_push_sum"] = max(
                    max_errors["over_under_push_sum"], abs(market["over"]+market["under"]+market["push"]-1))
            for prev, curr in zip(ordered, ordered[1:]):
                monotonicity_violations += int(curr["over"] > prev["over"] + 1e-10)
                monotonicity_violations += int(curr["under"] < prev["under"] - 1e-10)

    raw_nll = float(np.mean([x["raw_exact_nll"] for x in scored]))
    cal_nll = float(np.mean([x["cal_exact_nll"] for x in scored]))
    report = {
        "method": "prequential_two_band_macro_multi_market_scoreline_temperature_scaling",
        "team_history_window": 50,
        "goal_shrinkage_strength": 5.0,
        "matches_total_walk_forward": len(predictions),
        "matches_calibration_warmup": WARMUP,
        "matches_evaluated": len(scored),
        "block_size": BLOCK, "fit_window_max": FIT_WINDOW,
        "temperature_search_grid_per_band": {"low": {"min": min(TEMPERATURE_LOW_CANDIDATES), "max": max(TEMPERATURE_LOW_CANDIDATES), "step": 0.10, "candidates": len(TEMPERATURE_LOW_CANDIDATES)}, "high": {"min": min(TEMPERATURE_HIGH_CANDIDATES), "max": max(TEMPERATURE_HIGH_CANDIDATES), "step": 0.10, "candidates": len(TEMPERATURE_HIGH_CANDIDATES)}, "pairs_per_block": len(TEMPERATURE_LOW_CANDIDATES) * len(TEMPERATURE_HIGH_CANDIDATES)},
        "first_test_kickoff": str(scored[0]["item"]["kickoff"]),
        "last_test_kickoff": str(scored[-1]["item"]["kickoff"]),
        "temperature_low": {"min": min(temperatures_low), "max": max(temperatures_low), "median": float(np.median(temperatures_low)), "mean": float(np.mean(temperatures_low)), "values": temperatures_low},
        "temperature_high": {"min": min(temperatures_high), "max": max(temperatures_high), "median": float(np.median(temperatures_high)), "mean": float(np.mean(temperatures_high)), "values": temperatures_high},
        "calibration_blocks": len(temperatures_low),
        "exact_score": {
            "raw_log_loss": raw_nll, "calibrated_log_loss": cal_nll,
            "delta_log_loss": cal_nll-raw_nll,
        },
        "market_comparisons": comparisons,
        "markets_improving_both": sum(x["improves_both"] for x in comparisons.values()),
        "markets_compared": len(comparisons),
        "max_identity_errors_after_calibration": max_errors,
        "monotonicity_violations_after_calibration": monotonicity_violations,
        "production_activated": False,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        # EDGE V2 — Calibración multiobjetivo de marcadores, "",
        f"- Método: **{report['method']}**",
        f"- Partidos fuera de muestra: **{len(scored):,}**",
        f"- Periodo: **{report['first_test_kickoff']} a {report['last_test_kickoff']}**",
        f"- T banda 0–2 goles (mediana): **{report['temperature_low']['median']:.3f}**",
        f"- T banda 3+ goles (mediana): **{report['temperature_high']['median']:.3f}**",
        f"- NLL marcador exacto: **{raw_nll:.5f} → {cal_nll:.5f}** (Δ {cal_nll-raw_nll:+.5f})",
        f"- Mercados con mejora simultánea LL/Brier: **{report['markets_improving_both']}/{len(comparisons)}**", "",
        "| Mercado | N | Δ Log Loss | Δ Brier | Δ Accuracy | Mejora ambas |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for name, value in comparisons.items():
        lines.append(f"| {name} | {value['matches']} | {value['delta_log_loss']:+.5f} | {value['delta_brier']:+.5f} | {value['delta_accuracy']:+.3%} | {'Sí' if value['improves_both'] else 'No'} |")
    lines.extend(["", "## Coherencia posterior a calibración", "",
                  "| Comprobación | Error absoluto máximo |", "|---|---:|"])
    for name, value in max_errors.items():
        lines.append(f"| {name} | {value:.3e} |")
    lines.extend([f"", f"- Violaciones de monotonicidad: **{monotonicity_violations}**",
                  "- Calibración experimental; no se activa en producción.", ""])
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("JOINT_SCORELINE_AUDIT=" + json.dumps({
        "matches": len(scored), "temperature_low_median": report["temperature_low"]["median"], "temperature_high_median": report["temperature_high"]["median"],
        "raw_exact_nll": raw_nll, "cal_exact_nll": cal_nll,
        "markets_improving_both": report["markets_improving_both"],
        "markets_compared": len(comparisons),
        "max_identity_error": max(max_errors.values()),
        "monotonicity_violations": monotonicity_violations,
    }))


if __name__ == "__main__":
    main()
