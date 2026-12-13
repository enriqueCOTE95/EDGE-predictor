"""Registro diario e inmutable del todas las recomendaciones con probabilidad >=90% de EDGE."""
from __future__ import annotations

import csv
import io
import json
import hashlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

PATH = "data/football_featured_recommendations.csv"
MIN_PROBABILITY = 0.90
STRATEGY_VERSION = "probability_gte_0.90"
MEXICO = ZoneInfo("America/Mexico_City")
FIELDS = [
    "recommendation_id", "capture_date_local", "target_match_date_local", "captured_at_utc",
    "fixture_record_key", "competition", "kickoff_utc", "home_team", "away_team",
    "market", "selection", "probability", "model_version", "strategy_version", "odds_decimal",
    "status", "actual_home_score", "actual_away_score", "settled_at_utc",
]
FINAL = {"FINISHED", "AWARDED", "FT", "AET", "PEN", "AOT", "AWD", "WO"}
CANCELLED = {"CANCELLED", "CANC"}


def _rows(content):
    if not content:
        return []
    return [{f: (r.get(f) or "") for f in FIELDS}
            for r in csv.DictReader(io.StringIO(content))
            if r.get("recommendation_id")]


def _csv(rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    for row in sorted(rows, key=lambda x: (
        x.get("capture_date_local", ""), x.get("captured_at_utc", ""),
        x.get("probability", ""), x.get("recommendation_id", "")
    )):
        w.writerow({f: row.get(f, "") for f in FIELDS})
    return out.getvalue()


def _prob(value):
    try:
        n = float(value)
        return n if 0 <= n <= 1 else None
    except (TypeError, ValueError):
        return None


def _market_candidates(snapshot):
    candidates = []
    for label, field in (
        ("Victoria local", "home_win"), ("Empate", "draw"),
        ("Victoria visitante", "away_win"),
        ("Ambos anotan · Sí", "btts_yes"), ("Ambos anotan · No", "btts_no"),
    ):
        p = _prob(snapshot.get(field))
        if p is not None:
            candidates.append((label, label, p))
    try:
        totals = json.loads(snapshot.get("total_goals_markets_json") or "{}")
    except (TypeError, ValueError):
        totals = {}
    for line, sides in totals.items():
        if not isinstance(sides, dict):
            continue
        for side, key in (("Over", "over"), ("Under", "under")):
            p = _prob(sides.get(key))
            if p is not None:
                candidates.append((f"{side} {line}", f"{side} {line}", p))
    return candidates


def _settle(row, fixture, now_text):
    status = str(fixture.get("status", "")).upper()
    if status in CANCELLED:
        row.update(status="VOID", settled_at_utc=now_text)
        return
    if status not in FINAL:
        return
    try:
        hg, ag = int(fixture.get("home_score")), int(fixture.get("away_score"))
    except (TypeError, ValueError):
        return
    total = hg + ag
    market = row["market"]
    selection = row["selection"]
    if market == "Victoria local":
        result = "WON" if hg > ag else "LOST"
    elif market == "Empate":
        result = "WON" if hg == ag else "LOST"
    elif market == "Victoria visitante":
        result = "WON" if ag > hg else "LOST"
    elif market == "Ambos anotan · Sí":
        result = "WON" if hg > 0 and ag > 0 else "LOST"
    elif market == "Ambos anotan · No":
        result = "WON" if hg == 0 or ag == 0 else "LOST"
    else:
        parts = selection.split()
        if len(parts) != 2 or parts[0] not in {"Over", "Under"}:
            return
        try:
            line = float(parts[1])
        except ValueError:
            return
        if total == line and line.is_integer():
            result = "VOID"
        elif parts[0] == "Over":
            result = "WON" if total > line else "LOST"
        else:
            result = "WON" if total < line else "LOST"
    row.update(status=result, actual_home_score=str(hg),
               actual_away_score=str(ag), settled_at_utc=now_text)


def build_featured_recommendations(predictions_csv, live_rows, existing_csv="", now=None):
    """Guarda todas las selecciones >=90%; no impone cupo y evita duplicados por día."""
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        raise ValueError("now debe incluir zona horaria.")
    now_dt = now_dt.astimezone(timezone.utc)
    now_text = now_dt.isoformat()
    capture_day = now_dt.astimezone(MEXICO).date().isoformat()
    existing = _rows(existing_csv)
    by_id = {r["recommendation_id"]: r for r in existing}
    fixtures = {r.get("record_key"): r for r in live_rows if r.get("record_key")}
    for row in by_id.values():
        fixture = fixtures.get(row.get("fixture_record_key"))
        if fixture:
            _settle(row, fixture, now_text)

    if predictions_csv:
        predictions = list(csv.DictReader(io.StringIO(predictions_csv)))
    else:
        predictions = []
    grouped = {}
    for snapshot in predictions:
        if snapshot.get("snapshot_status") != "PENDING":
            continue
        fixture = fixtures.get(snapshot.get("fixture_record_key"))
        if not fixture or fixture.get("sport") != "football":
            continue
        try:
            kickoff = pd.to_datetime(snapshot.get("kickoff_utc"), utc=True, errors="coerce")
            if pd.isna(kickoff) or kickoff <= pd.Timestamp(now_dt):
                continue
            day = kickoff.tz_convert(MEXICO).date().isoformat()
        except Exception:
            continue
        match = {
            "fixture_record_key": snapshot.get("fixture_record_key", ""),
            "competition": snapshot.get("competition", ""),
            "kickoff_utc": snapshot.get("kickoff_utc", ""),
            "home_team": snapshot.get("home_team", ""),
            "away_team": snapshot.get("away_team", ""),
            "model_version": snapshot.get("model_version", ""),
        }
        for market, selection, probability in _market_candidates(snapshot):
            if probability >= MIN_PROBABILITY:
                grouped.setdefault(day, []).append((probability, match, market, selection))
    for target_day, candidates in grouped.items():
        for probability, match, market, selection in sorted(candidates, key=lambda x: x[0], reverse=True):
            raw = "|".join((capture_day, match["fixture_record_key"], market, selection))
            rec_id = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
            if rec_id in by_id:
                continue
            by_id[rec_id] = {
                "recommendation_id": rec_id, "capture_date_local": capture_day,
                "target_match_date_local": target_day, "captured_at_utc": now_text, **match, "market": market,
                "selection": selection, "probability": f"{probability:.8f}",
                "strategy_version": STRATEGY_VERSION, "odds_decimal": "", "status": "PENDING",
                "actual_home_score": "", "actual_away_score": "", "settled_at_utc": "",
            }
    return _csv(list(by_id.values()))
