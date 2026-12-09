"""Estadísticas históricas previas al inicio de un partido (anti data leakage)."""
from __future__ import annotations
import io
import re
import unicodedata
import pandas as pd

HISTORY_COLUMNS = [
    "ID partido", "Fecha UTC", "Competición", "Código competición",
    "ID equipo local", "Local", "ID equipo visitante", "Visitante",
    "Estado", "Goles local", "Goles visitante",
]


def _norm(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def parse_history_csv(content):
    if not content:
        return pd.DataFrame(columns=HISTORY_COLUMNS)
    frame = pd.read_csv(io.StringIO(content), dtype=str, keep_default_na=False)
    missing = [column for column in HISTORY_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError("CSV histórico sin columnas requeridas: " + ", ".join(missing))
    frame["kickoff_dt"] = pd.to_datetime(frame["Fecha UTC"], utc=True, errors="coerce")
    frame["home_goals"] = pd.to_numeric(frame["Goles local"], errors="coerce")
    frame["away_goals"] = pd.to_numeric(frame["Goles visitante"], errors="coerce")
    return frame[
        frame["kickoff_dt"].notna()
        & frame["home_goals"].notna()
        & frame["away_goals"].notna()
        & (frame["Estado"].str.upper() == "FINISHED")
    ].copy()


def team_history(frame, team_id, team_name, cutoff, venue=None, limit=10):
    """Obtiene solo partidos finalizados estrictamente antes de cutoff."""
    if frame.empty:
        return frame.copy()
    cutoff = pd.to_datetime(cutoff, utc=True, errors="coerce")
    if pd.isna(cutoff):
        return frame.iloc[0:0].copy()
    team_id = str(team_id or "").strip()
    normalized_name = _norm(team_name)
    home_id = frame["ID equipo local"].astype(str)
    away_id = frame["ID equipo visitante"].astype(str)
    home_name = frame["Local"].map(_norm)
    away_name = frame["Visitante"].map(_norm)
    if team_id:
        is_home, is_away = home_id.eq(team_id), away_id.eq(team_id)
        if not (is_home | is_away).any():
            is_home, is_away = home_name.eq(normalized_name), away_name.eq(normalized_name)
    else:
        is_home, is_away = home_name.eq(normalized_name), away_name.eq(normalized_name)
    selected = frame[(is_home | is_away) & (frame["kickoff_dt"] < cutoff)].copy()
    if venue == "home":
        selected = selected[is_home.loc[selected.index]]
    elif venue == "away":
        selected = selected[is_away.loc[selected.index]]
    selected = selected.sort_values("kickoff_dt", ascending=False).head(limit).copy()
    selected["team_goals_for"] = [
        row["home_goals"] if is_home.loc[idx] else row["away_goals"]
        for idx, row in selected.iterrows()
    ]
    selected["team_goals_against"] = [
        row["away_goals"] if is_home.loc[idx] else row["home_goals"]
        for idx, row in selected.iterrows()
    ]
    selected["team_result"] = [
        "V" if gf > ga else "E" if gf == ga else "D"
        for gf, ga in zip(selected["team_goals_for"], selected["team_goals_against"])
    ]
    return selected


def summarize_team(matches):
    if matches.empty:
        return {"matches": 0, "gf": None, "ga": None, "form": "Sin muestra"}
    ordered = matches.sort_values("kickoff_dt")
    return {
        "matches": int(len(matches)),
        "gf": round(float(matches["team_goals_for"].mean()), 2),
        "ga": round(float(matches["team_goals_against"].mean()), 2),
        "form": " ".join(ordered["team_result"].tolist()),
        "last_match": matches["kickoff_dt"].max().isoformat(),
    }


def competition_goal_average(frame, competition, cutoff, code=None):
    cutoff = pd.to_datetime(cutoff, utc=True, errors="coerce")
    if frame.empty or pd.isna(cutoff):
        return None, 0
    eligible = frame[frame["kickoff_dt"] < cutoff].copy()
    if competition:
        same = eligible["Competición"].map(_norm).eq(_norm(competition))
        if code:
            same |= eligible["Código competición"].astype(str).eq(str(code))
        eligible = eligible[same]
    if eligible.empty:
        return None, 0
    avg = (eligible["home_goals"] + eligible["away_goals"]).sum() / (2 * len(eligible))
    return round(float(avg), 3), int(len(eligible))

def competition_goal_averages(frame, competition, cutoff, code=None):
    """Promedios separados de goles local y visitante, solo antes del kickoff."""
    cutoff = pd.to_datetime(cutoff, utc=True, errors="coerce")
    if frame.empty or pd.isna(cutoff):
        return None, None, 0
    eligible = frame[frame["kickoff_dt"] < cutoff].copy()
    if competition:
        same = eligible["Competición"].map(_norm).eq(_norm(competition))
        if code:
            same |= eligible["Código competición"].astype(str).eq(str(code))
        eligible = eligible[same]
    if eligible.empty:
        return None, None, 0
    return (
        round(float(eligible["home_goals"].mean()), 3),
        round(float(eligible["away_goals"].mean()), 3),
        int(len(eligible)),
    )

