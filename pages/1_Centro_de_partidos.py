import os
import json
import calendar as pycalendar
from datetime import datetime, date
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from live_data import has_confirmed_final_score, load_live_matches, load_sync_state, load_prediction_ledger

st.set_page_config(page_title="EDGE V2 | Centro de partidos", page_icon="⚽", layout="wide")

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
df["kickoff_local"] = df["kickoff_dt"].dt.tz_convert(ZoneInfo("America/Mexico_City"))
df["kickoff_day"] = df["kickoff_local"].dt.date
df["Hora México"] = df["kickoff_local"].dt.strftime("%d/%m/%Y %H:%M")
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
st.caption("Selecciona un día para consultar los partidos y mercados guardados antes de cada encuentro. Las probabilidades son estimaciones del modelo, no garantías.")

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

    if upcoming.empty:
        st.info("No hay pronósticos pendientes para partidos futuros.")
    else:
        daily_counts = upcoming.groupby("kickoff_day").size().to_dict()
        available_days = sorted(daily_counts)
        default_day = today_local if today_local in available_days else available_days[0]
        day_labels = {
            day: (
                f"{['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'][day.weekday()]} "
                f"{day.day} de {['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'][day.month - 1]}"
            )
            for day in available_days
        }
        selected_day = st.selectbox(
            "Consultar cartera del día",
            options=available_days,
            index=available_days.index(default_day),
            format_func=lambda day: f"{day_labels[day].capitalize()} · {daily_counts[day]} partidos",
            key="edge_portfolio_day",
        )
        selected_games = upcoming[upcoming["kickoff_day"] == selected_day]
        st.markdown(f"#### {day_labels[selected_day].capitalize()}")
        st.caption(f"{len(selected_games)} pronósticos pendientes · Horario de Ciudad de México")

        # Radar: ordena probabilidades estimadas, sin confundir probabilidad alta con valor.
        radar_rows = []
        for _, game in selected_games.iterrows():
            match_name = f"{game.get('home_team', 'Local')} vs {game.get('away_team', 'Visitante')}"
            kickoff_label = game["kickoff_local"].strftime("%H:%M")
            for market_name, probability in (
                ("Victoria local", game.get("home_win")),
                ("Empate", game.get("draw")),
                ("Victoria visitante", game.get("away_win")),
                ("Ambos anotan · Sí", game.get("btts_yes")),
                ("Ambos anotan · No", game.get("btts_no")),
            ):
                try:
                    value = float(probability)
                    if 0 <= value <= 1:
                        radar_rows.append({
                            "Hora": kickoff_label, "Partido": match_name,
                            "Mercado": market_name, "Probabilidad EDGE": value,
                        })
                except (TypeError, ValueError):
                    pass
            try:
                goal_markets = json.loads(game.get("total_goals_markets_json") or "{}")
            except (TypeError, ValueError):
                goal_markets = {}
            for line, values in goal_markets.items():
                for side, key in (("Over", "over"), ("Under", "under")):
                    try:
                        value = float(values.get(key))
                        if 0 <= value <= 1:
                            radar_rows.append({
                                "Hora": kickoff_label, "Partido": match_name,
                                "Mercado": f"{side} {line}", "Probabilidad EDGE": value,
                            })
                    except (TypeError, ValueError, AttributeError):
                        pass
        if radar_rows:
            radar = pd.DataFrame(radar_rows).sort_values(
                "Probabilidad EDGE", ascending=False
            ).head(10)
            st.markdown("**🔎 Radar de mercados · 10 probabilidades más altas**")
            radar["Probabilidad EDGE"] = radar["Probabilidad EDGE"].map(lambda value: f"{value:.1%}")
            st.dataframe(radar, use_container_width=True, hide_index=True)
            st.caption(
                "Ordenado por probabilidad estimada del modelo. No es una clasificación de valor: "
                "sin cuotas reales verificadas no calculamos ventaja, EV ni rentabilidad."
            )

        for _, game in selected_games.iterrows():
            local_time = game["kickoff_local"].strftime("%H:%M")
            competition = game.get("competition", "Competición")
            with st.container(border=True):
                st.markdown(f"**{local_time} · {competition}**")
                st.markdown(f"**{game.get('home_team', 'Local')} vs {game.get('away_team', 'Visitante')}**")
                # Tablas compactas para conservar el formato horizontal también en móvil.
                st.dataframe(
                    pd.DataFrame([{
                        "1 · Local": f"{float(game.get('home_win', 0)):.1%}",
                        "X · Empate": f"{float(game.get('draw', 0)):.1%}",
                        "2 · Visita": f"{float(game.get('away_win', 0)):.1%}",
                    }]),
                    use_container_width=True,
                    hide_index=True,
                    height=78,
                )
                # Doble oportunidad y empate no acción derivadas del 1X2 guardado.
                try:
                    dc_values = {
                        "1X": float(game.get("double_chance_1x", float(game.get("home_win", 0)) + float(game.get("draw", 0)))),
                        "X2": float(game.get("double_chance_x2", float(game.get("draw", 0)) + float(game.get("away_win", 0)))),
                        "12": float(game.get("double_chance_12", float(game.get("home_win", 0)) + float(game.get("away_win", 0)))),
                    }
                    p_home = float(game.get("home_win", 0) or 0)
                    p_away = float(game.get("away_win", 0) or 0)
                    decisive_total = p_home + p_away
                    decisive = float(game.get("dnb_home_win_if_decisive") or (p_home / decisive_total if decisive_total else 0))
                    decisive_away = float(game.get("dnb_away_win_if_decisive") or (p_away / decisive_total if decisive_total else 0))
                    st.dataframe(
                        pd.DataFrame([{
                            "Doble oportunidad 1X": f"{dc_values['1X']:.1%}",
                            "Doble oportunidad X2": f"{dc_values['X2']:.1%}",
                            "Doble oportunidad 12": f"{dc_values['12']:.1%}",
                        }]),
                        use_container_width=True, hide_index=True, height=78,
                    )
                    st.dataframe(
                        pd.DataFrame([{
                            "Empate no acción · Local": f"{decisive:.1%}",
                            "Empate no acción · Visita": f"{decisive_away:.1%}",
                        }]),
                        use_container_width=True, hide_index=True, height=78,
                    )
                except (TypeError, ValueError):
                    st.caption("Mercados derivados no disponibles en esta fotografía.")
                try:
                    markets = json.loads(game.get("total_goals_markets_json") or "{}")
                except (TypeError, ValueError):
                    markets = {}
                btts_yes = float(game.get("btts_yes", 0))
                expected_total = float(game.get("expected_total", 0))
                st.dataframe(
                    pd.DataFrame([{
                        "Ambos anotan · Sí": f"{btts_yes:.0%}",
                        "Ambos anotan · No": f"{1-btts_yes:.0%}",
                        "Goles esperados": f"{expected_total:.2f}",
                    }]),
                    use_container_width=True,
                    hide_index=True,
                    height=78,
                )
                st.markdown("**Goles · comparativa Over / Under**")
                market_lines = [line for line in ("0.5", "1.5", "2.5", "3.5", "4.5", "5.5", "6.5") if line in markets]
                if market_lines:
                    goals_table = pd.DataFrame([
                        {
                            "Línea": f"{line}",
                            "Over": f"{float(markets[line].get('over', 0)):.0%}",
                            "Under": f"{float(markets[line].get('under', 0)):.0%}",
                        }
                        for line in market_lines
                    ])
                    st.dataframe(
                        goals_table,
                        use_container_width=True,
                        hide_index=True,
                        height= min(270, 38 + 35 * len(goals_table)),
                    )
                else:
                    st.caption("El registro no contiene líneas de goles para este partido.")
                try:
                    top_scores = json.loads(game.get("top_scorelines_json") or "[]")
                except (TypeError, ValueError):
                    top_scores = []
                if top_scores:
                    st.markdown("**Marcadores probables · comparativa**")
                    score_items = top_scores[:5]
                    st.dataframe(
                        pd.DataFrame([{
                            f"{int(item.get('home', 0))}-{int(item.get('away', 0))}": f"{float(item.get('probability', 0)):.1%}"
                            for item in score_items
                        }]),
                        use_container_width=True,
                        hide_index=True,
                        height=78,
                    )

        st.markdown("#### Agenda de próximos días")
        later_days = [day for day in available_days if day != selected_day]
        if not later_days:
            st.caption("No hay otras fechas futuras con pronósticos guardados.")
        else:
            agenda_rows = []
            for day in later_days:
                day_games = upcoming[upcoming["kickoff_day"] == day]
                agenda_rows.append({
                    "Fecha": day_labels[day].capitalize(),
                    "Partidos": len(day_games),
                    "Primer partido": day_games.iloc[0]["kickoff_local"].strftime("%H:%M"),
                    "Último partido": day_games.iloc[-1]["kickoff_local"].strftime("%H:%M"),
                })
            st.dataframe(pd.DataFrame(agenda_rows), use_container_width=True, hide_index=True)

    evaluated = portfolio[portfolio["snapshot_status"].isin(["EVALUATED", "VOID"])].copy()
    with st.expander(f"Seguimiento de pronósticos anteriores · {len(evaluated)}", expanded=False):
        if evaluated.empty:
            st.caption("Aún no hay pronósticos anteriores evaluados o anulados.")
        else:
            evaluated["Fecha"] = evaluated["kickoff_local"].dt.strftime("%d/%m/%Y %H:%M")
            show_cols = [col for col in ("Fecha", "competition", "home_team", "away_team", "snapshot_status", "actual_home_score", "actual_away_score") if col in evaluated.columns]
            st.dataframe(evaluated[show_cols].sort_values("Fecha", ascending=False), use_container_width=True, hide_index=True)

