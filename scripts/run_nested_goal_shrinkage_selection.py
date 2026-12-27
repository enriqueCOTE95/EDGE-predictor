"""Selección temporal anidada del suavizado de goles, sin fuga de información."""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest
from scripts.run_goal_shrinkage_sensitivity import evaluate, match_keys

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/nested_goal_shrinkage_selection.json")
OUT_MD = Path("reports/nested_goal_shrinkage_selection.md")
WINDOW = 50
STRENGTHS = (0.0, 2.0, 5.0, 10.0, 20.0, 30.0, 40.0, 60.0, 80.0)
MIN_TRAIN_BLOCKS = 2
MIN_TRAIN_MATCHES = 1000


def block_key(value):
    stamp = value
    year = int(stamp.year)
    half = 1 if int(stamp.month) <= 6 else 2
    return f"{year}-H{half}"


def match_composite_loss(item):
    """Promedio de log loss por partido en 1X2 y mercados de goles predefinidos."""
    eps = 1e-15
    probs = [max(eps, float(p)) for p in item["probabilities"]]
    probs = [p / sum(probs) for p in probs]
    actual = int(item["actual_1x2"])
    losses = [-math.log(probs[actual])]

    binary = [
        (item["predicted_btts_yes"], item["actual_btts_yes"]),
        (item["predicted_over_2_5"], item["actual_over_2_5"]),
    ]
    for line in ("0.5", "1.5", "3.5"):
        market = item["total_goal_markets"][line]
        binary.append((market["over_probability"], market["actual_over"]))
    for side in ("home", "away"):
        market = item["team_goal_markets"][side]["1.5"]
        binary.append((market["over_probability"], market["actual_over"]))

    for probability, outcome in binary:
        p = min(1 - eps, max(eps, float(probability)))
        y = int(outcome)
        losses.append(-(y * math.log(p) + (1 - y) * math.log(1 - p)))
    return sum(losses) / len(losses)


def aggregate_loss(predictions):
    if not predictions:
        return None
    return sum(match_composite_loss(x) for x in predictions) / len(predictions)


