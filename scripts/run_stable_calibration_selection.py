"""Auditoría de selección estable de calibradores por familia.

Compara ventanas internas de 150/300/500 partidos, penalización por
inestabilidad entre subventanas y umbral mínimo para cambiar de método.
La selección usa exclusivamente validación anterior al bloque externo.
No combina matrices por familia ni modifica la ruta de producción.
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
from multiobjective_scoreline_calibration import _family_losses, fit_multiobjective_temperature
from two_band_scoreline_calibration import fit_two_band_temperature, scoreline_distribution_two_band

DATA = Path("data/football_history.csv")
OUT_JSON = Path("reports/stable_calibration_selection.json")
OUT_MD = Path("reports/stable_calibration_selection.md")
MAX_GOALS = 10
WARMUP = 300
OUTER_BLOCK = 250
FIT_WINDOW = 1000
WINDOWS = (150, 300, 500)
PENALTIES = (0.0, 0.25, 0.50)
SWITCH_THRESHOLDS = (0.0, 0.001, 0.002, 0.005)
JOINT_CANDIDATES = [round(0.70 + i * 0.05, 2) for i in range(31)]
MULTI_CANDIDATES = [round(0.70 + i * 0.05, 2) for i in range(31)]
LOW_CANDIDATES = [round(1.40 + i * 0.10, 2) for i in range(37)]
HIGH_CANDIDATES = [round(0.90 + i * 0.10, 2) for i in range(17)]
METHODS = ("raw", "joint", "multiobjective", "two_band")
FAMILIES = ("1x2", "double_chance", "dnb", "total_goals", "team_goals", "btts", "winning_margin")


def fit_methods(rows):
    return {
        "joint": {"temperature": fit_temperature(rows, candidates=JOINT_CANDIDATES, max_goals=MAX_GOALS)},
        "multiobjective": fit_multiobjective_temperature(rows, candidates=MULTI_CANDIDATES, max_goals=MAX_GOALS),
        "two_band": fit_two_band_temperature(rows, low_candidates=LOW_CANDIDATES,
                                             high_candidates=HIGH_CANDIDATES, max_goals=MAX_GOALS),
    }


def family_losses(rows, fitted):
    matrices = {name: [] for name in METHODS}
    for item in rows:
        h, a = item["predicted_home_goals"], item["predicted_away_goals"]
        matrices["raw"].append(scoreline_distribution(h, a, temperature=1.0, max_goals=MAX_GOALS))
        matrices["joint"].append(scoreline_distribution(h, a, temperature=fitted["joint"]["temperature"], max_goals=MAX_GOALS))
        matrices["multiobjective"].append(scoreline_distribution(h, a, temperature=fitted["multiobjective"]["temperature"], max_goals=MAX_GOALS))
        matrices["two_band"].append(scoreline_distribution_two_band(
            h, a, temperature_low=fitted["two_band"]["temperature_low"],
            temperature_high=fitted["two_band"]["temperature_high"], max_goals=MAX_GOALS))
    hg = np.asarray([int(x["actual_home_goals"]) for x in rows])
    ag = np.asarray([int(x["actual_away_goals"]) for x in rows])
    return {method: _family_losses(np.asarray(values, dtype=float), hg, ag)
            for method, values in matrices.items()}


def weighted_mean(values):
    return float(np.mean(values))


def main():
    frame = parse_history_csv(DATA.read_text(encoding="utf-8-sig"))
    predictions = walk_forward_backtest(
        frame, min_team_matches=5, max_team_matches=50,
        min_competition_matches=5, goal_shrinkage_strength=5,
        include_predictions=True).get("predictions", [])
    if len(predictions) <= WARMUP + max(WINDOWS):
        raise RuntimeError("Muestra insuficiente para selección estable.")
    if max(max(int(x["actual_home_goals"]), int(x["actual_away_goals"])) for x in predictions) > MAX_GOALS:
        raise RuntimeError("Hay marcadores fuera del soporte 0..10.")

    results = {}
    for window in WINDOWS:
        states = {}
        counters = {}
        accum = {}
        blocks = []
        fixed_accum = {family: {method: [] for method in METHODS} for family in FAMILIES}
        for penalty in PENALTIES:
            for threshold in SWITCH_THRESHOLDS:
                key = f"w{window}_p{penalty:.2f}_t{threshold:.3f}"
                states[key] = {family: "raw" for family in FAMILIES}
                counters[key] = {family: Counter() for family in FAMILIES}
                accum[key] = {family: [] for family in FAMILIES}

        for start in range(WARMUP + window, len(predictions), OUTER_BLOCK):
            val_start = start - window
            selection_train = predictions[max(0, val_start-FIT_WINDOW):val_start]
            validation = predictions[val_start:start]
            outer_train = predictions[max(0, start-FIT_WINDOW):start]
            test = predictions[start:start+OUTER_BLOCK]
            if not selection_train or not validation or not outer_train or not test:
                continue

            inner_fit = fit_methods(selection_train)
            outer_fit = fit_methods(outer_train)
            # Tres segmentos cronológicos permiten medir variabilidad sin tocar el bloque externo.
            segments = [part for part in np.array_split(np.asarray(validation, dtype=object), 3) if len(part)]
            segment_losses = [family_losses(list(part), inner_fit) for part in segments]
            val_mean, val_std = {}, {}
            for method in METHODS:
                for family in FAMILIES:
                    vals = [float(x[method][family]) for x in segment_losses]
                    val_mean[(method, family)] = weighted_mean(vals)
                    val_std[(method, family)] = float(np.std(vals))

            outer_losses = family_losses(test, outer_fit)
            for family in FAMILIES:
                for method in METHODS:
                    fixed_accum[family][method].append((float(outer_losses[method][family]), len(test)))
            for penalty in PENALTIES:
                for threshold in SWITCH_THRESHOLDS:
                    key = f"w{window}_p{penalty:.2f}_t{threshold:.3f}"
                    selected = {}
                    for family in FAMILIES:
                        scores = {m: val_mean[(m, family)] + penalty * val_std[(m, family)]
                                  for m in METHODS}
                        challenger = min(METHODS, key=lambda m: scores[m])
                        incumbent = states[key][family]
                        # Solo cambia si la mejora supera el umbral; evita cambios por ruido.
                        if scores[incumbent] - scores[challenger] >= threshold:
                            incumbent = challenger
                        states[key][family] = incumbent
                        selected[family] = incumbent
                        counters[key][family][incumbent] += len(test)
                        accum[key][family].append((float(outer_losses[incumbent][family]), len(test)))
                    blocks.append({
                        "config": key, "test_matches": len(test),
                        "selected_by_family": selected,
                        "validation_score": {
                            family: {m: round(val_mean[(m, family)] + penalty * val_std[(m, family)], 8)
                                     for m in METHODS} for family in FAMILIES
                        },
                    })

        for penalty in PENALTIES:
            for threshold in SWITCH_THRESHOLDS:
                key = f"w{window}_p{penalty:.2f}_t{threshold:.3f}"
                family_result = {}
                for family in FAMILIES:
                    vals = accum[key][family]
                    if not vals:
                        continue
                    family_result[family] = {
                        "log_loss": sum(v*n for v, n in vals) / sum(n for _, n in vals),
                        "selected_matches_by_method": dict(counters[key][family]),
                    }
                results[key] = {
                    "window": window, "stability_penalty": penalty,
                    "minimum_switch_improvement": threshold,
                    "outer_blocks": len(accum[key][FAMILIES[0]]),
                    "families": family_result,
                    "fixed_method_log_loss": {
                        family: {method: sum(v*n for v, n in fixed_accum[family][method]) / sum(n for _, n in fixed_accum[family][method])
                                 for method in METHODS} for family in FAMILIES
                    },
                }

    if not results:
        raise RuntimeError("No se generaron resultados de selección estable.")
    report = {
        "method": "stable_nested_chronological_family_calibrator_selection",
        "team_history_window": 50,
        "goal_shrinkage_strength": 5.0,
        "matches_total_walk_forward": len(predictions),
        "initial_warmup_matches": WARMUP,
        "outer_block_size": OUTER_BLOCK,
        "fit_window_max": FIT_WINDOW,
        "windows_tested": list(WINDOWS),
        "stability_penalties": list(PENALTIES),
        "switch_thresholds": list(SWITCH_THRESHOLDS),
        "results": results,
        "candidate_methods": list(METHODS),
        "families": list(FAMILIES),
        "operational_combination_enabled": False,
        "production_activated": False,
        "warning": "Auditoría experimental; selección independiente por familia. No se fusionan matrices ni se activa producción.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# EDGE V2 — Selección estable de calibradores", "",
             f"- Predicciones walk-forward disponibles: **{len(predictions):,}**",
             f"- Ventanas internas: **{', '.join(map(str, WINDOWS))} partidos**",
             f"- Penalizaciones de inestabilidad: **{', '.join(map(str, PENALTIES))}**",
             f"- Umbrales mínimos de cambio: **{', '.join(map(str, SWITCH_THRESHOLDS))}**", "",
             "La selección usa tres subventanas internas; el bloque externo posterior solo evalúa.",
             "La configuración de referencia debe compararse contra el mejor método fijo por familia.",
             "No se combinan matrices de familias y no se modifica producción.", "",
             "| Configuración | 1X2 | Doble oportunidad | DNB | Totales | Goles equipo | BTTS | Margen |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for key, value in results.items():
        f = value["families"]
        lines.append("| " + key + " | " + " | ".join(f"{f[x]['log_loss']:.5f}" for x in FAMILIES) + " |")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("STABLE_CALIBRATION_SELECTION=" + json.dumps({
        "configurations": len(results), "windows": list(WINDOWS),
        "production_activated": False,
        "best_by_family": {
            family: min((key for key, value in results.items() if family in value["families"]),
                        key=lambda key: results[key]["families"][family]["log_loss"])
            for family in FAMILIES
        },
    }))


if __name__ == "__main__":
    main()
