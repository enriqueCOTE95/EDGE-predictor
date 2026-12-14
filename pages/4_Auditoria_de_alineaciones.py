import pandas as pd
import requests
import streamlit as st

from lineup_data_audit import COMPETITIONS, fetch_competition_coverage

st.set_page_config(page_title="EDGE V2 | Cobertura de alineaciones", page_icon="🧩", layout="wide")

from navigation_ui import render_back_to_top
render_back_to_top()

st.markdown("""
<style>
/* EDGE compact mobile-first: reduce typography, vertical rhythm and card height. */
.block-container {padding-top: 1.15rem !important; padding-bottom: 1rem !important; max-width: 1500px;}
html, body, [class*="css"] {font-size: 13px !important;}
[data-testid="stAppViewContainer"] .main .block-container {gap: .45rem !important;}
h1 {font-size: 1.45rem !important; line-height: 1.2 !important; margin: 0 0 .35rem 0 !important;}
h2 {font-size: 1.18rem !important; line-height: 1.2 !important; margin: .55rem 0 .25rem 0 !important;}
h3 {font-size: 1.02rem !important; line-height: 1.2 !important; margin: .35rem 0 .2rem 0 !important;}
p, label, li, [data-testid="stCaptionContainer"], [data-testid="stMarkdownContainer"] {font-size: .82rem !important; line-height: 1.28 !important;}
[data-testid="stMetric"] {padding: 5px 7px !important; min-height: 0 !important; gap: 1px !important;}
[data-testid="stMetricLabel"] {font-size: .72rem !important; line-height: 1.15 !important;}
[data-testid="stMetricValue"] {font-size: 1.08rem !important; line-height: 1.15 !important;}
[data-testid="stMetricDelta"] {font-size: .68rem !important;}
[data-testid="stVerticalBlock"] {gap: .42rem !important;}
[data-testid="stHorizontalBlock"] {gap: .45rem !important;}
div[data-testid="stVerticalBlockBorderWrapper"] {padding: .48rem .58rem !important; border-radius: 9px !important;}
[data-testid="stExpander"] details summary {padding: .35rem .55rem !important; font-size: .82rem !important;}
[data-testid="stSelectbox"] label, [data-testid="stTextInput"] label {font-size: .78rem !important;}
[data-testid="stDataFrame"] {font-size: .76rem !important;}
.stButton button {min-height: 2rem !important; padding: .25rem .55rem !important; font-size: .8rem !important;}
hr {margin: .4rem 0 !important;}
@media (max-width: 700px) {
  .block-container {padding-left: .65rem !important; padding-right: .65rem !important;}
  h1 {font-size: 1.25rem !important;}
  h2 {font-size: 1.05rem !important;}
  [data-testid="stMetricValue"] {font-size: .98rem !important;}
  [data-testid="stMetric"] {padding: 4px 5px !important;}
}
</style>
""", unsafe_allow_html=True)


def test_api_football_auth():
    """Prueba /status desde esta página sin depender de imports de api_client."""
    try:
        api_key = st.secrets.get("API_SPORTS_KEY")
    except Exception as exc:
        return {
            "ok": False,
            "kind": "secret_error",
            "message": f"Streamlit no pudo leer API_SPORTS_KEY ({type(exc).__name__}).",
        }

    if not isinstance(api_key, str) or not api_key.strip():
        return {
            "ok": False,
            "kind": "missing_secret",
            "message": "No se encontró una clave no vacía llamada API_SPORTS_KEY.",
        }

    try:
        response = requests.get(
            "https://v3.football.api-sports.io/status",
            headers={"x-apisports-key": api_key.strip()},
            timeout=20,
        )
    except requests.RequestException as exc:
        return {
            "ok": False,
            "kind": "connection_error",
            "message": f"No se pudo conectar con API-Football ({type(exc).__name__}).",
        }

    try:
        payload = response.json()
    except ValueError:
        return {
            "ok": False,
            "kind": "invalid_response",
            "http_status": response.status_code,
            "message": "API-Football respondió con un formato no JSON.",
        }

    errors = payload.get("errors") or {}
    if response.status_code >= 400 or errors:
        error_text = str(errors).lower()
        if "token" in error_text or response.status_code in (401, 403):
            kind = "authentication_rejected"
            message = "API-Football rechazó la clave enviada. Aún no podemos afirmar si está revocada o si hay otro problema de cuenta/configuración."
        elif response.status_code == 429:
            kind = "rate_limited"
            message = "La API recibió la solicitud, pero se alcanzó el límite de consultas."
        else:
            kind = "api_error"
            message = f"API-Football devolvió HTTP {response.status_code}: {errors or 'error sin detalle'}."
        return {
            "ok": False,
            "kind": kind,
            "http_status": response.status_code,
            "message": message,
        }

    data = payload.get("response") or {}
    requests_info = data.get("requests") or {}
    subscription = data.get("subscription") or {}
    return {
        "ok": True,
        "kind": "authenticated",
        "http_status": response.status_code,
        "message": "API-Football reconoció la clave: autenticación correcta.",
        "requests_current": requests_info.get("current"),
        "requests_limit": requests_info.get("limit_day"),
        "plan": subscription.get("plan"),
    }


st.title("🧩 Auditoría de alineaciones y ausencias")
st.caption("Consulta de cobertura de API-Football para las 13 competiciones del historial EDGE.")

st.info(
    "Primero comprueba la autenticación con una sola solicitud al endpoint /status. "
    "Esta prueba no modifica datos ni consume las 13 consultas de cobertura."
)

st.markdown("### 1. Comprobar conexión y autenticación")
if st.button("Probar conexión con API-Football", type="primary"):
    with st.spinner("Comprobando autenticación..."):
        st.session_state["edge_api_connection_test"] = test_api_football_auth()

connection = st.session_state.get("edge_api_connection_test")
if connection:
    if connection["ok"]:
        st.success(connection["message"])
        st.caption(f"Respuesta HTTP: {connection['http_status']}")
        if connection.get("plan"):
            st.write(f"Plan reportado por API-Football: {connection['plan']}")
        if connection.get("requests_current") is not None:
            st.write(
                f"Consultas utilizadas hoy: {connection['requests_current']} / "
                f"{connection.get('requests_limit', 'no informado')}"
            )
    else:
        st.error(connection["message"])
        st.caption(f"Diagnóstico: {connection['kind']}")
        if connection.get("http_status") is not None:
            st.caption(f"Respuesta HTTP: {connection['http_status']}")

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
        "coverage=True indica disponibilidad general para la competición/temporada; "
        "no garantiza que cada partido tenga alineación o lesión. Antes de cruzar datos "
        "con el histórico probaremos fixtures reales."
    )
else:
    st.caption("Todavía no hay una consulta de cobertura en esta sesión.")