with st.expander("Estado de la última sincronización", expanded=False):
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

# Centro de partidos: la vista inicial es HOY; el calendario permite consultar cualquier fecha.
from calendar_filters import filter_calendar_matches

now_utc = pd.Timestamp.now(tz="UTC")
now_local = now_utc.tz_convert(ZoneInfo("America/Mexico_City"))
today_local = now_local.date()

filter_col1, filter_col2 = st.columns([1, 1])
with filter_col1:
    sports = ["Todos"] + sorted(df["Deporte"].dropna().unique().tolist())
    selected_sport = st.selectbox("Deporte", sports, key="center_sport")
with filter_col2:
    team_query = st.text_input("Buscar equipo", key="center_team_search")

filtered = df.copy()
if selected_sport != "Todos":
    filtered = filtered[filtered["Deporte"] == selected_sport]
if team_query.strip():
    filtered = filtered[filtered["Partido"].str.contains(team_query.strip(), case=False, na=False)]

# Calendario mensual interactivo. Los días muestran cuántos partidos hay
# después de aplicar los filtros de deporte y equipo.
def activate_calendar_date():
    st.session_state["center_match_view"] = "Calendario"

def choose_calendar_day(day_value):
    st.session_state["center_calendar_date"] = day_value
    st.session_state["center_match_view"] = "Calendario"
    st.session_state["edge_calendar_month"] = day_value.replace(day=1)

