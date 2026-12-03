
import base64
import json
import requests
import streamlit as st

GITHUB_OWNER = "enriqueCOTE95"
GITHUB_REPO = "EDGE-predictor"
GITHUB_BRANCH = "main"

GITHUB_FILE = "data/football_history.csv"
GITHUB_PROGRESS_FILE = "data/football_progress.json"

API_URL = (
    f"https://api.github.com/repos/"
    f"{GITHUB_OWNER}/{GITHUB_REPO}/contents/{GITHUB_FILE}"
)

PROGRESS_API_URL = (
    f"https://api.github.com/repos/"
    f"{GITHUB_OWNER}/{GITHUB_REPO}/contents/{GITHUB_PROGRESS_FILE}"
)


def _headers():
    token = st.secrets.get("GITHUB_TOKEN")

    if not token:
        raise RuntimeError(
            "No se encontró GITHUB_TOKEN en Streamlit Secrets."
        )

    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def _load_github_file(url):
    """Descarga un archivo de GitHub y devuelve su contenido y SHA."""

    response = requests.get(
        url,
        headers=_headers(),
        params={"ref": GITHUB_BRANCH},
        timeout=30
    )

    if response.status_code == 404:
        return None, None

    if response.status_code != 200:
        raise RuntimeError(
            f"No se pudo descargar el archivo. "
            f"Error HTTP {response.status_code}."
        )

    data = response.json()
    content = data.get("content", "")

    decoded = base64.b64decode(content)

    return decoded.decode("utf-8-sig"), data.get("sha")


def _save_github_file(url, content, message):
    """Crea o actualiza un archivo en GitHub."""

    headers = _headers()

    response = requests.get(
        url,
        headers=headers,
        params={"ref": GITHUB_BRANCH},
        timeout=30
    )

    payload = {
        "message": message,
        "content": base64.b64encode(
            content.encode("utf-8")
        ).decode("utf-8"),
        "branch": GITHUB_BRANCH
    }

    if response.status_code == 200:
        payload["sha"] = response.json()["sha"]

    elif response.status_code != 404:
        raise RuntimeError(
            f"No se pudo consultar el archivo. "
            f"Error HTTP {response.status_code}."
        )

    response = requests.put(
        url,
        headers=headers,
        json=payload,
        timeout=30
    )

    if response.status_code not in (200, 201):
        raise RuntimeError(
            f"No se pudo guardar el archivo. "
            f"Error HTTP {response.status_code}."
        )

    return True


def load_csv():
    """Descarga el CSV histórico directamente desde GitHub."""

    raw_url = (
        "https://raw.githubusercontent.com/"
        "enriqueCOTE95/EDGE-predictor/"
        "main/data/football_history.csv"
    )

    response = requests.get(
        raw_url,
        timeout=60
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"No se pudo descargar la base histórica. "
            f"Error HTTP {response.status_code}."
        )

    return response.content.decode("utf-8-sig")


def save_csv(csv_content):
    """Guarda o actualiza el CSV histórico en GitHub."""

    return _save_github_file(
        API_URL,
        csv_content,
        "EDGE: actualizar base historica de futbol"
    )


def load_progress():
    """Recupera el progreso de recopilación desde GitHub."""

    content, _ = _load_github_file(PROGRESS_API_URL)

    if content is None:
        return None

    try:
        return json.loads(content)

    except json.JSONDecodeError:
        raise RuntimeError(
            "El archivo de progreso de GitHub no contiene JSON válido."
        )


def save_progress(progress):
    """Guarda el progreso de recopilación en GitHub."""

    content = json.dumps(
        progress,
        ensure_ascii=False,
        indent=4
    )

    return _save_github_file(
        PROGRESS_API_URL,
        content,
        "EDGE: actualizar progreso de recopilacion historica"
    )


def test_connection():
    """Comprueba el acceso al repositorio de EDGE."""

    url = (
        f"https://api.github.com/repos/"
        f"{GITHUB_OWNER}/{GITHUB_REPO}"
    )

    response = requests.get(
        url,
        headers=_headers(),
        timeout=20
    )

    if response.status_code == 200:
        return True

    raise RuntimeError(
        f"Error al conectar con GitHub: "
        f"HTTP {response.status_code}. "
        f"{response.text[:300]}"
    )
    
