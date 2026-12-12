"""Ejecuta y resume el backtest cronológico sobre el histórico protegido."""
import json
import sys
from pathlib import Path

# Permite ejecutar el script desde scripts/ sin perder los módulos de la raíz.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest
from temporal_audit import build_temporal_audit
from competition_market_audit import build_competition_market_audit

path = Path("data/football_history.csv")
if not path.exists():
    raise SystemExit(f"No se encontró el histórico: {path}")

frame = parse_history_csv(path.read_text(encoding="utf-8-sig"))
print(f"PARTIDOS_HISTORICOS_VALIDOS={len(frame)}")
result = walk_forward_backtest(
    frame,
    min_team_matches=5,
    max_team_matches=10,
    min_competition_matches=5,
)
summary = {k: v for k, v in result.items() if k != "predictions"}
temporal_audit = build_temporal_audit(result.get("predictions", []))
market_audit = build_competition_market_audit(result.get("predictions", []))

# Informe JSON/Markdown adjunto a cada ejecución de GitHub Actions.
report_dir = Path("reports")
report_dir.mkdir(parents=True, exist_ok=True)
calibration_report = {
    "report_version": "1.0",
    "method": result.get("method"),
    "matches_evaluated": result.get("matches_evaluated", 0),
    "first_test_kickoff": result.get("first_test_kickoff"),
    "last_test_kickoff": result.get("last_test_kickoff"),
    "bin_width": 0.05,
    "markets": result.get("markets", {}),
    "rolling_calibration": result.get("rolling_calibration", {}),
    "temporal_holdout": temporal_audit,
    "result_markets": result.get("result_markets", {}),
    "scorelines": result.get("scorelines", {}),
    "model_1x2": result.get("model_1x2", {}),
    "baseline_1x2": result.get("baseline_1x2", {}),
}
json_path = report_dir / "backtest_calibration.json"
json_path.write_text(
    json.dumps(calibration_report, ensure_ascii=False, indent=2, sort_keys=True),
    encoding="utf-8",
)

def pct(value):
    return "—" if value is None else f"{value * 100:.1f}%"

table_rows = []
def add_calibration_rows(market_name, metrics):
    for bucket in metrics.get("calibration", []):
        table_rows.append(
            f"| {market_name} | {bucket['range']} | {bucket['matches']} | "
            f"{pct(bucket['mean_probability'])} | {pct(bucket['observed_frequency'])} | "
            f"{pct(bucket['calibration_gap'])} |"
        )

for outcome, metrics in result.get("result_markets", {}).get("match_result", {}).items():
    add_calibration_rows(f"1X2 {outcome}", metrics)
for market, metrics in result.get("result_markets", {}).get("double_chance", {}).items():
    add_calibration_rows(f"Doble oportunidad {market}", metrics)
for side, details in result.get("result_markets", {}).get("draw_no_bet", {}).items():
    label = "local" if side == "home" else "visitante"
    add_calibration_rows(f"DNB {label} (sin empates)", details.get("decisive_only", {}))
for line, details in result.get("markets", {}).get("total_goals", {}).items():
    add_calibration_rows(f"Over total {line}", details.get("over", {}))
    add_calibration_rows(f"Under total {line}", details.get("under", {}))
for side, lines in result.get("markets", {}).get("team_goals", {}).items():
    side_label = "local" if side == "home" else "visitante"
    for line, details in lines.items():
        add_calibration_rows(f"Over goles {side_label} {line}", details.get("over", {}))
        add_calibration_rows(f"Under goles {side_label} {line}", details.get("under", {}))
for outcome, details in result.get("markets", {}).get("winning_margin", {}).items():
    add_calibration_rows(f"Margen {outcome}", details)
add_calibration_rows("BTTS Sí", result.get("markets", {}).get("btts_yes", {}))

