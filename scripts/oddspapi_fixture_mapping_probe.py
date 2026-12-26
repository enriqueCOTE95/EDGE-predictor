"""Discover OddsPapi fixture IDs for evaluated EDGE football ledger records.

Only calls GET /v4/fixtures in <=8-day windows (quota-consuming).
Does not request odds, touch the ledger, or log credentials/raw responses.
Automatic mapping requires exact normalized home/away names and kickoff within
60 seconds. Wider 5-minute candidates are emitted for manual review only.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://api.oddspapi.io/v4"
BOOKMAKERS = "bet365,betano.mx,winpot.mx"
WINDOW_DAYS = 8
AUTO_TOLERANCE_SECONDS = 60
REVIEW_TOLERANCE_SECONDS = 300
TIMEOUT = 60


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp without timezone")
    return parsed.astimezone(timezone.utc)


def iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_team(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", text)


def load_latest_evaluated_ledger(path: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    latest: dict[str, dict[str, Any]] = {}
    scores_by_fixture: dict[str, set[tuple[str, str]]] = {}
    conflicts: set[str] = set()
    counts = {"ledger_rows": 0, "evaluated_rows": 0, "unique_evaluated_fixtures": 0,
              "conflicting_result_fixtures": 0, "invalid_rows": 0}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            counts["ledger_rows"] += 1
            if str(row.get("snapshot_status", "")).upper() != "EVALUATED":
                continue
            counts["evaluated_rows"] += 1
            fixture_key = str(row.get("fixture_record_key") or "").strip()
            record_key = str(row.get("record_key") or "").strip()
            try:
                kickoff = parse_utc(str(row.get("kickoff_utc") or ""))
                generated = parse_utc(str(row.get("generated_at_utc") or ""))
                home_score = int(row["actual_home_score"])
                away_score = int(row["actual_away_score"])
            except (ValueError, TypeError, KeyError):
                counts["invalid_rows"] += 1
                continue
            if not fixture_key or not record_key or generated >= kickoff:
                counts["invalid_rows"] += 1
                continue
            scores_by_fixture.setdefault(fixture_key, set()).add((str(home_score), str(away_score)))
            previous = latest.get(fixture_key)
            if previous is None or generated > parse_utc(previous["generated_at_utc"]):
                latest[fixture_key] = row
    for key, scores in scores_by_fixture.items():
        if len(scores) != 1:
            conflicts.add(key)
    counts["conflicting_result_fixtures"] = len(conflicts)
    records = []
    for key, row in latest.items():
        if key in conflicts:
            continue
        records.append({
            "fixture_record_key": key,
            "record_key": str(row["record_key"]),
            "source_match_id": str(row.get("source_match_id") or ""),
            "competition": str(row.get("competition") or ""),
            "kickoff_utc": parse_utc(row["kickoff_utc"]).isoformat(),
            "generated_at_utc": parse_utc(row["generated_at_utc"]).isoformat(),
            "home_team": str(row.get("home_team") or ""),
            "away_team": str(row.get("away_team") or ""),
            "actual_home_score": int(row["actual_home_score"]),
            "actual_away_score": int(row["actual_away_score"]),
            "model_version": str(row.get("model_version") or ""),
        })
    counts["unique_evaluated_fixtures"] = len(records)
    return records, counts


def fetch_fixture_window(session: requests.Session, key: str,
                         start: datetime, end: datetime) -> list[dict[str, Any]]:
    params = {
        "apiKey": key,
        "sportId": 10,
        "from": iso_z(start),
        "to": iso_z(end),
        "statusId": 2,
    }
    try:
        response = session.get(f"{BASE_URL}/fixtures", params=params, timeout=TIMEOUT)
    except requests.RequestException:
        raise RuntimeError("OddsPapi fixtures connection failed; details suppressed") from None
    if response.status_code == 404:
        # OddsPapi uses 404 for a valid query window with no matching fixtures.
        return []
    if response.status_code != 200:
        raise RuntimeError(f"OddsPapi fixtures returned HTTP {response.status_code}; body suppressed")
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("OddsPapi fixtures returned invalid JSON") from None
    if not isinstance(payload, list):
        raise RuntimeError("OddsPapi fixtures returned an unexpected response shape")
    return [x for x in payload if isinstance(x, dict)]


def build_mapping(records: list[dict[str, Any]],
                  provider_fixtures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    indexed: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for fixture in provider_fixtures:
        fixture_id = str(fixture.get("fixtureId") or "")
        start_time = fixture.get("startTime")
        home = normalize_team(fixture.get("participant1Name"))
        away = normalize_team(fixture.get("participant2Name"))
        if not fixture_id or not home or not away or not isinstance(start_time, str):
            continue
        try:
            kickoff = parse_utc(start_time)
        except ValueError:
            continue
        item = {
            "odds_fixture_id": fixture_id,
            "odds_home_team": str(fixture.get("participant1Name") or ""),
            "odds_away_team": str(fixture.get("participant2Name") or ""),
            "odds_kickoff_utc": kickoff.isoformat(),
            "odds_tournament_id": fixture.get("tournamentId"),
            "odds_season_id": fixture.get("seasonId"),
            "odds_has_odds": fixture.get("hasOdds"),
        }
        indexed.setdefault((home, away), []).append(item)

    output = []
    for record in records:
        home, away = normalize_team(record["home_team"]), normalize_team(record["away_team"])
        kickoff = parse_utc(record["kickoff_utc"])
        candidates = []
        for item in indexed.get((home, away), []):
            delta = abs((parse_utc(item["odds_kickoff_utc"]) - kickoff).total_seconds())
            if delta <= REVIEW_TOLERANCE_SECONDS:
                candidates.append((delta, item))
        candidates.sort(key=lambda x: x[0])
        base = dict(record)
        if len(candidates) == 1 and candidates[0][0] <= AUTO_TOLERANCE_SECONDS:
            base.update(candidates[0][1])
            base.update({"mapping_status": "matched_exact", "kickoff_delta_seconds": candidates[0][0]})
        elif candidates:
            base.update({
                "mapping_status": "manual_review",
                "candidate_count": len(candidates),
                "candidates": [{"kickoff_delta_seconds": d, **item} for d, item in candidates[:5]],
            })
        else:
            base.update({"mapping_status": "unmatched"})
        output.append(base)
    return output


def main() -> int:
    key = os.environ.get("ODDSPAPI_API_KEY", "").strip()
    if not key:
        print(json.dumps({"status": "error", "message": "Missing ODDSPAPI_API_KEY secret"}))
        return 2
    ledger_path = Path("data/football_predictions.csv")
    if not ledger_path.exists():
        print(json.dumps({"status": "error", "message": "Prediction ledger file not found"}))
        return 2
    records, ledger_counts = load_latest_evaluated_ledger(ledger_path)
    if not records:
        print(json.dumps({"status": "error", "message": "No valid evaluated pre-match ledger records"}))
        return 2

    kickoffs = [parse_utc(row["kickoff_utc"]) for row in records]
    start = min(kickoffs) - timedelta(hours=12)
    finish = max(kickoffs) + timedelta(hours=12)
    windows = []
    cursor = start
    while cursor < finish:
        end = min(cursor + timedelta(days=WINDOW_DAYS), finish)
        windows.append((cursor, end))
        cursor = end

    session = requests.Session()
    try:
        fixtures: dict[str, dict[str, Any]] = {}
        for index, (window_start, window_end) in enumerate(windows):
            if index:
                time.sleep(0.6)
            result = fetch_fixture_window(session, key, window_start, window_end)
            for fixture in result:
                fixture_id = str(fixture.get("fixtureId") or "")
                if fixture_id:
                    fixtures[fixture_id] = fixture

        mapping = build_mapping(records, list(fixtures.values()))
        counts = {
            "status": "success",
            "provider": "OddsPapi v4",
            "endpoint": "/fixtures",
            "quota_requests_used_by_this_run": len(windows),
            "fixture_windows": [{"from": iso_z(a), "to": iso_z(b)} for a, b in windows],
            "ledger": ledger_counts,
            "provider_fixture_count": len(fixtures),
            "mapping_counts": {
                status: sum(1 for row in mapping if row["mapping_status"] == status)
                for status in ("matched_exact", "manual_review", "unmatched")
            },
        }
        report = {
            **counts,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "mapping_filter": "settled football fixtures (statusId=2); hasOdds intentionally omitted because finished fixtures may have historical prices while live hasOdds is false",
            "mappings": mapping,
        }
        Path("oddspapi_fixture_mapping.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(counts, ensure_ascii=False, indent=2))
        return 0
    except RuntimeError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        return 3
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
