"""Lectura segura del calendario incremental de EDGE V2."""
from __future__ import annotations
import base64
import csv
import io
import json
import requests

OWNER, REPO = "enriqueCOTE95", "EDGE-predictor"
LIVE_PATH = "data/football_live_matches.csv"
HISTORY_PATH = "data/football_history.csv"
STATE_PATH = "data/football_sync_state.json"
PREDICTIONS_PATH = "data/football_predictions.csv"
FEATURED_PATH = "data/football_featured_recommendations.csv"
ALL_MARKETS_PATH = "data/football_all_market_predictions.csv"
TIMEOUT = 25

FINAL_STATUSES = {"FINISHED", "AWARDED", "FT", "AET", "PEN", "AOT", "AWD", "WO"}


def has_confirmed_final_score(status):
    """True solo cuando el proveedor marca el encuentro como final."""
    return str(status or "").strip().upper() in FINAL_STATUSES



def _headers(token):
    if not token:
        raise RuntimeError("Falta GITHUB_TOKEN para consultar el calendario EDGE.")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _read_file(path, token, branch):
    if branch != "edge-v2-development":
        raise RuntimeError("Bloqueo EDGE: el calendario V2 solo se lee desde edge-v2-development.")
    url = f"https://api.github.com/repos/{OWNER}/{REPO}/contents/{path}"
    headers = _headers(token)
    response = requests.get(url, headers=headers, params={"ref": branch}, timeout=TIMEOUT)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    payload = response.json()
    content = payload.get("content") or ""
    if not content.strip() or payload.get("encoding") == "none":
        raw_headers = dict(headers)
        raw_headers["Accept"] = "application/vnd.github.raw+json"
        raw = requests.get(url, headers=raw_headers, params={"ref": branch}, timeout=60)
        raw.raise_for_status()
        return raw.content.decode("utf-8-sig")
    try:
        return base64.b64decode(content).decode("utf-8-sig")
    except Exception as exc:
        raise RuntimeError(f"El archivo {path} no se pudo decodificar como UTF-8: {exc}") from exc


def load_historical_csv(token, branch="edge-v2-development"):
    """Lee el histórico compartido de main en modo exclusivamente lectura.

    El argumento branch se conserva por compatibilidad con las páginas V2,
    pero el histórico oficial siempre procede de main. Los archivos operativos,
    predicciones y estados de V2 continúan restringidos a edge-v2-development.
    """
    url = f"https://api.github.com/repos/{OWNER}/{REPO}/contents/{HISTORY_PATH}"
    headers = _headers(token)
    response = requests.get(url, headers=headers, params={"ref": "main"}, timeout=TIMEOUT)
    if response.status_code != 200:
        raise RuntimeError(
            f"No se pudo leer el histórico oficial de main: "
            f"HTTP {response.status_code} {response.text[:300]}"
        )
    payload = response.json()
    content = payload.get("content") or ""
    if not content.strip() or payload.get("encoding") == "none":
        raw_headers = dict(headers)
        raw_headers["Accept"] = "application/vnd.github.raw+json"
        raw = requests.get(url, headers=raw_headers, params={"ref": "main"}, timeout=60)
        raw.raise_for_status()
        return raw.content.decode("utf-8-sig")
    try:
        return base64.b64decode(content).decode("utf-8-sig")
    except Exception as exc:
        raise RuntimeError(f"El histórico oficial de main no se pudo decodificar como UTF-8: {exc}") from exc


def load_live_matches(token, branch="edge-v2-development"):
    content = _read_file(LIVE_PATH, token, branch)
    if content is None:
        return []
    return [
        {key: (value or "") for key, value in row.items()}
        for row in csv.DictReader(io.StringIO(content))
        if row.get("record_key")
    ]


def load_sync_state(token, branch="edge-v2-development"):
    content = _read_file(STATE_PATH, token, branch)
    if content is None:
        return {}
    try:
        state = json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError("El estado de sincronización no contiene JSON válido.") from exc
    if not isinstance(state, dict):
        raise RuntimeError("El estado de sincronización tiene una estructura inválida.")
    return state



def load_prediction_ledger(token, branch="edge-v2-development"):
    """Carga snapshots de pronósticos; nunca escribe ni modifica el registro."""
    content = _read_file(PREDICTIONS_PATH, token, branch)
    if content is None:
        return []
    return [
        {key: (value or "") for key, value in row.items()}
        for row in csv.DictReader(io.StringIO(content))
        if row.get("record_key")
    ]


def load_featured_recommendations(token, branch="edge-v2-development"):
    """Carga el historial inmutable del radar diario de mercados destacados."""
    content = _read_file(FEATURED_PATH, token, branch)
    if content is None:
        return []
    return [
        {key: (value or "") for key, value in row.items()}
        for row in csv.DictReader(io.StringIO(content))
        if row.get("recommendation_id")
    ]



def load_all_market_predictions(token, branch="edge-v2-development"):
    """Carga el registro completo de selecciones por mercado."""
    content = _read_file(ALL_MARKETS_PATH, token, branch)
    if content is None:
        return []
    return [
        {key: (value or "") for key, value in row.items()}
        for row in csv.DictReader(io.StringIO(content))
        if row.get("selection_id")
    ]
