import os
import json
import calendar as pycalendar
from datetime import datetime, date
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from live_data import has_confirmed_final_score, load_live_matches, load_sync_state, load_prediction_ledger, load_featured_recommendations, load_all_market_predictions
from calendar_ui import render_date_picker
from poisson_engine import predict_from_rates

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

from navigation_ui import render_back_to_top
render_back_to_top()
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

# El registro completo de mercados supera decenas de MB. Se carga solo bajo demanda
# para evitar que cada visita al calendario descargue y renderice todo el histórico.
load_full_audit = st.checkbox(
    "Cargar auditoría histórica completa de mercados (consulta pesada)",
    value=st.session_state.get("load_full_market_audit", False),
    key="load_full_market_audit",
    help="Actívala únicamente cuando necesites revisar métricas y selecciones históricas. El calendario funciona sin esta descarga.",
)

try:
    with st.spinner("Cargando calendario EDGE..."):
        records = load_live_matches(token, branch)
        state = load_sync_state(token, branch)
        prediction_records = load_prediction_ledger(token, branch)
        featured_records = load_featured_recommendations(token, branch)
        all_market_records = (
            load_all_market_predictions(token, branch) if load_full_audit else []
        )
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
    # Respaldo visual para datos históricos con varias fotografías pendientes:
    # primero se elige la última fotografía de cada partido (incluidos VOID/EVALUATED),
    # después se filtran los pronósticos realmente vigentes.
    portfolio["_fixture_group"] = portfolio.get(
        "fixture_record_key", portfolio["record_key"]
    ).fillna(portfolio["record_key"]).astype(str)
    portfolio = portfolio.sort_values(
        ["generated_at_utc", "record_key"], kind="stable"
    ).drop_duplicates("_fixture_group", keep="last")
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
            try:
                derived = predict_from_rates(
                    float(game.get("home_lambda")), float(game.get("away_lambda"))
                )
                for line, values in derived.get("total_goals_markets", {}).items():
                    goal_markets.setdefault(line, values)
            except (TypeError, ValueError):
                pass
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
            radar = pd.DataFrame(radar_rows)
            radar = radar[radar["Probabilidad EDGE"] >= 0.90].sort_values(
                "Probabilidad EDGE", ascending=False
            )
            st.markdown(f"**🔎 Radar EDGE · {len(radar)} selecciones con probabilidad ≥90%**")
            # Formatear una sola vez; un segundo map intentaba operar sobre texto y causaba ValueError.
            if radar.empty:
                st.caption("Ningún mercado de esta jornada alcanza el umbral mínimo de 90.00%.")
            else:
                radar["Probabilidad EDGE"] = radar["Probabilidad EDGE"].map(lambda value: f"{value:.2%}")
                st.dataframe(radar, use_container_width=True, hide_index=True)
            st.caption(
                "Se muestran todas las selecciones que alcanzan 90.00%–100.00%, sin límite de cantidad. "
                "La probabilidad alta no garantiza valor ni rentabilidad; para calcular ROI hacen falta cuotas verificadas."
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
                # Completa líneas nuevas a partir de las lambdas congeladas del pronóstico.
                try:
                    frozen_home = float(game.get("home_lambda"))
                    frozen_away = float(game.get("away_lambda"))
                    derived = predict_from_rates(frozen_home, frozen_away)
                    for line, values in derived.get("total_goals_markets", {}).items():
                        markets.setdefault(line, values)
                except (TypeError, ValueError):
                    pass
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
                st.markdown("**Goles · líneas Over / Under**")
                st.caption("En líneas enteras (1.0, 2.0, 3.0…), Push indica la probabilidad de devolución; no cuenta como Over ni Under ganador.")
                market_lines = sorted(markets, key=lambda line: float(line))
                if market_lines:
                    goals_table = pd.DataFrame([
                        {
                            "Línea": f"{line}",
                            "Over gana": f"{float(markets[line].get('over', 0)):.1%}",
                            "Under gana": f"{float(markets[line].get('under', 0)):.1%}",
                            "Push": f"{float(markets[line].get('push', 0)):.1%}",
                        }
                        for line in market_lines
                    ])
                    st.dataframe(
                        goals_table,
                        use_container_width=True,
                        hide_index=True,
                        height=min(560, 38 + 34 * len(goals_table)),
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


selected_date = render_date_picker(
    filtered["kickoff_day"].dropna(),
    date_key="edge_shared_calendar_date",
    view_key="center_match_view",
    default_date=today_local,
    title="Consultar fecha",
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


# Historial de todas las recomendaciones EDGE con probabilidad mínima del 90%.
st.divider()
st.subheader("📊 Historial de recomendaciones ≥90%")
st.caption("Se conservan todas las selecciones que cumplen el umbral, sin cupo. Los registros del criterio anterior se mantienen identificados por separado.")
featured_df = pd.DataFrame(featured_records)
if featured_df.empty:
    st.info("El radar histórico comenzará a llenarse después de la primera sincronización válida con pronósticos disponibles.")
else:
    featured_df["probability"] = pd.to_numeric(featured_df["probability"], errors="coerce")
    if "strategy_version" not in featured_df.columns:
        featured_df["strategy_version"] = ""
    legacy_count = int((featured_df["strategy_version"] != "probability_gte_0.90").sum())
    featured_df = featured_df[featured_df["strategy_version"] == "probability_gte_0.90"].copy()
    if legacy_count:
        st.caption(f"Se conservan {legacy_count} registros del radar anterior; no se mezclan con las métricas del nuevo criterio ≥90%.")
    if featured_df.empty:
        st.info("Todavía no hay recomendaciones registradas con el nuevo criterio ≥90%. Las capturas antiguas se conservan por separado.")
    else:
        counts = featured_df["status"].value_counts().to_dict()
        wins = int(counts.get("WON", 0))
        losses = int(counts.get("LOST", 0))
        voids = int(counts.get("VOID", 0))
        pending = int(counts.get("PENDING", 0))
        decided = wins + losses
        hit_rate = wins / decided if decided else None
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Acierto", f"{hit_rate:.1%}" if hit_rate is not None else "—", help="Solo ganadas / (ganadas + perdidas); excluye nulas y pendientes.")
        m2.metric("Ganadas", wins)
        m3.metric("Fallidas", losses)
        m4.metric("Pendientes / nulas", f"{pending} / {voids}")
        capture_days = sorted(featured_df["capture_date_local"].dropna().unique().tolist(), reverse=True)
        chosen_capture = st.selectbox("Fecha de captura", capture_days, key="featured_capture_day")
        captured_df = featured_df[featured_df["capture_date_local"] == chosen_capture].copy()
        target_days = sorted(captured_df["target_match_date_local"].dropna().unique().tolist())
        if target_days:
            chosen_target = st.selectbox("Jornada de partidos", target_days, key="featured_target_day")
            view_df = captured_df[captured_df["target_match_date_local"] == chosen_target].copy()
        else:
            view_df = captured_df.copy()
        view_df = view_df.sort_values("probability", ascending=False)
        view_df["Probabilidad EDGE"] = view_df["probability"].map(lambda x: f"{x:.1%}" if pd.notna(x) else "—")
        view_df["Partido"] = view_df["home_team"].astype(str) + " vs " + view_df["away_team"].astype(str)
        view_df["Marcador"] = view_df.apply(lambda r: f"{r['actual_home_score']} - {r['actual_away_score']}" if str(r.get("actual_home_score", "")).strip() and str(r.get("actual_away_score", "")).strip() else "—", axis=1)
        show = view_df.rename(columns={"competition":"Competición","market":"Mercado","selection":"Selección","status":"Resultado","kickoff_utc":"Inicio UTC"})
        st.dataframe(show[["capture_date_local","Inicio UTC","Competición","Partido","Selección","Resultado","Marcador","Probabilidad EDGE"]].rename(columns={"capture_date_local":"Captura"}), use_container_width=True, hide_index=True)
        odds_df = featured_df.copy()
        odds_df["odds_decimal"] = pd.to_numeric(odds_df["odds_decimal"], errors="coerce")
        priced = odds_df[odds_df["odds_decimal"].notna() & (odds_df["odds_decimal"] > 1)].copy()
        settled_priced = priced[priced["status"].isin(["WON", "LOST"])].copy()
        if not settled_priced.empty:
            settled_priced["profit_units"] = settled_priced.apply(
                lambda r: r["odds_decimal"] - 1 if r["status"] == "WON" else -1, axis=1
            )
            net_units = float(settled_priced["profit_units"].sum())
            roi = net_units / len(settled_priced)
            r1, r2, r3 = st.columns(3)
            r1.metric("ROI con cuotas registradas", f"{roi:.2%}")
            r2.metric("Beneficio neto", f"{net_units:+.2f} unidades")
            r3.metric("Apuestas liquidadas con cuota", len(settled_priced))
        else:
            st.info("ROI todavía no disponible: necesitamos registrar cuotas decimales verificadas antes de cada partido. No estimaremos cuotas ni rentabilidad.")
        st.caption("La tasa de acierto y el ROI son métricas distintas. El ROI solo incluye selecciones con cuota decimal registrada y resultado WON/LOST; cada selección representa una unidad de stake.")



# Auditoría completa: cada mercado y cada rango de probabilidad.
st.divider()
st.subheader("🧪 Auditoría completa de pronósticos EDGE")
st.caption("Incluye todas las selecciones guardadas en cada fotografía prepartido, sin umbral mínimo ni límite de cantidad. Las anuladas, devoluciones y pendientes no entran en la tasa de acierto.")

audit_df = pd.DataFrame(all_market_records)
if audit_df.empty:
    st.info("El registro completo empezará a llenarse en la siguiente sincronización válida que procese fotografías de pronósticos.")
else:
    audit_df["probability"] = pd.to_numeric(audit_df["probability"], errors="coerce")
    for col in ("status", "market_group", "market", "probability_band"):
        if col not in audit_df.columns:
            audit_df[col] = ""
    audit_df["status"] = audit_df["status"].astype(str).str.upper()
    wins_all = int((audit_df["status"] == "WON").sum())
    losses_all = int((audit_df["status"] == "LOST").sum())
    pending_all = int((audit_df["status"] == "PENDING").sum())
    void_all = int((audit_df["status"] == "VOID").sum())
    decided_all = wins_all + losses_all
    accuracy_all = wins_all / decided_all if decided_all else None
    a1, a2, a3, a4, a5 = st.columns(5)
    a1.metric("Selecciones registradas", len(audit_df))
    a2.metric("Tasa de acierto", f"{accuracy_all:.2%}" if accuracy_all is not None else "—")
    a3.metric("Ganadas", wins_all)
    a4.metric("Fallidas", losses_all)
    a5.metric("Pendientes / nulas", f"{pending_all} / {void_all}")
    st.caption("La tasa global es solo descriptiva: cada partido aporta varias selecciones y los mercados con más opciones, como marcador exacto, generan más filas. Para evaluar el modelo, compara siempre dentro de la misma familia de mercado y rango. En DNB, la probabilidad es condicional a que el partido no termine empatado; el empate se registra como devolución.")

    st.markdown("**Efectividad por mercado y probabilidad**")
    settled = audit_df[audit_df["status"].isin(["WON", "LOST"])].copy()
    if settled.empty:
        st.info("Aún no hay suficientes partidos finalizados para calcular tasas de acierto.")
    else:
        settled["outcome"] = (settled["status"] == "WON").astype(float)
        settled["p_clipped"] = settled["probability"].clip(1e-15, 1 - 1e-15)
        settled["brier_component"] = (settled["p_clipped"] - settled["outcome"]) ** 2
        settled["log_loss_component"] = -(
            settled["outcome"] * settled["p_clipped"].map(__import__("math").log)
            + (1 - settled["outcome"]) * (1 - settled["p_clipped"]).map(__import__("math").log)
        )
        grouped = settled.groupby(["market_group", "market", "probability_band"], dropna=False).agg(
            Ganadas=("status", lambda x: int((x == "WON").sum())),
            Fallidas=("status", lambda x: int((x == "LOST").sum())),
            Selecciones=("status", "count"),
            **{
                "Probabilidad media": ("probability", "mean"),
                "Brier Score": ("brier_component", "mean"),
                "Log Loss": ("log_loss_component", "mean"),
            },
        ).reset_index()
        grouped["Tasa de acierto"] = (
            grouped["Ganadas"] / (grouped["Ganadas"] + grouped["Fallidas"])
        )
        grouped["Brecha de calibración"] = grouped["Tasa de acierto"] - grouped["Probabilidad media"]
        for col in ("Tasa de acierto", "Probabilidad media", "Brecha de calibración"):
            grouped[col] = grouped[col].map(lambda x: f"{x:+.2%}" if col == "Brecha de calibración" else f"{x:.2%}")
        for col in ("Brier Score", "Log Loss"):
            grouped[col] = grouped[col].map(lambda x: f"{x:.4f}")
        grouped = grouped.rename(columns={
            "market_group": "Familia de mercado",
            "market": "Mercado",
            "probability_band": "Rango de probabilidad",
        })
        st.dataframe(
            grouped[["Familia de mercado", "Mercado", "Rango de probabilidad",
                     "Ganadas", "Fallidas", "Selecciones", "Tasa de acierto",
                     "Brecha de calibración", "Brier Score", "Log Loss", "Probabilidad media"]],
            use_container_width=True, hide_index=True,
        )
        st.caption("Brecha negativa = el acierto observado quedó por debajo de la probabilidad anunciada. Brier Score y Log Loss evalúan la calidad probabilística (menor es mejor). Las selecciones de un mismo partido/mercado no son observaciones independientes.")

    st.markdown("**Explorar selecciones individuales**")
    market_groups = ["Todos"] + sorted(x for x in audit_df["market_group"].dropna().unique() if str(x))
    selected_group = st.selectbox("Familia de mercado", market_groups, key="all_market_group_filter")
    bands = ["Todos"] + sorted(x for x in audit_df["probability_band"].dropna().unique() if str(x))
    selected_band = st.selectbox("Rango de probabilidad", bands, key="all_market_band_filter")
    filtered_audit = audit_df.copy()
    if selected_group != "Todos":
        filtered_audit = filtered_audit[filtered_audit["market_group"] == selected_group]
    if selected_band != "Todos":
        filtered_audit = filtered_audit[filtered_audit["probability_band"] == selected_band]
    filtered_audit = filtered_audit.sort_values(["captured_at_utc", "kickoff_utc"], ascending=[False, True])
    filtered_audit["Probabilidad EDGE"] = filtered_audit["probability"].map(
        lambda x: f"{x:.2%}" if pd.notna(x) else "—"
    )
    filtered_audit["Partido"] = (
        filtered_audit["home_team"].astype(str) + " vs " + filtered_audit["away_team"].astype(str)
    )
    display_audit = filtered_audit.rename(columns={
        "market_group": "Familia", "market": "Mercado", "selection": "Selección",
        "status": "Resultado", "probability_band": "Rango",
        "captured_at_utc": "Capturado UTC", "kickoff_utc": "Inicio UTC",
        "actual_home_score": "Goles local", "actual_away_score": "Goles visitante",
    })
    visible_columns = [
        "Capturado UTC", "Inicio UTC", "competition", "Partido", "Familia",
        "Mercado", "Selección", "Rango", "Resultado",
        "Goles local", "Goles visitante", "Probabilidad EDGE",
    ]
    visible_columns = [c for c in visible_columns if c in display_audit.columns]
    audit_display_limit = 200
    st.caption(
        f"Registro histórico cargado: {len(display_audit)} selecciones. "
        f"Se muestran las {min(audit_display_limit, len(display_audit))} más recientes para proteger el navegador."
    )
    st.dataframe(
        display_audit[visible_columns].head(audit_display_limit),
        use_container_width=True,
        hide_index=True,
        column_config={
            "Mercado": st.column_config.TextColumn(
                "Mercado",
                width="large",
                help="Nombre completo del mercado para evitar que se corte en pantalla.",
            ),
        },
    )
