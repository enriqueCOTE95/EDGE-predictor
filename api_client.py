
import requests
import streamlit as st


BASE_URLS = {
    "football": "https://v3.football.api-sports.io",
    "basketball": "https://v1.basketball.api-sports.io",
}


def _request(sport, endpoint, params=None):
    api_key = st.secrets.get("API_SPORTS_KEY")

    if not api_key:
        raise RuntimeError(
            "No se encontró API_SPORTS_KEY en Streamlit Secrets."
        )

    if sport not in BASE_URLS:
        raise ValueError("Deporte no compatible.")

    url = f"{BASE_URLS[sport]}/{endpoint}"

    headers = {
        "x-apisports-key": api_key
    }

    response = requests.get(
        url,
        headers=headers,
        params=params or {},
        timeout=25
    )

    response.raise_for_status()

    data = response.json()

    if data.get("errors"):
        raise RuntimeError(
            f"API-Sports devolvió errores: {data['errors']}"
        )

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
