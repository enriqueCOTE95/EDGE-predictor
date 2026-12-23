"""Audita calibración por mercado y coherencia matemática entre selecciones."""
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
OUT_JSON = Path("reports/market_coherence_audit.json")
OUT_MD = Path("reports/market_coherence_audit.md")


def _record(errors, label, value, tolerance=1e-9):
    errors[label] = max(errors.get(label, 0.0), abs(float(value)))


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    result = walk_forward_backtest(
        frame, min_team_matches=5, max_team_matches=50,
        min_competition_matches=5, goal_shrinkage_strength=5,
        include_predictions=True,
    )
    predictions = result.get("predictions", [])
    if len(predictions) < 100:
        raise RuntimeError("Muestra insuficiente para auditoría de mercados.")

    errors = {}
    monotonic_violations = {
        "total_goals_over": 0, "total_goals_under": 0,
        "home_team_over": 0, "home_team_under": 0,
        "away_team_over": 0, "away_team_under": 0,
    }
    for item in predictions:
        probs = item["probabilities"]
        _record(errors, "1x2_sum", sum(probs) - 1.0)
        dc = item["double_chance"]
        _record(errors, "double_chance_1X", dc["1X"]["p"] - (probs[0] + probs[1]))
        _record(errors, "double_chance_X2", dc["X2"]["p"] - (probs[1] + probs[2]))
        _record(errors, "double_chance_12", dc["12"]["p"] - (probs[0] + probs[2]))
        _record(errors, "double_chance_complement_1X_vs_2", dc["1X"]["p"] + probs[2] - 1.0)
        for side in ("home", "away"):
            dnb = item["dnb"][side]["probabilities"]
            decisive = dnb[0] + dnb[2]
            conditional = dnb[0] / decisive if decisive else 0.0
            _record(errors, f"dnb_{side}_conditional_sum", conditional + (dnb[2] / decisive if decisive else 0.0) - 1.0)
        margins = item["winning_margin_markets"]
        _record(errors, "winning_margin_sum", sum(x["p"] for x in margins.values()) - 1.0)

        total = item["total_goal_markets"]
        lines = sorted(total, key=float)
        over_values = [total[line].get("over_win_probability", total[line]["over_probability"]) for line in lines]
        under_values = [total[line].get("under_win_probability", total[line]["under_probability"]) for line in lines]
        for previous, current in zip(over_values, over_values[1:]):
            monotonic_violations["total_goals_over"] += int(current > previous + 1e-9)
        for previous, current in zip(under_values, under_values[1:]):
            monotonic_violations["total_goals_under"] += int(current < previous - 1e-9)

        for side, prefix in (("home", "home_team"), ("away", "away_team")):
            markets = item["team_goal_markets"][side]
            side_lines = sorted(markets, key=float)
            overs = [markets[line].get("over_win_probability", markets[line]["over_probability"]) for line in side_lines]
            unders = [markets[line].get("under_win_probability", markets[line]["under_probability"]) for line in side_lines]
            for previous, current in zip(overs, overs[1:]):
                monotonic_violations[f"{prefix}_over"] += int(current > previous + 1e-9)
            for previous, current in zip(unders, unders[1:]):
                monotonic_violations[f"{prefix}_under"] += int(current < previous - 1e-9)

    rolling = result.get("rolling_calibration", {})
    rows = []
    def add(name, report):
        raw, cal = report["raw"], report["rolling_calibrated"]
        rows.append({
            "market": name, "matches": raw.get("matches", 0),
            "raw_log_loss": raw.get("log_loss"),
            "calibrated_log_loss": cal.get("log_loss"),
            "delta_log_loss": report.get("delta_log_loss"),
            "raw_brier": raw.get("brier"),
            "calibrated_brier": cal.get("brier"),
            "delta_brier": report.get("delta_brier"),
            "raw_accuracy": raw.get("accuracy"),
            "calibrated_accuracy": cal.get("accuracy"),
            "delta_accuracy": report.get("delta_accuracy"),
            "improves_both": bool(report.get("delta_log_loss") is not None
                                  and report.get("delta_brier") is not None
                                  and report["delta_log_loss"] < 0
                                  and report["delta_brier"] < 0),
        })
    # Estos tres diagnósticos son one-vs-rest y no constituyen un vector 1X2.
    for name, report in rolling.get("match_result_one_vs_rest", {}).items():
        add(f"1X2 diagnóstico {name} (no desplegable independientemente)", report)
    for name, report in rolling.get("double_chance", {}).items():
        add(f"Doble oportunidad {name}", report)
    for name, report in rolling.get("draw_no_bet_decisive", {}).items():
        add(f"DNB decisivo {name}", report)
    for line, report in rolling.get("total_goals", {}).items():
        add(f"Over total {line} (sin push)", report)
        if report.get("push"):
            add(f"Push total {line}", report["push"])
    add("BTTS Sí", rolling["btts_yes"])
    for side, markets in rolling.get("team_goals", {}).items():
        for line, report in markets.items():
            add(f"Over goles {side} {line} (sin push)", report)
            if report.get("push"):
                add(f"Push goles {side} {line}", report["push"])
    for name, report in rolling.get("winning_margin", {}).items():
        add(f"Margen {name}", report)

    report = {
        "team_history_window": 50,
        "goal_shrinkage_strength": 5.0,
        "method": "strict_chronological_walk_forward",
        "matches_evaluated": len(predictions),
        "first_test_kickoff": result.get("first_test_kickoff"),
        "last_test_kickoff": result.get("last_test_kickoff"),
        "calibration_comparisons": rows,
        "markets_improving_both_log_loss_and_brier": sum(x["improves_both"] for x in rows),
        "markets_compared": len(rows),
        "maximum_probability_identity_errors": errors,
        "monotonicity_violations": monotonic_violations,
        "production_activated": False,
        "interpretation": (
            "Los calibradores binarios se evalúan por mercado, pero no se activan "
            "independientemente cuando eso pueda romper identidades entre mercados "
            "relacionados. 1X2 one-vs-rest es solo diagnóstico."
        ),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# EDGE V2 — Auditoría de calibración y coherencia entre mercados", "",
        f"- Partidos evaluados: **{len(predictions)}**",
        f"- Periodo: **{report['first_test_kickoff']}** a **{report['last_test_kickoff']}**",
        f"- Mercados comparados: **{len(rows)}**",
        f"- Mercados con mejora simultánea de Log Loss y Brier: **{report['markets_improving_both_log_loss_and_brier']}**",
        "- Los ajustes permanecen experimentales; no se activan en producción.", "",
        "| Mercado | N | Δ Log Loss | Δ Brier | Δ Accuracy | Mejora ambas métricas |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for x in rows:
        lines.append(
            f"| {x['market']} | {x['matches']} | {x['delta_log_loss']:+.5f} | "
            f"{x['delta_brier']:+.5f} | {x['delta_accuracy']:+.4%} | "
            f"{'Sí' if x['improves_both'] else 'No'} |"
        )
    lines.extend(["", "## Coherencia matemática", "",
        "| Identidad | Error absoluto máximo |", "|---|---:|"])
    for name, value in sorted(errors.items()):
        lines.append(f"| {name} | {value:.3e} |")
    lines.extend(["", "## Monotonicidad de líneas", "",
        "| Familia | Violaciones |", "|---|---:|"])
    for name, value in monotonic_violations.items():
        lines.append(f"| {name} | {value} |")
    lines.extend(["", "Los diagnósticos 1X2 one-vs-rest no forman un vector de probabilidades conjunto. "
        "Doble oportunidad, DNB, márgenes y líneas de goles tienen relaciones matemáticas "
        "que deben preservarse antes de desplegar cualquier calibrador.", ""])
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("MARKET_COHERENCE_AUDIT=" + json.dumps({
        "matches": len(predictions),
        "markets_compared": len(rows),
        "improved_both": report["markets_improving_both_log_loss_and_brier"],
        "max_identity_error": max(errors.values(), default=0.0),
        "monotonicity_violations": monotonic_violations,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
