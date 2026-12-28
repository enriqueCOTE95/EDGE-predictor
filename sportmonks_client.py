"""Cliente aislado para Sportmonks Football API v3.

No modifica el motor de predicción ni los CSV históricos de EDGE.
"""
from __future__ import annotations

import os
from typing import Any

import requests

API_ROOT = "https://api.sportmonks.com/v3"
BASE_URL = f"{API_ROOT}/football"
DEFAULT_INCLUDES = (
    "participants;"
    "league;"
    "season;"
    "lineups.player;"
    "lineups.type;"
    "formations;"
    "sidelined.player;"
    "sidelined.type"
)


class SportmonksAPIError(RuntimeError):
    """Error controlado de autenticación, transporte o respuesta de Sportmonks."""


def get_api_token(environ=None) -> str:
    env = os.environ if environ is None else environ
    token = env.get("SPORTMONKS_API_TOKEN")
    if not isinstance(token, str) or not token.strip():
        raise SportmonksAPIError(
            "Falta el secreto SPORTMONKS_API_TOKEN en el entorno de ejecución."
        )
    return token.strip()


def _request(path: str, params: dict[str, Any] | None = None, *,
             token: str | None = None, session=None,
             base_url: str = BASE_URL) -> dict[str, Any]:
    if not path or path.startswith("/") or ".." in path:
        raise ValueError("La ruta de Sportmonks no es válida.")
    api_token = token or get_api_token()
    client = session or requests
    try:
        response = client.get(
            f"{base_url}/{path}",
            headers={"Authorization": api_token, "Accept": "application/json"},
            params=params or {},
            timeout=30,
        )
    except requests.RequestException as exc:
        raise SportmonksAPIError(
            f"No se pudo conectar con Sportmonks ({type(exc).__name__})."
        ) from exc

    if response.status_code in (401, 403):
        raise SportmonksAPIError(
            f"Sportmonks rechazó la autenticación o el acceso (HTTP {response.status_code})."
        )
    if response.status_code == 429:
        raise SportmonksAPIError("Sportmonks indicó límite de consultas (HTTP 429).")
    if response.status_code >= 400:
        raise SportmonksAPIError(
            f"Sportmonks devolvió un error HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise SportmonksAPIError("Sportmonks devolvió una respuesta que no es JSON.") from exc
    if not isinstance(payload, dict):
        raise SportmonksAPIError("La respuesta de Sportmonks no es un objeto JSON.")
    errors = payload.get("errors")
    if errors:
        # No incluir el request URL ni parámetros que pudieran revelar credenciales.
        raise SportmonksAPIError(f"Sportmonks reportó errores de API: {errors}")
    return payload



def get_my_leagues(*, token: str | None = None, session=None) -> list[dict[str, Any]]:
    """Devuelve las ligas incluidas en la suscripción Sportmonks."""
    payload = _request("my/leagues", token=token, session=session, base_url=API_ROOT)
    data = payload.get("data")
    if not isinstance(data, list):
        raise SportmonksAPIError(
            "Sportmonks no devolvió una lista válida de ligas de la suscripción."
        )
    if any(not isinstance(item, dict) for item in data):
        raise SportmonksAPIError("Sportmonks devolvió una liga con formato inválido.")
    return data


def summarize_leagues(leagues: list[dict[str, Any]]) -> dict[str, Any]:
    """Resume la cobertura contratada sin asumir que todos los partidos tienen datos."""
    normalized = []
    for league in leagues:
        country = league.get("country") or {}
        normalized.append({
            "id": league.get("id"),
            "name": league.get("name"),
            "country": country.get("name") if isinstance(country, dict) else None,
            "country_id": league.get("country_id"),
            "active": league.get("active"),
            "type": league.get("type"),
            "sub_type": league.get("sub_type"),
            "last_played_at": league.get("last_played_at"),
        })
    return {
        "total_leagues": len(normalized),
        "active_leagues": sum(item["active"] is True for item in normalized),
        "leagues": normalized,
    }



def get_all_seasons(*, token: str | None = None, session=None) -> list[dict[str, Any]]:
    """Devuelve temporadas históricas y actuales disponibles en la suscripción."""
    page = 1
    seasons: list[dict[str, Any]] = []
    while True:
        payload = _request(
            "seasons",
            {"include": "league", "per_page": 50, "page": page},
            token=token,
            session=session,
        )
        data = payload.get("data")
        if not isinstance(data, list):
            raise SportmonksAPIError(
                "Sportmonks no devolvió una lista válida de temporadas."
            )
        if any(not isinstance(item, dict) for item in data):
            raise SportmonksAPIError("Sportmonks devolvió una temporada con formato inválido.")
        seasons.extend(data)
        pagination = (payload.get("pagination") or
                      (payload.get("meta") or {}).get("pagination") or {})
        if not pagination.get("has_more"):
            break
        page += 1
        if page > 100:
            raise SportmonksAPIError("La paginación de temporadas excedió el límite de seguridad.")
    return seasons


def summarize_seasons(seasons: list[dict[str, Any]]) -> dict[str, Any]:
    """Agrupa temporadas por liga para medir profundidad histórica disponible."""
    by_league: dict[str, dict[str, Any]] = {}
    for season in seasons:
        league = season.get("league") or {}
        league_id = season.get("league_id") or league.get("id")
        league_name = league.get("name") or f"Liga {league_id or 'sin identificar'}"
        key = str(league_id or league_name)
        item = by_league.setdefault(key, {
            "league_id": league_id,
            "league": league_name,
            "seasons": 0,
            "current_seasons": 0,
            "finished_seasons": 0,
            "years": [],
        })
        item["seasons"] += 1
        if season.get("is_current") is True:
            item["current_seasons"] += 1
        if season.get("finished") is True:
            item["finished_seasons"] += 1
        name = season.get("name")
        if name:
            item["years"].append(str(name))

    rows = sorted(by_league.values(), key=lambda item: (item["league"].lower(), str(item["league_id"])))
    for item in rows:
        item["years"] = sorted(set(item["years"]))
        item["oldest_season"] = item["years"][0] if item["years"] else None
        item["newest_season"] = item["years"][-1] if item["years"] else None
        del item["years"]
    return {
        "total_seasons": len(seasons),
        "leagues_with_seasons": len(rows),
        "by_league": rows,
    }


def get_fixtures_by_date(match_date: str, *, token: str | None = None,
                         include: str = DEFAULT_INCLUDES,
                         session=None) -> list[dict[str, Any]]:
    """Obtiene fixtures del día con alineaciones, suplentes y bajas disponibles."""
    from datetime import date
    try:
        date.fromisoformat(match_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("La fecha debe tener formato YYYY-MM-DD.") from exc

    page = 1
    fixtures: list[dict[str, Any]] = []
    while True:
        payload = _request(
            f"fixtures/date/{match_date}",
            {"include": include, "per_page": 50, "page": page},
            token=token,
            session=session,
        )
        data = payload.get("data")
        if not isinstance(data, list):
            raise SportmonksAPIError(
                "Sportmonks no devolvió una lista válida en el campo data."
            )
        if any(not isinstance(item, dict) for item in data):
            raise SportmonksAPIError("Sportmonks devolvió un fixture con formato inválido.")
        fixtures.extend(data)
        pagination = (payload.get("pagination") or
                      (payload.get("meta") or {}).get("pagination") or {})
        if not pagination.get("has_more"):
            break
        page += 1
        if page > 20:
            raise SportmonksAPIError("La paginación excedió el límite de seguridad.")
    return fixtures


def summarize_fixtures(fixtures: list[dict[str, Any]]) -> dict[str, Any]:
    """Resume disponibilidad sin guardar ni imprimir datos personales del token."""
    by_league: dict[str, int] = {}
    fixtures_with_lineups = 0
    starters = 0
    substitutes = 0
    fixtures_with_sidelined = 0
    sidelined_records = 0

    for fixture in fixtures:
        league = fixture.get("league") or {}
        league_name = league.get("name") or str(fixture.get("league_id") or "Sin identificar")
        by_league[league_name] = by_league.get(league_name, 0) + 1

        lineups = fixture.get("lineups")
        if isinstance(lineups, list) and lineups:
            fixtures_with_lineups += 1
            for player in lineups:
                if not isinstance(player, dict):
                    continue
                if player.get("type_id") == 11:
                    starters += 1
                elif player.get("type_id") == 12:
                    substitutes += 1

        sidelined = fixture.get("sidelined")
        if isinstance(sidelined, list) and sidelined:
            fixtures_with_sidelined += 1
            sidelined_records += len(sidelined)

    sample = fixtures[0] if fixtures else {}
    participants = sample.get("participants") or []
    lineups = sample.get("lineups") or []
    sidelined = sample.get("sidelined") or []
    sample_schema = {
        "fixture_fields": sorted(sample.keys()),
        "participant_fields": sorted(participants[0].keys()) if participants and isinstance(participants[0], dict) else [],
        "lineup_fields": sorted(lineups[0].keys()) if lineups and isinstance(lineups[0], dict) else [],
        "sidelined_fields": sorted(sidelined[0].keys()) if sidelined and isinstance(sidelined[0], dict) else [],
    }

    return {
        "fixtures": len(fixtures),
        "competitions": by_league,
        "sample_schema": sample_schema,
        "fixtures_with_lineups": fixtures_with_lineups,
        "starting_players": starters,
        "substitutes": substitutes,
        "fixtures_with_sidelined": fixtures_with_sidelined,
        "sidelined_records": sidelined_records,
    }
