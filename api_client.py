import requests
import streamlit as st


BASE_URLS = {
    "football": "https://v3.football.api-sports.io",
    "basketball": "https://v1.basketball.api-sports.io",
}


def _get_api_key():
    """Obtiene la clave desde Streamlit Secrets sin mostrarla ni registrarla."""
    try:
        api_key = st.secrets.get("API_SPORTS_KEY")
    except Exception as exc:
        raise RuntimeError(
            "No se pudo leer API_SPORTS_KEY desde Streamlit Secrets."
        ) from exc

    if not isinstance(api_key, str) or not api_key.strip():
        raise RuntimeError(
            "No se encontró una clave válida en Streamlit Secrets con el nombre API_SPORTS_KEY."
        )

    return api_key.strip()


def check_football_api_connection():
    """Comprueba autenticación contra /status sin revelar la clave."""
    api_key = _get_api_key()
    try:
        response = requests.get(
            f"{BASE_URLS['football']}/status",
            headers={"x-apisports-key": api_key},
            timeout=20,
        )
    except requests.RequestException as exc:
        return {
            "ok": False,
            "kind": "connection_error",
            "http_status": None,
            "message": f"No se pudo conectar con API-Football: {type(exc).__name__}.",
        }

    try:
        payload = response.json()
    except ValueError:
        return {
            "ok": False,
            "kind": "invalid_response",
            "http_status": response.status_code,
            "message": "API-Football respondió con un formato que no es JSON.",
        }

    errors = payload.get("errors") or {}
    if errors or response.status_code >= 400:
        error_text = str(errors).lower()
        if "token" in error_text or response.status_code in (401, 403):
            kind = "authentication_rejected"
            message = (
                "API-Football rechazó la autenticación. La clave llegó a la solicitud, "
                "pero el servicio no la reconoció o no autorizó el acceso."
            )
        elif response.status_code == 429:
            kind = "rate_limited"
            message = "API-Football recibió la solicitud, pero alcanzó el límite de consultas."
        else:
            kind = "api_error"
            message = f"API-Football devolvió HTTP {response.status_code}: {errors or 'error sin detalle'}."
        return {
            "ok": False,
            "kind": kind,
            "http_status": response.status_code,
            "message": message,
        }

    status_data = payload.get("response") or {}
    requests_data = status_data.get("requests") or {}
    subscription = status_data.get("subscription") or {}
    return {
        "ok": True,
        "kind": "authenticated",
        "http_status": response.status_code,
        "message": "API-Football reconoció la clave y la autenticación fue correcta.",
        "requests_current": requests_data.get("current"),
        "requests_limit": requests_data.get("limit_day"),
        "subscription_plan": subscription.get("plan"),
    }


def _request(sport, endpoint, params=None):
    api_key = _get_api_key()

    if sport not in BASE_URLS:
        raise ValueError("Deporte no compatible.")

    url = f"{BASE_URLS[sport]}/{endpoint}"
    headers = {"x-apisports-key": api_key}

    response = requests.get(
        url,
        headers=headers,
        params=params or {},
        timeout=25
    )
    response.raise_for_status()

    data = response.json()
    if data.get("errors"):
        raise RuntimeError(f"API-Sports devolvió errores: {data['errors']}")

    return data


def get_football_fixtures(date):
    return _request(
        "football",
        "fixtures",
        {
            "date": date,
            "timezone": "America/Mexico_City"
        }
    )


def get_basketball_games(date):
    return _request(
        "basketball",
        "games",
        {
            "date": date
        }
    )