def shift_calendar_month(delta):
    current = st.session_state.get("edge_calendar_month", today_local.replace(day=1))
    month_index = current.year * 12 + current.month - 1 + delta
    year, month_zero = divmod(month_index, 12)
    st.session_state["edge_calendar_month"] = date(year, month_zero + 1, 1)

st.session_state.setdefault("edge_calendar_month", today_local.replace(day=1))
st.markdown("### 📅 Calendario de partidos")
date_col, help_col = st.columns([1.15, 2])
with date_col:
    selected_date = st.date_input(
        "Fecha seleccionada",
        value=st.session_state.get("center_calendar_date", today_local),
        format="DD/MM/YYYY",
        key="center_calendar_date",
        on_change=activate_calendar_date,
    )
with help_col:
    st.caption("Selecciona un día en el calendario mensual o escribe la fecha. Cada número indica cuántos partidos hay disponibles con los filtros actuales.")

month_value = st.session_state["edge_calendar_month"]
month_names = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
               "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
nav_left, month_title, nav_right = st.columns([1, 4, 1])
with nav_left:
    st.button("‹ Anterior", key="edge_calendar_prev", on_click=shift_calendar_month, args=(-1,), use_container_width=True)
with month_title:
    st.markdown(f"**{month_names[month_value.month - 1].capitalize()} {month_value.year}**")
