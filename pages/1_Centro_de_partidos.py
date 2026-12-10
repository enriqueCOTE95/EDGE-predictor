import os
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from live_data import has_confirmed_final_score, load_live_matches, load_sync_state, load_prediction_ledger

st.set_page_config(page_title="EDGE V2 | Centro de partidos", page_icon="⚽", layout="wide")
st.title("🏟️ Centro de partidos")
st.caption("Calendario y resultados recibidos por el sincronizador independiente de EDGE V2.")
st.info("Esta pantalla consulta exclusivamente el calendario incremental. No modifica ni utiliza el histórico protegido.")

def setting(name):
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:
        return None

token = setting("GITHUB_TOKEN")
branch = setting("GITHUB_BRANCH") or "edge-v2-development"
if branch != "edge-v2-development":
    st.error("Protección activa: esta pantalla solo puede consultar la rama edge-v2-development.")
    st.stop()

try:
    with st.spinner("Cargando calendario EDGE..."):
        records = load_live_matches(token, branch)
        state = load_sync_state(token, branch)
        prediction_records = load_prediction_ledger(token, branch)
except Exception as exc:
    st.error(f"No se pudo cargar el calendario: {exc}")
    st.stop()

if not records:
    st.warning("Todavía no hay partidos sincronizados. El calendario aparecerá aquí después de la primera ejecución válida del sincronizador.")
    st.caption("La consulta no se considera una sincronización y no consume cuota de los proveedores deportivos.")
    st.stop()

df = pd.DataFrame(records)
for col in ("kickoff_utc", "home_score", "away_score"):
    if col not in df.columns:
        df[col] = ""
df["kickoff_dt"] = pd.to_datetime(df["kickoff_utc"], utc=True, errors="coerce")
df["Hora México"] = df["kickoff_dt"].dt.tz_convert(ZoneInfo("America/Mexico_City")).dt.strftime("%d/%m/%Y %H:%M")
df["Deporte"] = df.get("sport", "").map({"football": "Fútbol", "basketball": "Baloncesto"}).fillna(df.get("sport", ""))
df["Partido"] = df.get("home_team", "") + " vs " + df.get("away_team", "")
df["Marcador"] = df.apply(
    lambda r: (
        f"{r['home_score']} - {r['away_score']}"
        if has_confirmed_final_score(r.get("status"))
        and str(r["home_score"]).strip()
        and str(r["away_score"]).strip()
        else "—"
    ),
    axis=1,
)

prediction_df = pd.DataFrame(prediction_records)
prediction_status = (
    prediction_df["snapshot_status"].astype(str).str.upper()
    if not prediction_df.empty and "snapshot_status" in prediction_df.columns
    else pd.Series(dtype=str)
)
pending_count = int((prediction_status == "PENDING").sum())
evaluated_count = int((prediction_status == "EVALUATED").sum())
void_count = int((prediction_status == "VOID").sum())

c1, c2, c3, c4 = st.columns(4)
c1.metric("Partidos en calendario", len(df))
c2.metric("Fútbol", int((df["sport"] == "football").sum()))
c3.metric("Baloncesto", int((df["sport"] == "basketball").sum()))
c4.metric("Pronósticos guardados", len(prediction_records))
if prediction_records:
    st.caption(
        f"Seguimiento EDGE: {pending_count} pendientes · "
        f"{evaluated_count} evaluados · {void_count} anulados."
    )
    generated = (
        pd.to_datetime(prediction_df["generated_at_utc"], utc=True, errors="coerce").max()
        if "generated_at_utc" in prediction_df.columns else pd.NaT
    )
    if pd.notna(generated):
        st.caption(f"Última fotografía guardada: {generated.strftime('%d/%m/%Y %H:%M UTC')}.")
else:
    st.caption("Todavía no hay fotografías de pronósticos guardadas.")

# Cartera diaria: utiliza exclusivamente snapshots persistidos antes del inicio.
st.subheader("📅 Cartera diaria de pronósticos")
st.caption("Pronósticos guardados por EDGE antes del partido. Las probabilidades son estimaciones del modelo, no garantías ni recomendaciones de apuesta.")

