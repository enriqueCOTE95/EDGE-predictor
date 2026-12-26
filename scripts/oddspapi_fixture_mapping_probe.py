"""Audit exact OddsPapi fixture mappings and a small historical 1X2 benchmark.

The workflow makes two quota-consuming fixture discovery calls and one market
catalog call. Historical-odds calls are quota-neutral but rate-limited to one
per 3 seconds. No credentials/raw responses are written to logs or artifacts.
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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from odds_store import normalize_historical_odds_payload
from historical_odds_benchmark import (
    build_historical_1x2_snapshots,
    analyze_historical_1x2_snapshot,
)
from matched_odds_evaluation import (
    build_matched_1x2_dataset,
    evaluate_matched_1x2_dataset,
)

BASE_URL = "https://api.oddspapi.io/v4"
BOOKMAKERS = ("bet365", "betano.mx", "winpot.mx")
WINDOW_DAYS = 8
AUTO_TOLERANCE_SECONDS = 60
REVIEW_TOLERANCE_SECONDS = 300
TIMEOUT = 60
HISTORICAL_INTERVAL_SECONDS = 3.1


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp without timezone")
    return parsed.astimezone(timezone.utc)


def iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_team(value: Any) -> str:
    """Canonicalize accents, punctuation and generic club labels; never fuzzy-match."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    tokens = re.sub(r"[^a-z0-9]+", " ", text).split()
    generic_labels = {"fc", "afc", "cf", "sc", "sv", "ac", "as", "cd", "ud", "fk", "if", "sk", "bk"}
    while tokens and tokens[0] in generic_labels:
        tokens.pop(0)
    while tokens and tokens[-1] in generic_labels:
        tokens.pop()
    return "".join(tokens)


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
                probabilities = [float(row[k]) for k in ("home_win", "draw", "away_win")]
            except (ValueError, TypeError, KeyError):
                counts["invalid_rows"] += 1
                continue
            if (not fixture_key or not record_key or generated >= kickoff
                    or any(not 0 <= p <= 1 for p in probabilities)
                    or abs(sum(probabilities) - 1.0) > 1e-6):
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
            "home_win": float(row["home_win"]),
            "draw": float(row["draw"]),
            "away_win": float(row["away_win"]),
            "snapshot_status": "EVALUATED",
            "model_version": str(row.get("model_version") or ""),
        })
    counts["unique_evaluated_fixtures"] = len(records)
    return records, counts


def _get_json(session: requests.Session, endpoint: str, params: dict[str, Any],
              allow_404: bool = False, rate_limit_retries: int = 3) -> Any:
    for attempt in range(rate_limit_retries + 1):
        try:
            response = session.get(f"{BASE_URL}/{endpoint}", params=params, timeout=TIMEOUT)
        except requests.RequestException:
            raise RuntimeError(f"OddsPapi {endpoint} connection failed; details suppressed") from None
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code == 429:
            try:
                error = response.json().get("error", {})
            except (ValueError, AttributeError):
                error = {}
            if error.get("code") == "RATE_LIMITED" and attempt < rate_limit_retries:
                retry_ms = error.get("retryMs", 3000)
                try:
                    delay = max(float(retry_ms) / 1000.0 + 0.5, 3.1)
                except (TypeError, ValueError):
                    delay = 3.5
                time.sleep(delay)
                continue
            raise RuntimeError(f"OddsPapi {endpoint} returned HTTP 429 (rate limit/quota); details suppressed")
        if response.status_code != 200:
            raise RuntimeError(f"OddsPapi {endpoint} returned HTTP {response.status_code}; body suppressed")
        try:
            return response.json()
        except ValueError:
            raise RuntimeError(f"OddsPapi {endpoint} returned invalid JSON") from None
    raise RuntimeError(f"OddsPapi {endpoint} rate limit retries exhausted")


def fetch_fixture_window(session: requests.Session, key: str,
                         start: datetime, end: datetime) -> list[dict[str, Any]]:
    payload = _get_json(session, "fixtures", {
        "apiKey": key, "sportId": 10, "from": iso_z(start), "to": iso_z(end),
        "statusId": 2,
    }, allow_404=True)
    if payload is None:
        return []
    if not isinstance(payload, list):
        raise RuntimeError("OddsPapi fixtures returned an unexpected response shape")
    return [x for x in payload if isinstance(x, dict)]


