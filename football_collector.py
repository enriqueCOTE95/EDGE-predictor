
import pandas as pd
from datetime import timedelta
import time

from football_data_client import get_matches


def _match_key(match):
    """Genera una clave única para identificar cada partido."""

    match_id = match.get("ID partido")

    if match_id is not None:
        return str(match_id)

    return "|".join([
        str(match.get("Fecha UTC", "")),
        str(match.get("Competición", "")),
        str(match.get("Local", "")),
        str(match.get("Visitante", ""))
    ])


def _format_match(match):
    """Convierte un partido al formato histórico de EDGE."""

    competition = match.get("competition") or {}
    area = match.get("area") or competition.get("area") or {}
    season = match.get("season") or {}
    home_team = match.get("homeTeam") or {}
    away_team = match.get("awayTeam") or {}
    score = match.get("score") or {}
    full_time = score.get("fullTime") or {}
    half_time = score.get("halfTime") or {}

    return {
        "ID partido": match.get("id"),
        "Fecha UTC": match.get("utcDate"),
        "Competición": competition.get("name"),
        "Código competición": competition.get("code"),
        "País/Área": area.get("name"),
        "ID equipo local": home_team.get("id"),
        "Local": home_team.get("name"),
        "ID equipo visitante": away_team.get("id"),
        "Visitante": away_team.get("name"),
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


def collect_one_block(start_date, end_date, existing_rows=None):
    """
    Recopila un bloque de máximo 10 días.

    IMPORTANTE:
    Si la consulta falla o la respuesta no es válida,
    lanza un error y NO devuelve una fecha siguiente.
    """

    if existing_rows is None:
        existing_rows = []

    start_date = pd.to_datetime(start_date).date()
    end_date = pd.to_datetime(end_date).date()

    if end_date < start_date:
        raise ValueError(
            "La fecha final no puede ser anterior a la inicial."
        )

    block_end = min(
        end_date,
        start_date + timedelta(days=9)
    )

    # Si falla, la excepción se propaga.
    # No se avanza ninguna fecha.
    data = get_matches(
        start_date.isoformat(),
        block_end.isoformat()
    )

    # Validación adicional antes de procesar.
    if not isinstance(data, dict):
        raise RuntimeError(
            "La respuesta de la API no es un objeto válido."
        )

    if "matches" not in data:
        raise RuntimeError(
            "La respuesta no contiene la lista de partidos."
        )

    matches = data["matches"]

    if not isinstance(matches, list):
        raise RuntimeError(
            "La lista de partidos tiene un formato incorrecto."
        )

    rows_by_key = {
        _match_key(row): row.copy()
        for row in existing_rows
    }

    new_matches = 0
    updated_matches = 0

    for match in matches:

        if not isinstance(match, dict):
            raise RuntimeError(
                "Se recibió un partido con formato incorrecto."
            )

        if match.get("id") is None:
            raise RuntimeError(
                "Se recibió un partido sin identificador."
            )

        formatted = _format_match(match)
        key = _match_key(formatted)

        if key not in rows_by_key:

            rows_by_key[key] = formatted
            new_matches += 1

        else:

            existing = rows_by_key[key]
            changed = False

            for field, value in formatted.items():

                if (
                    _is_empty(existing.get(field))
                    and not _is_empty(value)
                ):
                    existing[field] = value
                    changed = True

            if changed:
                updated_matches += 1

    # Solo se llega aquí si la respuesta fue válida.
    next_date = block_end + timedelta(days=1)
    finished = next_date > end_date

    return {
        "rows": list(rows_by_key.values()),
        "new_matches": new_matches,
        "updated_matches": updated_matches,
        "found_matches": len(matches),
        "start_date": start_date,
        "end_date": block_end,
        "next_date": next_date,
        "finished": finished,
        "validated": True
    }


def collect_batch(
    start_date,
    end_date,
    existing_rows=None,
    max_blocks=3,
    delay_seconds=7
):
    """
    Recopila varios bloques consecutivos.

    Si un bloque falla, se detiene y conserva
    como próxima fecha la fecha que falló.
    """

    if existing_rows is None:
        existing_rows = []

    current_date = pd.to_datetime(start_date).date()
    final_date = pd.to_datetime(end_date).date()

    all_rows = existing_rows.copy()

    messages = []
    processed_blocks = 0
    total_new = 0
    total_updated = 0
    finished = False
    stopped = False

    if final_date < current_date:
        raise ValueError(
            "La fecha final no puede ser anterior a la inicial."
        )

    while (
        current_date <= final_date
        and processed_blocks < max_blocks
    ):

        try:

            result = collect_one_block(
                start_date=current_date,
                end_date=final_date,
                existing_rows=all_rows
            )

            # No aceptar resultados que no estén validados.
            if result.get("validated") is not True:
                raise RuntimeError(
                    "El bloque no fue validado correctamente."
                )

            all_rows = result["rows"]

            total_new += result["new_matches"]
            total_updated += result["updated_matches"]

            processed_blocks += 1

            messages.append(
                f"{result['start_date']} a {result['end_date']}: "
                f"{result['found_matches']} encontrados, "
                f"{result['new_matches']} nuevos, "
                f"{result['updated_matches']} actualizados."
            )

            current_date = result["next_date"]
            finished = result["finished"]

            if finished:
                break

            if processed_blocks < max_blocks:
                time.sleep(delay_seconds)

        except Exception as error:

            messages.append(
                f"Bloque NO completado desde {current_date}. "
                f"La fecha se conserva para reintentar. Error: {error}"
            )

            stopped = True
            break

    return {
        "rows": all_rows,
        "messages": messages,
        "processed_blocks": processed_blocks,
        "new_matches": total_new,
        "updated_matches": total_updated,
        "finished": finished,
        "stopped": stopped,
        "next_date": current_date
    }
