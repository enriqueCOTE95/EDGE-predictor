"""Capture OddsPapi full-time football markets and EDGE probability vectors.

All market IDs/outcome IDs were checked against the OddsPapi v4 catalogue and
a one-fixture response. No fuzzy market matching is used.
"""
from __future__ import annotations

import json
import math
import statistics
from typing import Any

# Full-time markets only. Team 1 is participant 1 (home); team 2 is away.
MARKET_SPECS: dict[str, dict[str, Any]] = {
    "btts": {"market_id": "104", "outcomes": {"yes": "104", "no": "105"}, "kind": "btts"},
    "dnb": {"market_id": "10214", "outcomes": {"home": "10214", "away": "10215"}, "kind": "dnb"},
}
for line, market_id, over_id, under_id in (
    ("0.5", "106", "106", "107"),
    ("1.5", "108", "108", "109"),
    ("2.5", "1010", "1010", "1011"),
    ("3.5", "1012", "1012", "1013"),
    ("4.5", "1014", "1014", "1015"),
    ("5.5", "1016", "1016", "1017"),
    ("6.5", "1018", "1018", "1019"),
    ("7.5", "1020", "1020", "1021"),
):
    MARKET_SPECS[f"total_{line}"] = {
        "market_id": market_id, "outcomes": {"over": over_id, "under": under_id},
        "kind": "total", "line": line,
    }
for side, first_market_id, first_over_id in (
    ("home", 10224, 10224),
    ("away", 10240, 10240),
):
    for index, line in enumerate(("0.5", "1.5", "2.5", "3.5", "4.5", "5.5", "6.5", "7.5")):
        market_id = str(first_market_id + index * 2)
        over_id = str(first_over_id + index * 2)
        under_id = str(first_over_id + index * 2 + 1)
        MARKET_SPECS[f"{side}_goals_{line}"] = {
            "market_id": market_id, "outcomes": {"over": over_id, "under": under_id},
            "kind": "team_total", "side": side, "line": line,
        }


def _active_price(book: dict[str, Any], market: dict[str, Any],
                  player: dict[str, Any]) -> bool:
    return (
        book.get("bookmakerIsActive") is True
        and book.get("suspended") is False
        and market.get("marketActive") is True
        and player.get("active") is True
    )


def _edge_vector(edge_row: dict[str, Any], key: str,
                 spec: dict[str, Any]) -> dict[str, float] | None:
    kind = spec["kind"]
    try:
        if kind == "btts":
            yes = float(edge_row["btts_yes"])
            vector = {"yes": yes, "no": 1.0 - yes}
        elif kind == "dnb":
            home = float(edge_row["dnb_home_win_if_decisive"])
            away = float(edge_row["dnb_away_win_if_decisive"])
            vector = {"home": home, "away": away}
        elif kind == "total":
            markets = json.loads(edge_row["total_goals_markets_json"])
            line = markets[spec["line"]]
            vector = {"over": float(line["over"]), "under": float(line["under"])}
        elif kind == "team_total":
            markets = json.loads(edge_row["team_goals_markets_json"])
            line = markets[spec["side"]][spec["line"]]
            vector = {"over": float(line["over"]), "under": float(line["under"])}
        else:
            return None
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None
    if any(not math.isfinite(value) or value < 0 or value > 1 for value in vector.values()):
        return None
    if not math.isclose(sum(vector.values()), 1.0, rel_tol=0.0, abs_tol=1e-5):
        return None
    return vector


def capture_market_prices(payload: dict[str, Any],
                          bookmakers: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    if payload.get("statusId") != 0 or payload.get("hasOdds") is not True:
        return {
            key: {"status": "fixture_not_upcoming_with_odds", "bookmaker_count": 0,
                  "market_probabilities": None, "bookmakers": []}
            for key in MARKET_SPECS
        }
    bookmaker_map = payload.get("bookmakerOdds")
    if not isinstance(bookmaker_map, dict):
        return {
            key: {"status": "bookmaker_odds_missing", "bookmaker_count": 0,
                  "market_probabilities": None, "bookmakers": []}
            for key in MARKET_SPECS
        }

    output: dict[str, dict[str, Any]] = {}
    for key, spec in MARKET_SPECS.items():
        books = []
        seen_vectors = set()
        for slug in bookmakers:
            book = bookmaker_map.get(slug)
            if not isinstance(book, dict):
                continue
            markets = book.get("markets")
            market = markets.get(spec["market_id"]) if isinstance(markets, dict) else None
            if not isinstance(market, dict) or market.get("marketActive") is not True:
                continue
            prices = {}
            timestamps = {}
            valid = True
            outcomes = market.get("outcomes")
            if not isinstance(outcomes, dict):
                continue
            for label, outcome_id in spec["outcomes"].items():
                outcome = outcomes.get(outcome_id)
                players = outcome.get("players") if isinstance(outcome, dict) else None
                player = players.get("0") if isinstance(players, dict) else None
                if not isinstance(player, dict) or not _active_price(book, market, player):
                    valid = False
                    break
                price = player.get("price")
                if isinstance(price, bool) or not isinstance(price, (int, float)):
                    valid = False
                    break
                price = float(price)
                if not math.isfinite(price) or price <= 1.0:
                    valid = False
                    break
                prices[label] = price
                timestamps[label] = {
                    "changed_at_utc": player.get("changedAt"),
                    "bookmaker_changed_at_utc": player.get("bookmakerChangedAt"),
                }
            if not valid or set(prices) != set(spec["outcomes"]):
                continue
            implied = {label: 1.0 / price for label, price in prices.items()}
            overround = sum(implied.values())
            if overround <= 0:
                continue
            probabilities = {label: value / overround for label, value in implied.items()}
            vector_key = tuple(round(probabilities[label], 8) for label in spec["outcomes"])
            if vector_key in seen_vectors:
                continue
            seen_vectors.add(vector_key)
            books.append({
                "bookmaker": slug,
                "prices": prices,
                "no_vig_probabilities": probabilities,
                "price_timestamps": timestamps,
            })
        if len(books) < 2:
            output[key] = {
                "status": "insufficient_independent_bookmakers",
                "bookmaker_count": len(books),
                "market_probabilities": None,
                "bookmakers": books,
            }
            continue
        median = {
            label: statistics.median(book["no_vig_probabilities"][label] for book in books)
            for label in spec["outcomes"]
        }
        total = sum(median.values())
        consensus = {label: value / total for label, value in median.items()}
        output[key] = {
            "status": "ok",
            "market_id": spec["market_id"],
            "line": spec.get("line"),
            "bookmaker_count": len(books),
            "market_probabilities": consensus,
            "bookmakers": books,
        }
    return output


def build_market_records(edge_row: dict[str, Any], payload: dict[str, Any],
                         bookmakers: tuple[str, ...]) -> list[dict[str, Any]]:
    prices = capture_market_prices(payload, bookmakers)
    records = []
    for key, spec in MARKET_SPECS.items():
        edge = _edge_vector(edge_row, key, spec)
        market = prices[key]
        status = market["status"] if edge is not None else "edge_market_unavailable"
        records.append({
            "market_key": key,
            "market_id": spec["market_id"],
            "kind": spec["kind"],
            "line": spec.get("line"),
            "side": spec.get("side"),
            "status": status,
            "edge_probabilities": edge,
            "market_probabilities": market["market_probabilities"],
            "bookmaker_count": market["bookmaker_count"],
            "bookmakers": market["bookmakers"],
        })
    return records
