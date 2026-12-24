"""Reconstrucción auditable de snapshots históricos de mercado 1X2.

No consulta proveedores, no persiste datos y no toca el ledger/modelo EDGE.
Los IDs de outcomes se reciben explícitamente: nunca se adivina el catálogo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from odds_analysis import analyze_1x2_market, analyze_two_way_market_no_vig
from odds_store import select_historical_observation_at_or_before


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("cutoff_utc debe ser un timestamp ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("cutoff_utc debe ser ISO-8601") from None
    if parsed.tzinfo is None:
        raise ValueError("cutoff_utc debe incluir zona horaria")
    return parsed


def build_historical_1x2_snapshots(
    rows: list[dict[str, Any]],
    fixture_id: str,
    market_id: str,
    cutoff_utc: str,
    outcome_ids: dict[str, str],
    max_age_seconds: float,
    player_id: str = "0",
) -> dict[str, Any]:
    """Reconstruye 1X2 por casa, exige terna completa y frescura por outcome.

    outcome_ids debe mapear exactamente home/draw/away a IDs confirmados por
    el catálogo del deporte/mercado. Una selección inactiva o stale invalida
    esa terna; no se retrocede a un precio activo más antiguo.
    """
    if not isinstance(rows, list):
        raise ValueError("rows debe ser una lista")
    if not isinstance(outcome_ids, dict) or set(outcome_ids) != {"home", "draw", "away"}:
        raise ValueError("outcome_ids debe contener home, draw y away")
    if len(set(map(str, outcome_ids.values()))) != 3:
        raise ValueError("Los tres outcome IDs deben ser distintos")
    if isinstance(max_age_seconds, bool) or max_age_seconds < 0:
        raise ValueError("max_age_seconds debe ser >= 0")
    cutoff = _utc(cutoff_utc)
    cutoff_iso = cutoff.isoformat()

    grouped: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("fixture_id")) != str(fixture_id):
            continue
        if str(row.get("market_id")) != str(market_id):
            continue
        if str(row.get("player_id")) != str(player_id):
            continue
        bookmaker = str(row.get("bookmaker_slug") or "")
        if not bookmaker:
            continue
        for label, expected_id in outcome_ids.items():
            if str(row.get("outcome_id")) == str(expected_id):
                grouped.setdefault(bookmaker, {}).setdefault(label, []).append(row)

    accepted: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for bookmaker, selections in sorted(grouped.items()):
        chosen: dict[str, dict[str, Any]] = {}
        reasons: list[str] = []
        for label in ("home", "draw", "away"):
            selected = select_historical_observation_at_or_before(
                selections.get(label, []), cutoff_iso,
                max_age_seconds=max_age_seconds,
            )
            if selected is None:
                reasons.append(f"missing_{label}")
                continue
            chosen[label] = selected
            if selected.get("active") is not True:
                reasons.append(f"inactive_{label}")
            if not selected.get("snapshot_within_max_age"):
                reasons.append(f"stale_{label}")

        if len(chosen) != 3:
            reasons.append("incomplete_1x2")
        if reasons:
            excluded.append({
                "bookmaker": bookmaker,
                "reasons": sorted(set(reasons)),
                "selections": chosen,
            })
            continue

        prices = {label: chosen[label]["decimal_price"] for label in ("home", "draw", "away")}
        timestamps = {label: chosen[label]["created_at_utc"] for label in ("home", "draw", "away")}
        ages = {label: chosen[label]["snapshot_age_seconds"] for label in ("home", "draw", "away")}
        accepted.append({
            "name": bookmaker,
            **prices,
            "timestamps_utc": timestamps,
            "ages_seconds": ages,
            "cutoff_utc": cutoff_iso,
        })

    # Evita que clones con el mismo vector de cuotas cuenten como casas independientes.
    unique: list[dict[str, Any]] = []
    duplicates: list[dict[str, str]] = []
    seen: dict[tuple[float, float, float], str] = {}
    for bookmaker in accepted:
        fingerprint = tuple(round(bookmaker[k], 8) for k in ("home", "draw", "away"))
        if fingerprint in seen:
            duplicates.append({"bookmaker": bookmaker["name"], "duplicate_of": seen[fingerprint]})
            continue
        seen[fingerprint] = bookmaker["name"]
        unique.append(bookmaker)

    return {
        "fixture_id": fixture_id,
        "market_id": str(market_id),
        "cutoff_utc": cutoff_iso,
        "max_age_seconds": max_age_seconds,
        "bookmakers": unique,
        "excluded": excluded,
        "duplicate_price_vectors": duplicates,
        "eligible_bookmaker_count": len(unique),
    }


def analyze_historical_1x2_snapshot(
    snapshot: dict[str, Any], min_bookmakers: int = 2
) -> dict[str, Any]:
    """Calcula no-vig/consenso solo si hay suficientes casas independientes."""
    if isinstance(min_bookmakers, bool) or min_bookmakers < 2:
        raise ValueError("min_bookmakers debe ser >= 2 para evitar llamar consenso a una sola casa")
    bookmakers = snapshot.get("bookmakers") if isinstance(snapshot, dict) else None
    count = len(bookmakers) if bookmakers else 0
    if count < min_bookmakers:
        return {
            "status": "insufficient_data",
            "eligible_bookmaker_count": count,
            "minimum_bookmakers_required": min_bookmakers,
            "message": "No hay suficientes casas independientes con 1X2 completo y dentro del umbral de frescura.",
        }
    result = analyze_1x2_market(bookmakers)
    return {
        "status": "ok",
        "eligible_bookmaker_count": len(bookmakers),
        "excluded_bookmaker_count": len(snapshot.get("excluded", [])),
        "duplicate_bookmaker_count": len(snapshot.get("duplicate_price_vectors", [])),
        "market_analysis": result,
    }


def build_historical_two_way_snapshots(
    rows: list[dict[str, Any]],
    fixture_id: str,
    market_id: str,
    cutoff_utc: str,
    outcome_ids: dict[str, str],
    max_age_seconds: float,
    player_id: str = "0",
    period: str | None = None,
    line_value: float | None = None,
    market_kind: str = "binary",
) -> dict[str, Any]:
    """Reconstruye un mercado binario exacto por casa, con frescura por lado.

    Solo sirve para resultados mutuamente excluyentes/exhaustivos sin push.
    Los mercados asiáticos o con posibilidad de devolución requieren otro
    motor de liquidación. period/line_value son metadatos confirmados por el
    catálogo; no se infieren de los históricos si el proveedor no los expone.
    """
    if not isinstance(rows, list):
        raise ValueError("rows debe ser una lista")
    if not isinstance(outcome_ids, dict) or set(outcome_ids) != {"outcome_a", "outcome_b"}:
        raise ValueError("outcome_ids debe contener outcome_a y outcome_b")
    if len(set(map(str, outcome_ids.values()))) != 2:
        raise ValueError("Los dos outcome IDs deben ser distintos")
    if isinstance(max_age_seconds, bool) or max_age_seconds < 0:
        raise ValueError("max_age_seconds debe ser >= 0")
    if market_kind not in {"binary", "btts", "totals", "team_totals"}:
        raise ValueError("market_kind no permitido para este comparador binario")
    cutoff_iso = _utc(cutoff_utc).isoformat()
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("fixture_id")) != str(fixture_id):
            continue
        if str(row.get("market_id")) != str(market_id):
            continue
        if str(row.get("player_id")) != str(player_id):
            continue
        bookmaker = str(row.get("bookmaker_slug") or "")
        if not bookmaker:
            continue
        for label, expected_id in outcome_ids.items():
            if str(row.get("outcome_id")) == str(expected_id):
                grouped.setdefault(bookmaker, {}).setdefault(label, []).append(row)

    accepted, excluded = [], []
    for bookmaker, selections in sorted(grouped.items()):
        chosen, reasons = {}, []
        for label in ("outcome_a", "outcome_b"):
            selected = select_historical_observation_at_or_before(
                selections.get(label, []), cutoff_iso, max_age_seconds
            )
            if selected is None:
                reasons.append(f"missing_{label}")
                continue
            chosen[label] = selected
            if selected.get("active") is not True:
                reasons.append(f"inactive_{label}")
            if not selected.get("snapshot_within_max_age"):
                reasons.append(f"stale_{label}")
        if len(chosen) != 2:
            reasons.append("incomplete_market")
        if reasons:
            excluded.append({"bookmaker": bookmaker, "reasons": sorted(set(reasons))})
            continue
        accepted.append({
            "name": bookmaker,
            "outcome_a": chosen["outcome_a"]["decimal_price"],
            "outcome_b": chosen["outcome_b"]["decimal_price"],
            "timestamps_utc": {k: chosen[k]["created_at_utc"] for k in chosen},
            "ages_seconds": {k: chosen[k]["snapshot_age_seconds"] for k in chosen},
        })

    unique, duplicates, seen = [], [], {}
    for book in accepted:
        fingerprint = (round(book["outcome_a"], 8), round(book["outcome_b"], 8))
        if fingerprint in seen:
            duplicates.append({"bookmaker": book["name"], "duplicate_of": seen[fingerprint]})
            continue
        seen[fingerprint] = book["name"]
        unique.append(book)
    return {
        "fixture_id": fixture_id, "market_id": str(market_id),
        "market_kind": market_kind, "period": period, "line_value": line_value,
        "player_id": str(player_id), "cutoff_utc": cutoff_iso,
        "max_age_seconds": max_age_seconds, "bookmakers": unique,
        "excluded": excluded, "duplicate_price_vectors": duplicates,
        "eligible_bookmaker_count": len(unique),
        "market_definition_warning": (
            "Confirma market_id, periodo y línea con el catálogo; no usar en mercados con push."
        ),
    }


def analyze_historical_two_way_snapshot(
    snapshot: dict[str, Any], min_bookmakers: int = 2,
    labels: tuple[str, str] = ("outcome_a", "outcome_b"),
) -> dict[str, Any]:
    """Calcula probabilidades no-vig por casa y consenso mediano de mercado."""
    if isinstance(min_bookmakers, bool) or min_bookmakers < 2:
        raise ValueError("min_bookmakers debe ser >= 2")
    books = snapshot.get("bookmakers") if isinstance(snapshot, dict) else None
    count = len(books) if books else 0
    if count < min_bookmakers:
        return {
            "status": "insufficient_data", "eligible_bookmaker_count": count,
            "minimum_bookmakers_required": min_bookmakers,
        }
    import statistics
    rows = []
    for book in books:
        result = analyze_two_way_market_no_vig(
            book["outcome_a"], book["outcome_b"], labels=labels
        )
        rows.append({
            "bookmaker": book["name"],
            "probabilities_no_vig": result["probabilities_no_vig"],
            "overround": result["overround"],
            "ages_seconds": book["ages_seconds"],
        })
    medians = {
        label: statistics.median(row["probabilities_no_vig"][label] for row in rows)
        for label in labels
    }
    total = sum(medians.values())
    consensus = {label: value / total for label, value in medians.items()}
    return {
        "status": "ok", "eligible_bookmaker_count": count,
        "bookmakers": rows, "consensus_median_no_vig": consensus,
        "excluded_bookmaker_count": len(snapshot.get("excluded", [])),
        "duplicate_bookmaker_count": len(snapshot.get("duplicate_price_vectors", [])),
    }
