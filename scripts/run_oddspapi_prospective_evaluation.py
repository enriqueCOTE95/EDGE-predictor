"""Evaluate frozen prospective EDGE-vs-OddsPapi snapshots after results settle.

This script only reads the prospective capture CSV and the prediction ledger.
It never changes model forecasts or source ledger rows. T-24, T-60 and the
latest valid pre-kickoff CLOSE snapshot are evaluated independently.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from datetime import datetime
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CAPTURE_PATH = ROOT / "data" / "oddspapi_prospective_snapshots.csv"
LEDGER_PATH = ROOT / "data" / "football_predictions.csv"
JSON_OUTPUT = ROOT / "reports" / "oddspapi_prospective_evaluation.json"
MD_OUTPUT = ROOT / "reports" / "oddspapi_prospective_evaluation.md"

from matched_odds_evaluation import (
    build_matched_1x2_dataset,
    evaluate_matched_1x2_dataset,
)

CHECKPOINTS = ("T24", "T60", "CLOSE")


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Required input file missing: {path.relative_to(ROOT)}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _number(value: Any) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non_finite_number")
    return result


def _result_index(ledger_rows: list[dict[str, str]]) -> dict[str, set[tuple[int, int]]]:
    results: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for row in ledger_rows:
        if str(row.get("snapshot_status", "")).upper() != "EVALUATED":
            continue
        fixture_key = str(row.get("fixture_record_key") or "")
        if not fixture_key:
            continue
        try:
            score = (int(row.get("actual_home_score")), int(row.get("actual_away_score")))
        except (TypeError, ValueError):
            continue
        results[fixture_key].add(score)
    return results


def _actual_market_side(record: dict[str, Any], home: int, away: int) -> str | None:
    key = str(record.get("market_key") or "")
    kind = str(record.get("kind") or "")
    if kind == "btts":
        return "yes" if home > 0 and away > 0 else "no"
    if kind == "dnb":
        if home == away:
            return None
        return "home" if home > away else "away"
    try:
        line = float(record.get("line"))
    except (TypeError, ValueError):
        return None
    if kind == "total":
        goals = home + away
    elif kind == "team_total":
        goals = home if record.get("side") == "home" else away
    else:
        return None
    return "over" if goals > line else "under"


def evaluate_multi_market_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"sample_size": 0}
    labels = tuple(rows[0]["edge_probabilities"])
    edge_losses, market_losses = [], []
    edge_briers, market_briers = [], []
    edge_hits = market_hits = agreements = 0
    ev_values, profits = [], []
    positive_ev = 0
    for row in rows:
        edge = row["edge_probabilities"]
        market = row["market_probabilities"]
        actual = row["actual"]
        edge_pick = max(edge, key=edge.get)
        market_pick = max(market, key=market.get)
        edge_losses.append(-math.log(max(edge[actual], 1e-15)))
        market_losses.append(-math.log(max(market[actual], 1e-15)))
        edge_briers.append(sum((edge[label] - (1.0 if label == actual else 0.0)) ** 2 for label in labels))
        market_briers.append(sum((market[label] - (1.0 if label == actual else 0.0)) ** 2 for label in labels))
        edge_hits += edge_pick == actual
        market_hits += market_pick == actual
        agreements += edge_pick == market_pick
        available = [
            (float(book["prices"][edge_pick]), str(book.get("bookmaker") or ""))
            for book in row.get("bookmakers", [])
            if edge_pick in (book.get("prices") or {})
        ]
        if available:
            best_price, best_book = max(available)
            expected_value = edge[edge_pick] * best_price - 1.0
            ev_values.append(expected_value)
            positive_ev += expected_value > 0
            profits.append(best_price - 1.0 if edge_pick == actual else -1.0)
    n = len(rows)
    ev_n = len(ev_values)
    return {
        "sample_size": n,
        "edge": {
            "log_loss": sum(edge_losses) / n,
            "brier_score": sum(edge_briers) / n,
            "accuracy": edge_hits / n,
        },
        "market": {
            "log_loss": sum(market_losses) / n,
            "brier_score": sum(market_briers) / n,
            "accuracy": market_hits / n,
        },
        "difference_edge_minus_market": {
            "log_loss": (sum(edge_losses) - sum(market_losses)) / n,
            "brier_score": (sum(edge_briers) - sum(market_briers)) / n,
            "accuracy": (edge_hits - market_hits) / n,
        },
        "favorite_comparison": {
            "agreement_rate": agreements / n,
            "edge_favorite_accuracy": edge_hits / n,
            "market_favorite_accuracy": market_hits / n,
        },
        "edge_pick_best_price_diagnostic": {
            "priced_picks": ev_n,
            "mean_expected_value": sum(ev_values) / ev_n if ev_n else None,
            "positive_expected_value_rate": positive_ev / ev_n if ev_n else None,
            "hypothetical_flat_stake_roi": sum(profits) / ev_n if ev_n else None,
            "selection_rule": "always choose the most probable EDGE outcome; use the best price among captured bookmakers",
            "warning": "Retrospective diagnostic only; no thresholds, limits, execution slippage, or prospective profitability claim.",
        },
    }


def evaluate_checkpoint(
    captures: list[dict[str, str]],
    result_index: dict[str, set[tuple[int, int]]],
    checkpoint: str,
) -> dict[str, Any]:
    checkpoint_rows = [
        row for row in captures
        if str(row.get("checkpoint", "")).upper() == checkpoint
    ]
    if checkpoint == "CLOSE":
        # The most recent valid pre-kickoff quote is the closing snapshot.
        checkpoint_rows.sort(key=lambda row: row.get("captured_at_utc", ""), reverse=True)
    prediction_rows: list[dict[str, Any]] = []
    market_snapshots: list[dict[str, Any]] = []
    fixture_to_record_key: dict[str, str] = {}
    multi_market_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pending_results = 0
    conflicting_results = 0
    invalid_captures = 0
    duplicate_provider_fixtures = 0
    excluded_details = []

    for row in checkpoint_rows:
        fixture_key = str(row.get("fixture_record_key") or "")
        snapshot_id = str(row.get("snapshot_id") or "")
        odds_fixture_id = str(row.get("odds_fixture_id") or "")
        try:
            if row.get("status") != "CAPTURED":
                raise ValueError("capture_status_not_captured")
            if not fixture_key or not snapshot_id or not odds_fixture_id:
                raise ValueError("missing_capture_identity")
            max_offset = 35 if checkpoint == "CLOSE" else 20
            if abs(_number(row.get("checkpoint_offset_minutes"))) > max_offset:
                raise ValueError("outside_checkpoint_tolerance")
            if checkpoint == "CLOSE":
                captured_at = datetime.fromisoformat(str(row.get("captured_at_utc", "")).replace("Z", "+00:00"))
                kickoff_at = datetime.fromisoformat(str(row.get("kickoff_utc", "")).replace("Z", "+00:00"))
                if captured_at >= kickoff_at:
                    raise ValueError("close_snapshot_not_before_kickoff")
            if _number(row.get("edge_market_delta_seconds")) > 300:
                raise ValueError("market_forecast_delta_over_5_minutes")
            if int(row.get("bookmaker_count") or 0) < 2:
                raise ValueError("fewer_than_two_bookmakers")
            edge_probs = {
                "home": _number(row.get("edge_home")),
                "draw": _number(row.get("edge_draw")),
                "away": _number(row.get("edge_away")),
            }
            market_probs = {
                "home": _number(row.get("market_home")),
                "draw": _number(row.get("market_draw")),
                "away": _number(row.get("market_away")),
            }
            if any(p < 0 or p > 1 for p in (*edge_probs.values(), *market_probs.values())):
                raise ValueError("probability_out_of_range")
            if abs(sum(edge_probs.values()) - 1) > 1e-6:
                raise ValueError("edge_probabilities_do_not_sum_to_one")
            if abs(sum(market_probs.values()) - 1) > 1e-6:
                raise ValueError("market_probabilities_do_not_sum_to_one")
        except (TypeError, ValueError) as exc:
            invalid_captures += 1
            excluded_details.append({
                "snapshot_id": snapshot_id,
                "fixture_record_key": fixture_key,
                "reason": str(exc),
            })
            continue

        if odds_fixture_id in fixture_to_record_key:
            duplicate_provider_fixtures += 1
            excluded_details.append({
                "snapshot_id": snapshot_id,
                "fixture_record_key": fixture_key,
                "reason": "duplicate_odds_fixture_id_within_checkpoint",
            })
            continue

        # Deduplicate by provider fixture even while the final result is pending.
        # For CLOSE, rows are sorted newest-first, so this retains the latest quote.
        fixture_to_record_key[odds_fixture_id] = snapshot_id
        scores = result_index.get(fixture_key, set())
        if not scores:
            pending_results += 1
            continue
        if len(scores) != 1:
            conflicting_results += 1
            excluded_details.append({
                "snapshot_id": snapshot_id,
                "fixture_record_key": fixture_key,
                "reason": "conflicting_final_scores_in_prediction_ledger",
                "scores": sorted([list(score) for score in scores]),
            })
            continue
        home_score, away_score = next(iter(scores))

        try:
            additional_market_records = json.loads(row.get("markets_json") or "[]")
        except (TypeError, ValueError):
            additional_market_records = []
        for market_record in additional_market_records:
            if not isinstance(market_record, dict) or market_record.get("status") != "ok":
                continue
            edge_vector = market_record.get("edge_probabilities")
            market_vector = market_record.get("market_probabilities")
            if not isinstance(edge_vector, dict) or not isinstance(market_vector, dict):
                continue
            if set(edge_vector) != set(market_vector) or len(edge_vector) != 2:
                continue
            try:
                edge_vector = {str(k): _number(v) for k, v in edge_vector.items()}
                market_vector = {str(k): _number(v) for k, v in market_vector.items()}
            except (TypeError, ValueError):
                continue
            if (any(v < 0 or v > 1 for v in (*edge_vector.values(), *market_vector.values()))
                    or abs(sum(edge_vector.values()) - 1) > 1e-5
                    or abs(sum(market_vector.values()) - 1) > 1e-5):
                continue
            actual_side = _actual_market_side(market_record, home_score, away_score)
            if actual_side is None or actual_side not in edge_vector:
                continue
            multi_market_rows[str(market_record.get("market_key") or "unknown")].append({
                "edge_probabilities": edge_vector,
                "market_probabilities": market_vector,
                "actual": actual_side,
                "bookmakers": market_record.get("bookmakers") or [],
            })

        prediction_rows.append({
            "record_key": snapshot_id,
            "fixture_record_key": fixture_key,
            "kickoff_utc": row.get("kickoff_utc", ""),
            "generated_at_utc": row.get("edge_generated_at_utc", ""),
            "model_version": row.get("model_version", ""),
            "snapshot_status": "EVALUATED",
            "actual_home_score": str(home_score),
            "actual_away_score": str(away_score),
            "home_win": edge_probs["home"],
            "draw": edge_probs["draw"],
            "away_win": edge_probs["away"],
        })
        market_snapshots.append({
            "fixture_id": odds_fixture_id,
            "cutoff_utc": row.get("captured_at_utc", ""),
            "benchmark_kickoff_utc": row.get("kickoff_utc", ""),
            "status": "ok",
            "market_analysis": {
                "bookmaker_count": int(row.get("bookmaker_count") or 0),
                "consensus_median_no_vig": market_probs,
            },
        })

    dataset = build_matched_1x2_dataset(
        prediction_rows,
        market_snapshots,
        fixture_to_record_key,
        require_market_at_or_before_prediction=True,
    )
    metrics = (
        evaluate_matched_1x2_dataset(dataset["matched_rows"])
        if dataset["matched_count"] else None
    )
    favorite_rows = dataset["matched_rows"]
    favorite_agreements = 0
    edge_favorite_hits = 0
    market_favorite_hits = 0
    disagreements = []
    for matched in favorite_rows:
        edge_favorite = max(matched["edge_probabilities"], key=matched["edge_probabilities"].get)
        market_favorite = max(matched["market_probabilities"], key=matched["market_probabilities"].get)
        actual = matched["actual"]
        favorite_agreements += edge_favorite == market_favorite
        edge_favorite_hits += edge_favorite == actual
        market_favorite_hits += market_favorite == actual
        if edge_favorite != market_favorite:
            disagreements.append({
                "fixture_id": matched["fixture_id"],
                "record_key": matched["record_key"],
                "kickoff_utc": matched["kickoff_utc"],
                "edge_favorite": edge_favorite,
                "market_favorite": market_favorite,
                "actual": actual,
                "edge_probabilities": matched["edge_probabilities"],
                "market_probabilities": matched["market_probabilities"],
            })
    n_favorites = len(favorite_rows)
    multi_market_comparison = {
        key: evaluate_multi_market_rows(values)
        for key, values in sorted(multi_market_rows.items())
    }
    favorite_comparison = {
        "sample_size": n_favorites,
        "agreement_count": favorite_agreements,
        "agreement_rate": favorite_agreements / n_favorites if n_favorites else None,
        "edge_favorite_accuracy": edge_favorite_hits / n_favorites if n_favorites else None,
        "market_favorite_accuracy": market_favorite_hits / n_favorites if n_favorites else None,
        "disagreements": disagreements,
        "note": "Favorito = resultado con mayor probabilidad 1X2; empate también puede ser la clase más probable.",
    }
    return {
        "checkpoint": checkpoint,
        "capture_count": len(checkpoint_rows),
        "matched_count": dataset["matched_count"],
        "pending_results": pending_results,
        "conflicting_results": conflicting_results,
        "invalid_captures": invalid_captures,
        "duplicate_provider_fixtures": duplicate_provider_fixtures,
        "metrics": metrics,
        "favorite_comparison": favorite_comparison,
        "multi_market_comparison": multi_market_comparison,
        "matched_rows": dataset["matched_rows"],
        "excluded": excluded_details + dataset["excluded"],
        "excluded_count": len(excluded_details) + dataset["excluded_count"],
        "status": "evaluated" if dataset["matched_count"] else "awaiting_results_or_valid_matches",
    }


def build_report(captures: list[dict[str, str]], ledger_rows: list[dict[str, str]]) -> dict[str, Any]:
    result_index = _result_index(ledger_rows)
    checkpoints = {
        checkpoint: evaluate_checkpoint(captures, result_index, checkpoint)
        for checkpoint in CHECKPOINTS
    }
    matched_total = sum(item["matched_count"] for item in checkpoints.values())
    pending_total = sum(item["pending_results"] for item in checkpoints.values())
    return {
        "status": "evaluated" if matched_total else "awaiting_results",
        "capture_rows": len(captures),
        "ledger_rows": len(ledger_rows),
        "matched_total": matched_total,
        "pending_results_total": pending_total,
        "checkpoints": checkpoints,
        "methodology": {
            "markets": "1X2, BTTS, totals fulltime, team totals fulltime and DNB when available",
            "consensus": "median of bookmaker no-vig probabilities, normalized",
            "minimum_independent_bookmakers": 2,
            "market_cutoff_must_not_be_later_than_edge_forecast": True,
            "checkpoint_groups_evaluated_separately": True,
            "bootstrap": "paired match-level, exploratory; no competition/jornada clustering",
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# EDGE V2 — evaluación prospectiva OddsPapi",
        "",
        f"**Estado:** {report['status']}",
        f"**Capturas registradas:** {report['capture_rows']}",
        f"**Comparaciones emparejadas:** {report['matched_total']}",
        f"**Partidos pendientes de resultado:** {report['pending_results_total']}",
        "",
        "| Hito | Capturas | Emparejados | Pendientes | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for checkpoint in CHECKPOINTS:
        item = report["checkpoints"][checkpoint]
        metrics = item.get("metrics") or {}
        edge = metrics.get("edge") or {}
        market = metrics.get("market") or {}
        def fmt(value):
            return "—" if value is None else f"{value:.4f}"
        lines.append(
            f"| {checkpoint} | {item['capture_count']} | {item['matched_count']} | "
            f"{item['pending_results']} | {fmt(edge.get('log_loss'))} | "
            f"{fmt(market.get('log_loss'))} | {fmt(edge.get('brier_score'))} | "
            f"{fmt(market.get('brier_score'))} |"
        )
    lines.extend([
        "",
        "| Hito | Acuerdo EDGE-mercado sobre favorito | Acierto favorito EDGE | Acierto favorito mercado |",
        "|---|---:|---:|---:|",
    ])
    for checkpoint in CHECKPOINTS:
        favorite = report["checkpoints"][checkpoint].get("favorite_comparison") or {}
        lines.append(
            f"| {checkpoint} | {fmt(favorite.get('agreement_rate'))} | "
            f"{fmt(favorite.get('edge_favorite_accuracy'))} | "
            f"{fmt(favorite.get('market_favorite_accuracy'))} |"
        )
    lines.extend([
        "",
        "| Hito | Mercado | N | Acuerdo de lado | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado | EV medio EDGE | ROI hipotético |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for checkpoint in CHECKPOINTS:
        market_results = report["checkpoints"][checkpoint].get("multi_market_comparison") or {}
        for market_key, item in market_results.items():
            edge = item.get("edge") or {}
            market = item.get("market") or {}
            favorite = item.get("favorite_comparison") or {}
            value = item.get("edge_pick_best_price_diagnostic") or {}
            lines.append(
                f"| {checkpoint} | {market_key} | {item['sample_size']} | "
                f"{fmt(favorite.get('agreement_rate'))} | {fmt(edge.get('log_loss'))} | "
                f"{fmt(market.get('log_loss'))} | {fmt(edge.get('brier_score'))} | "
                f"{fmt(market.get('brier_score'))} | "
                f"{fmt(value.get('mean_expected_value'))} | "
                f"{fmt(value.get('hypothetical_flat_stake_roi'))} |"
            )
    lines.extend([
        "",
        "T-24, T-60 y CLOSE se evalúan por separado. CLOSE selecciona la última captura válida anterior al inicio. Un resultado pendiente no se interpreta como acierto ni fallo.",
        "El acuerdo de favorito mide coincidencia de la clase con mayor probabilidad; no mide por sí solo calidad probabilística.",
        "EV y ROI son diagnósticos retrospectivos de elegir siempre el lado más probable de EDGE al mejor precio capturado; no son recomendaciones ni prueban rentabilidad futura.",
        "Los intervalos bootstrap son exploratorios y no ajustan el agrupamiento por competición o jornada.",
        "Esta evaluación no demuestra superioridad general ni rentabilidad.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    captures = read_csv(CAPTURE_PATH)
    ledger_rows = read_csv(LEDGER_PATH)
    report = build_report(captures, ledger_rows)
    JSON_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    JSON_OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUTPUT.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "capture_rows": report["capture_rows"],
        "matched_total": report["matched_total"],
        "pending_results_total": report["pending_results_total"],
        "json_report": str(JSON_OUTPUT.relative_to(ROOT)),
        "markdown_report": str(MD_OUTPUT.relative_to(ROOT)),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
