"""Consulta conservadora de cobertura de alineaciones y lesiones en API-Football."""
from __future__ import annotations

# IDs oficiales de API-Football para las competiciones del histórico EDGE.
# El código de football-data.org se conserva como clave de unión del inventario.
COMPETITIONS = {
    "ELC": {"name": "Championship", "api_league_id": 40},
    "BSA": {"name": "Campeonato Brasileiro Série A", "api_league_id": 71},
    "PD": {"name": "Primera Division (La Liga)", "api_league_id": 140},
    "PL": {"name": "Premier League", "api_league_id": 39},
    "SA": {"name": "Serie A", "api_league_id": 135},
    "DED": {"name": "Eredivisie", "api_league_id": 88},
    "FL1": {"name": "Ligue 1", "api_league_id": 61},
    "PPL": {"name": "Primeira Liga", "api_league_id": 94},
    "BL1": {"name": "Bundesliga", "api_league_id": 78},
    "CL": {"name": "UEFA Champions League", "api_league_id": 2},
    "CLI": {"name": "Copa Libertadores", "api_league_id": 13},
    "WC": {"name": "FIFA World Cup", "api_league_id": 1},
    "EC": {"name": "European Championship", "api_league_id": 4},
}


def extract_season_coverage(response: dict, competition_code: str) -> list[dict]:
    """Normaliza cobertura por temporada sin asumir que true garantiza cada fixture."""
    entries = response.get("response") or []
    if not entries:
        return []
    league = entries[0].get("league") or {}
    seasons = entries[0].get("seasons") or []
    rows = []
    for season in seasons:
        coverage = season.get("coverage") or {}
        fixtures = coverage.get("fixtures") or {}
        rows.append({
            "competition_code": competition_code,
            "competition": league.get("name") or COMPETITIONS[competition_code]["name"],
            "api_league_id": league.get("id") or COMPETITIONS[competition_code]["api_league_id"],
            "season": season.get("year"),
            "start": season.get("start"),
            "end": season.get("end"),
            "current": bool(season.get("current")),
            "lineups": bool(fixtures.get("lineups")),
            "events": bool(fixtures.get("events")),
            "statistics_fixtures": bool(fixtures.get("statistics_fixtures")),
            "statistics_players": bool(fixtures.get("statistics_players")),
            "injuries": bool(coverage.get("injuries")),
            "players": bool(coverage.get("players")),
        })
    return rows


def fetch_competition_coverage() -> list[dict]:
    """Hace una solicitud /leagues por competición: máximo 13 solicitudes."""
    from api_client import _request

    rows = []
    for code, config in COMPETITIONS.items():
        payload = _request("football", "leagues", {"id": config["api_league_id"]})
        rows.extend(extract_season_coverage(payload, code))
    return rows
