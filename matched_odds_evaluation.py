"""Evaluación estrictamente emparejada EDGE vs consenso histórico 1X2.

No consulta APIs, no modifica el ledger ni el modelo. Requiere un mapeo
explícito fixture_id -> record_key y snapshots ya reconstruidos/analizados.
"""
from __future__ import annotations
import math
import random
from datetime import datetime
from typing import Any

LABELS = ("home", "draw", "away")
EPSILON = 1e-15


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} debe ser timestamp ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field} debe ser timestamp ISO-8601") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{field} debe incluir zona horaria")
    return parsed


def _vector(values: dict[str, Any], labels: tuple[str, ...], field: str) -> dict[str, float]:
    if not isinstance(values, dict) or set(values) != set(labels):
        raise ValueError(f"{field} debe contener exactamente {', '.join(labels)}")
    result = {}
    for label in labels:
        value = values[label]
        if isinstance(value, bool):
            raise ValueError(f"{field}.{label} debe ser numérica")
        try:
            probability = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field}.{label} debe ser numérica") from None
        if not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
            raise ValueError(f"{field}.{label} debe estar entre 0 y 1")
        result[label] = probability
    if not math.isclose(sum(result.values()), 1.0, rel_tol=0.0, abs_tol=1e-6):
        raise ValueError(f"{field} debe sumar 1")
    return result


def _ledger_actual(row: dict[str, Any]) -> str:
    if str(row.get("snapshot_status", "")).upper() != "EVALUATED":
        raise ValueError("ledger_not_evaluated")
    try:
        home = int(row.get("actual_home_score"))
        away = int(row.get("actual_away_score"))
    except (TypeError, ValueError):
        raise ValueError("missing_actual_score") from None
    return "home" if home > away else "draw" if home == away else "away"


