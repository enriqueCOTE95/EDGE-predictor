
import time
import requests
import streamlit as st


BASE_URL = "https://api.football-data.org/v4"

MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 30


def _request(endpoint, params=None):
    token = st.secrets.get("FOOTBALL_DATA_TOKEN")

    if not token:
        raise RuntimeError(
            "No se encontró FOOTBALL_DATA_TOKEN en Streamlit Secrets."
        )

    url = f"{BASE_URL}/{endpoint}"
    headers = {"X-Auth-Token": token}

    last_error = None

    for attempt in range(1, MAX_ATTEMPTS + 1):

        try:
            response = requests.get(
                url,
                headers=headers,
                params=params or {},
                timeout=REQUEST_TIMEOUT
            )

            # Un 403 no se reintenta: se informa y se detiene.
            if response.status_code == 403:
                raise RuntimeError(
                    "HTTP 403: la API rechazó el acceso. "
                    "El periodo NO debe marcarse como completado."
                )

            # Errores temporales: se pueden reintentar.
            if response.status_code == 429 or response.status_code >= 500:

                last_error = RuntimeError(
                    f"Error HTTP {response.status_code}: "
                    f"{response.text[:500]}"
                )

                if attempt < MAX_ATTEMPTS:
                    retry_after = response.headers.get("Retry-After")

                    try:
                        wait_seconds = min(float(retry_after), 30)
                    except (TypeError, ValueError):
                        wait_seconds = attempt * 5

                    time.sleep(wait_seconds)
                    continue

                raise last_error

            # Otros errores HTTP no se consideran consultas exitosas.
            if response.status_code != 200:
                raise RuntimeError(
                    f"Error HTTP {response.status_code}: "
                    f"{response.text[:500]}"
                )

            # La respuesta debe ser JSON válido.
            try:
                data = response.json()
            except ValueError as error:
                raise RuntimeError(
                    "La API respondió HTTP 200, pero el contenido "
                    "no es JSON válido."
                ) from error

            if not isinstance(data, dict):
                raise RuntimeError(
                    "La respuesta de la API no tiene el formato esperado."
                )

            return data

        except requests.exceptions.RequestException as error:

            last_error = error

            if attempt < MAX_ATTEMPTS:
                time.sleep(attempt * 5)
                continue

            raise RuntimeError(
                "No se pudo completar la consulta después de "
                f"{MAX_ATTEMPTS} intentos: {error}"
            ) from error

    raise RuntimeError(
        f"La consulta no pudo completarse: {last_error}"
    )


def get_competitions():
    return _request("competitions")


def get_matches(date_from, date_to, competition=None):
    params = {
        "dateFrom": date_from,
        "dateTo": date_to
    }

    if competition:
        params["competitions"] = competition

    data = _request("matches", params)

    # No aceptar respuestas sin la lista de partidos.
    if "matches" not in data:
        raise RuntimeError(
            "La API respondió correctamente, pero no incluyó "
            "el campo 'matches'. No se puede confirmar el periodo."
        )

    if not isinstance(data["matches"], list):
        raise RuntimeError(
            "El campo 'matches' no es una lista válida."
        )

    # Si la API informa el total, debe coincidir con los registros.
    result_set = data.get("resultSet")

    if isinstance(result_set, dict) and "count" in result_set:
        try:
            expected_count = int(result_set["count"])
        except (TypeError, ValueError):
            raise RuntimeError(
                "La API devolvió un contador de partidos inválido."
            )

        if expected_count != len(data["matches"]):
            raise RuntimeError(
                "La cantidad de partidos recibida no coincide "
                "con el contador informado por la API. "
                "El bloque no se marcará como completado."
            )

    # Cada partido debe ser un objeto con identificador.
    for index, match in enumerate(data["matches"]):

        if not isinstance(match, dict):
            raise RuntimeError(
                f"El registro {index} de la respuesta no es válido."
            )

        if match.get("id") is None:
            raise RuntimeError(
                f"El registro {index} no contiene ID de partido."
            )

    return data


def get_standings(competition):
    return _request(
        f"competitions/{competition}/standings"
    )
