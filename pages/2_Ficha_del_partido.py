"""Ficha individual de partido para EDGE V2."""
import math
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from live_data import has_confirmed_final_score, load_historical_csv, load_live_matches, load_sync_state, load_prediction_ledger
from live_sync import merge_prediction_history
from calendar_filters import filter_calendar_matches
from calendar_ui import render_date_picker
from historical_analysis import (
    parse_history_csv, team_history, summarize_team, competition_goal_averages
)
from poisson_engine import predict_match, predict_from_rates
from odds_analysis import analyze_two_way_market
from match_export import build_match_excel, build_match_pdf

st.set_page_config(page_title="EDGE V2 | Ficha del partido", page_icon="📋", layout="wide")

from navigation_ui import render_back_to_top
render_back_to_top()

# Tipografía y espaciado compactos para móvil.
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
if st.button("↻ Actualizar partidos y estados", key="refresh_match_calendar"):
    st.rerun()

token = setting("GITHUB_TOKEN")
branch = setting("GITHUB_BRANCH") or "edge-v2-development"
if branch != "edge-v2-development":
    st.error("Protección activa: esta ficha solo consulta edge-v2-development.")
    st.stop()

try:
    with st.spinner("Cargando partidos..."):
        records = load_live_matches(token, branch)
        sync_state = load_sync_state(token, branch)
        historical_csv = load_historical_csv(token, branch)
        prediction_ledger = load_prediction_ledger(token, branch)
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

# El mismo calendario mensual está disponible también en la ficha.
shared_selected_date = render_date_picker(
    filtered["kickoff_mexico"].dropna().dt.date,
    date_key="edge_shared_calendar_date",
    view_key="calendar_filter",
    default_date=pd.Timestamp.now(tz=ZoneInfo("America/Mexico_City")).date(),
    title="Consultar fecha",
)

# Calendario tipo centro de partidos: agrupado por fecha y competición.
st.markdown("### Calendario de partidos")
st.caption("Todos los encuentros recibidos, agrupados por día y liga. Selecciona un filtro y abre el partido para consultar su análisis.")

calendar_filter = st.segmented_control(
    "Vista",
    options=["Todos", "En vivo", "Próximos", "Resultados", "Calendario"],
    default="Todos",
    key="calendar_filter",
)
now_utc = pd.Timestamp.now(tz="UTC")
now_mexico = now_utc.tz_convert(ZoneInfo("America/Mexico_City"))
selected_calendar = filter_calendar_matches(filtered, calendar_filter, now_utc)
if calendar_filter == "Calendario":
    selected_calendar = filtered[
        filtered["kickoff_mexico"].dt.date == shared_selected_date
    ].copy()
st.caption(
    f"Hora de referencia: {now_mexico.strftime('%d/%m/%Y %H:%M:%S')} · "
    "Próximos excluye encuentros cuyo inicio ya pasó; En vivo usa el estado reportado por el proveedor."
)

if selected_calendar.empty:
    st.info("No hay partidos en esta categoría con los filtros actuales.")
    st.stop()

if st.session_state.get("calendar_selected_key") not in selected_calendar["record_key"].tolist():
    st.session_state["calendar_selected_key"] = None


def render_full_prediction_downloads(match, prediction, key_suffix):
    """Muestra descargas integrales junto al pronóstico visible del partido."""
    kickoff = match.get("kickoff_mexico")
    if kickoff is None or pd.isna(kickoff):
        kickoff_label = "No disponible"
    elif hasattr(kickoff, "strftime"):
        kickoff_label = kickoff.strftime("%d/%m/%Y %H:%M")
    else:
        kickoff_label = str(kickoff)

    def clean(value):
        return "" if value is None or pd.isna(value) else str(value)

    metadata = {
        "competition": clean(match.get("competition")),
        "country": clean(match.get("country")),
        "season": clean(match.get("season")),
        "kickoff_mexico": kickoff_label,
        "status": clean(match.get("status")),
        "source": clean(match.get("source")),
        "source_match_id": clean(match.get("source_match_id")),
        "generated_at": datetime.now(ZoneInfo("America/Mexico_City")).strftime("%d/%m/%Y %H:%M:%S"),
        "model_version": clean(prediction.get("model_version") or prediction.get("model") or "Poisson experimental"),
        "venue": clean(match.get("venue")),
        "home_team": clean(match.get("home_team")),
        "away_team": clean(match.get("away_team")),
    }
    try:
        excel_bytes = build_match_excel(metadata, prediction)
        pdf_bytes = build_match_pdf(metadata, prediction)
    except Exception as exc:
        st.error("No se pudieron preparar los archivos completos: {}".format(exc))
        return

    st.markdown("##### 📥 Pronóstico completo · Descargar")
    st.caption("Incluye todos los mercados disponibles, líneas, goles esperados y marcadores exactos.")
    safe_name = re.sub(
        r"[^A-Za-z0-9_-]+", "_",
        "{}_vs_{}".format(metadata["home_team"], metadata["away_team"])
    ).strip("_") or "partido"
    col_excel, col_pdf = st.columns(2, gap="small")
    with col_excel:
        st.download_button(
            "⬇️ Excel completo",
            data=excel_bytes,
            file_name="EDGE_{}_completo.xlsx".format(safe_name),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="edge_full_excel_{}".format(key_suffix),
            use_container_width=True,
        )
    with col_pdf:
        st.download_button(
            "⬇️ PDF completo",
            data=pdf_bytes,
            file_name="EDGE_{}_completo.pdf".format(safe_name),
            mime="application/pdf",
            key="edge_full_pdf_{}".format(key_suffix),
            use_container_width=True,
        )


