import pandas as pd
import streamlit as st

from api_client import check_football_api_connection
from lineup_data_audit import COMPETITIONS, fetch_competition_coverage

st.set_page_config(page_title="EDGE V2 | Cobertura de alineaciones", page_icon="🧩", layout="wide")
st.title("🧩 Auditoría de alineaciones y ausencias")
st.caption("Consulta de cobertura de API-Football para las 13 competiciones del historial EDGE.")

st.info(
    "Esta auditoría utiliza la clave API_SPORTS_KEY configurada en Streamlit Secrets. "
    "Primero puedes comprobar la autenticación con una sola solicitud al endpoint /status. "
    "La prueba no modifica datos ni consume las 13 consultas de cobertura."
)

st.markdown("### 1. Comprobar conexión y autenticación")
if st.button("Probar conexión con API-Football", type="primary"):
    with st.spinner("Comprobando autenticación..."):
        try:
            result = check_football_api_connection()
        except Exception as exc:
            result = {
                "ok": False,
                "kind": "secret_error",
                "message": str(exc),
            }
    st.session_state["edge_api_connection_test"] = result

connection = st.session_state.get("edge_api_connection_test")
if connection:
    if connection["ok"]:
        st.success(connection["message"])
        st.caption(f"Respuesta HTTP: {connection['http_status']}")
        if connection.get("subscription_plan"):
            st.write(f"Plan reportado por API-Football: {connection['subscription_plan']}")
        if connection.get("requests_current") is not None:
            st.write(
                f"Consultas utilizadas hoy: {connection['requests_current']} / "
                f"{connection.get('requests_limit', 'no informado')}"
            )
    else:
        st.error(connection["message"])
        if connection.get("http_status") is not None:
            st.caption(f"Respuesta HTTP: {connection['http_status']}")
        st.caption(f"Diagnóstico: {connection['kind']}")

st.divider()
st.markdown("### 2. Consultar cobertura por temporada")
st.caption("Esta segunda prueba realiza como máximo 13 solicitudes, una por competición.")

st.markdown("#### Competiciones que se van a revisar")
st.dataframe(
    pd.DataFrame([
        {"Código EDGE": code, "Competición": item["name"], "ID API-Football": item["api_league_id"]}
        for code, item in COMPETITIONS.items()
    ]),
    use_container_width=True,
    hide_index=True,
)

if st.button("Consultar cobertura por temporada"):
    try:
        with st.spinner("Consultando cobertura de las competiciones..."):
            rows = fetch_competition_coverage()
        if not rows:
            st.warning("La API no devolvió temporadas para las competiciones consultadas.")
        else:
            frame = pd.DataFrame(rows)
            frame = frame[frame["season"].between(2023, 2026)].copy()
            frame = frame.sort_values(["competition", "season"])
            st.session_state["edge_lineup_coverage"] = frame
            st.success(
                f"Consulta terminada. {len(frame)} combinaciones competición-temporada recibidas."
            )
    except Exception as exc:
        st.error(f"No se pudo consultar API-Football: {exc}")
        st.caption(
            "No se modificó ningún dato. Un error de autenticación, límite o conexión "
            "no se debe interpretar como cobertura inexistente."
        )

frame = st.session_state.get("edge_lineup_coverage")
if frame is not None and not frame.empty:
    st.markdown("### Cobertura declarada por API-Football")
    display = frame.rename(columns={
        "competition_code": "Código EDGE",
        "competition": "Competición",
        "api_league_id": "ID API",
        "season": "Temporada",
        "start": "Inicio",
        "end": "Fin",
        "current": "Actual",
        "lineups": "Alineaciones",
        "events": "Eventos",
        "statistics_fixtures": "Estadísticas partido",
        "statistics_players": "Estadísticas jugador",
        "injuries": "Lesiones",
        "players": "Datos jugadores",
    })
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.markdown("### Resumen")
    c1, c2, c3 = st.columns(3)
    c1.metric("Temporadas revisadas", len(frame))
    c2.metric("Con alineaciones", int(frame["lineups"].sum()))
    c3.metric("Con lesiones", int(frame["injuries"].sum()))
    st.warning(
        "Importante: coverage=True indica disponibilidad general de esa función para la "
        "competición/temporada; no garantiza que cada partido tenga alineación o lesión. "
        "El siguiente paso será probar fixtures reales y medir cobertura efectiva antes "
        "de cruzar datos con el historial."
    )
else:
    st.caption("Todavía no hay una consulta de cobertura en esta sesión.")
