"""Ficha individual de partido para EDGE V2."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from live_data import has_confirmed_final_score, load_live_matches, load_sync_state

st.set_page_config(page_title="EDGE V2 | Ficha del partido", page_icon="📋", layout="wide")


def setting(name):
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:
        return None


st.title("📋 Ficha del partido")
st.caption("Detalle individual basado exclusivamente en registros recibidos por las fuentes conectadas.")
token = setting("GITHUB_TOKEN")
branch = setting("GITHUB_BRANCH") or "edge-v2-development"
if branch != "edge-v2-development":
    st.error("Protección activa: esta ficha solo consulta edge-v2-development.")
    st.stop()

try:
    with st.spinner("Cargando partidos..."):
        records = load_live_matches(token, branch)
        sync_state = load_sync_state(token, branch)
except Exception as exc:
    st.error(f"No se pudo cargar la información: {exc}")
    st.stop()

if not records:
    st.warning("Aún no hay partidos disponibles en el calendario incremental.")
    st.stop()

df = pd.DataFrame(records)
for col in ("kickoff_utc", "home_score", "away_score", "status", "sport",
            "competition", "country", "source", "source_match_id",
            "source_updated_at", "retrieved_at", "home_team", "away_team",
            "venue", "season"):
    if col not in df.columns:
        df[col] = ""

df["kickoff_dt"] = pd.to_datetime(df["kickoff_utc"], utc=True, errors="coerce")
df["kickoff_mexico"] = df["kickoff_dt"].dt.tz_convert(ZoneInfo("America/Mexico_City"))
df["match_label"] = (
    df["home_team"].astype(str) + " vs " + df["away_team"].astype(str)
    + " · " + df["kickoff_mexico"].dt.strftime("%d/%m %H:%M").fillna("fecha no disponible")
    + " · " + df["competition"].astype(str)
)
df = df.sort_values("kickoff_dt", ascending=True, na_position="last")

c1, c2, c3 = st.columns(3)
c1.metric("Partidos disponibles", len(df))
c2.metric("Fútbol", int((df["sport"] == "football").sum()))
c3.metric("Baloncesto", int((df["sport"] == "basketball").sum()))

with st.expander("Sincronización y procedencia", expanded=False):
    st.write("Última sincronización:", sync_state.get("last_successful_sync", "No disponible"))
    st.write("Ventana consultada:", sync_state.get("last_window", {}))
    st.caption("Cada registro conserva su fuente, identificador y marcas de tiempo.")

sports = ["Todos"] + sorted(x for x in df["sport"].dropna().astype(str).unique() if x)
sport_choice = st.selectbox("Deporte", sports)
competitions = ["Todas"] + sorted(x for x in df["competition"].dropna().astype(str).unique() if x)
competition_choice = st.selectbox("Competición", competitions)
search = st.text_input("Buscar equipo")

filtered = df.copy()
if sport_choice != "Todos":
    filtered = filtered[filtered["sport"] == sport_choice]
if competition_choice != "Todas":
    filtered = filtered[filtered["competition"] == competition_choice]
if search.strip():
    mask = (
        filtered["home_team"].astype(str).str.contains(search.strip(), case=False, na=False)
        | filtered["away_team"].astype(str).str.contains(search.strip(), case=False, na=False)
    )
    filtered = filtered[mask]

if filtered.empty:
    st.info("No hay partidos que coincidan con esos filtros.")
    st.stop()

selected_key = st.selectbox(
    "Selecciona un partido para abrir su ficha",
    filtered["record_key"].tolist(),
    format_func=lambda key: filtered.loc[filtered["record_key"] == key, "match_label"].iloc[0],
)
match = filtered.loc[filtered["record_key"] == selected_key].iloc[0]

st.divider()
st.subheader(f"{match['home_team']}  vs  {match['away_team']}")
st.caption(" · ".join(x for x in [str(match["competition"]), str(match["country"]), str(match["season"])] if x))

kickoff = match["kickoff_mexico"]
left, center, right = st.columns([2, 1, 2])
with left:
    st.markdown("### " + str(match["home_team"]))
with center:
    if has_confirmed_final_score(match["status"]) and str(match["home_score"]).strip() and str(match["away_score"]).strip():
        st.markdown("## " + str(match["home_score"]) + " - " + str(match["away_score"]))
    else:
        st.markdown("## VS")
with right:
    st.markdown("### " + str(match["away_team"]))

status = str(match["status"] or "UNKNOWN").upper()
if status in {"CANCELLED", "POSTPONED"}:
    st.warning(f"Estado del encuentro: {status}. No se interpreta el marcador como resultado.")
elif has_confirmed_final_score(status):
    st.success("Encuentro finalizado según el estado reportado por la fuente.")
else:
    st.info(f"Estado reportado por la fuente: {status}. El resultado todavía no se considera final.")

a, b, c = st.columns(3)
a.metric("Fecha y hora (México)", kickoff.strftime("%d/%m/%Y %H:%M") if pd.notna(kickoff) else "No disponible")
b.metric("Deporte", "Fútbol" if match["sport"] == "football" else "Baloncesto" if match["sport"] == "basketball" else str(match["sport"]))
c.metric("Sede", str(match["venue"]) if str(match["venue"]).strip() else "No informada")

st.markdown("#### Procedencia y control de datos")
details = [
    {"Campo": "Proveedor", "Valor": match["source"]},
    {"Campo": "ID del partido en la fuente", "Valor": match["source_match_id"]},
    {"Campo": "Actualización del proveedor (UTC)", "Valor": match["source_updated_at"] or "No informada"},
    {"Campo": "Registro recibido por EDGE (UTC)", "Valor": match["retrieved_at"] or "No informado"},
    {"Campo": "Inicio original (UTC)", "Valor": match["kickoff_utc"] or "No informado"},
]
st.dataframe(pd.DataFrame(details), use_container_width=True, hide_index=True)

st.markdown("#### Análisis y pronóstico")
st.warning(
    "Pronóstico no disponible todavía para este encuentro. EDGE no debe convertir "
    "datos ausentes en estadísticas estimadas ni mostrar probabilidades sin una "
    "muestra histórica comparable, validada y anterior al inicio del partido."
)
st.caption(
    "La siguiente fase conectará forma reciente, rendimiento local/visitante, "
    "fuerza de competición, descanso y disponibilidad de jugadores cuando existan "
    "fuentes verificables. Las cuotas se mostrarán solo si se recibe una cotización "
    "real con proveedor y hora de captura."
)
