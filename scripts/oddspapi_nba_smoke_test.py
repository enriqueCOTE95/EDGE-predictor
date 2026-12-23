"""One-fixture NBA pre-match odds smoke test for EDGE basketball."""
from __future__ import annotations
import json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import requests

BASE_URL = "https://api.oddspapi.io/v4"
SECRET_ENV = "ODDSPAPI_API_KEY"
TOURNAMENT_ID = 132  # NBA, verified in OddsPapi catalogue
BOOKMAKERS = ("bet365", "betano.mx", "winpot.mx")
TIMEOUT = 25

def get_json(session: requests.Session, endpoint: str, key: str, **params: Any) -> Any:
    try:
        r = session.get(f"{BASE_URL}/{endpoint}", params={"apiKey": key, "language": "es", **params}, timeout=TIMEOUT)
    except requests.RequestException:
        raise RuntimeError(f"Connection failed on /{endpoint}; details suppressed") from None
    if r.status_code != 200:
        raise RuntimeError(f"/{endpoint} returned HTTP {r.status_code}; body suppressed")
    try:
        return r.json()
    except ValueError:
        raise RuntimeError(f"/{endpoint} returned invalid JSON") from None

def main() -> int:
    key = os.environ.get(SECRET_ENV, "").strip()
    if not key:
        print(json.dumps({"status":"error","message":f"Missing {SECRET_ENV} secret"}))
        return 2
    session = requests.Session()
    calls = 0
    try:
        payload = get_json(session, "fixtures", key, tournamentId=TOURNAMENT_ID,
                           statusId=0, hasOdds="true", bookmakers=",".join(BOOKMAKERS))
        calls += 1
        if not isinstance(payload, list):
            raise RuntimeError("Unexpected /fixtures response shape")
        fixtures = [x for x in payload if isinstance(x, dict) and x.get("hasOdds") is True
                    and x.get("statusId") == 0 and x.get("fixtureId")]
        fixtures.sort(key=lambda x: str(x.get("startTime") or ""))
        if not fixtures:
            report = {"status":"no_matching_fixture","sport":"basketball","tournament":"NBA",
                      "tournamentId":TOURNAMENT_ID,"bookmakers_requested":list(BOOKMAKERS),
                      "billable_requests_used":calls,"odds_endpoint_called":False}
        else:
            fixture = fixtures[0]
            time.sleep(0.3)
            odds = get_json(session, "odds", key, fixtureId=fixture["fixtureId"],
                            bookmakers=",".join(BOOKMAKERS), verbosity=3)
            calls += 1
            if not isinstance(odds, dict):
                raise RuntimeError("Unexpected /odds response shape")
            books = odds.get("bookmakerOdds") or {}
            if not isinstance(books, dict):
                books = {}
            summary = {}
            for slug, book in books.items():
                if not isinstance(book, dict):
                    continue
                markets = book.get("markets") or {}
                active_market_count = 0
                prices = []
                if isinstance(markets, dict):
                    for market_id, market in markets.items():
                        if not isinstance(market, dict):
                            continue
                        if market.get("marketActive") is True:
                            active_market_count += 1
                        outcomes = market.get("outcomes") or {}
                        if not isinstance(outcomes, dict):
                            continue
                        for outcome_id, outcome in outcomes.items():
                            players = outcome.get("players") or {} if isinstance(outcome, dict) else {}
                            if not isinstance(players, dict):
                                continue
                            for player_id, p in players.items():
                                if isinstance(p, dict) and p.get("active") is True and isinstance(p.get("price"), (int,float)) and p["price"] > 1:
                                    prices.append({"market_id":str(market_id),"outcome_id":str(outcome_id),
                                                   "player_id":str(player_id),"price":p["price"],
                                                   "main_line":p.get("mainLine"),"changed_at":p.get("changedAt")})
                summary[slug] = {"bookmaker_is_active":book.get("bookmakerIsActive"),
                                 "suspended":book.get("suspended"),
                                 "active_market_count":active_market_count,
                                 "active_price_count":len(prices),"active_price_samples":prices}
            report = {"status":"success","provider":"OddsPapi v4",
                      "captured_at_utc":datetime.now(timezone.utc).isoformat(),
                      "tournament":{"name":fixture.get("tournamentName"),"tournamentId":fixture.get("tournamentId"),
                                    "category":fixture.get("categoryName")},
                      "fixture":{"fixtureId":fixture.get("fixtureId"),"sportId":fixture.get("sportId"),
                                 "home":fixture.get("participant1Name"),"away":fixture.get("participant2Name"),
                                 "startTime":fixture.get("startTime"),"statusId":fixture.get("statusId"),
                                 "hasOdds":fixture.get("hasOdds")},
                      "bookmakers_requested":list(BOOKMAKERS),"bookmakers_returned":sorted(books.keys()),
                      "bookmaker_summary":summary,"billable_requests_used":calls}
        Path("oddspapi_nba_smoke_test.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"status":report["status"],"fixture":report.get("fixture"),
                          "bookmakers_returned":report.get("bookmakers_returned",[]),
                          "bookmaker_summary":{k:{kk:v for kk,v in x.items() if kk!="active_price_samples"}
                                               for k,x in report.get("bookmaker_summary",{}).items()},
                          "billable_requests_used":calls,"report_file":"oddspapi_nba_smoke_test.json"},
                         ensure_ascii=False,indent=2))
        return 0
    except RuntimeError as exc:
        print(json.dumps({"status":"error","message":str(exc),"billable_requests_used":calls}))
        return 3
    finally:
        session.close()

if __name__ == "__main__":
    sys.exit(main())

# Trigger the limited NBA prematch coverage test on the development branch.
