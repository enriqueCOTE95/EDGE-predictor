"""Free, quota-neutral OddsPapi historical-odds schema probe.

Uses one known documentation example fixture ID and at most one historical
request. It records only normalized price-history rows, never credentials,
URLs, headers, or raw response bodies.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://api.oddspapi.io/v4"
FIXTURE_ID = "id1000001761301153"  # Official docs example; dated 2026-04-13
BOOKMAKERS = ("bet365", "betano.mx", "winpot.mx")
TIMEOUT = 30


def fetch_history(session: requests.Session, key: str) -> Any:
    try:
        response = session.get(
            f"{BASE_URL}/historical-odds",
            params={"apiKey": key, "fixtureId": FIXTURE_ID,
                    "bookmakers": ",".join(BOOKMAKERS)},
            timeout=TIMEOUT,
        )
    except requests.RequestException:
        raise RuntimeError("Historical endpoint connection failed; details suppressed") from None
    if response.status_code != 200:
        raise RuntimeError(
            f"Historical endpoint returned HTTP {response.status_code}; body suppressed"
        )
    try:
        return response.json()
    except ValueError:
        raise RuntimeError("Historical endpoint returned invalid JSON") from None


def extract_rows(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    fixture_id = payload.get("fixtureId")
    books = payload.get("bookmakers")
    if not isinstance(books, dict):
        # Defensive compatibility with a possible nested response wrapper.
        books = payload.get("bookmakerOdds")
    if not isinstance(books, dict):
        raise RuntimeError("Unexpected historical response schema: bookmaker map absent")

    rows: list[dict[str, Any]] = []
    book_summary: dict[str, Any] = {}
    for slug, book in books.items():
        if not isinstance(book, dict):
            continue
        markets = book.get("markets") or {}
        if not isinstance(markets, dict):
            continue
        count = 0
        for market_id, market in markets.items():
            if not isinstance(market, dict):
                continue
            outcomes = market.get("outcomes") or {}
            if not isinstance(outcomes, dict):
                continue
            for outcome_id, outcome in outcomes.items():
                if not isinstance(outcome, dict):
                    continue
                players = outcome.get("players") or {}
                if not isinstance(players, dict):
                    continue
                for player_id, player in players.items():
                    if not isinstance(player, dict):
                        continue
                    history = player.get("history")
                    if not isinstance(history, list):
                        # Some schema revisions may expose the entries directly.
                        history = player.get("oddsHistory")
                    if not isinstance(history, list):
                        history = player.get("prices")
                    if not isinstance(history, list):
                        continue
                    for item in history:
                        if not isinstance(item, dict):
                            continue
                        price = item.get("price")
                        created = item.get("createdAt")
                        if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 1:
                            continue
                        if not isinstance(created, str) or not created:
                            continue
                        rows.append({
                            "fixture_id": fixture_id or FIXTURE_ID,
                            "bookmaker_slug": str(slug),
                            "market_id": str(market_id),
                            "outcome_id": str(outcome_id),
                            "player_id": str(player_id),
                            "history_entry_id": item.get("id"),
                            "created_at": created,
                            "decimal_price": float(price),
                            "active": item.get("active"),
                            "limit": item.get("limit"),
                        })
                        count += 1
        book_summary[str(slug)] = {
            "market_count": len(markets),
            "history_entry_count": count,
        }
    rows.sort(key=lambda x: (x["bookmaker_slug"], x["market_id"],
                             x["outcome_id"], x["player_id"], x["created_at"]))
    return rows, book_summary


def main() -> int:
    key = os.environ.get("ODDSPAPI_API_KEY", "").strip()
    if not key:
        print(json.dumps({"status": "error", "message": "Missing ODDSPAPI_API_KEY secret"}))
        return 2
    session = requests.Session()
    try:
        # Respect the documented three-second per-key historical endpoint interval.
        time.sleep(3.1)
        payload = fetch_history(session, key)
        if not isinstance(payload, dict):
            raise RuntimeError("Unexpected historical response shape")
        rows, books = extract_rows(payload)
        timestamps = [r["created_at"] for r in rows]
        report = {
            "status": "success",
            "provider": "OddsPapi v4",
            "endpoint": "/historical-odds",
            "quota_consumed": 0,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "fixture_id": FIXTURE_ID,
            "bookmakers_requested": list(BOOKMAKERS),
            "bookmakers_returned": sorted(books),
            "bookmaker_summary": books,
            "history_entry_count": len(rows),
            "earliest_created_at": min(timestamps) if timestamps else None,
            "latest_created_at": max(timestamps) if timestamps else None,
            "history_rows": rows,
        }
        Path("oddspapi_historical_probe.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps({
            "status": report["status"],
            "fixture_id": FIXTURE_ID,
            "bookmakers_returned": report["bookmakers_returned"],
            "bookmaker_summary": books,
            "history_entry_count": len(rows),
            "earliest_created_at": report["earliest_created_at"],
            "latest_created_at": report["latest_created_at"],
            "quota_consumed": 0,
            "report_file": "oddspapi_historical_probe.json",
        }, ensure_ascii=False, indent=2))
        return 0
    except RuntimeError as exc:
        print(json.dumps({"status": "error", "message": str(exc), "quota_consumed": 0}))
        return 3
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
