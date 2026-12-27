"""Compara suavizado de tasas de gol en backtest cronológico común."""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/goal_shrinkage_sensitivity.json")
OUT_MD = Path("reports/goal_shrinkage_sensitivity.md")
WINDOW = 50
STRENGTHS = (0.0, 2.0, 5.0, 10.0, 20.0, 30.0, 40.0, 60.0, 80.0)


def match_keys(result):
    return {
        (str(x["kickoff"]), x["home_team_id"], x["away_team_id"],
         x["competition_code"] or x["competition"])
        for x in result.get("predictions", [])
    }


def binary_metrics(rows):
    n = len(rows)
    if not n:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None}
    eps = 1e-15
    ll, bs, correct = [], [], 0
    for p, y in rows:
        p = min(1-eps, max(eps, float(p)))
        y = int(y)
        ll.append(-(y*math.log(p)+(1-y)*math.log(1-p)))
        bs.append((p-y)**2)
        correct += int((p >= .5) == bool(y))
    return {"matches": n, "log_loss": sum(ll)/n,
            "brier": sum(bs)/n, "accuracy": correct/n}


def multiclass_metrics(rows):
    n = len(rows)
    ll, bs, correct = [], [], 0
    for probs, y in rows:
        probs = [max(1e-15, float(p)) for p in probs]
        total = sum(probs)
        probs = [p/total for p in probs]
        ll.append(-math.log(probs[int(y)]))
        bs.append(sum((p-(1 if i == int(y) else 0))**2
                      for i, p in enumerate(probs)))
        correct += int(max(range(3), key=lambda i: probs[i]) == int(y))
    return {"matches": n, "log_loss": sum(ll)/n,
            "brier": sum(bs)/n, "accuracy": correct/n}


def evaluate(predictions):
    n = len(predictions)
    result = {
        "matches": n,
        "1x2": multiclass_metrics([(x["probabilities"], x["actual_1x2"]) for x in predictions]),
        "mae_home_goals": sum(abs(x["predicted_home_goals"]-x["actual_home_goals"]) for x in predictions)/n,
        "mae_away_goals": sum(abs(x["predicted_away_goals"]-x["actual_away_goals"]) for x in predictions)/n,
        "exact_score_nll": sum(-math.log(max(1e-15, x["actual_scoreline_probability"])) for x in predictions)/n,
        "top5_scoreline_hit_rate": sum(x["top5_scoreline_hit"] for x in predictions)/n,
        "btts_yes": binary_metrics([(x["predicted_btts_yes"], x["actual_btts_yes"]) for x in predictions]),
        "over_2_5": binary_metrics([(x["predicted_over_2_5"], x["actual_over_2_5"]) for x in predictions]),
        "total_goals": {},
        "team_goals": {"home": {}, "away": {}},
    }
    for line in ("0.5", "1.5", "2.5", "3.5"):
        result["total_goals"][line] = binary_metrics([
            (x["total_goal_markets"][line]["over_probability"],
             x["total_goal_markets"][line]["actual_over"])
            for x in predictions
        ])
        for side in ("home", "away"):
            result["team_goals"][side][line] = binary_metrics([
                (x["team_goal_markets"][side][line]["over_probability"],
                 x["team_goal_markets"][side][line]["actual_over"])
                for x in predictions
            ])
    return result


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    first_pass = {}
    for strength in STRENGTHS:
        name = f"prior_{strength:g}"
        print(f"Evaluando suavizado {strength:g} partidos equivalentes...", flush=True)
        first_pass[name] = walk_forward_backtest(
            frame, min_team_matches=5, max_team_matches=WINDOW,
            min_competition_matches=5, goal_shrinkage_strength=strength,
            include_predictions=True,
        )
    common = set.intersection(*(match_keys(x) for x in first_pass.values()))
    if not common:
        raise RuntimeError("No existe muestra común para comparar los niveles de suavizado.")

    scenarios = {}
    for strength in STRENGTHS:
        name = f"prior_{strength:g}"
        result = walk_forward_backtest(
            frame, min_team_matches=5, max_team_matches=WINDOW,
            min_competition_matches=5, goal_shrinkage_strength=strength,
            evaluation_match_keys=common, include_predictions=True,
        )
        predictions = result.get("predictions", [])
        if len(predictions) != len(common):
            raise RuntimeError(f"La muestra común no se conservó para {name}.")
        scenarios[name] = {
            "shrinkage_strength_equivalent_matches": strength,
            "metrics": evaluate(predictions),
        }

    report = {
        "method": "strict_chronological_walk_forward_same_matches_all_shrinkage_scenarios",
        "dataset_matches": len(frame),
        "matches_evaluated": len(common),
        "window": WINDOW,
        "common_sample_method": "intersection_then_second_pass",
        "scenarios": scenarios,
        "production_activated": False,
        "note": "Experimental only. Strength is prior-equivalent match count; zero exactly preserves the current formula.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# EDGE V2 — Sensibilidad al suavizado de expectativas de gol", "",
        f"- Partidos evaluados en muestra común: **{len(common):,}**",
        f"- Ventana por equipo/sede: **{WINDOW} partidos**",
        "- Suavizado: combinación de cada promedio de equipo con el promedio de su competición; fuerza expresada en partidos equivalentes.",
        "- Todos los escenarios usan exactamente los mismos partidos y orden cronológico.", "",
        "| Escenario | Log Loss 1X2 | Brier 1X2 | Acierto | MAE local | MAE visita | NLL marcador exacto | Top-5 marcador |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, item in scenarios.items():
        m = item["metrics"]
        lines.append(
            f"| {name} | {m['1x2']['log_loss']:.6f} | {m['1x2']['brier']:.6f} | "
            f"{m['1x2']['accuracy']:.3%} | {m['mae_home_goals']:.4f} | "
            f"{m['mae_away_goals']:.4f} | {m['exact_score_nll']:.5f} | "
            f"{m['top5_scoreline_hit_rate']:.3%} |"
        )
    lines += ["", "## Mercados de goles", "",
              "Los valores siguientes son Log Loss / Brier; menor es mejor.", "",
              "| Escenario | BTTS Sí | Over 2.5 | Total O0.5 | Total O1.5 | Total O3.5 | Local O1.5 | Visita O1.5 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, item in scenarios.items():
        m = item["metrics"]
        cells = [
            m["btts_yes"], m["over_2_5"], m["total_goals"]["0.5"],
            m["total_goals"]["1.5"], m["total_goals"]["3.5"],
            m["team_goals"]["home"]["1.5"], m["team_goals"]["away"]["1.5"],
        ]
        lines.append("| " + name + " | " + " | ".join(
            f"{x['log_loss']:.4f} / {x['brier']:.4f}" for x in cells) + " |")
    lines += ["", "- No se activa ningún escenario en producción.", ""]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"GOAL_SHRINKAGE_MATCHES={len(common)}")
    print(f"GOAL_SHRINKAGE_REPORT={OUT_JSON}")


if __name__ == "__main__":
    main()
