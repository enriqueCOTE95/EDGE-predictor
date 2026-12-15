"""Calibración conjunta 1X2 con temperatura multinomial y evaluación prequential."""
from __future__ import annotations

import math


def apply_temperature(probabilities, temperature):
    """Aplica temperature scaling al vector 1X2 y devuelve un simplex válido."""
    if not math.isfinite(float(temperature)) or temperature <= 0:
        raise ValueError("La temperatura debe ser positiva y finita.")
    values = [float(p) for p in probabilities]
    if len(values) != 3 or any(not math.isfinite(p) or p < 0 for p in values):
        raise ValueError("Se requieren tres probabilidades 1X2 válidas.")
    total = sum(values)
    if total <= 0:
        raise ValueError("La suma de probabilidades debe ser positiva.")
    eps = 1e-15
    logits = [math.log(max(eps, p / total)) / float(temperature) for p in values]
    pivot = max(logits)
    exp_values = [math.exp(x - pivot) for x in logits]
    denominator = sum(exp_values)
    return [x / denominator for x in exp_values]


def _mean_log_loss(rows, temperature):
    losses = []
    for probabilities, actual in rows:
        calibrated = apply_temperature(probabilities, temperature)
        losses.append(-math.log(max(1e-15, calibrated[int(actual)])))
    return sum(losses) / len(losses) if losses else None


def fit_temperature(prior_rows):
    """Selecciona T por log loss en pronósticos históricos ya resueltos."""
    if not prior_rows:
        raise ValueError("Se necesita una muestra previa para ajustar temperatura.")
    candidates = [round(0.50 + i * 0.05, 2) for i in range(31)]
    scored = [(_mean_log_loss(prior_rows, temperature), temperature)
              for temperature in candidates]
    # En empates se prefiere T más cercana a 1 para evitar ajustes innecesarios.
    return min(scored, key=lambda item: (item[0], abs(item[1] - 1.0)))[1]


def _metrics(rows, use_calibrated=False):
    if not rows:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None}
    losses, briers, correct = [], [], 0
    for item in rows:
        probabilities = (item["calibrated_probabilities"] if use_calibrated
                         else item["probabilities"])
        actual = int(item["actual_1x2"])
        losses.append(-math.log(max(1e-15, probabilities[actual])))
        briers.append(sum((p - (1.0 if i == actual else 0.0)) ** 2
                          for i, p in enumerate(probabilities)))
        correct += int(max(range(3), key=lambda i: probabilities[i]) == actual)
    n = len(rows)
    return {"matches": n, "log_loss": sum(losses) / n,
            "brier": sum(briers) / n, "accuracy": correct / n}


def prequential_temperature_calibration(predictions, *, min_history=300, block_size=50):
    """Calibra bloques futuros con T ajustada solo en resultados de bloques anteriores."""
    if min_history < 1 or block_size < 1:
        raise ValueError("min_history y block_size deben ser positivos.")
    ordered = sorted(predictions, key=lambda row: row["kickoff"])
    history = []
    evaluated = []
    temperatures = []
    for start in range(0, len(ordered), block_size):
        block = ordered[start:start + block_size]
        if len(history) >= min_history:
            temperature = fit_temperature(history)
            temperatures.append({"history_matches": len(history), "temperature": temperature,
                                 "block_matches": len(block),
                                 "first_kickoff": str(block[0]["kickoff"]),
                                 "last_kickoff": str(block[-1]["kickoff"])})
            for item in block:
                calibrated = dict(item)
                calibrated["calibrated_probabilities"] = apply_temperature(
                    item["probabilities"], temperature
                )
                evaluated.append(calibrated)
        # Solo después de predecir todo el bloque se incorporan sus resultados.
        history.extend((item["probabilities"], item["actual_1x2"]) for item in block)

    raw = _metrics(evaluated, False)
    calibrated = _metrics(evaluated, True)
    return {
        "method": "prequential_multinomial_temperature_scaling",
        "min_history": min_history,
        "block_size": block_size,
        "total_predictions": len(ordered),
        "calibrated_predictions": len(evaluated),
        "excluded_warmup_predictions": len(ordered) - len(evaluated),
        "raw_same_sample": raw,
        "calibrated": calibrated,
        "delta_log_loss": calibrated["log_loss"] - raw["log_loss"] if evaluated else None,
        "delta_brier": calibrated["brier"] - raw["brier"] if evaluated else None,
        "delta_accuracy": calibrated["accuracy"] - raw["accuracy"] if evaluated else None,
        "temperature_blocks": temperatures,
        "probability_sum_max_abs_error": max(
            (abs(sum(item["calibrated_probabilities"]) - 1.0) for item in evaluated),
            default=0.0,
        ),
        "production_activated": False,
    }
