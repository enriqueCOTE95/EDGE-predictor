"""Audita ponderación por recencia y tamaño de ventana en backtest walk-forward."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/recency_sensitivity.json")
OUT_MD = Path("reports/recency_sensitivity.md")
SCENARIOS = [
    ("current_10_equal", 10, None),
    ("10_half_life_5", 10, 5.0),
    ("10_half_life_3", 10, 3.0),
    ("15_equal", 15, None),
    ("20_equal", 20, None),
]


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    reports = {}
    for name, window, half_life in SCENARIOS:
        print(f"Escenario {name}: ventana={window}, half_life={half_life}", flush=True)
        reports[name] = walk_forward_backtest(
            frame,
            min_team_matches=5,
            max_team_matches=window,
            min_competition_matches=5,
            team_recency_half_life=half_life,
        )

    # Intersección exacta de partidos que los cinco modelos pudieron predecir.
    key_sets = [
        {
            (str(item["kickoff"]), item["home_team_id"], item["away_team_id"],
             item["competition_code"] or item["competition"])
            for item in result.get("predictions", [])
        }
        for result in reports.values()
    ]
    common_keys = set.intersection(*key_sets)
    if not common_keys:
        raise RuntimeError("No existe una muestra común entre escenarios.")

    # Segunda pasada: todos los escenarios puntúan exactamente esos mismos partidos.
    for name, window, half_life in SCENARIOS:
        print(f"Reevaluando {name} sobre {len(common_keys)} partidos comunes...", flush=True)
        reports[name] = walk_forward_backtest(
            frame,
            min_team_matches=5,
            max_team_matches=window,
            min_competition_matches=5,
            team_recency_half_life=half_life,
            evaluation_match_keys=common_keys,
        )

    counts = {result["matches_evaluated"] for result in reports.values()}
    if len(counts) != 1 or counts.pop() != len(common_keys):
        raise RuntimeError("La segunda pasada no conservó la misma muestra en todos los escenarios.")
    counts = {len(common_keys)}

    baseline = reports["current_10_equal"]
    metrics = {}
    for name, _, half_life in SCENARIOS:
        result = reports[name]
        metrics[name] = {
            "window": result.get("max_team_matches"),
            "recency_half_life": half_life,
            "matches_evaluated": result["matches_evaluated"],
            "model_1x2": result["model_1x2"],
            "baseline_1x2": result["baseline_1x2"],
            "mae_home_goals": result["mae_home_goals"],
            "mae_away_goals": result["mae_away_goals"],
            "scorelines": result["scorelines"],
            "markets": result["markets"],
        }

    out = {
        "method": "strict_chronological_walk_forward_same_matches_all_scenarios",
        "dataset_matches": len(frame),
        "matches_evaluated": counts.pop(),
        "common_sample_method": "intersection_of_match_keys_predicted_by_all_scenarios_then_second_pass",
        "first_test_kickoff": baseline["first_test_kickoff"],
        "last_test_kickoff": baseline["last_test_kickoff"],
        "production_configuration_unchanged": {
            "window": 10,
            "recency_half_life": None,
        },
        "scenarios": metrics,
        "note": "Exploratory sensitivity audit. No scenario is activated automatically.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    n_matches = out["matches_evaluated"]
    first_kickoff = out["first_test_kickoff"]
    last_kickoff = out["last_test_kickoff"]
    lines = [
        "# EDGE V2 — Auditoría de recencia y ventana histórica",
        "",
        f"- Partidos evaluados por escenario: **{n_matches}**",
        f"- Periodo: **{first_kickoff}** a **{last_kickoff}**",
        "- Configuración de producción conservada: últimos 10 partidos, todos con el mismo peso.",
        "",
        "| Escenario | Log loss 1X2 | Brier 1X2 | Acierto 1X2 | MAE goles local | MAE goles visita | Top-5 marcador |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, _, _ in SCENARIOS:
        x = metrics[name]
        m, score = x["model_1x2"], x["scorelines"]
        ll = m["log_loss"]
        brier = m["brier"]
        accuracy = m["accuracy"]
        mae_home = x["mae_home_goals"]
        mae_away = x["mae_away_goals"]
        top5 = score["top5_hit_rate"]
        lines.append(
            f"| {name} | {ll:.6f} | {brier:.6f} | {accuracy:.4%} | "
            f"{mae_home:.4f} | {mae_away:.4f} | {top5:.4%} |"
        )

    lines.extend([
        "",
        "## Comparación de mercados (log loss y Brier)",
        "",
        "Se incluyen resultados por mercado en el JSON adjunto para revisión detallada.",
        "Los cambios solo se considerarán si mejoran de forma consistente las métricas probabilísticas, sin deteriorar mercados importantes ni la coherencia entre desenlaces.",
        "",
        "No se modifica la configuración de producción.",
    ])
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"RECENCY_SENSITIVITY_JSON={OUT_JSON}")
    print(f"RECENCY_SENSITIVITY_MARKDOWN={OUT_MD}")
    print(f"MATCHES_EVALUATED={n_matches}")


if __name__ == "__main__":
    main()
