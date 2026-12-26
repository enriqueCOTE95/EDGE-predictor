"""Auditoría histórica prequential de calibración conjunta 1X2."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from calibration_1x2 import prequential_temperature_calibration
from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/1x2_calibration_audit.json")
OUT_MD = Path("reports/1x2_calibration_audit.md")


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    backtest = walk_forward_backtest(
        frame, min_team_matches=5, max_team_matches=50,
        min_competition_matches=5, goal_shrinkage_strength=5,
        include_predictions=True,
    )
    if not backtest.get("predictions"):
        raise RuntimeError("No hay pronósticos históricos suficientes para calibrar 1X2.")
    report = prequential_temperature_calibration(
        backtest["predictions"], min_history=300, block_size=50
    )
    report.update({
        "dataset_rows": len(frame),
        "walk_forward_predictions": backtest["matches_evaluated"],
        "first_prediction": backtest["first_test_kickoff"],
        "last_prediction": backtest["last_test_kickoff"],
        "raw_full_sample": backtest["model_1x2"],
        "calibration_training": "Solo resultados de bloques cronológicamente anteriores; cada bloque futuro se calibra antes de incorporar sus desenlaces.",
        "note": "Experimento de auditoría. No cambia el motor ni las predicciones de producción.",
    })
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    raw, temperature, calibrated = report["raw_same_sample"], report["temperature"], report["class_bias"]
    lines = [
        "# EDGE V2 — Calibración conjunta 1X2",
        "",
        f"- Pronósticos walk-forward disponibles: **{report['walk_forward_predictions']}**",
        f"- Muestra comparable calibrada: **{report['calibrated_predictions']}**",
        f"- Periodo: **{report['first_prediction']}** a **{report['last_prediction']}**",
        f"- Método: temperatura multinomial, ajustada solo con bloques anteriores.",
        "",
        "| Métrica (misma muestra) | Original | Temperatura | Sesgo por clase |",
        "|---|---:|---:|---:|",
        f"| Log Loss | {raw['log_loss']:.6f} | {temperature['log_loss']:.6f} | {calibrated['log_loss']:.6f} |",
        f"| Brier | {raw['brier']:.6f} | {temperature['brier']:.6f} | {calibrated['brier']:.6f} |",
        f"| Accuracy | {raw['accuracy']:.4%} | {temperature['accuracy']:.4%} | {calibrated['accuracy']:.4%} |",
        "",
        "## Calibración por clase (sesgo regularizado)",
        "",
        "| Clase | Rango de probabilidad | N | Probabilidad media | Frecuencia observada | Brecha observado - predicho |",
        "|---|---|---:|---:|---:|---:|",
        *[
            f"| {class_name} | {bucket['range']} | {bucket['matches']} | "
            f"{bucket['mean_probability']:.4f} | {bucket['observed_frequency']:.4f} | "
            f"{bucket['calibration_gap']:+.4f} |"
            for class_name, buckets in report['reliability_class_bias'].items()
            for bucket in buckets
        ],
        "",
        f"- Pronósticos de calentamiento excluidos: **{report['excluded_warmup_predictions']}**",
        f"- Error máximo de suma 1X2 contra 100%: **{report['probability_sum_max_abs_error']:.3e}**",
        f"- Delta Log Loss temperatura: **{report['delta_log_loss_temperature']:+.6f}**",
        f"- Delta Log Loss sesgo por clase: **{report['delta_log_loss_class_bias']:+.6f}**",
        f"- Delta Brier sesgo por clase: **{report['delta_brier_class_bias']:+.6f}**",
        "- Activado en producción: **No**",
        "",
        "La comparación principal utiliza exactamente los mismos partidos para evitar sesgo de muestra.",
    ]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("1X2_CALIBRATION_AUDIT=" + json.dumps({
        "matches": report["calibrated_predictions"],
        "raw": raw, "temperature": temperature, "class_bias": calibrated,
        "delta_log_loss_temperature": report["delta_log_loss_temperature"],
        "delta_brier_temperature": report["delta_brier_temperature"],
        "delta_log_loss_class_bias": report["delta_log_loss_class_bias"],
        "delta_brier_class_bias": report["delta_brier_class_bias"],
        "delta_accuracy_class_bias": report["delta_accuracy_class_bias"],
        "max_sum_error": report["probability_sum_max_abs_error"],
        "temperature_blocks": len(report["temperature_blocks"]),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