def build_matched_1x2_dataset(
    prediction_rows: list[dict[str, Any]],
    analyzed_market_snapshots: list[dict[str, Any]],
    fixture_to_record_key: dict[str, str],
    require_market_at_or_before_prediction: bool = True,
) -> dict[str, Any]:
    """Join exact fixture mappings to evaluated EDGE forecasts and market snapshots.

    Each analyzed snapshot must contain fixture_id, cutoff_utc, status='ok',
    and market_analysis.consensus_median_no_vig with home/draw/away.
    For a contemporaneous comparison, the market cutoff must not be later
    than EDGE generated_at_utc. Closing snapshots can be evaluated separately
    with this guard disabled and must be labelled as a closing benchmark.
    """
    if not isinstance(prediction_rows, list) or not isinstance(analyzed_market_snapshots, list):
        raise ValueError("prediction_rows y analyzed_market_snapshots deben ser listas")
    if not isinstance(fixture_to_record_key, dict):
        raise ValueError("fixture_to_record_key debe ser un mapeo explícito")

    ledger_by_key: dict[str, dict[str, Any]] = {}
    for row in prediction_rows:
        if not isinstance(row, dict):
            continue
        key = str(row.get("record_key") or "")
        if not key:
            continue
        if key in ledger_by_key:
            raise ValueError(f"record_key duplicado en ledger: {key}")
        ledger_by_key[key] = row

    reverse_keys = list(map(str, fixture_to_record_key.values()))
    if len(reverse_keys) != len(set(reverse_keys)):
        raise ValueError("El mapeo debe ser uno-a-uno; un record_key no puede representar varios fixtures")

    matched, excluded = [], []
    seen_snapshots = set()
    for snapshot in analyzed_market_snapshots:
        if not isinstance(snapshot, dict):
            excluded.append({"reason": "invalid_snapshot"})
            continue
        fixture_id = str(snapshot.get("fixture_id") or "")
        cutoff_text = snapshot.get("cutoff_utc")
        identity = (fixture_id, str(cutoff_text))
        if identity in seen_snapshots:
            excluded.append({"fixture_id": fixture_id, "reason": "duplicate_snapshot"})
            continue
        seen_snapshots.add(identity)

        record_key = fixture_to_record_key.get(fixture_id)
        if not record_key:
            excluded.append({"fixture_id": fixture_id, "reason": "fixture_not_explicitly_mapped"})
            continue
        ledger = ledger_by_key.get(str(record_key))
        if ledger is None:
            excluded.append({"fixture_id": fixture_id, "record_key": record_key, "reason": "ledger_record_missing"})
            continue
        if snapshot.get("status") != "ok":
            excluded.append({"fixture_id": fixture_id, "record_key": record_key, "reason": "market_consensus_unavailable"})
            continue

        try:
            kickoff = _timestamp(ledger.get("kickoff_utc"), "kickoff_utc")
            benchmark_kickoff = _timestamp(
                snapshot.get("benchmark_kickoff_utc") or ledger.get("kickoff_utc"),
                "benchmark_kickoff_utc",
            )
            generated = _timestamp(ledger.get("generated_at_utc"), "generated_at_utc")
            cutoff = _timestamp(cutoff_text, "cutoff_utc")
            if generated >= benchmark_kickoff:
                raise ValueError("EDGE forecast was not generated before actual kickoff")
            if cutoff >= benchmark_kickoff:
                raise ValueError("market snapshot is not pre-match relative to actual kickoff")
            if require_market_at_or_before_prediction and cutoff > generated:
                raise ValueError("market snapshot is later than EDGE forecast")
            actual = _ledger_actual(ledger)
            edge = _vector({
                "home": ledger.get("home_win"),
                "draw": ledger.get("draw"),
                "away": ledger.get("away_win"),
            }, LABELS, "edge_probabilities")
            analysis = snapshot.get("market_analysis")
            if not isinstance(analysis, dict):
                raise ValueError("market_analysis ausente")
            try:
                bookmaker_count = int(analysis.get("bookmaker_count", 0))
            except (TypeError, ValueError):
                raise ValueError("bookmaker_count inválido") from None
            if bookmaker_count < 2:
                raise ValueError("consenso requiere al menos dos casas independientes")
            market = _vector(
                analysis.get("consensus_median_no_vig"), LABELS,
                "market_consensus_no_vig",
            )
        except ValueError as exc:
            excluded.append({
                "fixture_id": fixture_id, "record_key": record_key,
                "reason": str(exc),
            })
            continue

        matched.append({
            "fixture_id": fixture_id,
            "record_key": str(record_key),
            "kickoff_utc": kickoff.isoformat(),
            "benchmark_kickoff_utc": benchmark_kickoff.isoformat(),
            "edge_generated_at_utc": generated.isoformat(),
            "market_cutoff_utc": cutoff.isoformat(),
            "model_version": str(ledger.get("model_version") or ""),
            "actual": actual,
            "edge_probabilities": edge,
            "market_probabilities": market,
            "market_bookmaker_count": bookmaker_count,
        })
    matched.sort(key=lambda row: (row["kickoff_utc"], row["fixture_id"]))
    return {"matched_rows": matched, "excluded": excluded,
            "matched_count": len(matched), "excluded_count": len(excluded)}


def _metrics(rows: list[dict[str, Any]], probability_field: str) -> dict[str, Any]:
    if not rows:
        return {"sample_size": 0, "log_loss": None, "brier_score": None, "accuracy": None}
    log_losses, briers, hits = [], [], []
    for row in rows:
        probabilities = row[probability_field]
        actual = row["actual"]
        log_losses.append(-math.log(max(probabilities[actual], EPSILON)))
        briers.append(sum(
            (probabilities[label] - (1.0 if label == actual else 0.0)) ** 2
            for label in LABELS
        ))
        hits.append(max(probabilities, key=probabilities.get) == actual)
    n = len(rows)
    return {
        "sample_size": n,
        "log_loss": sum(log_losses) / n,
        "brier_score": sum(briers) / n,
        "accuracy": sum(hits) / n,
    }


def _class_calibration(rows: list[dict[str, Any]], probability_field: str,
                       bins: int) -> dict[str, list[dict[str, Any]]]:
    output = {}
    for label in LABELS:
        buckets = [[] for _ in range(bins)]
        for row in rows:
            probability = row[probability_field][label]
            index = min(int(probability * bins), bins - 1)
            buckets[index].append((probability, 1.0 if row["actual"] == label else 0.0))
        output[label] = []
        for index, values in enumerate(buckets):
            if not values:
                continue
            output[label].append({
                "bin_lower": index / bins,
                "bin_upper": (index + 1) / bins,
                "count": len(values),
                "mean_predicted": sum(x[0] for x in values) / len(values),
                "observed_frequency": sum(x[1] for x in values) / len(values),
            })
    return output