def fetch_1x2_catalog(session: requests.Session, key: str) -> dict[str, Any]:
    payload = _get_json(session, "markets", {"apiKey": key, "language": "en"})
    if not isinstance(payload, list):
        raise RuntimeError("OddsPapi market catalog returned an unexpected response shape")
    matches = []
    for market in payload:
        if not isinstance(market, dict):
            continue
        try:
            handicap = float(market.get("handicap", 0))
        except (TypeError, ValueError):
            continue
        if (market.get("sportId") == 10 and market.get("marketType") == "1x2"
                and market.get("period") == "fulltime" and handicap == 0
                and market.get("playerProp") is False):
            outcomes = market.get("outcomes")
            if isinstance(outcomes, list):
                names = {str(x.get("outcomeName")): str(x.get("outcomeId"))
                         for x in outcomes if isinstance(x, dict)}
                if set(names) == {"1", "X", "2"}:
                    matches.append({
                        "market_id": str(market.get("marketId")),
                        "market_name": market.get("marketName"),
                        "period": market.get("period"),
                        "handicap": handicap,
                        "market_type": market.get("marketType"),
                        "outcome_ids": {"home": names["1"], "draw": names["X"], "away": names["2"]},
                    })
    if len(matches) != 1:
        raise RuntimeError("No se pudo resolver un único mercado 1X2 fulltime en el catálogo")
    return matches[0]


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
        if fixture.get("statusId") is not None and fixture.get("statusId") != 2:
            continue
        try:
            kickoff = parse_utc(start_time)
        except ValueError:
            continue
        true_start = fixture.get("trueStartTime")
        try:
            true_start_iso = parse_utc(true_start).isoformat() if true_start else None
        except ValueError:
            true_start_iso = None
        item = {
            "odds_fixture_id": fixture_id,
            "odds_home_team": str(fixture.get("participant1Name") or ""),
            "odds_away_team": str(fixture.get("participant2Name") or ""),
            "odds_kickoff_utc": kickoff.isoformat(),
            "odds_true_start_time_utc": true_start_iso,
            "odds_tournament_id": fixture.get("tournamentId"),
            "odds_season_id": fixture.get("seasonId"),
            "odds_status_id": fixture.get("statusId"),
        }
        indexed.setdefault((home, away), []).append(item)

    output = []
    for record in records:
        home, away = normalize_team(record["home_team"]), normalize_team(record["away_team"])
        kickoff = parse_utc(record["kickoff_utc"])
        team_candidates = indexed.get((home, away), [])
        candidates = []
        for item in team_candidates:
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
        elif team_candidates:
            nearest = sorted(
                ((abs((parse_utc(item["odds_kickoff_utc"]) - kickoff).total_seconds()), item)
                 for item in team_candidates), key=lambda x: x[0]
            )[:3]
            base.update({
                "mapping_status": "time_mismatch_review",
                "candidate_count": len(nearest),
                "candidates": [{"kickoff_delta_seconds": d, **item} for d, item in nearest],
            })
        else:
            base.update({"mapping_status": "unmatched"})
        output.append(base)
    return output


def fetch_historical_rows(session: requests.Session, key: str, fixture_id: str,
                          previous_request_at: float | None) -> tuple[list[dict[str, Any]], str, float]:
    if previous_request_at is not None:
        wait = HISTORICAL_INTERVAL_SECONDS - (time.monotonic() - previous_request_at)
        if wait > 0:
            time.sleep(wait)
    requested_at = time.monotonic()
    payload = _get_json(session, "historical-odds", {
        "apiKey": key, "fixtureId": fixture_id,
        "bookmakers": ",".join(BOOKMAKERS),
    }, allow_404=True)
    if payload is None:
        return [], "no_history_404", requested_at
    if not isinstance(payload, dict):
        return [], "invalid_payload", requested_at
    try:
        rows = normalize_historical_odds_payload(payload)
    except (ValueError, TypeError):
        return [], "invalid_payload", requested_at
    return rows, "success", requested_at


