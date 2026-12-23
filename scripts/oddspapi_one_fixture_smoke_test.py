"""One-fixture OddsPapi smoke test for private EDGE market benchmarking.

Uses at most two quota-consuming calls:
  1) /fixtures for Liga MX Apertura, upcoming fixtures with odds at selected books
  2) /odds for the earliest matching fixture, restricted to those books

No credentials, request URLs, raw provider payloads, or exception details are printed.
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
SECRET_ENV = "ODDSPAPI_API_KEY"
TIMEOUT = 25
SPORT_ID = 10
TOURNAMENT_ID = 27464  # Liga MX Apertura, verified in catalogue audit
BOOKMAKERS = ("bet365", "betano.mx", "winpot.mx")
# EDGE's first validation markets: 1X2, BTTS, totals and team totals.
EDGE_MARKET_TYPES = {
    "1x2", "bothteamsscore", "totals",
    "teamtotals-team1", "teamtotals-team2",
    "doublechance", "drawnobet",
}


def api_get(session: requests.Session, endpoint: str, api_key: str, **params: Any) -> Any:
    try:
        response = session.get(
            f"{BASE_URL}/{endpoint}",
            params={"apiKey": api_key, "language": "es", **params},
            timeout=TIMEOUT,
        )
    except requests.RequestException:
        raise RuntimeError(f"Connection failed on /{endpoint}; details suppressed") from None
    if response.status_code != 200:
        raise RuntimeError(
            f"/{endpoint} returned HTTP {response.status_code}; response body suppressed"
        )
    try:
        return response.json()
    except ValueError:
        raise RuntimeError(f"/{endpoint} returned invalid JSON") from None


def normalize_fixture_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list) and all(isinstance(x, dict) for x in payload):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("fixtures"), list):
        return [x for x in payload["fixtures"] if isinstance(x, dict)]
    raise RuntimeError("Unexpected /fixtures response shape")


def price_count(book_data: dict[str, Any]) -> tuple[int, int]:
    markets = book_data.get("markets") or {}
    active_markets = 0
    active_prices = 0
    if isinstance(markets, dict):
        for market in markets.values():
            if not isinstance(market, dict):
                continue
            if market.get("marketActive") is True:
                active_markets += 1
            outcomes = market.get("outcomes") or {}
            if not isinstance(outcomes, dict):
                continue
            for outcome in outcomes.values():
                if not isinstance(outcome, dict):
                    continue
                players = outcome.get("players") or {}
                if isinstance(players, dict):
                    for player in players.values():
                        if isinstance(player, dict) and player.get("active") is True and isinstance(player.get("price"), (int, float)):
                            active_prices += 1
    return active_markets, active_prices


def main() -> int:
    api_key = os.environ.get(SECRET_ENV, "").strip()
    if not api_key:
        print(json.dumps({"status": "error", "message": f"Missing {SECRET_ENV} secret"}))
        return 2

    session = requests.Session()
    calls_used = 0
    try:
        fixture_payload = api_get(
            session,
            "fixtures",
            api_key,
            tournamentId=TOURNAMENT_ID,
            statusId=0,
            hasOdds="true",
            bookmakers=",".join(BOOKMAKERS),
        )
        calls_used += 1
        fixtures = normalize_fixture_list(fixture_payload)
        fixtures = [
            f for f in fixtures
            if f.get("hasOdds") is True and f.get("statusId") == 0 and f.get("fixtureId")
        ]
        fixtures.sort(key=lambda f: str(f.get("startTime") or ""))

        if not fixtures:
            report = {
                "status": "no_matching_fixture",
                "provider": "OddsPapi v4",
                "tournamentId": TOURNAMENT_ID,
                "tournament": "Liga MX Apertura",
                "bookmakers_checked": list(BOOKMAKERS),
                "fixtures_returned_with_odds": 0,
                "billable_requests_used": calls_used,
                "note": "No fixture matched all selected bookmaker filters; /odds was not called.",
                "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        else:
            fixture = fixtures[0]
            time.sleep(0.3)
            odds = api_get(
                session,
                "odds",
                api_key,
                fixtureId=fixture["fixtureId"],
                bookmakers=",".join(BOOKMAKERS),
                verbosity=3,
            )
            calls_used += 1
            if not isinstance(odds, dict):
                raise RuntimeError("Unexpected /odds response shape")

            bookmaker_odds = odds.get("bookmakerOdds") or {}
            if not isinstance(bookmaker_odds, dict):
                bookmaker_odds = {}

            bookmaker_summary = {}
            for slug, data in bookmaker_odds.items():
                if not isinstance(data, dict):
                    continue
                active_markets, active_prices = price_count(data)
                price_samples = []
                markets = data.get("markets") or {}
                if isinstance(markets, dict):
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
                                if not isinstance(player, dict) or player.get("active") is not True:
                                    continue
                                price = player.get("price")
                                if isinstance(price, (int, float)) and price > 1:
                                    price_samples.append({
                                        "market_id": str(market_id),
                                        "outcome_id": str(outcome_id),
                                        "player_id": str(player_id),
                                        "price": price,
                                        "main_line": player.get("mainLine"),
                                        "changed_at": player.get("changedAt"),
                                    })
                bookmaker_summary[slug] = {
                    "bookmaker_is_active": data.get("bookmakerIsActive"),
                    "suspended": data.get("suspended"),
                    "active_market_count": active_markets,
                    "active_price_count": active_prices,
                    "market_ids": sorted(str(k) for k in (data.get("markets") or {}).keys()),
                    "active_price_samples": price_samples[:100],
                }

            report = {
                "status": "success",
                "provider": "OddsPapi v4",
                "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                "tournament": {
                    "name": fixture.get("tournamentName"),
                    "tournamentId": fixture.get("tournamentId"),
                    "category": fixture.get("categoryName"),
                },
                "fixture": {
                    "fixtureId": fixture.get("fixtureId"),
                    "sportId": fixture.get("sportId"),
                    "home": fixture.get("participant1Name"),
                    "away": fixture.get("participant2Name"),
                    "startTime": fixture.get("startTime"),
                    "statusId": fixture.get("statusId"),
                    "hasOdds": fixture.get("hasOdds"),
                },
                "bookmakers_requested": list(BOOKMAKERS),
                "bookmakers_returned": sorted(bookmaker_odds.keys()),
                "bookmaker_summary": bookmaker_summary,
                "edge_relevant_market_types": sorted(EDGE_MARKET_TYPES),
                "billable_requests_used": calls_used,
                "raw_prices_saved": False,
            }

        Path("oddspapi_one_fixture_smoke_test.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps({
            "status": report["status"],
            "fixture": report.get("fixture"),
            "bookmakers_returned": report.get("bookmakers_returned", []),
            "bookmaker_summary": report.get("bookmaker_summary", {}),
            "billable_requests_used": calls_used,
            "report_file": "oddspapi_one_fixture_smoke_test.json",
        }, ensure_ascii=False, indent=2))
        return 0
    except RuntimeError as exc:
        print(json.dumps({
            "status": "error",
            "message": str(exc),
            "billable_requests_used": calls_used,
        }, ensure_ascii=False))
        return 3
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())

# Trigger the controlled one-fixture smoke test on the development branch.
