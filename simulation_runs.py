"""Persistencia de hasta cinco simulacros Monte Carlo por partido y modelo.

El registro vive exclusivamente en edge-v2-development. Al iniciar el sexto
simulacro, el ciclo completo anterior se archiva y comienza un ciclo nuevo.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone

import requests

OWNER = "enriqueCOTE95"
REPO = "EDGE-predictor"
BRANCH = "edge-v2-development"
PATH = "data/football_simulation_runs.json"
MAX_RUNS = 5
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/contents/{PATH}"


def next_run_position(document: dict, session_key: str) -> tuple[int, int]:
    session = document.get("sessions", {}).get(session_key, {})
    cycle = int(session.get("cycle", 1))
    runs = session.get("runs", [])
    if len(runs) >= MAX_RUNS:
        return cycle + 1, 1
    return cycle, len(runs) + 1


def append_simulation_run(document: dict, session_key: str, run: dict) -> dict:
    """Devuelve un documento nuevo; nunca modifica el objeto recibido."""
    updated = json.loads(json.dumps(document or {}))
    updated.setdefault("schema_version", 1)
    updated.setdefault("sessions", {})
    session = updated["sessions"].setdefault(
        session_key, {"cycle": 1, "runs": [], "archives": []}
    )
    session.setdefault("archives", [])
    session.setdefault("runs", [])

    if len(session["runs"]) >= MAX_RUNS:
        session["archives"].append({
            "cycle": int(session.get("cycle", 1)),
            "archived_at_utc": datetime.now(timezone.utc).isoformat(),
            "runs": session["runs"],
        })
        session["cycle"] = int(session.get("cycle", 1)) + 1
        session["runs"] = []

    expected_cycle, expected_slot = next_run_position(updated, session_key)
    record = dict(run)
    record["cycle"] = expected_cycle
    record["run_number"] = expected_slot
    session["runs"].append(record)
    return updated


def load_simulation_runs(token: str, branch: str = BRANCH) -> tuple[dict, str | None]:
    if branch != BRANCH:
        raise RuntimeError("Bloqueo EDGE: los simulacros solo se guardan en edge-v2-development.")
    if not token:
        raise RuntimeError("Falta GITHUB_TOKEN para guardar los simulacros.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    response = requests.get(API_URL, headers=headers, params={"ref": BRANCH}, timeout=30)
    if response.status_code == 404:
        return {"schema_version": 1, "sessions": {}}, None
    if response.status_code != 200:
        raise RuntimeError(f"No se pudo leer el historial de simulacros (HTTP {response.status_code}).")
    payload = response.json()
    try:
        content = base64.b64decode(payload.get("content", "")).decode("utf-8-sig")
        document = json.loads(content) if content.strip() else {"schema_version": 1, "sessions": {}}
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("El historial de simulacros está dañado o no contiene JSON válido.") from exc
    if not isinstance(document, dict) or not isinstance(document.get("sessions", {}), dict):
        raise RuntimeError("La estructura del historial de simulacros no es válida.")
    return document, payload.get("sha")


def save_simulation_runs(document: dict, token: str, sha: str | None, branch: str = BRANCH) -> None:
    if branch != BRANCH:
        raise RuntimeError("Bloqueo EDGE: se rechazó cualquier escritura fuera de edge-v2-development.")
    if not token:
        raise RuntimeError("Falta GITHUB_TOKEN para guardar los simulacros.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    payload = {
        "message": "EDGE V2: guardar simulacro Monte Carlo",
        "content": base64.b64encode(
            json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
        ).decode("ascii"),
        "branch": BRANCH,
    }
    if sha:
        payload["sha"] = sha
    response = requests.put(API_URL, headers=headers, json=payload, timeout=45)
    if response.status_code not in (200, 201):
        if response.status_code in (409, 422):
            raise RuntimeError("El historial cambió durante el guardado. Recarga la página y vuelve a ejecutar; no se sobrescribieron datos.")
        raise RuntimeError(f"No se pudo guardar el simulacro (HTTP {response.status_code}): {response.text[:250]}")