def build_as_of_edge_freshness_sensitivity(
    record: dict[str, Any],
    history_rows: list[dict[str, Any]],
    catalog: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Measure coverage at alternate freshness limits; 2h remains the primary rule."""
    edge_time = parse_utc(record["generated_at_utc"])
    result = {}
    for hours in (1, 2, 4, 6):
        snapshot = build_historical_1x2_snapshots(
            history_rows,
            fixture_id=record["odds_fixture_id"],
            market_id=catalog["market_id"],
            cutoff_utc=iso_z(edge_time),
            outcome_ids=catalog["outcome_ids"],
            max_age_seconds=hours * 60 * 60,
            player_id="0",
        )
        analysis = analyze_historical_1x2_snapshot(snapshot, min_bookmakers=2)
        result[f"{hours}h"] = {
            "status": analysis["status"],
            "eligible_bookmaker_count": analysis["eligible_bookmaker_count"],
        }
    return result


def build_market_windows(record: dict[str, Any], history_rows: list[dict[str, Any]],
                         catalog: dict[str, Any]) -> dict[str, Any]:
    kickoff = parse_utc(record["kickoff_utc"])
    edge_time = parse_utc(record["generated_at_utc"])
    close_text = record.get("odds_true_start_time_utc") or record["odds_kickoff_utc"]
    close_time = parse_utc(close_text)
    windows = {
        "as_of_edge_forecast": (edge_time, 2 * 60 * 60, True),
        "t_minus_24h": (kickoff - timedelta(hours=24), 6 * 60 * 60, False),
        "t_minus_60m": (kickoff - timedelta(minutes=60), 90 * 60, False),
        # Use the last observation strictly before the actual start.
        "closing": (close_time - timedelta(seconds=1), 60 * 60, False),
    }
    output = {}
    for name, (cutoff, max_age, contemporaneous) in windows.items():
        snapshot = build_historical_1x2_snapshots(
            history_rows,
            fixture_id=record["odds_fixture_id"],
            market_id=catalog["market_id"],
            cutoff_utc=iso_z(cutoff),
            outcome_ids=catalog["outcome_ids"],
            max_age_seconds=max_age,
            player_id="0",
        )
        analysis = analyze_historical_1x2_snapshot(snapshot, min_bookmakers=2)
        item = {
            "fixture_id": record["odds_fixture_id"],
            "cutoff_utc": iso_z(cutoff),
            "benchmark_kickoff_utc": iso_z(close_time),
            "status": analysis["status"],
            "eligible_bookmaker_count": analysis["eligible_bookmaker_count"],
            "market_window": name,
            "market_analysis": analysis["market_analysis"] if analysis["status"] == "ok" else None,
            "market_analysis_status": analysis["status"],
            "snapshot_diagnostics": {
                "excluded_bookmakers": snapshot["excluded"],
                "duplicate_price_vectors": snapshot["duplicate_price_vectors"],
                "accepted_bookmaker_ages": [
                    {"bookmaker": book["name"], "ages_seconds": book["ages_seconds"]}
                    for book in snapshot["bookmakers"]
                ],
                "max_age_seconds": max_age,
            },
            "contemporaneous_with_edge": contemporaneous,
        }
        output[name] = item
    output["as_of_edge_forecast"]["freshness_sensitivity"] = (
        build_as_of_edge_freshness_sensitivity(record, history_rows, catalog)
    )
    return output


def main() -> int:
    key = os.environ.get("ODDSPAPI_API_KEY", "").strip()
    if not key:
        print(json.dumps({"status": "error", "message": "Missing ODDSPAPI_API_KEY secret"}))
        return 2
    ledger_path = ROOT / "data" / "football_predictions.csv"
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
        exact = [row for row in mapping if row["mapping_status"] == "matched_exact"]
        catalog = fetch_1x2_catalog(session, key)

        history_summary = []
        all_market_snapshots = {name: [] for name in (
            "as_of_edge_forecast", "t_minus_24h", "t_minus_60m", "closing"
        )}
        history_rows_total = 0
        previous_request_at = None
        for index, record in enumerate(exact):
            rows, status, previous_request_at = fetch_historical_rows(
                session, key, record["odds_fixture_id"], previous_request_at
            )
            rows = [
                row for row in rows
                if row["market_id"] == catalog["market_id"]
                and row["player_id"] == "0"
                and row["outcome_id"] in set(catalog["outcome_ids"].values())
            ]
            history_rows_total += len(rows)
            history_summary.append({
                "fixture_id": record["odds_fixture_id"],
                "record_key": record["record_key"],
                "status": status,
                "one_x_two_history_rows": len(rows),
            })
            if status != "success":
                continue
            market_windows = build_market_windows(record, rows, catalog)
            for name, snapshot in market_windows.items():
                all_market_snapshots[name].append(snapshot)

        fixture_map = {row["odds_fixture_id"]: row["record_key"] for row in exact}
        benchmark_reports = {}
        for name, snapshots in all_market_snapshots.items():
            status_counts = {}
            eligible_counts = {}
            excluded_reason_counts = {}
            accepted_age_seconds = []
            for snapshot in snapshots:
                status = snapshot["status"]
                status_counts[status] = status_counts.get(status, 0) + 1
                count = int(snapshot.get("eligible_bookmaker_count", 0))
                eligible_counts[str(count)] = eligible_counts.get(str(count), 0) + 1
                diagnostics = snapshot.get("snapshot_diagnostics", {})
                for excluded_book in diagnostics.get("excluded_bookmakers", []):
                    for reason in excluded_book.get("reasons", []):
                        excluded_reason_counts[reason] = excluded_reason_counts.get(reason, 0) + 1
                for accepted_book in diagnostics.get("accepted_bookmaker_ages", []):
                    accepted_age_seconds.extend(accepted_book.get("ages_seconds", {}).values())
            sorted_ages = sorted(accepted_age_seconds)
            age_summary = None
            if sorted_ages:
                age_summary = {
                    "selection_count": len(sorted_ages),
                    "median_age_minutes": sorted_ages[len(sorted_ages) // 2] / 60.0,
                    "p90_age_minutes": sorted_ages[min(len(sorted_ages) - 1, int(0.9 * len(sorted_ages)))] / 60.0,
                }
            paired = build_matched_1x2_dataset(
                records, snapshots, fixture_map,
                require_market_at_or_before_prediction=(name == "as_of_edge_forecast"),
            )
            freshness_sensitivity_coverage = None
            if name == "as_of_edge_forecast":
                freshness_sensitivity_coverage = {}
                for threshold in ("1h", "2h", "4h", "6h"):
                    status_counts = {}
                    eligible_distribution = {}
                    for snapshot in snapshots:
                        result = snapshot.get("freshness_sensitivity", {}).get(threshold)
                        if not result:
                            continue
                        status = result.get("status", "unknown")
                        status_counts[status] = status_counts.get(status, 0) + 1
                        count = str(result.get("eligible_bookmaker_count", 0))
                        eligible_distribution[count] = eligible_distribution.get(count, 0) + 1
                    freshness_sensitivity_coverage[threshold] = {
                        "fixtures_with_two_or_more_fresh_books": status_counts.get("ok", 0),
                        "status_counts": status_counts,
                        "eligible_bookmaker_count_distribution": eligible_distribution,
                        "purpose": "coverage sensitivity only; no threshold selected by predictive score",
                    }
            benchmark_reports[name] = {
                "market_time_semantics": (
                    "market available no later than EDGE forecast generation"
                    if name == "as_of_edge_forecast"
                    else "later pre-match market diagnostic; not information available at EDGE forecast time"
                ),
                "freshness_sensitivity_coverage": freshness_sensitivity_coverage,
                "snapshot_coverage": {
                    "fixtures_with_history": len(snapshots),
                    "status_counts": status_counts,
                    "eligible_bookmaker_count_distribution": eligible_counts,
                    "excluded_bookmaker_reason_counts": excluded_reason_counts,
                    "accepted_price_age_summary": age_summary,
                },
                "paired_dataset": {
                    "matched_count": paired["matched_count"],
                    "excluded_count": paired["excluded_count"],
                    "excluded_reasons": {},
                },
                "metrics": evaluate_matched_1x2_dataset(paired["matched_rows"]),
            }
            reasons = {}
            for row in paired["excluded"]:
                reason = row.get("reason", "unknown")
                reasons[reason] = reasons.get(reason, 0) + 1
            benchmark_reports[name]["paired_dataset"]["excluded_reasons"] = reasons

        counts = {
            "status": "success",
            "provider": "OddsPapi v4",
            "quota_requests_used_by_this_run": len(windows) + 1,
            "historical_requests_quota_consumed": 0,
            "fixture_windows": [{"from": iso_z(a), "to": iso_z(b)} for a, b in windows],
            "ledger": ledger_counts,
            "provider_fixture_count": len(fixtures),
            "mapping_counts": {
                status: sum(1 for row in mapping if row["mapping_status"] == status)
                for status in ("matched_exact", "manual_review", "time_mismatch_review", "unmatched")
            },
            "market_catalog": catalog,
            "historical_fixture_requests": len(exact),
            "historical_fixture_status_counts": {
                status: sum(1 for row in history_summary if row["status"] == status)
                for status in sorted({row["status"] for row in history_summary})
            },
            "one_x_two_history_rows": history_rows_total,
        }
        report = {
            **counts,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "mapping": mapping,
            "historical_fetch_summary": history_summary,
            "benchmarks": benchmark_reports,
        }
        Path("oddspapi_historical_benchmark.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps({
            **counts,
            "benchmark_samples": {
                name: value["paired_dataset"]["matched_count"]
                for name, value in benchmark_reports.items()
            },
        }, ensure_ascii=False, indent=2))
        return 0
    except RuntimeError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        return 3
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