markdown = [
    "# EDGE V2 — Calibración histórica por mercado",
    "",
    f"- Método: `{result.get('method')}`",
    f"- Partidos evaluados: **{result.get('matches_evaluated', 0)}**",
    f"- Periodo: **{result.get('first_test_kickoff', '—')}** a **{result.get('last_test_kickoff', '—')}**",
    "- Intervalos: **5 puntos porcentuales**",
    "",
    "La probabilidad media es el promedio pronosticado por EDGE dentro del intervalo. "
    "La frecuencia observada es la proporción real de aciertos. La diferencia es "
    "frecuencia observada menos probabilidad media; valores negativos indican "
    "sobreestimación del modelo.",
    "",
    "| Mercado | Rango EDGE | Partidos | Prob. media | Acierto real | Diferencia |",
    "|---|---:|---:|---:|---:|---:|",
    *table_rows,
    "",
    "Nota: DNB se calibra sobre partidos decisivos, excluyendo empates que son devolución. "
    "No es una estimación de rentabilidad: no incluye cuotas ni ROI.",
    "",
    "## Comparación de calibración rolling (solo resultados anteriores)",
    "",
    "| Mercado | Log loss original | Log loss calibrado | Δ log loss | Brier original | Brier calibrado | Δ Brier |",
    "|---|---:|---:|---:|---:|---:|---:|",
]

def add_rolling_row(name, report):
    raw, calibrated = report["raw"], report["rolling_calibrated"]
    table_rows_rolling.append(
        f"| {name} | {raw['log_loss']:.5f} | {calibrated['log_loss']:.5f} | "
        f"{report['delta_log_loss']:+.5f} | {raw['brier']:.5f} | "
        f"{calibrated['brier']:.5f} | {report['delta_brier']:+.5f} |"
    )

table_rows_rolling = []
rolling = result.get("rolling_calibration", {})
for outcome, report in rolling.get("match_result_one_vs_rest", {}).items():
    add_rolling_row(f"1X2 diagnóstico {outcome}", report)
for market, report in rolling.get("double_chance", {}).items():
    add_rolling_row(f"Doble oportunidad {market}", report)
for side, report in rolling.get("draw_no_bet_decisive", {}).items():
    add_rolling_row(f"DNB {'local' if side == 'home' else 'visitante'} decisivo", report)
for line, report in rolling.get("total_goals", {}).items():
    add_rolling_row(f"Over total {line}", report)
add_rolling_row("BTTS Sí", rolling["btts_yes"])
for side, lines in rolling.get("team_goals", {}).items():
    for line, report in lines.items():
        add_rolling_row(f"Over goles {'local' if side == 'home' else 'visitante'} {line}", report)
for outcome, report in rolling.get("winning_margin", {}).items():
    add_rolling_row(f"Margen {outcome}", report)
markdown.extend(table_rows_rolling)
markdown.extend([
    "",
    "Δ negativo en log loss/Brier indica mejora; Δ positivo indica deterioro. "
    "La calibración se actualiza partido a partido después de observar el resultado "
    "anterior; el partido actual nunca participa en su propio ajuste. Los tres "
    "diagnósticos 1X2 one-vs-rest no forman un vector que sume 100%. Nada se activa "
    "automáticamente en los pronósticos de producción.",
])

markdown.extend([
    "",
    "## Auditoría temporal independiente (60/20/20)",
    "",
    "Train ajusta el calibrador; validation selecciona la intensidad de suavizado; "
    "test se evalúa una sola vez con el calibrador congelado. Esta sección no es "
    "la calibración rolling online.",
])
if temporal_audit.get("status") == "completed":
    markdown.extend([
        f"- Train: {temporal_audit['train']['matches']} partidos ({temporal_audit['train']['first']} a {temporal_audit['train']['last']})",
        f"- Validation: {temporal_audit['validation']['matches']} partidos ({temporal_audit['validation']['first']} a {temporal_audit['validation']['last']})",
        f"- Test intocable: {temporal_audit['test']['matches']} partidos ({temporal_audit['test']['first']} a {temporal_audit['test']['last']})",
        "",
        "| Mercado | N test | Suavizado elegido | Δ log loss | Δ Brier |",
        "|---|---:|---:|---:|---:|",
    ])
    for name, audit in temporal_audit["markets"].items():
        markdown.append(f"| {name} | {audit['test_matches']} | {audit['selected_prior_strength']:g} | {audit['delta_log_loss']:+.5f} | {audit['delta_brier']:+.5f} |")
    markdown.extend(["", "Desglose por temporada y competición (solo grupos con N ≥ 30):"])
    for name, audit in temporal_audit["markets"].items():
        markdown.append(f"### {name}")
        for dimension in ("by_season", "by_competition"):
            markdown.append(f"**{ 'Temporada' if dimension == 'by_season' else 'Competición' }**")
            markdown.append("| Grupo | N | Acierto original | IC 95% Wilson | Acierto calibrado | Δ log loss |")
            markdown.append("|---|---:|---:|---:|---:|---:|")
            for row in audit[dimension]:
                ci = row["raw_accuracy_95ci"]
                ci_text = "—" if ci is None else f"{ci[0]*100:.1f}–{ci[1]*100:.1f}%"
                markdown.append(f"| {row['group']} | {row['matches']} | {row['raw']['accuracy']*100:.1f}% | {ci_text} | {row['frozen_calibrated']['accuracy']*100:.1f}% | {row['frozen_calibrated']['log_loss']-row['raw']['log_loss']:+.5f} |")