if prediction_df.empty or not {"kickoff_utc", "snapshot_status"}.issubset(prediction_df.columns):
    st.info("Todavía no hay pronósticos guardados para mostrar en la cartera.")
else:
    portfolio = prediction_df.copy()
    portfolio["kickoff_dt"] = pd.to_datetime(portfolio["kickoff_utc"], utc=True, errors="coerce")
    portfolio["kickoff_local"] = portfolio["kickoff_dt"].dt.tz_convert(ZoneInfo("America/Mexico_City"))
    now_local = datetime.now(ZoneInfo("America/Mexico_City"))
    today_local = now_local.date()
    portfolio["kickoff_day"] = portfolio["kickoff_local"].dt.date
    portfolio["snapshot_status"] = portfolio["snapshot_status"].astype(str).str.upper()
    upcoming = portfolio[
        (portfolio["snapshot_status"] == "PENDING")
        & portfolio["kickoff_local"].notna()
        & (portfolio["kickoff_local"] >= now_local)
    ].sort_values("kickoff_local")

    today_games = upcoming[upcoming["kickoff_day"] == today_local]
    future_games = upcoming[upcoming["kickoff_day"] > today_local]
    st.markdown("#### 🔴 Hoy")
    if today_games.empty:
        st.info("No hay pronósticos pendientes guardados para el resto del día.")
    else:
        st.caption(f"{len(today_games)} partidos con pronóstico guardado.")
        day_frames = [(today_local, today_games)]

    if not today_games.empty:
        day_frames = [(today_local, today_games)]
    else:
        day_frames = []
    for day, games in day_frames:
        for _, game in games.iterrows():
            local_time = game["kickoff_local"].strftime("%H:%M")
            with st.container(border=True):
                st.markdown(f"**{local_time} · {game.get('competition', 'Competición')}**")
                st.markdown(f"### {game.get('home_team', 'Local')} vs {game.get('away_team', 'Visitante')}")
                p1, px, p2 = st.columns(3)
                p1.metric("Local", f"{float(game.get('home_win', 0)):.1%}")
                px.metric("Empate", f"{float(game.get('draw', 0)):.1%}")
                p2.metric("Visitante", f"{float(game.get('away_win', 0)):.1%}")
                try:
                    markets = json.loads(game.get("total_goals_markets_json") or "{}")
                except (TypeError, ValueError):
                    markets = {}
                try:
                    top_scores = json.loads(game.get("top_scorelines_json") or "[]")
                except (TypeError, ValueError):
                    top_scores = []
                btts_yes = float(game.get("btts_yes", 0))
                st.caption(f"Ambos anotan: Sí {btts_yes:.1%} · No {1-btts_yes:.1%} · Goles esperados: {float(game.get('expected_total', 0)):.2f}")
                market_cols = st.columns(4)
                for idx, line in enumerate(("1.5", "2.5", "3.5", "4.5")):
                    values = markets.get(line, {})
                    if values:
                        over = float(values.get("over", 0))
                        under = float(values.get("under", 0))
                        market_cols[idx].metric(f"Total {line}", f"Over {over:.0%}", f"Under {under:.0%}")
                if top_scores:
                    score_text = " · ".join(
                        f"{int(x.get('home', 0))}-{int(x.get('away', 0))} ({float(x.get('probability', 0)):.1%})"
                        for x in top_scores[:3]
                    )
                    st.caption(f"Marcadores más probables: {score_text}")

    st.markdown("#### Próximos días")
    if future_games.empty:
        st.info("No hay más pronósticos futuros guardados por el momento.")
    else:
        for day, games in future_games.groupby("kickoff_day", sort=True):
            day_label = f"{['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'][day.weekday()]} {day.day} de {['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'][day.month - 1]}"
            with st.expander(f"{day_label} · {len(games)} partidos", expanded=(day == future_games['kickoff_day'].min())):
                for _, game in games.iterrows():
                    local_time = game["kickoff_local"].strftime("%H:%M")
                    with st.container(border=True):
                        st.markdown(f"**{local_time} · {game.get('competition', 'Competición')}**")
                        st.markdown(f"**{game.get('home_team', 'Local')} vs {game.get('away_team', 'Visitante')}**")
                        p1, px, p2 = st.columns(3)
                        p1.metric("Local", f"{float(game.get('home_win', 0)):.1%}")
                        px.metric("Empate", f"{float(game.get('draw', 0)):.1%}")
                        p2.metric("Visitante", f"{float(game.get('away_win', 0)):.1%}")
                        try:
                            markets = json.loads(game.get("total_goals_markets_json") or "{}")
                        except (TypeError, ValueError):
                            markets = {}
                        btts_yes = float(game.get("btts_yes", 0))
                        st.caption(f"Ambos anotan Sí {btts_yes:.1%} / No {1-btts_yes:.1%} · Goles esperados {float(game.get('expected_total', 0)):.2f}")
                        market_cols = st.columns(4)
                        for idx, line in enumerate(("1.5", "2.5", "3.5", "4.5")):
                            values = markets.get(line, {})
                            if values:
                                over = float(values.get("over", 0))
                                under = float(values.get("under", 0))
                                market_cols[idx].metric(f"Total {line}", f"Over {over:.0%}", f"Under {under:.0%}")

    evaluated = portfolio[portfolio["snapshot_status"].isin(["EVALUATED", "VOID"])].copy()
    with st.expander(f"Seguimiento de pronósticos anteriores · {len(evaluated)}", expanded=False):
        if evaluated.empty:
            st.caption("Aún no hay pronósticos anteriores evaluados o anulados.")
        else:
            evaluated["Fecha"] = evaluated["kickoff_local"].dt.strftime("%d/%m/%Y %H:%M")
            show_cols = [x for x in ("Fecha", "competition", "home_team", "away_team", "snapshot_status", "actual_home_score", "actual_away_score") if x in evaluated.columns]
            st.dataframe(evaluated[show_cols].sort_values("Fecha", ascending=False), use_container_width=True, hide_index=True)

