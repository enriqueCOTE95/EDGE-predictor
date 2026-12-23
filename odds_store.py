"""Independent normalization layer for OddsPapi v4 prematch snapshots.

This module deliberately does not read prediction ledgers, alter model outputs,
call the provider, or persist data. It creates auditable rows for a separate
odds store. Unknown market periods/lines remain unknown (never guessed).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _utc_iso(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field} must be ISO-8601") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def _optional_utc(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return _utc_iso(value, "provider timestamp")
    except ValueError:
        return None


def _positive_price(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if price > 1.0 else None


def normalize_odds_payload(
    payload: dict[str, Any],
    captured_at_utc: str,
    provider: str = "oddspapi_v4",
) -> list[dict[str, Any]]:
    """Flatten one GET /v4/odds response into one row per bookmaker selection.

    The output retains inactive/suspended flags for audit. Consumers must filter
    them before computing market probabilities. Market period and handicap line
    are intentionally null unless the provider exposes a trustworthy value.
    """
    if not isinstance(payload, dict):
        raise ValueError("Odds payload must be an object")
    fixture_id = payload.get("fixtureId")
    if not isinstance(fixture_id, str) or not fixture_id:
        raise ValueError("Odds payload is missing fixtureId")
    captured = _utc_iso(captured_at_utc, "captured_at_utc")
    start_time = _optional_utc(payload.get("startTime"))
    bookmaker_odds = payload.get("bookmakerOdds")
    if not isinstance(bookmaker_odds, dict):
        return []

    fixture = {
        "provider": provider,
        "fixture_id": fixture_id,
        "sport_id": payload.get("sportId"),
        "tournament_id": payload.get("tournamentId"),
        "season_id": payload.get("seasonId"),
        "participant1_id": payload.get("participant1Id"),
        "participant2_id": payload.get("participant2Id"),
        "home_name": payload.get("participant1Name"),
        "away_name": payload.get("participant2Name"),
        "start_time_utc": start_time,
        "captured_at_utc": captured,
    }
    rows: list[dict[str, Any]] = []
    for bookmaker_slug, bookmaker in bookmaker_odds.items():
        if not isinstance(bookmaker, dict):
            continue
        bookmaker_active = bookmaker.get("bookmakerIsActive")
        suspended = bookmaker.get("suspended")
        markets = bookmaker.get("markets")
        if not isinstance(markets, dict):
            continue
        for market_id, market in markets.items():
            if not isinstance(market, dict):
                continue
            market_active = market.get("marketActive")
            outcomes = market.get("outcomes")
            if not isinstance(outcomes, dict):
                continue
            for outcome_id, outcome in outcomes.items():
                if not isinstance(outcome, dict):
                    continue
                players = outcome.get("players")
                if not isinstance(players, dict):
                    continue
                for player_id, player in players.items():
                    if not isinstance(player, dict):
                        continue
                    price = _positive_price(player.get("price"))
                    if price is None:
                        continue
                    exchange_meta = player.get("exchangeMeta")
                    exchange_line = (
                        exchange_meta.get("bookmakerHandicap")
                        if isinstance(exchange_meta, dict) else None
                    )
                    rows.append({
                        **fixture,
                        "bookmaker_slug": str(bookmaker_slug),
                        "bookmaker_fixture_id": bookmaker.get("bookmakerFixtureId"),
                        "bookmaker_market_id": market.get("bookmakerMarketId"),
                        "market_id": str(market_id),
                        "market_active": market_active,
                        "bookmaker_active": bookmaker_active,
                        "bookmaker_suspended": suspended,
                        "outcome_id": str(outcome_id),
                        "player_id": str(player_id),
                        "player_name": player.get("playerName"),
                        "bookmaker_outcome_id": player.get("bookmakerOutcomeId"),
                        "decimal_price": price,
                        "active": player.get("active"),
                        "main_line": player.get("mainLine"),
                        "changed_at_utc": _optional_utc(player.get("changedAt")),
                        "bookmaker_changed_at_utc": _optional_utc(
                            player.get("bookmakerChangedAt")
                        ),
                        "period": None,
                        "line_value": exchange_line,
                        "line_source": "exchangeMeta.bookmakerHandicap"
                            if exchange_line is not None else "not_exposed_by_odds_payload",
                        "limit": player.get("limit"),
                    })
    return rows


def is_eligible_current_price(row: dict[str, Any], require_main_line: bool = False) -> bool:
    """Eligibility gate; set require_main_line=True only for line-based markets."""
    return (
        row.get("active") is True
        and row.get("market_active") is True
        and row.get("bookmaker_active") is True
        and row.get("bookmaker_suspended") is False
        and (not require_main_line or row.get("main_line") is True)
        and _positive_price(row.get("decimal_price")) is not None
    )


def market_match_key(row: dict[str, Any]) -> tuple[Any, ...]:
    """Exact key; unknown period/line remain explicit and cannot match a known one."""
    return (
        row.get("sport_id"),
        row.get("fixture_id"),
        row.get("market_id"),
        row.get("period"),
        row.get("line_value"),
        row.get("outcome_id"),
        row.get("player_id"),
    )


def normalize_historical_odds_payload(
    payload: dict[str, Any],
    provider: str = "oddspapi_v4",
) -> list[dict[str, Any]]:
    """Flatten GET /v4/historical-odds player arrays into immutable price events."""
    if not isinstance(payload, dict):
        raise ValueError("Historical odds payload must be an object")
    fixture_id = payload.get("fixtureId")
    if not isinstance(fixture_id, str) or not fixture_id:
        raise ValueError("Historical odds payload is missing fixtureId")
    bookmakers = payload.get("bookmakers")
    if not isinstance(bookmakers, dict):
        raise ValueError("Historical odds payload is missing bookmakers")
    rows: list[dict[str, Any]] = []
    for bookmaker_slug, bookmaker in bookmakers.items():
        if not isinstance(bookmaker, dict):
            continue
        markets = bookmaker.get("markets")
        if not isinstance(markets, dict):
            continue
        for market_id, market in markets.items():
            if not isinstance(market, dict):
                continue
            outcomes = market.get("outcomes")
            if not isinstance(outcomes, dict):
                continue
            for outcome_id, outcome in outcomes.items():
                if not isinstance(outcome, dict):
                    continue
                players = outcome.get("players")
                if not isinstance(players, dict):
                    continue
                for player_id, history in players.items():
                    if not isinstance(history, list):
                        continue
                    for item in history:
                        if not isinstance(item, dict):
                            continue
                        price = _positive_price(item.get("price"))
                        created = _optional_utc(item.get("createdAt"))
                        if price is None or created is None:
                            continue
                        rows.append({
                            "provider": provider,
                            "fixture_id": fixture_id,
                            "bookmaker_slug": str(bookmaker_slug),
                            "market_id": str(market_id),
                            "outcome_id": str(outcome_id),
                            "player_id": str(player_id),
                            "history_entry_id": item.get("id"),
                            "created_at_utc": created,
                            "decimal_price": price,
                            "active": item.get("active"),
                            "limit": item.get("limit"),
                            "exchange_meta": item.get("exchangeMeta"),
                        })
    rows.sort(key=lambda row: (
        row["bookmaker_slug"], row["market_id"], row["outcome_id"],
        row["player_id"], row["created_at_utc"]
    ))
    return rows


def select_historical_observation_at_or_before(
    entries: list[dict[str, Any]],
    cutoff_utc: str,
    max_age_seconds: float | None = None,
) -> dict[str, Any] | None:
    """Select latest recorded price at/before cutoff; never use a future event."""
    cutoff = datetime.fromisoformat(_utc_iso(cutoff_utc, "cutoff_utc"))
    eligible: list[tuple[datetime, dict[str, Any]]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        timestamp = _optional_utc(entry.get("created_at_utc"))
        price = _positive_price(entry.get("decimal_price"))
        if timestamp is None or price is None:
            continue
        observed = datetime.fromisoformat(timestamp)
        if observed <= cutoff:
            eligible.append((observed, entry))
    if not eligible:
        return None
    observed, entry = max(eligible, key=lambda item: item[0])
    age = (cutoff - observed).total_seconds()
    result = dict(entry)
    result["snapshot_cutoff_utc"] = cutoff.isoformat()
    result["snapshot_age_seconds"] = age
    result["snapshot_within_max_age"] = (
        True if max_age_seconds is None else age <= max_age_seconds
    )
    return result