else:
    markdown.append(f"Auditoría no ejecutada: {temporal_audit.get('status')} (N={temporal_audit.get('matches', 0)}).")
markdown.extend(["", "Los resultados por grupo son descriptivos y requieren cautela con muestras pequeñas. Una mejora negativa en Δ log loss/Brier favorece al calibrador. No se activa ningún ajuste en producción."])

# Auditoría adicional de confianza alta desglosada por competición.
market_audit_json = report_dir / "competition_market_calibration.json"
market_audit_json.write_text(
    json.dumps(market_audit, ensure_ascii=False, indent=2, sort_keys=True),
    encoding="utf-8",
)
market_lines = [
    "# EDGE V2 — Calibración por competición y confianza alta",
    "",
    f"- Partidos evaluados: **{market_audit['matches_evaluated']}**",
    f"- Observaciones de mercado: **{market_audit['market_observations']}**",
    "- Bandas revisadas: **80–85%, 85–90%, 90–95%, 95–100%**",
    f"- Muestra mínima orientativa por celda: **{market_audit['minimum_reliable_n']}**",
    "",
    "Gap = frecuencia observada − probabilidad media. Un valor negativo indica sobreestimación.",
    "Las celdas con N inferior al mínimo son exploratorias. Este informe no modifica producción.",
]
for market_name, market in market_audit["markets"].items():
    if not (market_name.startswith(("Over total ", "Under total "))
            or market_name == "BTTS Sí"
            or market_name.startswith("1X2 ")):
        continue
    market_lines.extend([
        "",
        f"## {market_name}",
        "",
        "| Competición | N total | N banda | Banda | Prob. media | Frecuencia real | Gap | Brier | Log loss |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|",
    ])
    for comp in market["by_competition"]:
        if not comp["confidence_bins"]:
            continue
        for bucket in comp["confidence_bins"]:
            nflag = "" if bucket["sample_reliable"] else " (N baja)"
            market_lines.append(
                f"| {comp['competition']} ({comp['competition_code']}) | {comp['matches']} | "
                f"{bucket['matches']}{nflag} | {bucket['range']} | "
                f"{pct(bucket['mean_probability'])} | {pct(bucket['observed_frequency'])} | "
                f"{pct(bucket['calibration_gap'])} | {bucket['brier']:.4f} | "
                f"{bucket['log_loss']:.4f} |"
            )
market_md = report_dir / "competition_market_calibration.md"
market_md.write_text("\\n".join(market_lines) + "\\n", encoding="utf-8")

md_path = report_dir / "backtest_calibration.md"
md_path.write_text("\n".join(markdown) + "\n", encoding="utf-8")

print(f"CALIBRATION_REPORT_JSON={json_path}")
print(f"CALIBRATION_REPORT_MARKDOWN={md_path}")
print("BACKTEST_SUMMARY_JSON=" + json.dumps(summary, ensure_ascii=False, sort_keys=True))
if result.get("matches_evaluated", 0) < 100:
    raise SystemExit("Muestra de evaluación inferior a 100 partidos; revisar cobertura antes de interpretar.")
