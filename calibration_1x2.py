"""Calibración 1X2 prequential: temperatura y sesgo de clase regularizado."""
from __future__ import annotations

import math


def _softmax(logits):
    pivot = max(logits)
    values = [math.exp(value - pivot) for value in logits]
    total = sum(values)
    return [value / total for value in values]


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
    logits = [math.log(max(1e-15, p / total)) / float(temperature) for p in values]
    return _softmax(logits)


def apply_class_bias(probabilities, biases):
    """Aplica interceptos por clase; el vector resultante siempre suma uno."""
    values = [float(p) for p in probabilities]
    offsets = [float(value) for value in biases]
    if len(values) != 3 or len(offsets) != 3:
        raise ValueError("Se requieren tres probabilidades y tres sesgos.")
    if any(not math.isfinite(p) or p < 0 for p in values):
        raise ValueError("Las probabilidades deben ser finitas y no negativas.")
    if any(not math.isfinite(value) for value in offsets):
        raise ValueError("Los sesgos deben ser finitos.")
    total = sum(values)
    if total <= 0:
        raise ValueError("La suma de probabilidades debe ser positiva.")
    logits = [math.log(max(1e-15, p / total)) + bias
              for p, bias in zip(values, offsets)]
    return _softmax(logits)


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
    return min(scored, key=lambda item: (item[0], abs(item[1] - 1.0)))[1]


def fit_class_bias(prior_rows, *, regularization=0.05, iterations=120):
    """Ajusta tres interceptos con L2; usa solo resultados previos al bloque futuro."""
    if not prior_rows:
        raise ValueError("Se necesita una muestra previa para ajustar sesgos.")
    if regularization < 0 or iterations < 1:
        raise ValueError("Regularización e iteraciones no válidas.")
    biases = [0.0, 0.0, 0.0]
    learning_rate = 0.5
    for _ in range(iterations):
        gradients = [0.0, 0.0, 0.0]
        for probabilities, actual in prior_rows:
            predicted = apply_class_bias(probabilities, biases)
            for index in range(3):
                gradients[index] += predicted[index] - int(actual == index)
        count = len(prior_rows)
        gradients = [
            gradients[index] / count + 2.0 * regularization * biases[index]
            for index in range(3)
        ]
        biases = [biases[index] - learning_rate * gradients[index]
                  for index in range(3)]
        center = sum(biases) / 3.0
        biases = [value - center for value in biases]
    return biases


def _metrics(rows, probability_key="probabilities"):
    if not rows:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None}
    losses, briers, correct = [], [], 0
    for item in rows:
        probabilities = item[probability_key]
        actual = int(item["actual_1x2"])
        losses.append(-math.log(max(1e-15, probabilities[actual])))
        briers.append(sum((p - (1.0 if i == actual else 0.0)) ** 2
                          for i, p in enumerate(probabilities)))
        correct += int(max(range(3), key=lambda i: probabilities[i]) == actual)
    n = len(rows)
    return {"matches": n, "log_loss": sum(losses) / n,
            "brier": sum(briers) / n, "accuracy": correct / n}


def _reliability_by_class(rows, probability_key):
    output = {}
    for class_index, class_name in enumerate(("local", "empate", "visitante")):
        buckets = []
        for bucket_index in range(10):
            lower, upper = bucket_index / 10, (bucket_index + 1) / 10
            selected = [
                item for item in rows
                if lower <= item[probability_key][class_index]
                and (item[probability_key][class_index] < upper
                     or (bucket_index == 9 and item[probability_key][class_index] <= 1.0))
            ]
            if not selected:
                continue
            count = len(selected)
            mean_probability = sum(item[probability_key][class_index] for item in selected) / count
            observed = sum(int(item["actual_1x2"] == class_index) for item in selected) / count
            buckets.append({
                "range": f"{lower:.1f}-{upper:.1f}",
                "matches": count,
                "mean_probability": mean_probability,
                "observed_frequency": observed,
                "calibration_gap": observed - mean_probability,
            })
        output[class_name] = buckets
    return output


def prequential_temperature_calibration(predictions, *, min_history=300, block_size=50):
    """Evalúa temperatura e interceptos por clase en bloques cronológicos futuros."""
    if min_history < 1 or block_size < 1:
        raise ValueError("min_history y block_size deben ser positivos.")
    ordered = sorted(predictions, key=lambda row: row["kickoff"])
    history = []
    evaluated = []
    temperatures = []
    bias_blocks = []
    for start in range(0, len(ordered), block_size):
        block = ordered[start:start + block_size]
        if len(history) >= min_history:
            temperature = fit_temperature(history)
            biases = fit_class_bias(history)
            temperatures.append({
                "history_matches": len(history), "temperature": temperature,
                "block_matches": len(block), "first_kickoff": str(block[0]["kickoff"]),
                "last_kickoff": str(block[-1]["kickoff"]),
            })
            bias_blocks.append({
                "history_matches": len(history), "biases": biases,
                "block_matches": len(block), "first_kickoff": str(block[0]["kickoff"]),
                "last_kickoff": str(block[-1]["kickoff"]),
            })
            for item in block:
                calibrated = dict(item)
                calibrated["temperature_probabilities"] = apply_temperature(
                    item["probabilities"], temperature
                )
                calibrated["class_bias_probabilities"] = apply_class_bias(
                    item["probabilities"], biases
                )
                evaluated.append(calibrated)
        history.extend((item["probabilities"], item["actual_1x2"]) for item in block)

    raw = _metrics(evaluated, "probabilities")
    temperature_metrics = _metrics(evaluated, "temperature_probabilities")
    bias_metrics = _metrics(evaluated, "class_bias_probabilities")
    return {
        "method": "prequential_multinomial_temperature_and_regularized_class_bias",
        "min_history": min_history,
        "block_size": block_size,
        "total_predictions": len(ordered),
        "calibrated_predictions": len(evaluated),
        "excluded_warmup_predictions": len(ordered) - len(evaluated),
        "raw_same_sample": raw,
        "temperature": temperature_metrics,
        "class_bias": bias_metrics,
        "delta_log_loss_temperature": temperature_metrics["log_loss"] - raw["log_loss"] if evaluated else None,
        "delta_brier_temperature": temperature_metrics["brier"] - raw["brier"] if evaluated else None,
        "delta_log_loss_class_bias": bias_metrics["log_loss"] - raw["log_loss"] if evaluated else None,
        "delta_brier_class_bias": bias_metrics["brier"] - raw["brier"] if evaluated else None,
        "delta_accuracy_class_bias": bias_metrics["accuracy"] - raw["accuracy"] if evaluated else None,
        "temperature_blocks": temperatures,
        "class_bias_blocks": bias_blocks,
        "reliability_raw": _reliability_by_class(evaluated, "probabilities"),
        "reliability_class_bias": _reliability_by_class(evaluated, "class_bias_probabilities"),
        "probability_sum_max_abs_error": max(
            (abs(sum(item["class_bias_probabilities"]) - 1.0) for item in evaluated),
            default=0.0,
        ),
        "production_activated": False,
    }
