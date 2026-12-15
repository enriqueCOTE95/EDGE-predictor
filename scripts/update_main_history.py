#!/usr/bin/env python3
"""Incremental, validated results synchronization for EDGE main historical data.

This script updates ONLY data/football_history.csv and a separate sync-status
file. It does not touch the model, UI, prediction records, or progress marker
used by the original historical collector.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests

OWNER = "enriqueCOTE95"
REPO = "EDGE-predictor"
BRANCH = "main"
HISTORY_PATH = "data/football_history.csv"
STATUS_PATH = "data/football_sync_status.json"
API_BASE = "https://api.football-data.org/v4"
GITHUB_API = f"https://api.github.com/repos/{OWNER}/{REPO}/contents"
TIMEOUT = 45
MAX_DAYS_PER_REQUEST = 10
LOOKBACK_DAYS = int(os.getenv("SYNC_LOOKBACK_DAYS", "3"))

FIELDS = [
    "ID partido", "Fecha UTC", "Competición", "Código competición",
    "País/Área", "ID equipo local", "Local", "ID equipo visitante",
    "Visitante", "Estado", "Goles local", "Goles visitante",
    "Descanso local", "Descanso visitante", "Jornada", "Fase",
    "Temporada inicio", "Temporada fin", "Última actualización",
]


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Falta la variable/secreto {name}.")
    return value


def github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def github_get(path: str, token: str) -> tuple[str, str]:
    response = requests.get(
        f"{GITHUB_API}/{path}",
        headers=github_headers(token),
        params={"ref": BRANCH},
        timeout=TIMEOUT,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"No se pudo leer {path} desde {BRANCH}: "
            f"HTTP {response.status_code} {response.text[:400]}"
        )
    payload = response.json()
    content = payload.get("content") or ""
    if not content.strip() or payload.get("encoding") == "none":
        raw_headers = github_headers(token).copy()
        raw_headers["Accept"] = "application/vnd.github.raw+json"
        raw_response = requests.get(
            f"{GITHUB_API}/{path}",
            headers=raw_headers,
            params={"ref": BRANCH},
            timeout=TIMEOUT,
        )
        if raw_response.status_code != 200:
            raise RuntimeError(
                f"No se pudo descargar {path} en formato raw: "
                f"HTTP {raw_response.status_code} {raw_response.text[:300]}"
            )
        return raw_response.content.decode("utf-8-sig"), payload["sha"]
    raw = base64.b64decode(content)
    return raw.decode("utf-8-sig"), payload["sha"]


def github_put(path: str, content: str, sha: str | None, message: str, token: str) -> None:
    payload: dict[str, Any] = {
        "message": message,
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "branch": BRANCH,
    }
    if sha:
        payload["sha"] = sha
    response = requests.put(
        f"{GITHUB_API}/{path}",
        headers=github_headers(token),
        json=payload,
        timeout=TIMEOUT,
    )
    if response.status_code not in (200, 201):
        raise RuntimeError(
            f"No se pudo guardar {path}: HTTP {response.status_code} "
            f"{response.text[:500]}"
        )


def football_data_get(start: date, end: date, api_token: str) -> list[dict[str, Any]]:
    response = requests.get(
        f"{API_BASE}/matches",
        headers={"X-Auth-Token": api_token},
        params={"dateFrom": start.isoformat(), "dateTo": end.isoformat()},
        timeout=TIMEOUT,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"Football-data.org rechazó {start} a {end}: "
            f"HTTP {response.status_code} {response.text[:500]}"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError(f"Respuesta no JSON para {start} a {end}.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise RuntimeError(f"Respuesta incompleta o inválida para {start} a {end}.")
    matches = payload["matches"]
    result_set = payload.get("resultSet")
    if isinstance(result_set, dict) and "count" in result_set:
        if int(result_set["count"]) != len(matches):
            raise RuntimeError(
                f"Conteo inconsistente en {start} a {end}: "
                f"API={result_set['count']}, recibidos={len(matches)}."
            )
    for index, match in enumerate(matches):
        if not isinstance(match, dict) or match.get("id") is None:
            raise RuntimeError(
                f"Partido inválido o sin ID en bloque {start} a {end}, índice {index}."
            )
    return matches


def format_match(match: dict[str, Any]) -> dict[str, str]:
    competition = match.get("competition") or {}
    area = match.get("area") or competition.get("area") or {}
    season = match.get("season") or {}
    home = match.get("homeTeam") or {}
    away = match.get("awayTeam") or {}
    score = match.get("score") or {}
    full = score.get("fullTime") or {}
    half = score.get("halfTime") or {}

    values = {
        "ID partido": match.get("id"),
        "Fecha UTC": match.get("utcDate"),
        "Competición": competition.get("name"),
        "Código competición": competition.get("code"),
        "País/Área": area.get("name"),
        "ID equipo local": home.get("id"),
        "Local": home.get("name"),
        "ID equipo visitante": away.get("id"),
        "Visitante": away.get("name"),
        "Estado": match.get("status"),
        "Goles local": full.get("home"),
        "Goles visitante": full.get("away"),
        "Descanso local": half.get("home"),
        "Descanso visitante": half.get("away"),
        "Jornada": match.get("matchday"),
        "Fase": match.get("stage"),
        "Temporada inicio": season.get("startDate"),
        "Temporada fin": season.get("endDate"),
        "Última actualización": match.get("lastUpdated"),
    }
    return {key: "" if value is None else str(value) for key, value in values.items()}


def parse_dt(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def merge_match(existing: dict[str, str], incoming: dict[str, str]) -> tuple[dict[str, str], bool]:
    """Use newer source records; never erase known values with null/empty fields."""
    old_time = parse_dt(existing.get("Última actualización", ""))
    new_time = parse_dt(incoming.get("Última actualización", ""))
    source_is_newer = new_time is not None and (old_time is None or new_time >= old_time)
    merged = existing.copy()
    changed = False

    for field in FIELDS:
        new_value = incoming.get(field, "")
        if not new_value:
            continue
        old_value = merged.get(field, "")
        # Core identity fields are immutable unless previously missing.
        if field in {"ID partido", "Fecha UTC", "ID equipo local", "Local", "ID equipo visitante", "Visitante"}:
            if not old_value:
                merged[field] = new_value
                changed = True
            continue
        # State, scores and metadata follow the source's lastUpdated timestamp.
        if source_is_newer or not old_value:
            if old_value != new_value:
                merged[field] = new_value
                changed = True
    return merged, changed


def serialize_csv(rows: list[dict[str, str]]) -> str:
    rows.sort(key=lambda row: (row.get("Fecha UTC", ""), row.get("ID partido", "")))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def main() -> None:
    github_token = require_env("GITHUB_TOKEN")
    api_token = require_env("FOOTBALL_DATA_TOKEN")
    now = datetime.now(timezone.utc)
    today = now.date()

    raw_csv, history_sha = github_get(HISTORY_PATH, github_token)
    reader = csv.DictReader(io.StringIO(raw_csv))
    actual_fields = [
        unicodedata.normalize("NFC", (field or "").strip().lstrip("\\ufeff"))
        for field in (reader.fieldnames or [])
    ]
    expected_fields = [unicodedata.normalize("NFC", field) for field in FIELDS]
    if actual_fields != expected_fields:
        raise RuntimeError(
            "La estructura de football_history.csv no coincide con el esquema esperado. "
            f"Columnas recibidas: {actual_fields!r}. No se modificará el archivo."
        )
    # Normalize the header labels used as DictReader keys without changing data.
    reader.fieldnames = FIELDS
    existing_rows = list(reader)
    by_id: dict[str, dict[str, str]] = {}
    for row in existing_rows:
        match_id = (row.get("ID partido") or "").strip()
        if not match_id:
            raise RuntimeError("El histórico contiene un registro sin ID; se detiene sin escribir.")
        if match_id in by_id:
            raise RuntimeError(f"El histórico contiene ID duplicado: {match_id}.")
        by_id[match_id] = {field: row.get(field, "") or "" for field in FIELDS}

    date_override = os.getenv("SYNC_FROM_DATE", "").strip()
    if date_override:
        start_date = date.fromisoformat(date_override)
    else:
        dated = [
            parse_dt(row.get("Fecha UTC", ""))
            for row in existing_rows
        ]
        dated = [value for value in dated if value is not None]
        if not dated:
            raise RuntimeError("No se pudo determinar la fecha máxima del histórico.")
        latest_match_date = max(value.date() for value in dated)
        # Re-read a small overlap to capture late score/status corrections,
        # while naturally catching up any gap between the file and today.
        start_date = min(latest_match_date - timedelta(days=LOOKBACK_DAYS), today - timedelta(days=LOOKBACK_DAYS))

    if start_date > today:
        start_date = today - timedelta(days=LOOKBACK_DAYS)

    total_api = 0
    new_count = 0
    updated_count = 0
    blocks: list[str] = []
    cursor = start_date

    while cursor <= today:
        block_end = min(today, cursor + timedelta(days=MAX_DAYS_PER_REQUEST - 1))
        matches = football_data_get(cursor, block_end, api_token)
        total_api += len(matches)
        block_new = 0
        block_updated = 0

        for match in matches:
            incoming = format_match(match)
            match_id = incoming["ID partido"]
            if match_id not in by_id:
                by_id[match_id] = incoming
                block_new += 1
            else:
                merged, changed = merge_match(by_id[match_id], incoming)
                if changed:
                    by_id[match_id] = merged
                    block_updated += 1

        new_count += block_new
        updated_count += block_updated
        blocks.append(
            f"{cursor.isoformat()}..{block_end.isoformat()}: "
            f"{len(matches)} consultados, {block_new} nuevos, {block_updated} actualizados"
        )
        cursor = block_end + timedelta(days=1)

    # Final structural checks before any write.
    final_rows = list(by_id.values())
    if len(final_rows) != len(by_id):
        raise RuntimeError("La validación de unicidad falló; no se escribirá el CSV.")
    if any(not row.get("ID partido") or not row.get("Fecha UTC") for row in final_rows):
        raise RuntimeError("La validación de campos obligatorios falló; no se escribirá el CSV.")

    csv_content = serialize_csv(final_rows)
    if csv_content != raw_csv:
        github_put(
            HISTORY_PATH,
            csv_content,
            history_sha,
            f"EDGE main: sincronizar resultados hasta {today.isoformat()}",
            github_token,
        )
        csv_written = True
    else:
        csv_written = False

    status = {
        "branch": BRANCH,
        "source": "football-data.org",
        "last_success_utc": now.isoformat(),
        "queried_from": start_date.isoformat(),
        "queried_through": today.isoformat(),
        "api_matches_returned": total_api,
        "new_matches": new_count,
        "updated_matches": updated_count,
        "total_unique_matches": len(final_rows),
        "csv_written": csv_written,
        "blocks": blocks,
        "note": "No se modificaron el algoritmo, la interfaz ni football_progress.json.",
    }
    try:
        previous_status_content, status_sha = github_get(STATUS_PATH, github_token)
        previous_status = json.loads(previous_status_content)
    except RuntimeError as exc:
        if "HTTP 404" not in str(exc):
            raise
        previous_status = {}
        status_sha = None
    except json.JSONDecodeError:
        raise RuntimeError("El estado previo de sincronización no contiene JSON válido.")

    # Avoid creating a Git commit every 30 minutes when nothing changed.
    # Persist status when the CSV changes or at least once per UTC day.
    previous_success = str(previous_status.get("last_success_utc", ""))
    should_write_status = csv_written or previous_success[:10] != now.date().isoformat()
    if should_write_status:
        github_put(
            STATUS_PATH,
            json.dumps(status, ensure_ascii=False, indent=2) + "\n",
            status_sha,
            f"EDGE main: registrar sincronización {now.isoformat()}",
            github_token,
        )

    print(json.dumps(status, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
