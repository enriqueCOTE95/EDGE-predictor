import base64
import json
import os
import requests
import streamlit as st


GITHUB_OWNER = "enriqueCOTE95"
GITHUB_REPO = "EDGE-predictor"


def _setting(name, default=None):
    """Lee primero variables de entorno y después Streamlit Secrets."""
    value = os.getenv(name)

    if value:
        return value

    try:
        value = st.secrets.get(name)
    except Exception:
        value = None

    return value if value else default


EDGE_ENV = str(_setting("EDGE_ENV", "production")).strip().lower()
DEFAULT_GITHUB_BRANCH = (
    "edge-v2-development" if EDGE_ENV == "development" else "main"
)
GITHUB_BRANCH = str(
    _setting("GITHUB_BRANCH", DEFAULT_GITHUB_BRANCH)
).strip()

if not GITHUB_BRANCH:
    raise RuntimeError("GITHUB_BRANCH no puede estar vacío.")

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


def _assert_write_target():
    """Impide que el entorno de desarrollo escriba en producción."""
    if EDGE_ENV == "development" and GITHUB_BRANCH == "main":
        raise RuntimeError(
            "Protección de EDGE: el entorno está marcado como desarrollo, "
            "pero GITHUB_BRANCH apunta a main. No se realizó ningún cambio. "
            "Configura GITHUB_BRANCH=edge-v2-development."
        )


def _headers():
    token = _setting("GITHUB_TOKEN")

    if not token:
        raise RuntimeError(
            "No se encontró GITHUB_TOKEN en Streamlit Secrets "
            "ni en las variables de entorno."
        )

    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def _load_github_file(url):
    """Descarga archivos pequeños y grandes desde la rama configurada."""
    headers = _headers()
    response = requests.get(
        url,
        headers=headers,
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
    encoding = data.get("encoding")

    # GitHub puede omitir el contenido en la respuesta JSON de archivos
    # grandes (por ejemplo, el CSV histórico de EDGE de más de 1 MB).
    # En ese caso se solicita el mismo archivo en formato sin procesar.
    if not content or encoding == "none":
        raw_headers = dict(headers)
        raw_headers["Accept"] = "application/vnd.github.raw+json"

        raw_response = requests.get(
            url,
            headers=raw_headers,
            params={"ref": GITHUB_BRANCH},
            timeout=60
        )

        if raw_response.status_code != 200:
            raise RuntimeError(
                "GitHub encontró el archivo, pero no se pudo descargar "
                f"su contenido sin procesar. Error HTTP "
                f"{raw_response.status_code}."
            )

        return raw_response.content.decode("utf-8-sig"), data.get("sha")

    decoded = base64.b64decode(content)
    return decoded.decode("utf-8-sig"), data.get("sha")


def _save_github_file(url, content, message):
    """Crea o actualiza un archivo exclusivamente en la rama configurada."""
    _assert_write_target()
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
    """Descarga el CSV histórico desde la rama configurada."""
    content, _ = _load_github_file(API_URL)

    if content is None:
        raise RuntimeError(
            f"No existe {GITHUB_FILE} en la rama {GITHUB_BRANCH}."
        )

    return content


def save_csv(csv_content):
    """Guarda o actualiza el CSV en la rama configurada."""
    return _save_github_file(
        API_URL,
        csv_content,
        "EDGE: actualizar base historica de futbol"
    )


def load_progress():
    """Recupera el progreso de recopilación desde la rama configurada."""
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
    """Guarda el progreso de recopilación desde la rama configurada."""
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
    """Comprueba el acceso al repositorio y muestra la rama configurada."""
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