def render_match_detail(match, historical_csv, selected_key, prediction_ledger=None):
    """Renderiza el análisis justo debajo del partido seleccionado."""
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

    # Mostrar evaluación persistida de la fotografía original.
    fixture_snapshots = [item for item in (prediction_ledger or []) if item.get("fixture_record_key") == match.get("record_key")]
    latest_snapshot = max(fixture_snapshots, key=lambda item: item.get("generated_at_utc", ""), default=None)
    if latest_snapshot:
        if latest_snapshot.get("snapshot_status") == "EVALUATED":
            try:
                evaluation = json.loads(latest_snapshot.get("evaluation_json") or "{}")
                st.markdown("#### Seguimiento del pronóstico guardado")
                st.caption("Fotografía creada: {} · Modelo: {}".format(latest_snapshot.get("generated_at_utc", "N/D"), latest_snapshot.get("model_version", "N/D")))
                def outcome_badge(label, hit):
                    if not isinstance(hit, bool):
                        return
                    color = "#16803c" if hit else "#b42318"
                    badge_text = "ACIERTO" if hit else "FALLO"
                    st.markdown(
                        '<span style="display:inline-block;background:{};color:white;padding:3px 8px;border-radius:6px;margin:2px 4px 2px 0;font-size:0.78rem;font-weight:700">{}</span> {}'.format(color, badge_text, label),
                        unsafe_allow_html=True,
                    )
                one_x_two = evaluation.get("1X2", {})
                if isinstance(one_x_two, dict) and one_x_two.get("prediction"):
                    outcome_names = {
                        "home_win": "Victoria local",
                        "draw": "Empate",
                        "away_win": "Victoria visitante",
                    }
                    outcome_label = outcome_names.get(one_x_two["prediction"], "Resultado no identificado")
                    outcome_badge("1X2 · Pronóstico: {}".format(outcome_label), one_x_two.get("hit"))
                btts = evaluation.get("BTTS", {})
                if isinstance(btts, dict) and btts.get("predicted_side"):
                    side = "Sí" if btts["predicted_side"] == "yes" else "No"
                    outcome_badge("Ambos anotan · Pronóstico: {}".format(side), btts.get("yes_hit"))
                if isinstance(evaluation.get("top5_scoreline_hit"), bool):
                    outcome_badge("Marcador exacto entre los cinco primeros", evaluation["top5_scoreline_hit"])
                for line, result in evaluation.get("totals", {}).items():
                    if not isinstance(result, dict):
                        continue
                    side = str(result.get("predicted_side", "")).upper()
                    if side:
                        outcome_badge("{} {}".format(side, line), result.get("over_hit"))
                for market, result in evaluation.get("double_chance", {}).items():
                    if isinstance(result, dict):
                        outcome_badge("Doble oportunidad {}".format(market), result.get("hit"))
                dnb_result = evaluation.get("DNB", {})
                for side, result in dnb_result.items():
                    if not isinstance(result, dict):
                        continue
                    settlement = result.get("outcome")
                    label = "DNB {}".format("local" if side == "home" else "visitante")
                    if settlement == "win":
                        st.success("{} · GANADA".format(label))
                    elif settlement == "loss":
                        st.error("{} · PERDIDA".format(label))
                    elif settlement == "refund":
                        st.info("{} · DEVOLUCIÓN (no cuenta como acierto ni fallo)".format(label))
            except (ValueError, TypeError):
                st.warning("El registro guardado tiene una evaluación que no se pudo leer.")
        elif latest_snapshot.get("snapshot_status") == "PENDING":
            st.info("Pronóstico guardado antes del partido. Se evaluará cuando la fuente confirme el resultado final.")
        elif latest_snapshot.get("snapshot_status") == "VOID":
            st.warning("Pronóstico anulado: partido aplazado o cancelado. No cuenta como acierto ni fallo.")
    elif status in {"SCHEDULED", "TIMED", "NS", "NOT_STARTED"}:
        st.caption("Este encuentro todavía no tiene una fotografía persistida de EDGE.")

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
    
    with st.expander("Procedencia y control de datos", expanded=False):
        details = [
            {"Campo": "Proveedor", "Valor": match["source"]},
            {"Campo": "ID del partido en la fuente", "Valor": match["source_match_id"]},
            {"Campo": "Actualización del proveedor (UTC)", "Valor": match["source_updated_at"] or "No informada"},
            {"Campo": "Registro recibido por EDGE (UTC)", "Valor": match["retrieved_at"] or "No informado"},
            {"Campo": "Inicio original (UTC)", "Valor": match["kickoff_utc"] or "No informado"},
        ]
        st.dataframe(pd.DataFrame(details), use_container_width=True, hide_index=True)
        
    prediction = None
    st.markdown("#### Rendimiento histórico previo al partido")
    if match["sport"] != "football":
        st.info("El análisis histórico de baloncesto se incorporará con su propia base y métricas.")
    elif not historical_csv:
        st.warning("No se pudo recuperar la base histórica; no se mostrarán estadísticas estimadas.")
    else:
        try:
            history = parse_history_csv(historical_csv)
            cutoff = match["kickoff_utc"]
            home_history = team_history(
                history, match.get("home_team_id", ""), match["home_team"], cutoff, limit=10
            )
            away_history = team_history(
                history, match.get("away_team_id", ""), match["away_team"], cutoff, limit=10
            )
            home_home = team_history(
                history, match.get("home_team_id", ""), match["home_team"], cutoff, venue="home", limit=5
            )
            away_away = team_history(
                history, match.get("away_team_id", ""), match["away_team"], cutoff, venue="away", limit=5
            )
            league_home_avg, league_away_avg, league_count = competition_goal_averages(
                history, match["competition"], cutoff, match.get("competition_id", "")
            )
            hsum, asum = summarize_team(home_history), summarize_team(away_history)
            hsplit, asplit = summarize_team(home_home), summarize_team(away_away)
    
            st.caption(
                f"Filtro temporal estricto: solo partidos FINISHED anteriores a "
                f"{cutoff}. Base elegible: {len(history):,} partidos."
            )
            # Comparativa compacta: local y visitante en columnas, métricas en filas.
            def display_value(value):
                return "N/D" if value is None or pd.isna(value) else value

            comparison = pd.DataFrame([
                {"Estadística": "Partidos recientes", str(match["home_team"]): hsum["matches"], str(match["away_team"]): asum["matches"]},
                {"Estadística": "Goles a favor (GF)", str(match["home_team"]): display_value(hsum["gf"]), str(match["away_team"]): display_value(asum["gf"])},
                {"Estadística": "Goles recibidos (GC)", str(match["home_team"]): display_value(hsum["ga"]), str(match["away_team"]): display_value(asum["ga"])},
                {"Estadística": "Forma reciente", str(match["home_team"]): hsum["form"] or "N/D", str(match["away_team"]): asum["form"] or "N/D"},
                {"Estadística": "Rendimiento en casa/fuera", str(match["home_team"]): f'{hsplit["matches"]} PJ · {display_value(hsplit["gf"])} GF · {display_value(hsplit["ga"])} GC', str(match["away_team"]): f'{asplit["matches"]} PJ · {display_value(asplit["gf"])} GF · {display_value(asplit["ga"])} GC'},
            ])
            st.dataframe(
                comparison,
                use_container_width=True,
                hide_index=True,
                height=208,
                column_config={
                    "Estadística": st.column_config.TextColumn(width="medium"),
                    str(match["home_team"]): st.column_config.TextColumn(width="small"),
                    str(match["away_team"]): st.column_config.TextColumn(width="small"),
                },
            )
            avg_cols = st.columns(3)
            avg_cols[0].metric("Media gol local", display_value(league_home_avg))
            avg_cols[1].metric("Media gol visitante", display_value(league_away_avg))
            avg_cols[2].metric("Partidos de liga", league_count)
            st.caption("GF = goles a favor · GC = goles recibidos · PJ = partidos jugados. Forma: antiguo → nuevo.")
            prediction = predict_match(
                hsplit, asplit, league_home_avg, league_away_avg, min_team_matches=5
            )
            if prediction.get("available"):
                # Compatibilidad defensiva entre versiones desplegadas del motor.
                if "total_goals_markets" not in prediction:
                    # Compatibilidad con un motor Poisson antiguo aún cargado en caché.
                    total_lambda = float(prediction["home_lambda"]) + float(prediction["away_lambda"])
                    legacy_markets = {}
                    for goal_line in (
                        0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5,
                        4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5
                    ):
                        cutoff = math.floor(goal_line)
                        under_probability = math.exp(-total_lambda) * sum(
                            total_lambda ** goals / math.factorial(goals)
                            for goals in range(cutoff if float(goal_line).is_integer() else cutoff + 1)
                        )
                        push_probability = (
                            math.exp(-total_lambda) * total_lambda ** cutoff / math.factorial(cutoff)
                            if float(goal_line).is_integer() else 0.0
                        )
                        legacy_markets[f"{goal_line:.1f}"] = {
                            "over": max(0.0, 1.0 - under_probability - push_probability),
                            "under": under_probability,
                            "push": push_probability,
                        }
                    prediction["total_goals_markets"] = legacy_markets
                st.success("Muestra mínima alcanzada: estimación Poisson experimental disponible.")
                # Resumen de mercados en tablas compactas, siguiendo el formato del Centro.
                render_full_prediction_downloads(match, prediction, "detail_{}".format(selected_key))
                result_rows = [
                    {
                        "Mercado": "1X2",
                        "Local": "{:.1%}".format(prediction["home_win"]),
                        "Empate": "{:.1%}".format(prediction["draw"]),
                        "Visitante": "{:.1%}".format(prediction["away_win"]),
                        "12": "—",
                    },
                    {
                        "Mercado": "Doble oportunidad",
                        "Local": "{:.1%}".format(prediction["double_chance_1x"]),
                        "Empate": "—",
                        "Visitante": "{:.1%}".format(prediction["double_chance_x2"]),
                        "12": "{:.1%}".format(prediction["double_chance_12"]),
                    },
                    {
                        "Mercado": "DNB (condicional)",
                        "Local": "{:.1%}".format(prediction["dnb_home_win_if_decisive"]),
                        "Empate": "Devolución {:.1%}".format(prediction["dnb_draw_refund"]),
                        "Visitante": "{:.1%}".format(prediction["dnb_away_win_if_decisive"]),
                        "12": "—",
                    },
                ]
                st.dataframe(pd.DataFrame(result_rows), use_container_width=True, hide_index=True, height=145)
                goals_summary = pd.DataFrame([
                    {
                        "Mercado": "Ambos anotan",
                        "Sí / Over": "{:.1%}".format(prediction["btts_yes"]),
                        "No / Under": "{:.1%}".format(prediction["btts_no"]),
                        "Goles esperados": "{:.2f}".format(prediction["expected_total"]),
                    },
                    {
                        "Mercado": "Total 2.5 goles",
                        "Sí / Over": "{:.1%}".format(prediction["over_2_5"]),
                        "No / Under": "{:.1%}".format(prediction["under_2_5"]),
                        "Goles esperados": "{:.2f}".format(prediction["expected_total"]),
                    },
                ])
                st.dataframe(goals_summary, use_container_width=True, hide_index=True, height=112)
    
                st.markdown("##### Escalera de goles totales")
                st.caption(
                    "Probabilidades calculadas desde la misma matriz de marcadores. "
                    "En líneas enteras, Over + Under + Push suman 100%; Push significa devolución."
                )
                goal_markets = prediction["total_goals_markets"]
                goal_lines = sorted(goal_markets, key=lambda line: float(line))
                goal_cols = st.columns(3, gap="small")
                for idx, line in enumerate(goal_lines):
                    values = goal_markets[line]
                    goal_cols[idx % 3].markdown(
                        f"**Línea {line}** · Over {values['over']:.1%} · "
                        f"Under {values['under']:.1%} · Push {values.get('push', 0.0):.1%}",
                    )
                st.markdown("##### Goles por equipo")
                team_markets = prediction.get("team_goals_markets", {})
                for side, label in (("home", str(match["home_team"])), ("away", str(match["away_team"]))):
                    values = team_markets.get(side, {})
                    if values:
                        with st.expander(label + " · goles del equipo", expanded=False):
                            rows = [
                                {
                                    "Línea": line,
                                    "Over gana": f"{market['over']:.1%}",
                                    "Under gana": f"{market['under']:.1%}",
                                    "Push": f"{market.get('push', 0.0):.1%}",
                                }
                                for line, market in sorted(values.items(), key=lambda item: float(item[0]))
                            ]
                            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

                st.markdown("##### Margen de victoria")
                margins = prediction.get("win_margin_markets", {})
                if margins:
                    margin_rows = []
                    for side, label in (("home", "Gana local"), ("draw", "Empate"), ("away", "Gana visitante")):
                        values = margins.get(side, 0.0)
                        if isinstance(values, dict):
                            for band, probability in values.items():
                                margin_rows.append({"Resultado": label, "Margen": band, "Probabilidad": f"{probability:.1%}"})
                        else:
                            margin_rows.append({"Resultado": label, "Margen": "—", "Probabilidad": f"{values:.1%}"})
                    st.dataframe(pd.DataFrame(margin_rows), use_container_width=True, hide_index=True)

                with st.expander("Matriz completa de marcadores exactos · 0 a 6 goles", expanded=False):
                    score_matrix = prediction.get("scoreline_matrix", [])
                    matrix_lookup = {
                        (item["home"], item["away"]): item["probability"]
                        for item in score_matrix
                        if item["home"] <= 6 and item["away"] <= 6
                    }
                    matrix_rows = []
                    for home_goals in range(7):
                        matrix_rows.append({
                            "Goles local": str(home_goals),
                            **{str(away_goals): f"{matrix_lookup.get((home_goals, away_goals), 0.0):.2%}" for away_goals in range(7)}
                        })
                    st.caption("Filas = goles del local · columnas = goles del visitante. Cada celda muestra la probabilidad del marcador exacto.")
                    st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)

                st.caption("Cuota justa = inverso de la probabilidad estimada; no representa una cuota real de casa.")
                st.caption(
                    "Las cuotas justas son el inverso matemático de la probabilidad estimada; "
                    "no son cuotas ofrecidas por una casa ni una recomendación de apuesta. "
                    "El valor esperado solo podrá calcularse al incorporar cuotas reales "
                    "con proveedor y hora de captura."
                )
    
                with st.expander("Probar una cuota manualmente (simulador)", expanded=False):
                    st.caption(
                        "Introduce cuotas decimales de una misma línea Over/Under. "
                        "Este cálculo usa la probabilidad Poisson sin calibrar y no consulta "
                        "casas de apuestas ni representa una recomendación."
                    )
                    # El simulador de dos cuotas solo es válido en líneas de medio gol.
                    # Las líneas enteras incluyen devolución y requieren liquidación asiática.
                    available_lines = [
                        line for line in prediction["total_goals_markets"]
                        if not float(line).is_integer()
                    ]
                    st.caption(
                        "Las líneas enteras se muestran en el pronóstico con probabilidad de push. "
                        "El simulador de cuota de dos vías queda limitado a líneas .5 para no "
                        "tratar erróneamente una devolución como victoria Under."
                    )
                    chosen_line = st.selectbox(
                        "Línea de goles (medio gol)", available_lines, key=f"odds_line_{selected_key}"
                    )
                    odds_col1, odds_col2 = st.columns(2)
                    over_price = odds_col1.number_input(
                        "Cuota decimal Over", min_value=1.01, value=1.90, step=0.01,
                        key=f"odds_over_{selected_key}_{chosen_line}"
                    )
                    under_price = odds_col2.number_input(
                        "Cuota decimal Under", min_value=1.01, value=1.90, step=0.01,
                        key=f"odds_under_{selected_key}_{chosen_line}"
                    )
                    model_over = prediction["total_goals_markets"][chosen_line]["over"]
                    try:
                        odds_result = analyze_two_way_market(
                            model_over, over_price, under_price
                        )
                        st.write(
                            f"Margen implícito del mercado: "
                            f"{odds_result['market']['overround']:.2%}"
                        )
                        ev1, ev2 = st.columns(2)
                        ev1.metric(
                            "EDGE Over vs mercado sin margen",
                            f"{odds_result['over']['edge_percentage_points']:+.2f} pp"
                        )
                        ev2.metric(
                            "EDGE Under vs mercado sin margen",
                            f"{odds_result['under']['edge_percentage_points']:+.2f} pp"
                        )
                        ev3, ev4 = st.columns(2)
                        ev3.metric(
                            "EV teórico Over por unidad",
                            f"{odds_result['over']['expected_value_per_unit']:+.2%}"
                        )
                        ev4.metric(
                            "EV teórico Under por unidad",
                            f"{odds_result['under']['expected_value_per_unit']:+.2%}"
                        )
                        st.caption(
                            f"Probabilidad de modelo Over: {model_over:.1%} · "
                            f"Under: {1-model_over:.1%}. "
                            "El EV depende de que estas probabilidades sean fiables; "
                            "el simulador no conoce límites, comisiones ni cuotas reales."
                        )
                    except ValueError as exc:
                        st.error(str(exc))
    
                st.write("Marcadores exactos más probables:")
                actual_home = pd.to_numeric(pd.Series([match["home_score"]]), errors="coerce").iloc[0]
                actual_away = pd.to_numeric(pd.Series([match["away_score"]]), errors="coerce").iloc[0]
                has_actual = (
                    has_confirmed_final_score(status)
                    and pd.notna(actual_home) and pd.notna(actual_away)
                )
                actual_score = (
                    f"{int(actual_home)} - {int(actual_away)}" if has_actual else None
                )
                top_score_rows = []
                for item in prediction["top_scorelines"]:
                    score = f"{item['home']} - {item['away']}"
                    top_score_rows.append({
                        "Marcador": score,
                        "Probabilidad": f"{item['probability']:.2%}",
                        "Resultado real": "← Resultado final" if has_actual and score == actual_score else "",
                    })
                score_cols = st.columns(min(5, len(top_score_rows)), gap="small")
                for idx, item in enumerate(top_score_rows):
                    score_cols[idx].markdown(
                        f"**{item['Marcador']}**  \\n{item['Probabilidad']}"
                    )
    
                if has_actual:
                    st.markdown("##### Pronóstico reconstruido vs resultado final")
                    predicted_probs = {
                        "Victoria local": prediction["home_win"],
                        "Empate": prediction["draw"],
                        "Victoria visitante": prediction["away_win"],
                    }
                    predicted_outcome = max(predicted_probs, key=predicted_probs.get)
                    actual_outcome = (
                        "Victoria local" if actual_home > actual_away
                        else "Empate" if actual_home == actual_away
                        else "Victoria visitante"
                    )
                    top5_hit = any(
                        item["home"] == int(actual_home) and item["away"] == int(actual_away)
                        for item in prediction["top_scorelines"]
                    )
                    lam_h, lam_a = prediction["home_lambda"], prediction["away_lambda"]
                    exact_probability = (
                        math.exp(-lam_h) * lam_h ** int(actual_home) / math.factorial(int(actual_home))
                        * math.exp(-lam_a) * lam_a ** int(actual_away) / math.factorial(int(actual_away))
                    )
                    r1, r2, r3 = st.columns(3)
                    r1.metric("Marcador final", actual_score)
                    r2.metric("Pronóstico 1X2", predicted_outcome)
                    r3.metric("Acierto 1X2", "Sí" if predicted_outcome == actual_outcome else "No")
                    st.caption(
                        f"¿El marcador final estuvo entre los 5 más probables? "
                        f"{'Sí' if top5_hit else 'No'} · "
                        f"Probabilidad Poisson del marcador final: {exact_probability:.2%}."
                    )
                    st.info(
                        "Esta comparación reconstruye el pronóstico usando únicamente partidos "
                        "anteriores al inicio del encuentro. Es una consulta individual, no sustituye "
                        "el backtest global ni demuestra rentabilidad."
                    )
    
                st.caption(
                    f"λ local: {prediction['home_lambda']:.2f} · "
                    f"λ visitante: {prediction['away_lambda']:.2f} · "
                    "Modelo Poisson independiente experimental; no validado aún fuera de muestra."
                )
            else:
                st.warning("Pronóstico bloqueado: " + prediction["reason"])
        except Exception as exc:
            st.error(f"No se pudo calcular el análisis histórico: {exc}")
    
    st.markdown("#### Análisis y pronóstico")
    if match["sport"] == "football" and prediction and prediction.get("available"):
        st.info("Las probabilidades anteriores son una línea base experimental. No son garantía de resultado ni han superado todavía una validación temporal.")
    else:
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
    

