"""Audita descanso y congestión de calendario sin modificar el modelo."""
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

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/rest_days_audit.json")
OUT_MD = Path("reports/rest_days_audit.md")


def _bucket(value, edges):
    if value is None:
        return "sin_dato"
    for upper, label in edges:
        if value < upper:
            return label
    return edges[-1][1]


def _team_rows(predictions):
    rows = []
    for item in predictions:
        rows.extend([
            {
                "side": "local",
                "year": str(item["kickoff"])[:4],
                "competition": item["competition"],
                "rest_days": item["home_rest_days"],
                "matches_7d": item["home_matches_7d"],
                "matches_14d": item["home_matches_14d"],
                "matches_30d": item["home_matches_30d"],
                "actual": item["actual_home_goals"],
                "expected": item["predicted_home_goals"],
            },
            {
                "side": "visitante",
                "year": str(item["kickoff"])[:4],
                "competition": item["competition"],
                "rest_days": item["away_rest_days"],
                "matches_7d": item["away_matches_7d"],
                "matches_14d": item["away_matches_14d"],
                "matches_30d": item["away_matches_30d"],
                "actual": item["actual_away_goals"],
                "expected": item["predicted_away_goals"],
            },
        ])
    return rows


def _team_group_metrics(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    output = {}
    for label, values in sorted(groups.items()):
        n = len(values)
        errors = [abs(x["actual"] - x["expected"]) for x in values]
        output[label] = {
            "team_appearances": n,
            "mean_actual_goals": sum(x["actual"] for x in values) / n,
            "mean_expected_goals": sum(x["expected"] for x in values) / n,
            "mae_goals": sum(errors) / n,
            "bias_actual_minus_expected": sum(
                x["actual"] - x["expected"] for x in values
            ) / n,
        }
    return output


def _rest_robustness(rows):
    """Compara descanso corto (0-4d) vs largo (5+d) por año y competición."""
    by_year = defaultdict(list)
    by_competition = defaultdict(list)
    for row in rows:
        if row["rest_days"] is None:
            continue
        band = "short_0_4d" if row["rest_days"] < 5 else "long_5d_plus"
        by_year[(row["year"], band)].append(row)
        by_competition[(row["competition"], band)].append(row)

    yearly = {}
    for year in sorted({x["year"] for x in rows}):
        yearly[year] = {}
        for band in ("short_0_4d", "long_5d_plus"):
            values = by_year.get((year, band), [])
            if len(values) >= 50:
                residuals = [x["actual"] - x["expected"] for x in values]
                yearly[year][band] = {
                    "team_appearances": len(values),
                    "mean_residual_actual_minus_expected": sum(residuals) / len(residuals),
                    "mae_goals": sum(abs(x["actual"] - x["expected"]) for x in values) / len(values),
                }

    competitions = sorted({x["competition"] for x in rows})
    comp_deltas = []
    comp_report = {
        "team_history_window": 50,
        "goal_shrinkage_strength": 5.0,}
    for competition in competitions:
        short = by_competition.get((competition, "short_0_4d"), [])
        long = by_competition.get((competition, "long_5d_plus"), [])
        if len(short) < 50 or len(long) < 50:
            continue
        short_res = sum(x["actual"] - x["expected"] for x in short) / len(short)
        long_res = sum(x["actual"] - x["expected"] for x in long) / len(long)
        delta = short_res - long_res
        comp_deltas.append(delta)
        comp_report[competition] = {
            "short_team_appearances": len(short),
            "long_team_appearances": len(long),
            "short_rest_residual": short_res,
            "long_rest_residual": long_res,
            "short_minus_long_residual": delta,
        }
    return {
        "yearly_short_vs_long_rest": yearly,
        "competitions_with_min_50_appearances_per_band": comp_report,
        "competition_summary": {
            "competitions_eligible": len(comp_deltas),
            "competitions_short_rest_more_underestimated": sum(x > 0 for x in comp_deltas),
            "competitions_short_rest_more_overestimated": sum(x < 0 for x in comp_deltas),
            "mean_competition_delta_short_minus_long": (
                sum(comp_deltas) / len(comp_deltas) if comp_deltas else None
            ),
        },
    }


def _match_metrics(predictions, label_fn):
    groups = defaultdict(list)
    for item in predictions:
        groups[label_fn(item)].append(item)
    output = {}
    for label, rows in sorted(groups.items()):
        n = len(rows)
        ll, brier, correct = [], [], 0
        for item in rows:
            probs = item["probabilities"]
            actual = item["actual_1x2"]
            ll.append(-math.log(max(1e-15, probs[actual])))
            brier.append(sum(
                (p - (1.0 if i == actual else 0.0)) ** 2
                for i, p in enumerate(probs)
            ))
            correct += int(max(range(3), key=lambda i: probs[i]) == actual)
        output[label] = {
            "matches": n,
            "log_loss_1x2": sum(ll) / n,
            "brier_1x2": sum(brier) / n,
            "accuracy_1x2": correct / n,
            "home_goals_mae": sum(
                abs(x["actual_home_goals"] - x["predicted_home_goals"]) for x in rows
            ) / n,
            "away_goals_mae": sum(
                abs(x["actual_away_goals"] - x["predicted_away_goals"]) for x in rows
            ) / n,
        }
    return output


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    # 30 partidos es la mejor ventana provisional de la auditoría anterior.
    # Solo se usa aquí como base de diagnóstico; producción no se modifica.
    result = walk_forward_backtest(
        frame,
        min_team_matches=5,
        max_team_matches=50,
        min_competition_matches=5,
        goal_shrinkage_strength=5,
        include_predictions=True,
    )
    predictions = result.get("predictions", [])
    if not predictions:
        raise RuntimeError("El backtest no produjo predicciones para auditar.")

    team_rows = _team_rows(predictions)
    rest_edges = [(3, "0-2_dias"), (5, "3-4_dias"), (8, "5-7_dias"), (9999, "8+_dias")]
    congestion_7 = [(1, "0_partidos"), (2, "1_partido"), (9999, "2+_partidos")]
    congestion_14 = [(2, "0-1_partidos"), (4, "2-3_partidos"), (9999, "4+_partidos")]
    congestion_30 = [(3, "0-2_partidos"), (5, "3-4_partidos"), (9999, "5+_partidos")]

    rest_difference = _match_metrics(
        predictions,
        lambda x: (
            "local_descanso_mayor_2d" if x["home_rest_days"] - x["away_rest_days"] >= 2
            else "visitante_descanso_mayor_2d" if x["away_rest_days"] - x["home_rest_days"] >= 2
            else "descanso_similar_menos_2d"
        ),
    )
    report = {
        "method": "strict_chronological_walk_forward_rest_context",
        "dataset_matches": len(frame),
        "matches_evaluated": result["matches_evaluated"],
        "first_test_kickoff": result["first_test_kickoff"],
        "last_test_kickoff": result["last_test_kickoff"],
        "history_window": 30,
        "production_changed": False,
        "rest_days_by_team_appearance": _team_group_metrics(
            team_rows, lambda x: _bucket(x["rest_days"], rest_edges)
        ),
        "matches_in_previous_7_days_by_team_appearance": _team_group_metrics(
            team_rows, lambda x: _bucket(x["matches_7d"], congestion_7)
        ),
        "matches_in_previous_14_days_by_team_appearance": _team_group_metrics(
            team_rows, lambda x: _bucket(x["matches_14d"], congestion_14)
        ),
        "matches_in_previous_30_days_by_team_appearance": _team_group_metrics(
            team_rows, lambda x: _bucket(x["matches_30d"], congestion_30)
        ),
        "home_away_rest_difference": rest_difference,
        "rest_robustness": _rest_robustness(team_rows),
        "definitions": {
            "rest_days": "Diferencia exacta en días entre kickoff actual y kickoff anterior del equipo.",
            "congestion": "Número de partidos previos del equipo dentro de la ventana móvil indicada; el partido actual queda excluido.",
            "simultaneous_matches": "Los partidos con el mismo kickoff se evalúan antes de actualizar el historial.",
            "team_appearance_metrics": "Se agrupan apariciones de local y visitante; MAE y sesgo comparan goles reales con lambda del modelo.",
        },
        "caveat": "Análisis descriptivo por grupos. No demuestra causalidad ni aplica ajustes de fatiga al pronóstico.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# EDGE V2 — Auditoría de descanso y congestión",
        "",
        f"- Dataset: **{len(frame):,} partidos**",
        f"- Partidos evaluados: **{result['matches_evaluated']:,}**",
        f"- Periodo: **{result['first_test_kickoff']}** a **{result['last_test_kickoff']}**",
        "- Ventana histórica usada para el modelo de diagnóstico: **30 partidos**.",
        "- Producción: **sin cambios**.",
        "",
        "## Descanso entre partidos",
        "",
        "| Descanso | Apariciones | Goles reales promedio | Goles esperados promedio | MAE goles | Sesgo real - esperado |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for label, x in report["rest_days_by_team_appearance"].items():
        lines.append(
            f"| {label} | {x['team_appearances']} | {x['mean_actual_goals']:.3f} | "
            f"{x['mean_expected_goals']:.3f} | {x['mae_goals']:.3f} | "
            f"{x['bias_actual_minus_expected']:+.3f} |"
        )
    for title, key in [
        ("Partidos en los últimos 7 días", "matches_in_previous_7_days_by_team_appearance"),
        ("Partidos en los últimos 14 días", "matches_in_previous_14_days_by_team_appearance"),
        ("Partidos en los últimos 30 días", "matches_in_previous_30_days_by_team_appearance"),
    ]:
        lines.extend(["", f"## {title}", "",
                      "| Carga | Apariciones | Goles reales promedio | Goles esperados promedio | MAE goles | Sesgo real - esperado |",
                      "|---|---:|---:|---:|---:|---:|"])
        for label, x in report[key].items():
            lines.append(
                f"| {label} | {x['team_appearances']} | {x['mean_actual_goals']:.3f} | "
                f"{x['mean_expected_goals']:.3f} | {x['mae_goals']:.3f} | "
                f"{x['bias_actual_minus_expected']:+.3f} |"
            )
    lines.extend([
        "", "## Diferencia de descanso entre local y visitante", "",
        "| Grupo | Partidos | Log loss 1X2 | Brier 1X2 | Acierto 1X2 | MAE goles local | MAE goles visita |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for label, x in report["home_away_rest_difference"].items():
        lines.append(
            f"| {label} | {x['matches']} | {x['log_loss_1x2']:.5f} | "
            f"{x['brier_1x2']:.5f} | {x['accuracy_1x2']:.2%} | "
            f"{x['home_goals_mae']:.3f} | {x['away_goals_mae']:.3f} |"
        )
    lines.extend(["", "## Robustez por año: descanso corto vs largo", "",
                  "| Año | Grupo | Apariciones | Sesgo real - esperado | MAE goles |",
                  "|---|---|---:|---:|---:|"])
    for year, bands in report["rest_robustness"]["yearly_short_vs_long_rest"].items():
        for band, x in bands.items():
            lines.append(
                f"| {year} | {band} | {x['team_appearances']} | "
                f"{x['mean_residual_actual_minus_expected']:+.3f} | {x['mae_goals']:.3f} |"
            )
    comp_summary = report["rest_robustness"]["competition_summary"]
    lines.extend([
        "",
        f"Competiciones con al menos 50 apariciones en ambos grupos: **{comp_summary['competitions_eligible']}**.",
        f"Competiciones donde el descanso corto tuvo mayor subestimación: **{comp_summary['competitions_short_rest_more_underestimated']}**.",
        f"Competiciones donde el descanso corto tuvo mayor sobreestimación: **{comp_summary['competitions_short_rest_more_overestimated']}**.",
        "",
        "## Interpretación", "",
        "Este informe es descriptivo: identifica asociaciones y posibles segmentos donde el modelo falla, "
        "pero no prueba causalidad ni modifica las probabilidades. Antes de incorporar fatiga se necesitará "
        "una segunda prueba con un ajuste estimado exclusivamente con datos anteriores a cada partido.",
        "",
        "No se modifica la configuración de producción.",
    ])
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"REST_DAYS_AUDIT_JSON={OUT_JSON}")
    print(f"REST_DAYS_AUDIT_MARKDOWN={OUT_MD}")
    print(f"MATCHES_EVALUATED={result['matches_evaluated']}")


if __name__ == "__main__":
    main()
