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
            "markets": "1X2 fulltime",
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
        "T-24, T-60 y CLOSE se evalúan por separado. CLOSE selecciona la última captura válida anterior al inicio. Un resultado pendiente no se interpreta como acierto ni fallo.",
        "El acuerdo de favorito mide coincidencia de la clase 1X2 con mayor probabilidad; no mide por sí solo calidad probabilística.",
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