def _paired_bootstrap(rows: list[dict[str, Any]], replicates: int, seed: int) -> dict[str, Any]:
    """Exploratory paired match-level bootstrap for EDGE-minus-market metrics."""
    n = len(rows)
    if n < 2:
        return {
            "status": "insufficient_sample",
            "sample_size": n,
            "replicates": replicates,
            "confidence_level": 0.95,
            "resampling_unit": "match",
            "edge_minus_market": None,
        }
    rng = random.Random(seed)
    differences = {"log_loss": [], "brier_score": [], "accuracy": []}
    for _ in range(replicates):
        sample = [rows[rng.randrange(n)] for _ in range(n)]
        edge = _metrics(sample, "edge_probabilities")
        market = _metrics(sample, "market_probabilities")
        for metric in differences:
            differences[metric].append(edge[metric] - market[metric])
    intervals = {}
    for metric, values in differences.items():
        values.sort()
        lower_index = int(0.025 * (replicates - 1))
        upper_index = int(0.975 * (replicates - 1))
        intervals[metric] = {
            "lower": values[lower_index],
            "upper": values[upper_index],
        }
    return {
        "status": "exploratory",
        "sample_size": n,
        "replicates": replicates,
        "seed": seed,
        "confidence_level": 0.95,
        "resampling_unit": "match",
        "edge_minus_market": intervals,
        "interpretation": {
            "positive_log_loss_or_brier": "EDGE peor que mercado",
            "positive_accuracy": "EDGE mejor que mercado",
        },
        "limitations": [
            "Bootstrap por partido; no ajusta agrupamiento por competición o jornada.",
            "La muestra emparejada puede no representar todos los partidos.",
            "No demuestra superioridad prospectiva ni rentabilidad.",
        ],
    }


def evaluate_matched_1x2_dataset(
    matched_rows: list[dict[str, Any]], calibration_bins: int = 10,
    bootstrap_replicates: int = 2000, bootstrap_seed: int = 20261226,
) -> dict[str, Any]:
    """Compare EDGE and market on identical matches; lower LL/Brier is better."""
    if not isinstance(matched_rows, list):
        raise ValueError("matched_rows debe ser una lista")
    if isinstance(calibration_bins, bool) or not isinstance(calibration_bins, int) or calibration_bins < 2:
        raise ValueError("calibration_bins debe ser entero >= 2")
    if (isinstance(bootstrap_replicates, bool) or not isinstance(bootstrap_replicates, int)
            or bootstrap_replicates < 100):
        raise ValueError("bootstrap_replicates debe ser entero >= 100")
    if isinstance(bootstrap_seed, bool) or not isinstance(bootstrap_seed, int):
        raise ValueError("bootstrap_seed debe ser entero")
    for row in matched_rows:
        _vector(row.get("edge_probabilities"), LABELS, "edge_probabilities")
        _vector(row.get("market_probabilities"), LABELS, "market_probabilities")
        if row.get("actual") not in LABELS:
            raise ValueError("actual debe ser home, draw o away")
    edge = _metrics(matched_rows, "edge_probabilities")
    market = _metrics(matched_rows, "market_probabilities")
    return {
        "sample_size": len(matched_rows),
        "edge": edge,
        "market": market,
        "difference_edge_minus_market": {
            key: (edge[key] - market[key]) if edge[key] is not None and market[key] is not None else None
            for key in ("log_loss", "brier_score", "accuracy")
        },
        "calibration": {
            "edge": _class_calibration(matched_rows, "edge_probabilities", calibration_bins),
            "market": _class_calibration(matched_rows, "market_probabilities", calibration_bins),
        },
        "paired_bootstrap_95_ci": _paired_bootstrap(
            matched_rows, bootstrap_replicates, bootstrap_seed
        ),
        "interpretation": {
            "lower_log_loss_is_better": True,
            "lower_brier_is_better": True,
            "higher_accuracy_is_better": True,
            "positive_edge_minus_market_log_loss_or_brier_means_edge_is_worse": True,
        },
        "limitations": [
            "Los intervalos bootstrap son exploratorios y no ajustan agrupamiento por competición o jornada.",
            "No demuestran superioridad prospectiva ni rentabilidad.",
            "La validez depende de que fixture_id -> record_key y el catálogo 1X2 hayan sido verificados.",
        ],
    }