calendar_days = selected_calendar.copy()

# Pronóstico previo para próximos partidos: el corte temporal es el kickoff de cada juego.
try:
    # La vista de pronósticos utiliza el mismo histórico enriquecido que el sincronizador:
    # histórico canónico + resultados recientes confirmados del calendario operativo.
    prediction_history_csv, _, _ = merge_prediction_history(historical_csv, records)
    history_for_calendar = parse_history_csv(prediction_history_csv)
except Exception as exc:
    history_for_calendar = pd.DataFrame()
    st.warning(f"No se pudo enriquecer el histórico para los pronósticos previos: {exc}")

def preview_future_prediction(fixture):
    # Si ya existe una fotografía guardada, esa es la predicción oficial que se muestra.
    saved = [
        item for item in prediction_ledger
        if item.get("fixture_record_key") == fixture.get("record_key")
        and item.get("snapshot_status") == "PENDING"
    ]
    if saved:
        item = max(saved, key=lambda row: row.get("generated_at_utc", ""))
        try:
            saved_total_markets = json.loads(item["total_goals_markets_json"])
            saved_team_markets = json.loads(item.get("team_goals_markets_json") or "{}")
            # Completa mercados nuevos sin alterar la fotografía original:
            # se reconstruyen únicamente desde sus lambdas congeladas.
            frozen_prediction = predict_from_rates(
                float(item["home_lambda"]), float(item["away_lambda"])
            )
            for line, values in frozen_prediction.get("total_goals_markets", {}).items():
                saved_total_markets.setdefault(line, values)
            for side, values_by_line in frozen_prediction.get("team_goals_markets", {}).items():
                saved_team_markets.setdefault(side, {})
                for line, values in values_by_line.items():
                    saved_team_markets[side].setdefault(line, values)
            return {
                "home_win": float(item["home_win"]),
                "draw": float(item["draw"]),
                "away_win": float(item["away_win"]),
                "double_chance_1x": float(item.get("double_chance_1x") or (float(item["home_win"]) + float(item["draw"]))),
                "double_chance_x2": float(item.get("double_chance_x2") or (float(item["draw"]) + float(item["away_win"]))),
                "double_chance_12": float(item.get("double_chance_12") or (float(item["home_win"]) + float(item["away_win"]))),
                "dnb_home_win_if_decisive": float(item.get("dnb_home_win_if_decisive") or (float(item["home_win"]) / max(1e-12, float(item["home_win"]) + float(item["away_win"])))),
                "dnb_away_win_if_decisive": float(item.get("dnb_away_win_if_decisive") or (float(item["away_win"]) / max(1e-12, float(item["home_win"]) + float(item["away_win"])))),
                "expected_total": float(item["expected_total"]),
                "btts_yes": float(item["btts_yes"]),
                "btts_no": float(item["btts_no"]),
                "total_goals_markets": saved_total_markets,
                "team_goals_markets": saved_team_markets,
                "win_margin_markets": json.loads(item.get("win_margin_markets_json") or "{}"),
                "top_scorelines": json.loads(item["top_scorelines_json"]),
                "scoreline_matrix": json.loads(item.get("exact_scorelines_json") or "[]"),
                "_saved": True,
                "_generated_at": item.get("generated_at_utc", ""),
            }
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            pass

    if fixture.get('sport') != 'football':
        return None
    if str(fixture.get('status', '')).upper() not in {'SCHEDULED', 'TIMED', 'NS', 'NOT_STARTED'}:
        return None
    if history_for_calendar.empty:
        return None
    cutoff = fixture.get('kickoff_utc')
    home_home = team_history(history_for_calendar, fixture.get('home_team_id', ''), fixture.get('home_team', ''), cutoff, venue='home', limit=5)
    away_away = team_history(history_for_calendar, fixture.get('away_team_id', ''), fixture.get('away_team', ''), cutoff, venue='away', limit=5)
    league_home, league_away, _ = competition_goal_averages(history_for_calendar, fixture.get('competition', ''), cutoff, fixture.get('competition_id', ''))
    prediction = predict_match(summarize_team(home_home), summarize_team(away_away), league_home, league_away, min_team_matches=5)
    return prediction if prediction.get('available') else None

