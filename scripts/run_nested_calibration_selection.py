"""Selección anidada y prequential de calibradores por familia.

La selección se realiza en una ventana histórica interna. El bloque exterior
permanece intacto hasta la evaluación. Es una auditoría de investigación:
cada familia se evalúa con el calibrador que ganó su ventana interna, pero
NO se combinan esas matrices en una salida operativa.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from joint_scoreline_calibration import fit_temperature, scoreline_distribution
from model_validation import walk_forward_backtest
from multiobjective_scoreline_calibration import (
    _family_losses, fit_multiobjective_temperature,
)
from two_band_scoreline_calibration import (
    fit_two_band_temperature, scoreline_distribution_two_band,
)

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/nested_calibration_selection.json")
OUT_MD = Path("reports/nested_calibration_selection.md")
MAX_GOALS = 10
INITIAL_WARMUP = 300
INNER_VALIDATION = 150
OUTER_BLOCK = 250
FIT_WINDOW = 1000
JOINT_CANDIDATES = [round(0.70 + i * 0.05, 2) for i in range(31)]
MULTI_CANDIDATES = [round(0.70 + i * 0.05, 2) for i in range(31)]
LOW_CANDIDATES = [round(1.40 + i * 0.10, 2) for i in range(37)]
HIGH_CANDIDATES = [round(0.90 + i * 0.10, 2) for i in range(17)]
METHODS = ("raw", "joint", "multiobjective", "two_band")
FAMILIES = (
    "1x2", "double_chance", "dnb", "total_goals",
    "team_goals", "btts", "winning_margin",
)


def fit_methods(rows):
    return {
        "joint": {"temperature": fit_temperature(
            rows, candidates=JOINT_CANDIDATES, max_goals=MAX_GOALS)},
        "multiobjective": fit_multiobjective_temperature(
            rows, candidates=MULTI_CANDIDATES, max_goals=MAX_GOALS),
        "two_band": fit_two_band_temperature(
            rows, low_candidates=LOW_CANDIDATES,
            high_candidates=HIGH_CANDIDATES, max_goals=MAX_GOALS),
    }


def family_losses(rows, fitted):
    matrices = {name: [] for name in METHODS}
    for item in rows:
        h = item["predicted_home_goals"]
        a = item["predicted_away_goals"]
        matrices["raw"].append(scoreline_distribution(
            h, a, temperature=1.0, max_goals=MAX_GOALS))
        matrices["joint"].append(scoreline_distribution(
            h, a, temperature=fitted["joint"]["temperature"],
            max_goals=MAX_GOALS))
        matrices["multiobjective"].append(scoreline_distribution(
            h, a, temperature=fitted["multiobjective"]["temperature"],
            max_goals=MAX_GOALS))
        matrices["two_band"].append(scoreline_distribution_two_band(
            h, a,
            temperature_low=fitted["two_band"]["temperature_low"],
            temperature_high=fitted["two_band"]["temperature_high"],
            max_goals=MAX_GOALS))
    hg = np.asarray([int(x["actual_home_goals"]) for x in rows])
    ag = np.asarray([int(x["actual_away_goals"]) for x in rows])
    return {
        method: _family_losses(np.asarray(values, dtype=float), hg, ag)
        for method, values in matrices.items()
    }


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    backtest = walk_forward_backtest(
        frame, min_team_matches=5, max_team_matches=50,
        min_competition_matches=5, goal_shrinkage_strength=5,
        include_predictions=True)
    predictions = backtest.get("predictions", [])
    if len(predictions) <= INITIAL_WARMUP + INNER_VALIDATION:
        raise RuntimeError("Muestra insuficiente para selección anidada.")
    if max(max(int(x["actual_home_goals"]), int(x["actual_away_goals"]))
           for x in predictions) > MAX_GOALS:
        raise RuntimeError("Hay marcadores fuera del soporte 0..10.")

    outer = []
    selection_counts = {family: Counter() for family in FAMILIES}
    for start in range(INITIAL_WARMUP + INNER_VALIDATION,
                       len(predictions), OUTER_BLOCK):
        inner_start = start - INNER_VALIDATION
        selection_train = predictions[max(0, inner_start-FIT_WINDOW):inner_start]
        validation = predictions[inner_start:start]
        outer_train = predictions[max(0, start-FIT_WINDOW):start]
        test = predictions[start:start+OUTER_BLOCK]
        if not selection_train or not validation or not outer_train or not test:
            continue

        # Nivel interno: entrenar antes de la validación y seleccionar por familia.
        inner_fit = fit_methods(selection_train)
        validation_losses = family_losses(validation, inner_fit)
        selected = {
            family: min(METHODS, key=lambda method: validation_losses[method][family])
            for family in FAMILIES
        }

        # Nivel externo: reajustar solo con el pasado y evaluar el siguiente bloque.
        outer_fit = fit_methods(outer_train)
        test_losses = family_losses(test, outer_fit)
        block_record = {
            "test_matches": len(test),
            "validation_matches": len(validation),
            "selection_train_matches": len(selection_train),
            "selected_by_family": selected,
            "validation_losses": validation_losses,
            "outer_losses": test_losses,
            "selected_outer_losses": {},
        }
        for family, method in selected.items():
            selection_counts[family][method] += len(test)
            block_record["selected_outer_losses"][family] = test_losses[method][family]
        outer.append(block_record)

    if not outer:
        raise RuntimeError("No se generaron bloques externos.")

    summary = {}
    total_test_matches = sum(x["test_matches"] for x in outer)
    for family in FAMILIES:
        summary[family] = {}
        for method in METHODS:
            weighted = [
                (block["outer_losses"][method][family], block["test_matches"])
                for block in outer
            ]
            summary[family][method] = {
                "log_loss": sum(value * n for value, n in weighted) /
                            sum(n for _, n in weighted),
                "selected_blocks": sum(
                    1 for block in outer
                    if block["selected_by_family"][family] == method),
                "selected_matches": selection_counts[family][method],
            }
        selected_weighted = [
            (block["selected_outer_losses"][family], block["test_matches"])
            for block in outer
        ]
        summary[family]["nested_selected"] = {
            "log_loss": sum(value*n for value, n in selected_weighted) /
                        sum(n for _, n in selected_weighted),
            "selected_blocks": len(outer),
            "selected_matches": total_test_matches,
        }

    report = {
        "method": "nested_chronological_family_specific_calibrator_selection",
        "team_history_window": 50,
        "goal_shrinkage_strength": 5.0,
        "matches_total_walk_forward": len(predictions),
        "initial_warmup_matches": INITIAL_WARMUP,
        "inner_validation_matches_per_block": INNER_VALIDATION,
        "outer_block_size": OUTER_BLOCK,
        "fit_window_max": FIT_WINDOW,
        "matches_evaluated_outer": total_test_matches,
        "outer_blocks": len(outer),
        "first_test_kickoff": str(predictions[
            INITIAL_WARMUP + INNER_VALIDATION]["kickoff"]),
        "last_test_kickoff": str(predictions[-1]["kickoff"]),
        "families": summary,
        "block_details": outer,
        "candidate_methods": list(METHODS),
        "selection_metric": "family-specific mean Log Loss on the immediately preceding inner validation window",
        "operational_combination_enabled": False,
        "production_activated": False,
        "warning": (
            "Family-specific winners are evaluated independently. Their probability "
            "matrices are not merged; a separate constrained reconciliation is required "
            "before any combined operational output."
        ),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# EDGE V2 — Selección anidada de calibradores por familia", "",
        f"- Partidos evaluados en bloques externos: **{total_test_matches:,}**",
        f"- Bloques externos: **{len(outer)}**",
        f"- Ventana interna de selección: **{INNER_VALIDATION} partidos**",
        f"- Ventana máxima de ajuste: **{FIT_WINDOW} partidos**",
        f"- Periodo evaluado: **{report['first_test_kickoff']} a {report['last_test_kickoff']}**", "",
        "Cada ganador se elige usando una ventana interna anterior al bloque externo. "
        "Los resultados externos no participan en esa selección.", "",
        "| Familia | Sin calibrar | Joint | Multiobjetivo | Dos bandas | Selección anidada | Método más seleccionado |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for family in FAMILIES:
        values = summary[family]
        winner = min(METHODS, key=lambda method: values[method]["log_loss"])
        lines.append(
            f"| {family} | {values['raw']['log_loss']:.5f} | "
            f"{values['joint']['log_loss']:.5f} | "
            f"{values['multiobjective']['log_loss']:.5f} | "
            f"{values['two_band']['log_loss']:.5f} | "
            f"{values['nested_selected']['log_loss']:.5f} | {winner} |")
    lines.extend([
        "", "## Salvaguardas", "",
        "- Selección cronológica anidada; no se utiliza el bloque externo para elegir calibrador.",
        "- Cada calibrador se reajusta con datos anteriores al bloque evaluado.",
        "- Los ganadores por familia NO se mezclan en probabilidades operativas.",
        "- La combinación requiere una etapa independiente de reconciliación matemática.",
        "- Auditoría experimental; no activa cambios en producción.", "",
    ])
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("NESTED_CALIBRATION_SELECTION=" + json.dumps({
        "matches_evaluated_outer": total_test_matches,
        "outer_blocks": len(outer),
        "families": summary,
        "production_activated": False,
    }))


if __name__ == "__main__":
    main()
