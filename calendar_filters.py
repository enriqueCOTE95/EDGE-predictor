"""Time-aware filters for the EDGE match calendar."""
from __future__ import annotations

import pandas as pd

LIVE_STATUSES = {
    "IN_PLAY", "LIVE", "PAUSED", "1H", "2H", "HT", "ET", "P", "BT",
    "BREAK", "INT", "Q1", "Q2", "Q3", "Q4", "OT", "1ST", "2ND", "3RD", "4TH",
}
UPCOMING_STATUSES = {"SCHEDULED", "TIMED", "NS", "NOT_STARTED", "TBD"}
FINAL_STATUSES = {"FINISHED", "AWARDED", "FT", "AET", "PEN", "AOT", "AWD", "WO"}


def filter_calendar_matches(frame: pd.DataFrame, view: str, now_utc=None) -> pd.DataFrame:
    """Filter upcoming by actual kickoff time and live by provider-confirmed live status."""
    if frame.empty:
        return frame.copy()

    result = frame.copy()
    statuses = result["status"].fillna("").astype(str).str.strip().str.upper()
    kickoff = pd.to_datetime(result["kickoff_dt"], utc=True, errors="coerce")

    if now_utc is None:
        now = pd.Timestamp.now(tz="UTC")
    else:
        now = pd.Timestamp(now_utc)
        now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")

    if view == "En vivo":
        mask = statuses.isin(LIVE_STATUSES)
    elif view == "Próximos":
        mask = statuses.isin(UPCOMING_STATUSES) & kickoff.notna() & (kickoff >= now)
    elif view == "Resultados":
        mask = statuses.isin(FINAL_STATUSES)
    else:
        mask = pd.Series(True, index=result.index)

    result = result.loc[mask].copy()
    result["kickoff_dt"] = kickoff.loc[result.index]
    return result.sort_values("kickoff_dt", ascending=True, na_position="last")
