"""Capture contemporaneous EDGE-vs-bookmaker multi-market snapshots at T-24h, T-60m and near kickoff.

This is an experimental, append-only benchmark. It reads development-branch
fixtures/history, requests current OddsPapi prices only near checkpoints, then
generates the EDGE forecast immediately after the market capture. No model,
prediction ledger, or production file is modified.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prediction_ledger import build_prediction_ledger
from scripts.oddspapi_market_capture import build_market_records

BASE_URL = "https://api.oddspapi.io/v4"
BOOKMAKERS = ("bet365", "betano.mx", "winpot.mx")
MARKET_ID = "101"  # verified OddsPapi fulltime 1X2 market
OUTCOME_IDS = {"home": "101", "draw": "102", "away": "103"}
PLAYER_ID = "0"
LIVE_PATH = ROOT / "data" / "football_live_matches.csv"
HISTORY_PATH = ROOT / "data" / "football_history.csv"
OUTPUT_PATH = ROOT / "data" / "oddspapi_prospective_snapshots.csv"
REPORT_PATH = ROOT / "oddspapi_prospective_capture_run.json"
TIMEOUT = 30
FETCH_AHEAD_HOURS = 36
CHECKPOINTS = {"T24": 24 * 60 * 60, "T60": 60 * 60, "CLOSE": 0}
CHECKPOINT_TOLERANCE_SECONDS = {"T24": 20 * 60, "T60": 20 * 60, "CLOSE": 35 * 60}
KICKOFF_MATCH_TOLERANCE_SECONDS = 60
MAX_ODDS_REQUESTS_PER_RUN = 20

FIELDS = [
    "snapshot_id", "fixture_record_key", "source_match_id", "competition",
    "home_team", "away_team", "kickoff_utc", "checkpoint",
    "checkpoint_offset_minutes", "odds_fixture_id", "captured_at_utc",
    "edge_generated_at_utc", "edge_market_delta_seconds", "model_version",
    "edge_home", "edge_draw", "edge_away", "market_home", "market_draw",
    "market_away", "bookmaker_count", "bookmakers_json", "markets_json", "status",
]


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp without timezone")
    return parsed.astimezone(timezone.utc)


def iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_team(value: Any) -> str:
    """Deterministic club-name normalization; never uses fuzzy similarity."""
    import unicodedata
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    tokens = re.sub(r"[^a-z0-9]+", " ", text).split()
    generic_prefixes = {"fc", "afc", "cf", "sc", "sv", "ac", "as", "cd", "ud", "fk", "if", "sk", "bk"}
    generic_suffixes = generic_prefixes
    while tokens and tokens[0] in generic_prefixes:
        tokens.pop(0)
    while tokens and tokens[-1] in generic_suffixes:
        tokens.pop()
    return "".join(tokens)




def checkpoint_for(kickoff: datetime, now: datetime) -> tuple[str, float] | None:
    seconds = (kickoff - now).total_seconds()
    candidates = [
        (name, abs(seconds - target), seconds - target)
        for name, target in CHECKPOINTS.items()
    ]
    candidates.sort(key=lambda item: item[1])
    name, distance, offset = candidates[0]
    if distance > CHECKPOINT_TOLERANCE_SECONDS[name] or seconds <= 0:
        return None
    return name, offset / 60.0


def read_csv(path: Path) -> tuple[str, list[dict[str, str]]]:
    if not path.exists():
        raise RuntimeError(f"Required data file missing: {path.relative_to(ROOT)}")
    content = path.read_text(encoding="utf-8-sig")
    return content, list(csv.DictReader(io.StringIO(content)))


def read_existing(path: Path) -> tuple[str, list[dict[str, str]]]:
    if not path.exists():
        return "", []
    content = path.read_text(encoding="utf-8-sig")
    return content, list(csv.DictReader(io.StringIO(content)))


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in FIELDS})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(output.getvalue(), encoding="utf-8")


def api_get(session: requests.Session, endpoint: str, key: str,
            params: dict[str, Any]) -> Any:
    request_params = {"apiKey": key, **params}
    try:
        response = session.get(
            f"{BASE_URL}/{endpoint}", params=request_params, timeout=TIMEOUT
        )
    except requests.RequestException:
        raise RuntimeError(f"OddsPapi {endpoint} connection failed; details suppressed") from None
    if response.status_code != 200:
        raise RuntimeError(
            f"OddsPapi {endpoint} returned HTTP {response.status_code}; body suppressed"
        )
    try:
        return response.json()
    except ValueError:
        raise RuntimeError(f"OddsPapi {endpoint} returned invalid JSON") from None


def local_targets(live_rows: list[dict[str, str]], now: datetime,
                  existing_ids: set[str]) -> list[dict[str, Any]]:
    targets = []
    for row in live_rows:
        if str(row.get("sport", "")).casefold() != "football":
            continue
        if str(row.get("status", "")).upper() not in {
            "SCHEDULED", "TIMED", "NS", "NOT_STARTED"
        }:
            continue
        try:
            kickoff = parse_utc(row.get("kickoff_utc", ""))
        except ValueError:
            continue
        if kickoff <= now:
            continue
        checkpoint = checkpoint_for(kickoff, now)
        if checkpoint is None:
            continue
        checkpoint_name, offset_minutes = checkpoint
        if checkpoint_name == "CLOSE":
            # Preserve each scheduled near-kickoff capture; evaluation will keep
            # the latest valid pre-kickoff snapshot for each fixture.
            snapshot_id = f"{row.get('record_key', '')}|CLOSE|{now.strftime('%Y%m%dT%H%M')}"
        else:
            snapshot_id = f"{row.get('record_key', '')}|{checkpoint_name}"
        if not row.get("record_key") or snapshot_id in existing_ids:
            continue
        targets.append({
            "live_row": row,
            "kickoff": kickoff,
            "checkpoint": checkpoint_name,
            "checkpoint_offset_minutes": round(offset_minutes, 2),
            "snapshot_id": snapshot_id,
        })
    return targets


def fetch_upcoming_fixtures(session: requests.Session, key: str,
                            now: datetime) -> list[dict[str, Any]]:
    payload = api_get(session, "fixtures", key, {
        "sportId": 10,
        "from": iso_z(now - timedelta(minutes=5)),
        "to": iso_z(now + timedelta(hours=FETCH_AHEAD_HOURS)),
        "statusId": 0,
        "hasOdds": "true",
        "bookmakers": ",".join(BOOKMAKERS),
        "language": "en",
    })
    if not isinstance(payload, list):
        raise RuntimeError("OddsPapi fixtures returned an unexpected response shape")
    return [row for row in payload if isinstance(row, dict)]


def map_exact_fixture(target: dict[str, Any],
                      provider_fixtures: list[dict[str, Any]]) -> dict[str, Any] | None:
    live = target["live_row"]
    home = normalize_team(live.get("home_team"))
    away = normalize_team(live.get("away_team"))
    candidates = []
    for fixture in provider_fixtures:
        if normalize_team(fixture.get("participant1Name")) != home:
            continue
        if normalize_team(fixture.get("participant2Name")) != away:
            continue
        try:
            delta = abs((parse_utc(fixture.get("startTime", "")) - target["kickoff"]).total_seconds())
        except ValueError:
            continue
        if delta <= KICKOFF_MATCH_TOLERANCE_SECONDS and fixture.get("statusId") == 0:
            candidates.append((delta, fixture))
    if len(candidates) != 1:
        return None
    return candidates[0][1]


def near_kickoff_candidates(target: dict[str, Any],
                           provider_fixtures: list[dict[str, Any]],
                           max_delta_seconds: int = 3 * 60 * 60) -> list[dict[str, Any]]:
    """Return review-only nearby fixtures; these candidates are never auto-matched."""
    candidates = []
    for fixture in provider_fixtures:
        try:
            provider_kickoff = parse_utc(fixture.get("startTime", ""))
        except ValueError:
            continue
        delta = abs((provider_kickoff - target["kickoff"]).total_seconds())
        if delta > max_delta_seconds:
            continue
        candidates.append({
            "fixture_id": str(fixture.get("fixtureId") or ""),
            "home_team": str(fixture.get("participant1Name") or ""),
            "away_team": str(fixture.get("participant2Name") or ""),
            "kickoff_utc": iso_z(provider_kickoff),
            "kickoff_delta_seconds": round(delta, 1),
            "tournament_name": str(fixture.get("tournamentName") or ""),
        })
    candidates.sort(key=lambda row: row["kickoff_delta_seconds"])
    return candidates[:5]


def _valid_price_node(book: dict[str, Any], market: dict[str, Any],
                      player: dict[str, Any]) -> bool:
    return (
        book.get("bookmakerIsActive") is True
        and book.get("suspended") is False
        and market.get("marketActive") is True
        and player.get("active") is True
    )


def parse_current_1x2(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract active, complete 1X2 prices and independent no-vig book vectors."""
    if payload.get("statusId") != 0 or payload.get("hasOdds") is not True:
        return {"status": "fixture_not_upcoming_with_odds", "books": [], "consensus": None}
    bookmaker_map = payload.get("bookmakerOdds")
    if not isinstance(bookmaker_map, dict):
        return {"status": "bookmaker_odds_missing", "books": [], "consensus": None}

    books = []
    seen_vectors = set()
    for slug in BOOKMAKERS:
        book = bookmaker_map.get(slug)
        if not isinstance(book, dict):
            continue
        markets = book.get("markets")
        market = markets.get(MARKET_ID) if isinstance(markets, dict) else None
        if not isinstance(market, dict):
            continue
        if market.get("marketActive") is not True:
            continue
        prices = {}
        valid = True
        for label, outcome_id in OUTCOME_IDS.items():
            outcomes = market.get("outcomes")
            outcome = outcomes.get(outcome_id) if isinstance(outcomes, dict) else None
            players = outcome.get("players") if isinstance(outcome, dict) else None
            player = players.get(PLAYER_ID) if isinstance(players, dict) else None
            if not isinstance(player, dict) or not _valid_price_node(book, market, player):
                valid = False
                break
            price = player.get("price")
            if isinstance(price, bool) or not isinstance(price, (int, float)):
                valid = False
                break
            if not math.isfinite(float(price)) or float(price) <= 1.0:
                valid = False
                break
            prices[label] = float(price)
        if not valid or set(prices) != set(OUTCOME_IDS):
            continue
        raw = {label: 1.0 / prices[label] for label in OUTCOME_IDS}
        total = sum(raw.values())
        if total <= 0:
            continue
        probabilities = {label: raw[label] / total for label in OUTCOME_IDS}
        vector_key = tuple(round(probabilities[label], 8) for label in OUTCOME_IDS)
        if vector_key in seen_vectors:
            continue
        seen_vectors.add(vector_key)
        price_timestamps = {}
        for label, outcome_id in OUTCOME_IDS.items():
            price_node = market["outcomes"][outcome_id]["players"][PLAYER_ID]
            price_timestamps[label] = {
                "changed_at_utc": price_node.get("changedAt"),
                "bookmaker_changed_at_utc": price_node.get("bookmakerChangedAt"),
            }
        books.append({
            "bookmaker": slug,
            "prices": prices,
            "no_vig_probabilities": probabilities,
            "price_timestamps": price_timestamps,
        })

    if len(books) < 2:
        return {
            "status": "insufficient_independent_bookmakers",
            "books": books,
            "consensus": None,
        }
    median_vector = {
        label: statistics.median(book["no_vig_probabilities"][label] for book in books)
        for label in OUTCOME_IDS
    }
    total = sum(median_vector.values())
    consensus = {label: median_vector[label] / total for label in OUTCOME_IDS}
    return {"status": "ok", "books": books, "consensus": consensus}