dias_es = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
meses_es = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

def fecha_espanol(valor):
    if pd.isna(valor):
        return "Fecha por confirmar"
    return f"{dias_es[valor.weekday()]} {valor.day} de {meses_es[valor.month - 1]} de {valor.year}"

calendar_days["fecha_local"] = calendar_days["kickoff_mexico"].apply(fecha_espanol)
for day, day_frame in calendar_days.groupby("fecha_local", sort=False):
    st.markdown(f"#### {day}")
    for competition, comp_frame in day_frame.groupby("competition", sort=False):
        with st.expander(f"🏆 {competition} · {len(comp_frame)} partidos", expanded=True):
            for _, fixture in comp_frame.iterrows():
                left, middle, right = st.columns([5, 2, 2])
                with left:
                    st.markdown(f"**{fixture['home_team']}**  vs  **{fixture['away_team']}**")
                    st.caption(f"{fixture['country']} · {fixture['sport']} · {fixture['status']}")
                    preview = preview_future_prediction(fixture)
                    if preview:
                        source_label = (
                            "PRONÓSTICO GUARDADO · " + preview.get("_generated_at", "")
                            if preview.get("_saved")
                            else "VISTA PREVIA · aún no archivada por la sincronización"
                        )
                        st.caption(source_label)
                        render_full_prediction_downloads(
                            fixture, preview, "calendar_{}".format(fixture["record_key"])
                        )
                        st.caption(
                            'EDGE · 1X2: Local {:.0%} | Empate {:.0%} | Visitante {:.0%} · '
                            'Goles esperados: {:.2f}'.format(
                                preview.get('home_win', 0), preview.get('draw', 0),
                                preview.get('away_win', 0), preview.get('expected_total', 0)
                            )
                        )
                        with st.expander("Ver mercados y marcadores EDGE", expanded=False):
                            st.caption(
                                'Ambos anotan: Sí {:.0%} | No {:.0%}'.format(
                                    preview.get('btts_yes', 0), preview.get('btts_no', 0)
                                )
                            )
                            st.caption(
                                'Doble oportunidad: 1X {:.0%} · X2 {:.0%} · 12 {:.0%}'.format(
                                    preview.get('double_chance_1x', 0),
                                    preview.get('double_chance_x2', 0),
                                    preview.get('double_chance_12', 0)
                                )
                            )
                            st.caption(
                                'DNB (condicional sin empate): Local {:.0%} · Visitante {:.0%}'.format(
                                    preview.get('dnb_home_win_if_decisive', 0),
                                    preview.get('dnb_away_win_if_decisive', 0)
                                )
                            )
                            market_rows = ["| Línea | Over gana | Under gana | Push |", "|:--:|--:|--:|--:|"]
                            for line, values in sorted(
                                preview.get('total_goals_markets', {}).items(),
                                key=lambda item: float(item[0])
                            ):
                                market_rows.append(
                                    "| {} | {:.1%} | {:.1%} | {:.1%} |".format(
                                        line, values.get('over', 0), values.get('under', 0),
                                        values.get('push', 0)
                                    )
                                )
                            st.markdown("\\n".join(market_rows))
                            team_markets = preview.get("team_goals_markets", {})
                            for side, label in (("home", fixture["home_team"]), ("away", fixture["away_team"])):
                                side_markets = team_markets.get(side, {})
                                if side_markets:
                                    st.caption(label + " · " + " | ".join(
                                        "{} O {:.0%}/U {:.0%}".format(line, values["over"], values["under"])
                                        for line, values in side_markets.items()
                                    ))
                            margins = preview.get("win_margin_markets", {})
                            if margins:
                                margin_parts = []
                                for side, label in (("home", "Local"), ("draw", "Empate"), ("away", "Visita")):
                                    values = margins.get(side, 0.0)
                                    if isinstance(values, dict):
                                        margin_parts.extend("{} +{}: {:.0%}".format(label, band, prob) for band, prob in values.items())
                                    else:
                                        margin_parts.append("{}: {:.0%}".format(label, values))
                                st.caption("Margen de victoria · " + " | ".join(margin_parts))
                            exact = preview.get("scoreline_matrix", [])
                            if exact:
                                with st.expander("Matriz de marcadores 0–6", expanded=False):
                                    lookup = {(x["home"], x["away"]): x["probability"] for x in exact}
                                    matrix = []
                                    for hg in range(7):
                                        matrix.append({"Goles local": hg, **{
                                            str(ag): "{:.2%}".format(lookup.get((hg, ag), 0.0))
                                            for ag in range(7)
                                        }})
                                    st.dataframe(pd.DataFrame(matrix), use_container_width=True, hide_index=True)
                            scores = preview.get('top_scorelines', [])
                            if scores:
                                score_text = " · ".join(
                                    "{}-{} ({:.1%})".format(
                                        item.get('home'), item.get('away'),
                                        item.get('probability', 0)
                                    )
                                    for item in scores
                                )
                                st.caption("Marcadores más probables: " + score_text)
                    elif str(fixture['status']).upper() in {'SCHEDULED', 'TIMED', 'NS', 'NOT_STARTED'} and fixture['sport'] == 'football':
                        st.caption('Pronóstico pendiente: muestra histórica insuficiente')
                with middle:
                    if has_confirmed_final_score(fixture["status"]) and str(fixture["home_score"]).strip() and str(fixture["away_score"]).strip():
                        st.markdown(f"**{fixture['home_score']} – {fixture['away_score']}**")
                    else:
                        st.caption(fixture["kickoff_mexico"].strftime("%H:%M") if pd.notna(fixture["kickoff_mexico"]) else "Hora N/D")
                with right:
                    if st.button("Ver análisis", key=f"open_{fixture['record_key']}", use_container_width=True):
                        st.session_state["calendar_selected_key"] = fixture["record_key"]
                        st.rerun()
                if st.session_state.get("calendar_selected_key") == fixture["record_key"]:
                    st.markdown("---")
                    st.markdown("### Análisis del encuentro seleccionado")
                    with st.container(border=True):
                        render_match_detail(fixture, historical_csv, fixture["record_key"], prediction_ledger)
