"""Auditoría temporal holdout: calibrador ajustado en train, elegido en validación y congelado en test."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime


def _metrics(rows):
    if not rows:
        return {"matches": 0, "log_loss": None, "brier": None, "accuracy": None}
    eps = 1e-15
    ll = bs = correct = 0.0
    for p, y in rows:
        p = min(1 - eps, max(eps, float(p)))
        y = int(y)
        ll += -(y * math.log(p) + (1-y) * math.log(1-p))
        bs += (p-y) ** 2
        correct += int((p >= 0.5) == bool(y))
    n = len(rows)
    return {"matches": n, "log_loss": ll/n, "brier": bs/n, "accuracy": correct/n}


def _calibration_bins(rows):
    """Desglose por deciles: probabilidad media frente a frecuencia observada."""
    bins = defaultdict(list)
    for p, y in rows:
        p = min(1.0, max(0.0, float(p)))
        bins[min(9, int(p * 10))].append((p, int(y)))
    return [
        {"decile": f"{bucket * 10}-{(bucket + 1) * 10}%", "matches": len(values),
         "mean_probability": sum(x[0] for x in values) / len(values),
         "observed_frequency": sum(x[1] for x in values) / len(values)}
        for bucket, values in sorted(bins.items())
    ]


def _split_indices(ordered, train_fraction, validation_fraction):
    """Elige cortes cercanos a 60/80% sin separar partidos del mismo kickoff."""
    n = len(ordered)
    boundaries = [i for i in range(1, n) if _date_key(ordered[i]) != _date_key(ordered[i - 1])]
    if len(boundaries) < 2:
        return None, None
    train_target = n * train_fraction
    validation_target = n * (train_fraction + validation_fraction)
    train_end = min(boundaries, key=lambda i: (abs(i - train_target), i))
    valid_boundaries = [i for i in boundaries if i > train_end]
    if not valid_boundaries:
        return None, None
    validation_end = min(valid_boundaries, key=lambda i: (abs(i - validation_target), i))
    return train_end, validation_end


def _fit_bins(rows):
    bins = defaultdict(list)
    for p, y in rows:
        bins[min(9, int(min(1.0, max(0.0, p))*10))].append(int(y))
    return {k: (len(v), sum(v)) for k, v in bins.items()}


def _apply(rows, fitted, prior_strength):
    output = []
    for p, y in rows:
        bucket = min(9, int(min(1.0, max(0.0, p))*10))
        n, wins = fitted.get(bucket, (0, 0))
        adjusted = (wins + prior_strength*p)/(n+prior_strength) if n+prior_strength else p
        output.append((adjusted, y))
    return output


def _wilson(successes, n, z=1.959963984540054):
    if not n:
        return None
    phat = successes/n
    denom = 1 + z*z/n
    center = (phat + z*z/(2*n))/denom
    half = z*math.sqrt(phat*(1-phat)/n + z*z/(4*n*n))/denom
    return [max(0.0, center-half), min(1.0, center+half)]


def _date_key(item):
    value = item["kickoff"]
    if hasattr(value, "year"):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _market_rows(items):
    markets = {}
    def put(name, rows):
        if rows:
            markets[name] = rows
    for index, name in enumerate(("1X2 local (diagnóstico)", "1X2 empate (diagnóstico)", "1X2 visitante (diagnóstico)")):
        put(name, [(float(x["probabilities"][index]), int(x["actual_1x2"] == index)) for x in items])
    for name in ("1X", "X2", "12"):
        put("Doble oportunidad "+name, [(x["double_chance"][name]["p"], x["double_chance"][name]["y"]) for x in items])
    put("BTTS Sí", [(x["predicted_btts_yes"], x["actual_btts_yes"]) for x in items])
    for line in items[0].get("total_goal_markets", {}):
        put("Over total "+line, [(x["total_goal_markets"][line]["over_probability"], x["total_goal_markets"][line]["actual_over"]) for x in items])
    for side in ("home", "away"):
        for line in items[0].get("team_goal_markets", {}).get(side, {}):
            put(f"Over goles {side} {line}", [(x["team_goal_markets"][side][line]["over_probability"], x["team_goal_markets"][side][line]["actual_over"]) for x in items])
    for market in items[0].get("winning_margin_markets", {}):
        put("Margen "+market, [(x["winning_margin_markets"][market]["p"], x["winning_margin_markets"][market]["y"]) for x in items])
    return markets


def _group_report(items, rows, calibrated_rows, key):
    groups = defaultdict(list)
    for item, raw, calibrated in zip(items, rows, calibrated_rows):
        value = item.get(key)
        if value in (None, ""):
            value = "Sin dato"
        groups[str(value)].append((raw, calibrated))
    report = []
    for name, values in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        if len(values) < 30:
            continue
        raw = _metrics([x[0] for x in values])
        cal = _metrics([x[1] for x in values])
        ci = _wilson(round(raw["accuracy"]*raw["matches"]), raw["matches"])
        report.append({"group": name, "matches": len(values), "raw": raw, "frozen_calibrated": cal, "raw_accuracy_95ci": ci})
    return report


def build_temporal_audit(predictions, *, train_fraction=0.60, validation_fraction=0.20,
                         prior_candidates=(0, 25, 50, 100, 200)):
    """60/20/20 cronológico; validación selecciona suavizado, test nunca ajusta."""
    if not (0 < train_fraction < 1 and 0 < validation_fraction < 1 and train_fraction + validation_fraction < 1):
        raise ValueError("Las fracciones train/validation deben ser positivas y sumar menos de 1.")
    ordered = sorted(predictions, key=_date_key)
    n = len(ordered)
    if n < 100:
        return {"status": "insufficient_sample", "matches": n, "minimum": 100}
    train_end, validation_end = _split_indices(ordered, train_fraction, validation_fraction)
    if train_end is None or validation_end is None or train_end < 30 or validation_end <= train_end or validation_end >= n:
        return {"status": "invalid_split", "matches": n}
    train, validation, test = ordered[:train_end], ordered[train_end:validation_end], ordered[validation_end:]
    markets = {}
    for name, all_rows in _market_rows(ordered).items():
        train_rows = all_rows[:train_end]
        validation_rows = all_rows[train_end:validation_end]
        test_rows = all_rows[validation_end:]
        if not train_rows or not validation_rows or not test_rows:
            continue
        fitted = _fit_bins(train_rows)
        candidates = []
        for strength in prior_candidates:
            candidate = _apply(validation_rows, fitted, float(strength))
            candidates.append(( _metrics(candidate)["log_loss"], float(strength)))
        selected_strength = min(candidates, key=lambda x: (x[0], x[1]))[1]
        calibrated_test = _apply(test_rows, fitted, selected_strength)
        raw_test = _metrics(test_rows)
        cal_test = _metrics(calibrated_test)
        if raw_test["matches"] == 0 or cal_test["matches"] == 0:
            continue
        markets[name] = {
            "train_matches": len(train_rows), "validation_matches": len(validation_rows),
            "test_matches": len(test_rows), "selected_prior_strength": selected_strength,
            "validation_selection_log_loss": min(candidates)[0],
            "raw_test": raw_test, "frozen_calibrated_test": cal_test,
            "delta_log_loss": cal_test["log_loss"]-raw_test["log_loss"],
            "delta_brier": cal_test["brier"]-raw_test["brier"],
            "train_decile_counts": {str(k): v[0] for k, v in fitted.items()},
            "test_calibration": _metrics(calibrated_test),
            "raw_test_deciles": _calibration_bins(test_rows),
            "frozen_calibrated_test_deciles": _calibration_bins(calibrated_test),
        }
        # Segmentación de estabilidad descriptiva en test, con calibrador idéntico congelado.
        test_items = test
        # DNB excluye empates; sus filas no se alinean uno-a-uno con todos los partidos.
        if len(test_rows) == len(test_items):
            for item in test_items:
                item["_audit_season"] = str(_date_key(item).year)
            markets[name]["by_season"] = _group_report(test_items, test_rows, calibrated_test, "_audit_season")
            markets[name]["by_competition"] = _group_report(test_items, test_rows, calibrated_test, "competition")
        else:
            markets[name]["by_season"] = []
            markets[name]["by_competition"] = []
    return {
        "status": "completed", "method": "chronological_60_20_20_frozen_decile_calibrator",
        "matches": n,
        "train": {"matches": len(train), "first": str(_date_key(train[0])), "last": str(_date_key(train[-1]))},
        "validation": {"matches": len(validation), "first": str(_date_key(validation[0])), "last": str(_date_key(validation[-1]))},
        "test": {"matches": len(test), "first": str(_date_key(test[0])), "last": str(_date_key(test[-1]))},
        "prior_candidates": list(prior_candidates), "markets": markets,
        "notes": ["El calibrador se ajusta solo con train.", "Validation selecciona únicamente la intensidad de suavizado.", "Test permanece congelado y no actualiza el calibrador.", "1X2 one-vs-rest son diagnósticos independientes y no forman un vector que sume 100%.", "Los intervalos Wilson se reportan para tasas de acierto por grupo; log loss y Brier se presentan descriptivamente."]
    }
