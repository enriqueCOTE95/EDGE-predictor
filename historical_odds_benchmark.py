"""Reconstrucción auditable de snapshots históricos de mercado 1X2.

No consulta proveedores, no persiste datos y no toca el ledger/modelo EDGE.
Los IDs de outcomes se reciben explícitamente: nunca se adivina el catálogo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from odds_analysis import analyze_1x2_market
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