def generate_edge_rows(live_rows: list[dict[str, str]], history_csv: str,
                       generated_at: datetime) -> list[dict[str, Any]]:
    csv_text = build_prediction_ledger(
        live_rows, history_csv, existing_csv="", now=generated_at
    )
    return list(csv.DictReader(io.StringIO(csv_text)))


def make_snapshot(target: dict[str, Any], provider_fixture: dict[str, Any],
                  odds_payload: dict[str, Any], live_rows: list[dict[str, str]],
                  history_csv: str, market_data: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if str(odds_payload.get("fixtureId") or "") != str(provider_fixture.get("fixtureId") or ""):
        return None
    captured_at = datetime.now(timezone.utc)
    market = market_data or parse_current_1x2(odds_payload)
    if market["status"] != "ok":
        return None

    # Generate EDGE after the market request so the market cutoff is never later
    # than the forecast timestamp. The model does not consume bookmaker prices.
    edge_generated = datetime.now(timezone.utc)
    edge_rows = generate_edge_rows(live_rows, history_csv, edge_generated)
    live_key = target["live_row"]["record_key"]
    matches = [
        row for row in edge_rows
        if row.get("fixture_record_key") == live_key
        and row.get("snapshot_status") == "PENDING"
    ]
    if len(matches) != 1:
        return None
    edge = matches[0]
    try:
        edge_probs = {
            "home": float(edge["home_win"]),
            "draw": float(edge["draw"]),
            "away": float(edge["away_win"]),
        }
    except (KeyError, TypeError, ValueError):
        return None
    if any(not math.isfinite(p) or not 0 <= p <= 1 for p in edge_probs.values()):
        return None
    if abs(sum(edge_probs.values()) - 1.0) > 1e-6:
        return None

    additional_markets = build_market_records(edge, odds_payload, BOOKMAKERS)
    all_markets = [{
        "market_key": "1x2", "market_id": MARKET_ID, "kind": "1x2",
        "status": "ok", "edge_probabilities": edge_probs,
        "market_probabilities": market["consensus"],
        "bookmaker_count": len(market["books"]), "bookmakers": market["books"],
    }] + additional_markets

    delta = (edge_generated - captured_at).total_seconds()
    if delta < 0 or delta > 300:
        return None
    return {
        "snapshot_id": target["snapshot_id"],
        "fixture_record_key": live_key,
        "source_match_id": target["live_row"].get("source_match_id", ""),
        "competition": target["live_row"].get("competition", ""),
        "home_team": target["live_row"].get("home_team", ""),
        "away_team": target["live_row"].get("away_team", ""),
        "kickoff_utc": iso_z(target["kickoff"]),
        "checkpoint": target["checkpoint"],
        "checkpoint_offset_minutes": round(((target["kickoff"] - captured_at).total_seconds() - CHECKPOINTS[target["checkpoint"]]) / 60.0, 2),
        "odds_fixture_id": str(provider_fixture.get("fixtureId") or ""),
        "captured_at_utc": iso_z(captured_at),
        "edge_generated_at_utc": iso_z(edge_generated),
        "edge_market_delta_seconds": round(delta, 3),
        "model_version": edge.get("model_version", ""),
        "edge_home": edge_probs["home"],
        "edge_draw": edge_probs["draw"],
        "edge_away": edge_probs["away"],
        "market_home": market["consensus"]["home"],
        "market_draw": market["consensus"]["draw"],
        "market_away": market["consensus"]["away"],
        "bookmaker_count": len(market["books"]),
        "bookmakers_json": json.dumps(market["books"], ensure_ascii=False, separators=(",", ":")),
        "markets_json": json.dumps(all_markets, ensure_ascii=False, separators=(",", ":")),
        "status": "CAPTURED",
    }


def main() -> int:
    run_report: dict[str, Any] = {
        "provider": "OddsPapi v4",
        "team_normalization": "accents/punctuation plus generic club prefix/suffix tokens; no fuzzy matching",
        "captured_at_utc": iso_z(datetime.now(timezone.utc)),
        "status": "started",
        "odds_api_requests": 0,
        "local_targets": 0,
        "provider_fixtures": 0,
        "exact_mappings": 0,
        "odds_requests": 0,
        "captured_snapshots": 0,
        "skipped": 0,
        "unmapped_targets": [],
        "rejection_reasons": {},
    }

    def save_report() -> None:
        REPORT_PATH.write_text(
            json.dumps(run_report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    key = os.environ.get("ODDSPAPI_API_KEY", "").strip()
    if not key:
        run_report.update({"status": "error", "reason": "missing_api_key_secret"})
        save_report()
        print(json.dumps(run_report, ensure_ascii=False, indent=2))
        return 2

    try:
        now = datetime.now(timezone.utc)
        _, live_rows = read_csv(LIVE_PATH)
        history_csv, _ = read_csv(HISTORY_PATH)
        _, existing_rows = read_existing(OUTPUT_PATH)
        existing_ids = {row.get("snapshot_id", "") for row in existing_rows}
        targets = local_targets(live_rows, now, existing_ids)
        run_report["local_targets"] = len(targets)
        if not targets:
            run_report.update({
                "status": "skipped",
                "reason": "no_local_fixtures_inside_T24_T60_or_close_capture_windows",
            })
            save_report()
            print(json.dumps(run_report, ensure_ascii=False, indent=2))
            return 0

        session = requests.Session()
        try:
            provider_fixtures = fetch_upcoming_fixtures(session, key, now)
            run_report["odds_api_requests"] += 1
            run_report["provider_fixtures"] = len(provider_fixtures)
            mapped = []
            for target in targets:
                fixture = map_exact_fixture(target, provider_fixtures)
                if fixture is not None:
                    mapped.append((target, fixture))
                else:
                    run_report["unmapped_targets"].append({
                        "snapshot_id": target["snapshot_id"],
                        "home_team": target["live_row"].get("home_team", ""),
                        "away_team": target["live_row"].get("away_team", ""),
                        "kickoff_utc": iso_z(target["kickoff"]),
                        "reason": "no_unique_exact_canonical_team_and_kickoff_match",
                        "near_kickoff_candidates": near_kickoff_candidates(target, provider_fixtures),
                    })
            mapped.sort(key=lambda pair: (
                abs(pair[0]["checkpoint_offset_minutes"]),
                pair[0]["kickoff"],
            ))
            selected = mapped[:MAX_ODDS_REQUESTS_PER_RUN]
            run_report["exact_mappings"] = len(mapped)
            run_report["odds_requests"] = len(selected)
            run_report["truncated_by_per_run_cap"] = max(0, len(mapped) - len(selected))
            snapshots = list(existing_rows)
            rejection_reasons: dict[str, int] = {}
            captured = 0
            for target, fixture in selected:
                payload = api_get(session, "odds", key, {
                    "fixtureId": str(fixture.get("fixtureId")),
                    "bookmakers": ",".join(BOOKMAKERS),
                    "language": "en",
                    "verbosity": 3,
                })
                run_report["odds_api_requests"] += 1
                if not isinstance(payload, dict):
                    rejection_reasons["invalid_odds_payload"] = rejection_reasons.get("invalid_odds_payload", 0) + 1
                    continue
                market = parse_current_1x2(payload)
                if market["status"] != "ok":
                    reason = market["status"]
                    rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
                    continue
                row = make_snapshot(
                    target, fixture, payload, live_rows, history_csv,
                    market_data=market,
                )
                if row is None:
                    rejection_reasons["edge_snapshot_unavailable_or_fixture_mismatch"] = (
                        rejection_reasons.get("edge_snapshot_unavailable_or_fixture_mismatch", 0) + 1
                    )
                    continue
                snapshots.append(row)
                captured += 1
            if captured:
                write_rows(OUTPUT_PATH, snapshots)
            run_report.update({
                "status": "success",
                "captured_snapshots": captured,
                "skipped": len(selected) - captured,
                "rejection_reasons": rejection_reasons,
                "snapshot_data_file": str(OUTPUT_PATH.relative_to(ROOT)) if captured else None,
                "max_odds_requests_per_run": MAX_ODDS_REQUESTS_PER_RUN,
            })
            save_report()
            print(json.dumps(run_report, ensure_ascii=False, indent=2))
            return 0
        finally:
            session.close()
    except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:
        run_report.update({"status": "error", "reason": str(exc)})
        save_report()
        print(json.dumps(run_report, ensure_ascii=False, indent=2))
        return 3


if __name__ == "__main__":
    sys.exit(main())