with nav_right:
    st.button("Siguiente ›", key="edge_calendar_next", on_click=shift_calendar_month, args=(1,), use_container_width=True)

weekday_names = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
weekday_cols = st.columns(7)
for col, weekday in zip(weekday_cols, weekday_names):
    col.markdown(f"<div style='text-align:center;font-size:.72rem;font-weight:600'>{weekday}</div>", unsafe_allow_html=True)

counts_by_day = filtered.groupby("kickoff_day").size().to_dict()
for week_index, week in enumerate(pycalendar.monthcalendar(month_value.year, month_value.month)):
    week_cols = st.columns(7)
    for col, day_number in zip(week_cols, week):
        if day_number == 0:
            col.markdown("<div style='height:2.6rem'></div>", unsafe_allow_html=True)
            continue
        calendar_day = date(month_value.year, month_value.month, day_number)
        count = int(counts_by_day.get(calendar_day, 0))
        is_selected = calendar_day == selected_date
        label = f"{'● ' if is_selected else ''}{day_number}\n{count} partidos" if count else f"{'● ' if is_selected else ''}{day_number}\n—"
        col.button(
            label,
            key=f"edge_calendar_day_{calendar_day.isoformat()}",
            on_click=choose_calendar_day,
            args=(calendar_day,),
            use_container_width=True,
            type="primary" if is_selected else "secondary",
        )


view = st.segmented_control(
    "Partidos",
    options=["Hoy", "En vivo", "Próximos", "Calendario"],
    default="Hoy",
    key="center_match_view",
)

if view == "Hoy":
    day_matches = filtered[filtered["kickoff_day"] == today_local].copy()
    view_title = f"Partidos de hoy · {today_local.strftime('%d/%m/%Y')}"
elif view == "En vivo":
    day_matches = filter_calendar_matches(filtered, "En vivo", now_utc).copy()
    view_title = "Partidos en vivo"
elif view == "Próximos":
    day_matches = filter_calendar_matches(filtered, "Próximos", now_utc).copy()
    view_title = "Próximos partidos · ordenados por hora de inicio"
else:
    day_matches = filtered[filtered["kickoff_day"] == selected_date].copy()
    view_title = f"Calendario · {selected_date.strftime('%d/%m/%Y')}"

day_matches = day_matches.sort_values("kickoff_dt", ascending=True, na_position="last")
st.subheader(f"{view_title} ({len(day_matches)})")
columns = ["Hora México", "Deporte", "competition", "country", "Partido", "Marcador", "status", "source"]
available = [col for col in columns if col in day_matches.columns]
if day_matches.empty:
    st.info("No hay partidos para esta vista y fecha.")
else:
    st.dataframe(day_matches[available], use_container_width=True, hide_index=True)
st.caption("Hoy incluye todos los estados de los partidos de la fecha local. Próximos excluye los encuentros cuyo inicio ya pasó y los ordena cronológicamente. Calendario permite consultar fechas pasadas y futuras. Los registros de proveedores distintos se mantienen separados; los datos ausentes no se sustituyen por estimaciones.")
