"""Registro completo e inmutable de cada selección generada por EDGE.

Una fila por mercado/selección/probabilidad y fotografía prepartido.
No aplica umbrales ni cupos. Los empates DNB y líneas push se marcan VOID.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone

from poisson_engine import predict_from_rates

PATH = "data/football_all_market_predictions.csv"
FIELDS = [
    "selection_id", "snapshot_record_key", "fixture_record_key", "source",
    "source_match_id", "competition", "kickoff_utc", "home_team", "away_team",
    "captured_at_utc", "model_version", "market_group", "market", "selection",
    "probability", "probability_band", "status", "actual_home_score",
    "actual_away_score", "settled_at_utc",
]
FINAL = {"FINISHED", "AWARDED", "FT", "AET", "PEN", "AOT", "AWD", "WO"}
VOID = {"CANCELLED", "CANC", "POSTPONED", "PST"}
BANDS = (
    (0.0, 0.50, "0–49.99%"),
    (0.50, 0.60, "50–59.99%"),
    (0.60, 0.70, "60–69.99%"),
    (0.70, 0.80, "70–79.99%"),
    (0.80, 0.90, "80–89.99%"),
    (0.90, 0.95, "90–94.99%"),
    (0.95, 1.0000001, "95–100%"),
)


def _band(value):
    for low, high, label in BANDS:
        if low <= value < high:
            return label
    return "Fuera de rango"


def _read(content):
    if not content:
        return []
    return [
        {field: (row.get(field) or "") for field in FIELDS}
        for row in csv.DictReader(io.StringIO(content))
        if row.get("selection_id")
    ]


def _write(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in sorted(rows, key=lambda r: (
        r.get("captured_at_utc", ""), r.get("kickoff_utc", ""),
        r.get("market_group", ""), r.get("market", ""), r.get("selection", "")
    )):
        writer.writerow({field: row.get(field, "") for field in FIELDS})
    return out.getvalue()


def _prob(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if 0.0 <= number <= 1.0 else None


def _candidate(items, group, market, selection, probability):
    p = _prob(probability)
    if p is not None:
        items.append((group, market, selection, p))


def _candidates(snapshot):
    items = []
    for label, field in (
        ("Victoria local", "home_win"), ("Empate", "draw"),
        ("Victoria visitante", "away_win"),
    ):
        _candidate(items, "1X2", "Resultado 1X2", label, snapshot.get(field))

    for label, field in (
        ("1X", "double_chance_1x"), ("X2", "double_chance_x2"),
        ("12", "double_chance_12"),
    ):
        _candidate(items, "Doble oportunidad", "Doble oportunidad", label, snapshot.get(field))

    _candidate(items, "Empate no acción", "DNB local", "Victoria local (empate = devolución)",
               snapshot.get("dnb_home_win_if_decisive"))
    _candidate(items, "Empate no acción", "DNB visitante", "Victoria visitante (empate = devolución)",
               snapshot.get("dnb_away_win_if_decisive"))

    for label, field in (("Sí", "btts_yes"), ("No", "btts_no")):
        _candidate(items, "Ambos anotan", "Ambos anotan", label, snapshot.get(field))

    def add_sides(group, market_prefix, data):
        if not isinstance(data, dict):
            return
        for line, sides in data.items():
            if not isinstance(sides, dict):
                continue
            for side in ("over", "under", "push"):
                if side in sides:
                    probability = sides.get(side)
                    if side != "push" or ( _prob(probability) or 0.0) > 0:
                        _candidate(items, group, f"{market_prefix} {line}",
                                   f"{side.title()} {line}", probability)

    try:
        total_markets = json.loads(snapshot.get("total_goals_markets_json") or "{}")
        team = json.loads(snapshot.get("team_goals_markets_json") or "{}")
        # Backfill de líneas asiáticas nuevas desde lambdas ya congeladas en la foto.
        # No modifica el pronóstico original ni recalcula 1X2/BTTS.
        try:
            frozen = predict_from_rates(
                float(snapshot.get("home_lambda")), float(snapshot.get("away_lambda"))
            )
            for line, values in frozen.get("total_goals_markets", {}).items():
                total_markets.setdefault(line, values)
            for side, values_by_line in frozen.get("team_goals_markets", {}).items():
                team.setdefault(side, {})
                for line, values in values_by_line.items():
                    team[side].setdefault(line, values)
        except (TypeError, ValueError):
            pass
        add_sides("Total de goles", "Total goles", total_markets)
        for side, data in team.items():
            add_sides("Goles por equipo", f"Goles {('local' if side == 'home' else 'visitante')}", data)
    except (TypeError, ValueError):
        pass

    try:
        margins = json.loads(snapshot.get("win_margin_markets_json") or "{}")
        for side in ("home", "draw", "away"):
            data = margins.get(side)
            if side == "draw" and isinstance(data, (int, float)):
                _candidate(items, "Margen de victoria", "Margen", "Empate", data)
            elif isinstance(data, dict):
                for band, probability in data.items():
                    label = "Local" if side == "home" else "Visitante"
                    _candidate(items, "Margen de victoria", "Margen",
                               f"{label} por {band}", probability)
    except (TypeError, ValueError):
        pass

    try:
        exact = json.loads(snapshot.get("exact_scorelines_json") or "[]")
        for score in exact:
            if isinstance(score, dict):
                _candidate(items, "Marcador exacto", "Marcador exacto",
                           f"{score.get('home')}-{score.get('away')}", score.get("probability"))
    except (TypeError, ValueError):
        pass
    return items


def _settlement(group, market, selection, hg, ag):
    total = hg + ag
    if group == "1X2":
        actual = "Victoria local" if hg > ag else "Empate" if hg == ag else "Victoria visitante"
        return "WON" if selection == actual else "LOST"
    if group == "Doble oportunidad":
        actual = {"1X": hg >= ag, "X2": ag >= hg, "12": hg != ag}.get(selection)
        return "WON" if actual else "LOST"
    if group == "Empate no acción":
        if hg == ag:
            return "VOID"
        local = market == "DNB local"
        won = hg > ag if local else ag > hg
        return "WON" if won else "LOST"
    if group == "Ambos anotan":
        actual = hg > 0 and ag > 0
        return "WON" if (actual == (selection == "Sí")) else "LOST"
    if group in {"Total de goles", "Goles por equipo"}:
        parts = selection.split()
        if len(parts) != 2:
            return "PENDING"
        side, line_text = parts
        try:
            line = float(line_text)
        except ValueError:
            return "PENDING"
        goals = total
        if group == "Goles por equipo":
            goals = hg if market.startswith("Goles local") else ag
        if side == "Push":
            return "WON" if line.is_integer() and goals == int(line) else "LOST"
        if goals == line and line.is_integer():
            return "VOID"
        over = goals > line
        return "WON" if over == (side == "Over") else "LOST"
    if group == "Margen de victoria":
        if selection == "Empate":
            actual = hg == ag
        else:
            parts = selection.split(" por ", 1)
            if len(parts) != 2:
                return "PENDING"
            side, band = parts
            diff = hg - ag if side == "Local" else ag - hg
            actual = diff > 0 and (str(diff) == band if band != "4+" else diff >= 4)
        return "WON" if actual else "LOST"
    if group == "Marcador exacto":
        try:
            expected_home, expected_away = map(int, selection.split("-", 1))
        except (TypeError, ValueError):
            return "PENDING"
        return "WON" if (hg, ag) == (expected_home, expected_away) else "LOST"
    return "PENDING"


def build_all_market_ledger(predictions_csv, live_rows, existing_csv="", now=None):
    """Agrega cada selección de cada snapshot una sola vez y liquida con resultados confirmados."""
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        raise ValueError("now debe incluir zona horaria.")
    now_text = now_dt.astimezone(timezone.utc).isoformat()
    rows = _read(existing_csv)
    by_id = {row["selection_id"]: row for row in rows}
    fixtures = {row.get("record_key"): row for row in live_rows if row.get("record_key")}

    for snapshot in csv.DictReader(io.StringIO(predictions_csv or "")):
        if not snapshot.get("record_key"):
            continue
        fixture_key = snapshot.get("fixture_record_key", "")
        fixture = fixtures.get(fixture_key, {})
        for group, market, selection, probability in _candidates(snapshot):
            raw_id = "|".join((snapshot["record_key"], group, market, selection))
            selection_id = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()
            if selection_id not in by_id:
                snapshot_status = str(snapshot.get("snapshot_status", "")).upper()
                initial_status = "VOID" if snapshot_status == "VOID" else "PENDING"
                actual_home = snapshot.get("actual_home_score", "")
                actual_away = snapshot.get("actual_away_score", "")
                settled_at = snapshot.get("evaluated_at_utc", "") if snapshot_status in {"VOID", "EVALUATED"} else ""
                if snapshot_status == "EVALUATED":
                    try:
                        initial_status = _settlement(group, market, selection, int(actual_home), int(actual_away))
                    except (TypeError, ValueError):
                        initial_status = "PENDING"
                by_id[selection_id] = {
                    "selection_id": selection_id,
                    "snapshot_record_key": snapshot["record_key"],
                    "fixture_record_key": fixture_key,
                    "source": snapshot.get("source", ""),
                    "source_match_id": snapshot.get("source_match_id", ""),
                    "competition": snapshot.get("competition", ""),
                    "kickoff_utc": snapshot.get("kickoff_utc", ""),
                    "home_team": snapshot.get("home_team", ""),
                    "away_team": snapshot.get("away_team", ""),
                    "captured_at_utc": snapshot.get("generated_at_utc", ""),
                    "model_version": snapshot.get("model_version", ""),
                    "market_group": group, "market": market, "selection": selection,
                    "probability": f"{probability:.10f}",
                    "probability_band": _band(probability),
                    "status": initial_status,
                    "actual_home_score": actual_home if snapshot_status == "EVALUATED" else "",
                    "actual_away_score": actual_away if snapshot_status == "EVALUATED" else "",
                    "settled_at_utc": settled_at,
                }

    for row in by_id.values():
        # La primera liquidación queda congelada; las sincronizaciones posteriores
        # no deben alterar el resultado ni la fecha de evaluación.
        if row.get("status") != "PENDING":
            continue
        fixture = fixtures.get(row.get("fixture_record_key"), {})
        status = str(fixture.get("status", "")).upper()
        if status in VOID:
            row.update(status="VOID", settled_at_utc=now_text)
        elif status in FINAL:
            try:
                hg, ag = int(fixture.get("home_score")), int(fixture.get("away_score"))
            except (TypeError, ValueError):
                continue
            row.update(
                status=_settlement(row["market_group"], row["market"], row["selection"], hg, ag),
                actual_home_score=str(hg), actual_away_score=str(ag),
                settled_at_utc=now_text,
            )
    return _write(list(by_id.values()))
