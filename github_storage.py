
import base64
import requests
import streamlit as st

GITHUB_OWNER = "enriqueCOTE95"
GITHUB_REPO = "EDGE-predictor"
GITHUB_BRANCH = "main"

GITHUB_FILE = "data/football_history.csv"

API_URL = (
    f"https://api.github.com/repos/"
    f"{GITHUB_OWNER}/{GITHUB_REPO}/contents/{GITHUB_FILE}"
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


def load_csv():
    """Descarga el CSV histórico desde GitHub."""

    response = requests.get(
        API_URL,
        headers=_headers(),
        params={"ref": GITHUB_BRANCH},
        timeout=30
    )

    if response.status_code == 404:
        return None

    if response.status_code != 200:
        raise RuntimeError(
            f"No se pudo descargar el histórico. "
            f"Error HTTP {response.status_code}."
        )

    data = response.json()
    content = data.get("content", "")

    decoded = base64.b64decode(content)

    return decoded.decode("utf-8-sig")


def save_csv(csv_content):
    """Guarda o actualiza el CSV histórico en GitHub."""

    headers = _headers()

    # Consultar si el archivo ya existe para obtener su SHA
    response = requests.get(
        API_URL,
        headers=headers,
        params={"ref": GITHUB_BRANCH},
        timeout=30
    )

    payload = {
        "message": "EDGE: actualizar base historica de futbol",
        "content": base64.b64encode(
            csv_content.encode("utf-8")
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

    # Crear o actualizar el archivo
    response = requests.put(
        API_URL,
        headers=headers,
        json=payload,
        timeout=30
    )

    if response.status_code not in (200, 201):
        raise RuntimeError(
            f"No se pudo guardar el histórico. "
            f"Error HTTP {response.status_code}."
        )

    return True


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
