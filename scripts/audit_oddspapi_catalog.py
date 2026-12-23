"""Audit the OddsPapi v4 catalogue for EDGE without fetching odds.

Makes exactly four billable requests:
  /sports
  /markets
  /tournaments?sportId=10 (football)
  /tournaments?sportId=11 (basketball)

Never prints credentials, request URLs, response bodies, or exception details.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://api.oddspapi.io/v4"
SECRET_ENV = "ODDSPAPI_API_KEY"
TIMEOUT = 25


def get_json(session: requests.Session, endpoint: str, api_key: str, **params: Any) -> Any:
    query = {"apiKey": api_key, "language": "es", **params}
    try:
        response = session.get(f"{BASE_URL}/{endpoint}", params=query, timeout=TIMEOUT)
    except requests.RequestException:
        raise RuntimeError(f"Connection failed for /{endpoint}; details suppressed") from None
    if response.status_code != 200:
        raise RuntimeError(
            f"/{endpoint} returned HTTP {response.status_code}; response suppressed"
        )
    try:
        return response.json()
    except ValueError:
        raise RuntimeError(f"/{endpoint} returned invalid JSON") from None


def as_list(value: Any, endpoint: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise RuntimeError(f"Unexpected response shape from /{endpoint}")
    return value


def summarize(sports: list[dict], markets: list[dict], football: list[dict], basketball: list[dict]) -> dict:
    sports_by_id = {int(s["sportId"]): s for s in sports if "sportId" in s}
    market_summary = {}
    for sport_id, label in ((10, "football"), (11, "basketball")):
        selected = [m for m in markets if m.get("sportId") == sport_id]
        market_summary[label] = {
            "count": len(selected),
            "market_types": sorted({str(m.get("marketType", "")) for m in selected if m.get("marketType")}),
            "periods": sorted({str(m.get("period", "")) for m in selected if m.get("period")}),
            "markets": [
                {
                    "marketId": m.get("marketId"),
                    "marketName": m.get("marketName"),
                    "marketType": m.get("marketType"),
                    "period": m.get("period"),
                    "handicap": m.get("handicap"),
                    "playerProp": m.get("playerProp"),
                    "outcomes": m.get("outcomes", []),
                }
                for m in selected
            ],
        }
    return {
        "sports_count": len(sports),
        "sports": sorted(sports, key=lambda x: (str(x.get("sportName", "")), int(x.get("sportId", 0)))),
        "football_sport": sports_by_id.get(10),
        "basketball_sport": sports_by_id.get(11),
        "market_summary": market_summary,
        "football_tournament_count": len(football),
        "football_tournaments": sorted(
            football, key=lambda x: (-int(x.get("upcomingFixtures") or 0), str(x.get("categoryName", "")), str(x.get("tournamentName", "")))
        ),
        "basketball_tournament_count": len(basketball),
        "basketball_tournaments": sorted(
            basketball, key=lambda x: (-int(x.get("upcomingFixtures") or 0), str(x.get("categoryName", "")), str(x.get("tournamentName", "")))
        ),
        "billable_requests_made": 4,
        "odds_endpoints_called": False,
    }


def main() -> int:
    api_key = os.environ.get(SECRET_ENV, "").strip()
    if not api_key:
        print(json.dumps({"status": "error", "message": f"Missing {SECRET_ENV} secret"}))
        return 2

    session = requests.Session()
    results: dict[str, list[dict]] = {}
    calls = [
        ("sports", {}),
        ("markets", {}),
        ("tournaments", {"sportId": 10}),
        ("tournaments", {"sportId": 11}),
    ]
    try:
        for index, (endpoint, params) in enumerate(calls):
            # Respect the documented minimum interval; no retries because failed
            # billable calls can still consume quota.
            if index:
                time.sleep(0.6)
            data = get_json(session, endpoint, api_key, **params)
            key = f"{endpoint}_{params.get('sportId', 'all')}"
            results[key] = as_list(data, endpoint)
    except RuntimeError as exc:
        print(json.dumps({"status": "error", "message": str(exc), "completed_billable_calls": len(results)}))
        return 3
    finally:
        session.close()

    report = summarize(
        results["sports_all"],
        results["markets_all"],
        results["tournaments_10"],
        results["tournaments_11"],
    )
    output = {
        "provider": "OddsPapi v4",
        "language": "es",
        "catalogue": report,
    }
    Path("oddspapi_catalog_audit.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "status": "success",
        "sports_count": report["sports_count"],
        "football_market_count": report["market_summary"]["football"]["count"],
        "basketball_market_count": report["market_summary"]["basketball"]["count"],
        "football_tournament_count": report["football_tournament_count"],
        "basketball_tournament_count": report["basketball_tournament_count"],
        "billable_requests_made": 4,
        "odds_endpoints_called": False,
        "report_file": "oddspapi_catalog_audit.json",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Catalogue audit scope is intentionally limited to four billable metadata calls.