with st.expander("Estado de la última sincronización", expanded=True):
    if state:
        st.write("Último intento:", state.get("last_attempt", "No disponible"))
        window = state.get("last_window") or {}
        st.write("Ventana consultada:", f"{window.get('from', '—')} a {window.get('to', '—')}")
        st.write("Registros nuevos:", state.get("records_added", "—"))
        st.write("Registros actualizados:", state.get("records_updated", "—"))
        if state.get("partial_failure"):
            st.warning("La última ejecución tuvo al menos una fuente con error. Revisa el detalle por proveedor.")
        st.json(state.get("sources", {}))
    else:
        st.caption("Aún no existe información de estado.")

sports = ["Todos"] + sorted(df["Deporte"].dropna().unique().tolist())
selected_sport = st.selectbox("Deporte", sports)
statuses = ["Todos"] + sorted(df["status"].dropna().unique().tolist())
selected_status = st.selectbox("Estado", statuses)
teams = sorted(set(df["home_team"].dropna().tolist() + df["away_team"].dropna().tolist()))
team_query = st.text_input("Buscar equipo")
filtered = df.copy()
if selected_sport != "Todos":
    filtered = filtered[filtered["Deporte"] == selected_sport]
if selected_status != "Todos":
    filtered = filtered[filtered["status"] == selected_status]
if team_query.strip():
    filtered = filtered[filtered["Partido"].str.contains(team_query.strip(), case=False, na=False)]

filtered = filtered.sort_values("kickoff_dt", na_position="last")
st.subheader(f"Partidos ({len(filtered)})")
columns = ["Hora México", "Deporte", "competition", "country", "Partido", "Marcador", "status", "source"]
available = [col for col in columns if col in filtered.columns]
st.dataframe(filtered[available], use_container_width=True, hide_index=True)
st.caption("Los registros de proveedores distintos se mantienen separados hasta resolver de forma fiable la identidad del partido. Los datos ausentes no se sustituyen por estimaciones.")
