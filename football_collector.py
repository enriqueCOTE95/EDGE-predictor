i
import pandas as pd

from datetime import timedelta
import time

from football_data_client import get_matches


def _match_key(match):
    """Identificador único para evitar partidos duplicados."""

    match_id = match.get("ID partido")

    if match_id is not None:
        return str(match_id)

    return "|".join([
        str(match.get("Fecha UTC")),
        str(match.get("Código competición")),
        str(match.get("Local")),
        str(match.get("Visitante"))
    ])


def _format_match(match):
    """Convierte la respuesta de la API en una fila uniforme."""

    competition = match.get("competition") or {}
    area = match.get("area") or competition.get("area") or {}

    home = match.get("homeTeam") or {}
    away = match.get("awayTeam") or {}
    score = match.get("score") or {}
    full_time = score.get("fullTime") or {}
    half_time = score.get("halfTime") or {}
    season = match.get("season") or {}

    return {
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
        "Goles local": full_time.get("home"),
        "Goles visitante": full_time.get("away"),
        "Descanso local": half_time.get("home"),
        "Descanso visitante": half_time.get("away"),
        "Jornada": match.get("matchday"),
        "Fase": match.get("stage"),
        "Temporada inicio": season.get("startDate"),
        "Temporada fin": season.get("endDate"),
        "Última actualización": match.get("lastUpdated")
    }



def _is_empty(value):
    """Comprueba si un campo está vacío, incluyendo NaN."""

    if value is None:
        return True

    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return isinstance(value, str) and value.strip() == ""

    if value is None:
        return True

    try:
        result = pd.isna(value)

        if isinstance(result, bool):
            return result

    except (TypeError, ValueError):
        pass

    return isinstance(value, str) and value.strip() == ""


def collect_one_block(
    start_date,
    end_date,
    existing_rows=None
):
    """
    Recopila un único bloque de máximo 10 días.
    Devuelve los partidos, resultados y siguiente fecha.
    """

    rows = list(existing_rows or [])
    known_keys = {}

    for index, row in enumerate(rows):
        known_keys[_match_key(row)] = index

    block_end = min(
        start_date + timedelta(days=9),
        end_date
    )

    date_from = start_date.strftime("%Y-%m-%d")
    date_to = block_end.strftime("%Y-%m-%d")

    data = get_matches(date_from, date_to)
    matches = data.get("matches", [])

    new_matches = 0
    updated_matches = 0

    for match in matches:

        row = _format_match(match)
        key = _match_key(row)

        if key not in known_keys:

            rows.append(row)
            known_keys[key] = len(rows) - 1
            new_matches += 1

        else:

            existing_index = known_keys[key]
            existing_row = rows[existing_index]

            changed = False

            for field, value in row.items():

                if (
                    _is_empty(existing_row.get(field))
                    and not _is_empty(value)
                ):
                    existing_row[field] = value
                    changed = True

            if changed:
                updated_matches += 1

    next_date = block_end + timedelta(days=1)

    return {
        "rows": rows,
        "new_matches": new_matches,
        "updated_matches": updated_matches,
        "found_matches": len(matches),
        "start_date": date_from,
        "end_date": date_to,
        "next_date": next_date,
        "finished": next_date > end_date
    }


def collect_batch(
    start_date,
    end_date,
    existing_rows=None,
    max_blocks=3,
    delay_seconds=7
):
    """
    Recopila varios bloques.
    Conserva compatibilidad con el botón manual existente.
    """

    rows = list(existing_rows or [])
    messages = []

    processed_blocks = 0
    new_matches = 0
    updated_matches = 0
    stopped = False

    current_date = start_date

    while current_date <= end_date and processed_blocks < max_blocks:

        try:

            result = collect_one_block(
                start_date=current_date,
                end_date=end_date,
                existing_rows=rows
            )

            rows = result["rows"]

            new_matches += result["new_matches"]
            updated_matches += result["updated_matches"]

            messages.append(
                f"{result['start_date']} a {result['end_date']}: "
                f"{result['found_matches']} encontrados, "
                f"{result['new_matches']} nuevos, "
                f"{result['updated_matches']} actualizados."
            )

            current_date = result["next_date"]

            processed_blocks += 1

            if current_date <= end_date and processed_blocks < max_blocks:
                time.sleep(delay_seconds)

        except Exception as error:

            error_text = str(error)

            if "HTTP 403" in error_text:

                messages.append(
                    f"Error 403 en {current_date}: "
                    "historial restringido por permisos de la cuenta."
                )

            elif "HTTP 429" in error_text:

                messages.append(
                    "Límite de consultas alcanzado. "
                    "Detuvimos la recopilación."
                )

            else:

                messages.append(
                    f"Error en {current_date}: {error_text}"
                )

            stopped = True
            break

    finished = current_date > end_date

    return {
        "rows": rows,
        "messages": messages,
        "processed_blocks": processed_blocks,
        "new_matches": new_matches,
        "updated_matches": updated_matches,
        "finished": finished,
        "stopped": stopped,
        "next_date": current_date
    }
    }
