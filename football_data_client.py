
import requests
import streamlit as st


BASE_URL = "https://api.football-data.org/v4"


def _request(endpoint, params=None):
    token = st.secrets.get("FOOTBALL_DATA_TOKEN")

    if not token:
        raise RuntimeError(
            "No se encontró FOOTBALL_DATA_TOKEN en Streamlit Secrets."
        )

    url = f"{BASE_URL}/{endpoint}"

    headers = {
        "X-Auth-Token": token
    }

    response = requests.get(
        url,
        headers=headers,
        params=params or {},
        timeout=25
    )

    if response.status_code == 429:
        raise RuntimeError(
            "Se alcanzó el límite de consultas de football-data.org."
        )

    if response.status_code != 200:
    raise RuntimeError(
        f"Error HTTP {response.status_code}: {response.text}"
    )

return response.json()


def get_competitions():
    return _request("competitions")


def get_matches(date_from, date_to, competition=None):
    params = {
        "dateFrom": date_from,
        "dateTo": date_to
    }

    if competition:
        params["competitions"] = competition

    return _request("matches", params)


def get_standings(competition):
    return _request(
        f"competitions/{competition}/standings"
    )