def keyed_predictions(result):
    return {
        (str(x["kickoff"]), x["home_team_id"], x["away_team_id"],
         x["competition_code"] or x["competition"]): x
        for x in result.get("predictions", [])
    }


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    first_pass = {}
    for strength in STRENGTHS:
        name = f"prior_{strength:g}"
        print(f"Generando pronósticos walk-forward para {name}...", flush=True)
        first_pass[name] = walk_forward_backtest(
            frame, min_team_matches=5, max_team_matches=WINDOW,
            min_competition_matches=5, goal_shrinkage_strength=strength,
            include_predictions=True,
        )

    common = set.intersection(*(match_keys(x) for x in first_pass.values()))
    if not common:
        raise RuntimeError("No existe muestra común para la selección anidada.")

    predictions_by_strength = {}
    for strength in STRENGTHS:
        name = f"prior_{strength:g}"
        result = walk_forward_backtest(
            frame, min_team_matches=5, max_team_matches=WINDOW,
            min_competition_matches=5, goal_shrinkage_strength=strength,
            evaluation_match_keys=common, include_predictions=True,
        )
        indexed = keyed_predictions(result)
        if set(indexed) != common:
            raise RuntimeError(f"La muestra común cambió para {name}.")
        predictions_by_strength[strength] = indexed

    reference = predictions_by_strength[0.0]
    ordered_blocks = sorted({
        block_key(item["kickoff"]) for item in reference.values()
    })
    rows_by_block = defaultdict(list)
    for key, item in reference.items():
        rows_by_block[block_key(item["kickoff"])].append(key)

    selected_rows = []
    selected_by_block = []
    test_blocks = []
    for block in ordered_blocks:
        keys = rows_by_block[block]
        prior_blocks = [b for b in ordered_blocks if b < block]
        prior_keys = [
            key for prior_block in prior_blocks
            for key in rows_by_block[prior_block]
        ]
        if (len(prior_blocks) < MIN_TRAIN_BLOCKS
                or len(prior_keys) < MIN_TRAIN_MATCHES):
            continue

        candidate_losses = {}
        for strength in STRENGTHS:
            candidate_losses[strength] = aggregate_loss([
                predictions_by_strength[strength][key] for key in prior_keys
            ])
        chosen = min(STRENGTHS, key=lambda value: candidate_losses[value])
        block_selected = [predictions_by_strength[chosen][key] for key in keys]
        selected_rows.extend(block_selected)
        test_blocks.append(block)
        selected_by_block.append({
            "block": block,
            "matches": len(keys),
            "selected_strength": chosen,
            "prior_training_matches": len(prior_keys),
            "prior_training_blocks": len(prior_blocks),
            "selection_loss_by_strength": {
                f"prior_{strength:g}": candidate_losses[strength]
                for strength in STRENGTHS
            },
            "test_composite_log_loss": aggregate_loss(block_selected),
            "baseline_prior_0_test_composite_log_loss": aggregate_loss([
                predictions_by_strength[0.0][key] for key in keys
            ]),
        })

    if not selected_rows:
        raise RuntimeError("No hubo bloques suficientes para la evaluación temporal anidada.")

    test_keys = [
        key for block in test_blocks for key in rows_by_block[block]
    ]
    selected_baseline = [reference[key] for key in test_keys]
    fixed_scenarios = {}
    for strength in STRENGTHS:
        rows = [predictions_by_strength[strength][key] for key in test_keys]
        fixed_scenarios[f"prior_{strength:g}"] = {
            "composite_log_loss": aggregate_loss(rows),
            "metrics": evaluate(rows),
        }

    report = {
        "method": "expanding_temporal_nested_selection_by_prior_half_year_blocks",
        "dataset_matches": len(frame),
        "common_sample_matches": len(common),
        "window": WINDOW,
        "strengths_tested": list(STRENGTHS),
        "selection_objective": "mean per-match log loss across 1X2, BTTS, total O0.5/O1.5/O2.5/O3.5, home team O1.5 and away team O1.5",
        "minimum_prior_blocks": MIN_TRAIN_BLOCKS,
        "minimum_prior_matches": MIN_TRAIN_MATCHES,
        "nested_test_blocks": test_blocks,
        "nested_test_matches": len(selected_rows),
        "selected_strength_by_block": selected_by_block,
        "nested_selected": {
            "composite_log_loss": aggregate_loss(selected_rows),
            "metrics": evaluate(selected_rows),
        },
        "fixed_strengths_on_same_nested_test_window": fixed_scenarios,
        "baseline_prior_0_on_nested_test_window": {
            "composite_log_loss": aggregate_loss(selected_baseline),
            "metrics": evaluate(selected_baseline),
        },
        "production_activated": False,
        "note": "Cada bloque selecciona la fuerza usando exclusivamente bloques cronológicos anteriores. Los resultados son experimentales; no activan el suavizado.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    lines = [
        "# EDGE V2 — Selección temporal anidada del suavizado", "",
        f"- Muestra común: **{len(common):,}** partidos",
        f"- Muestra de evaluación anidada: **{len(selected_rows):,}** partidos",
        f"- Ventana del modelo: **{WINDOW} partidos**",
        f"- Bloques de prueba: **{', '.join(test_blocks)}**",
        "- Cada bloque elige la fuerza con los bloques anteriores; no usa resultados futuros.", "",
        "| Bloque | Partidos | Fuerza elegida | Historial de selección | Log loss compuesto test | Baseline sin suavizado |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in selected_by_block:
        lines.append(
            f"| {row['block']} | {row['matches']} | {row['selected_strength']:g} | "
            f"{row['prior_training_matches']} partidos | "
            f"{row['test_composite_log_loss']:.6f} | "
            f"{row['baseline_prior_0_test_composite_log_loss']:.6f} |"
        )
    lines += ["", "## Comparación en la misma muestra anidada", "",
              "| Escenario | Log loss compuesto | Log loss 1X2 | Brier 1X2 | MAE local | MAE visita | BTTS LL | Over 2.5 LL |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, scenario in fixed_scenarios.items():
        m = scenario["metrics"]
        lines.append(
            f"| {name} | {scenario['composite_log_loss']:.6f} | "
            f"{m['1x2']['log_loss']:.6f} | {m['1x2']['brier']:.6f} | "
            f"{m['mae_home_goals']:.4f} | {m['mae_away_goals']:.4f} | "
            f"{m['btts_yes']['log_loss']:.6f} | {m['over_2_5']['log_loss']:.6f} |"
        )
    nested = report["nested_selected"]
    m = nested["metrics"]
    lines.append(
        f"| selección anidada | {nested['composite_log_loss']:.6f} | "
        f"{m['1x2']['log_loss']:.6f} | {m['1x2']['brier']:.6f} | "
        f"{m['mae_home_goals']:.4f} | {m['mae_away_goals']:.4f} | "
        f"{m['btts_yes']['log_loss']:.6f} | {m['over_2_5']['log_loss']:.6f} |"
    )
    lines += ["", "- No se modifica ni activa la configuración de producción.", ""]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"NESTED_GOAL_SHRINKAGE_MATCHES={len(selected_rows)}")
    print(f"NESTED_GOAL_SHRINKAGE_REPORT={OUT_JSON}")


if __name__ == "__main__":
    main()
