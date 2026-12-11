"""Compara límites de marcadores 10 y 15 en el mismo backtest cronológico."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/goal_limit_sensitivity.json")
OUT_MD = Path("reports/goal_limit_sensitivity.md")

def metric_rows(result):
    rows = []
    for market, report in result.get("markets", {}).get("total_goals", {}).items():
        for side in ("over", "under"):
            m = report[side]
            rows.append((f"Total {side} {market}", m["log_loss"], m["brier"], m["accuracy"]))
    for side, lines in result.get("markets", {}).get("team_goals", {}).items():
        for line, report in lines.items():
            for outcome in ("over", "under"):
                m = report[outcome]
                rows.append((f"{side} team {outcome} {line}", m["log_loss"], m["brier"], m["accuracy"]))
    btts = result.get("markets", {}).get("btts_yes", {})
    rows.append(("BTTS Sí", btts.get("log_loss"), btts.get("brier"), btts.get("accuracy")))
    for outcome, m in result.get("markets", {}).get("winning_margin", {}).items():
        rows.append((f"Margen {outcome}", m["log_loss"], m["brier"], m["accuracy"]))
    return rows

def average_probability_shift(a, b):
    specs = {
        "1X2 local": lambda x: x["probabilities"][0],
        "1X2 empate": lambda x: x["probabilities"][1],
        "1X2 visitante": lambda x: x["probabilities"][2],
        "BTTS Sí": lambda x: x["predicted_btts_yes"],
    }
    for line in a["predictions"][0]["total_goal_markets"]:
        specs[f"Over total {line}"] = lambda x, line=line: x["total_goal_markets"][line]["over_probability"]
    for side in ("home", "away"):
        for line in a["predictions"][0]["team_goal_markets"][side]:
            specs[f"Over equipo {side} {line}"] = lambda x, side=side, line=line: x["team_goal_markets"][side][line]["over_probability"]
    for outcome in a["predictions"][0]["winning_margin_markets"]:
        specs[f"Margen {outcome}"] = lambda x, outcome=outcome: x["winning_margin_markets"][outcome]["p"]
    out = {}
    for name, getter in specs.items():
        diffs = [abs(getter(y) - getter(x)) for x, y in zip(a["predictions"], b["predictions"])]
        out[name] = {"mean_absolute_probability_change": sum(diffs) / len(diffs) if diffs else None, "max_absolute_probability_change": max(diffs) if diffs else None}
    return out

def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    results = {}
    for limit in (10, 15):
        print(f"Ejecutando backtest con max_goals={limit}...", flush=True)
        results[str(limit)] = walk_forward_backtest(frame, min_team_matches=5, max_team_matches=10, min_competition_matches=5, max_goals=limit)
    a, b = results["10"], results["15"]
    if a.get("matches_evaluated") != b.get("matches_evaluated"):
        raise RuntimeError("Los backtests evaluaron muestras distintas; comparación inválida.")
    if not a.get("predictions"):
        raise RuntimeError("No hay predicciones para comparar.")
    comparison = {
        "method": "same_strict_chronological_walk_forward_two_truncation_limits",
        "dataset_matches": len(frame), "matches_evaluated": a["matches_evaluated"],
        "first_test_kickoff": a["first_test_kickoff"], "last_test_kickoff": a["last_test_kickoff"],
        "production_default_unchanged": 10,
        "limits": {
            "10": {"model_1x2": a["model_1x2"], "scorelines": a["scorelines"], "markets": metric_rows(a), "mae_home_goals": a.get("mae_home_goals"), "mae_away_goals": a.get("mae_away_goals")},
            "15": {"model_1x2": b["model_1x2"], "scorelines": b["scorelines"], "markets": metric_rows(b), "mae_home_goals": b.get("mae_home_goals"), "mae_away_goals": b.get("mae_away_goals")},
        },
        "probability_shift": average_probability_shift(a, b),
        "top1_scoreline_changed_matches": sum(x["top1_scoreline"] != y["top1_scoreline"] for x, y in zip(a["predictions"], b["predictions"])),
        "exact_score_probability_is_untruncated": True,
        "note": "The production default remains 10. This is a sensitivity analysis, not an automatic model upgrade.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8")
    def fmt(v): return "—" if v is None else f"{v:.6f}"
    lines = ["# EDGE V2 — Sensibilidad del límite de marcadores", "", f"- Partidos evaluados en ambos escenarios: **{comparison['matches_evaluated']}**", f"- Periodo: **{comparison['first_test_kickoff']}** a **{comparison['last_test_kickoff']}**", "- Escenarios comparados: max_goals=10 y max_goals=15.", "- El límite de producción permanece en **10** durante esta auditoría.", "", "## Métricas principales", "", "| Métrica | Límite 10 | Límite 15 | Diferencia (15−10) |", "|---|---:|---:|---:|"]
    for metric in ("log_loss", "brier", "accuracy"):
        x, y = a["model_1x2"][metric], b["model_1x2"][metric]
        lines.append(f"| 1X2 {metric} | {fmt(x)} | {fmt(y)} | {fmt(y-x)} |")
    for key in ("top1_hit_rate", "top5_hit_rate", "exact_score_log_loss"):
        x, y = a["scorelines"][key], b["scorelines"][key]
        lines.append(f"| Marcador {key} | {fmt(x)} | {fmt(y)} | {fmt(y-x)} |")
    lines.extend(["", f"- Cambió el marcador más probable en **{comparison['top1_scoreline_changed_matches']}** partidos.", "", "## Cambio medio absoluto de probabilidades", "", "| Mercado | Cambio medio | Cambio máximo |", "|---|---:|---:|"])
    for name, values in comparison["probability_shift"].items():
        lines.append(f"| {name} | {values['mean_absolute_probability_change']*100:.4f} pp | {values['max_absolute_probability_change']*100:.4f} pp |")
    lines.extend(["", "## Métricas por mercado", "", "| Mercado | LL 10 | LL 15 | Δ LL | Brier 10 | Brier 15 | Δ Brier | Acierto 10 | Acierto 15 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
    rows10 = {r[0]: r[1:] for r in comparison["limits"]["10"]["markets"]}
    rows15 = {r[0]: r[1:] for r in comparison["limits"]["15"]["markets"]}
    for name in rows10:
        x, y = rows10[name], rows15[name]
        lines.append(f"| {name} | {fmt(x[0])} | {fmt(y[0])} | {fmt(y[0]-x[0])} | {fmt(x[1])} | {fmt(y[1])} | {fmt(y[1]-x[1])} | {fmt(x[2])} | {fmt(y[2])} |")
    lines.extend(["", "Los valores negativos en Δ log loss y Δ Brier favorecen al límite 15. La decisión no se basa solo en una mejora agregada: también se revisan cambios de probabilidad por partido y mercados. El marcador exacto observado se puntúa con la probabilidad Poisson no truncada; el límite afecta la matriz renormalizada y sus mercados derivados.", "", "No se cambia el límite de producción automáticamente."])
    OUT_MD.write_text("\\n".join(lines) + "\\n", encoding="utf-8")
    print(f"GOAL_LIMIT_SENSITIVITY_JSON={OUT_JSON}")
    print(f"GOAL_LIMIT_SENSITIVITY_MARKDOWN={OUT_MD}")
    print(f"MATCHES_EVALUATED={a['matches_evaluated']}")

if __name__ == "__main__": main()