"""Centro de auditoría del modelo EDGE V2."""
import os

import pandas as pd
import streamlit as st

from historical_analysis import parse_history_csv
from live_data import load_historical_csv
from model_validation import walk_forward_backtest

st.set_page_config(page_title="EDGE V2 | Auditoría del modelo", page_icon="📊", layout="wide")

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
st.title("📊 Auditoría del modelo")
st.caption(
    "Evaluación cronológica: cada pronóstico se reconstruye usando solo partidos "
    "anteriores al encuentro evaluado. No es una promesa de rendimiento futuro."
)


def setting(name):
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:
        return None


@st.cache_data(ttl=1800, max_entries=1, show_spinner=False)
def run_audit(csv_text):
    frame = parse_history_csv(csv_text)
    valid_history_rows = len(frame)
    report = walk_forward_backtest(
        frame,
        min_team_matches=5,
        max_team_matches=10,
        min_competition_matches=5,
        include_predictions=False,
    )
    return valid_history_rows, report


token = setting("GITHUB_TOKEN")
branch = setting("GITHUB_BRANCH") or "edge-v2-development"
if branch != "edge-v2-development":
    st.error("Protección activa: esta auditoría solo consulta edge-v2-development.")
    st.stop()

try:
    with st.spinner("Recuperando histórico y reconstruyendo los pronósticos..."):
        csv_text = load_historical_csv(token, branch)
    if not csv_text:
        st.warning("No se pudo recuperar el histórico protegido.")
        st.stop()
    valid_history_rows, report = run_audit(csv_text)
except Exception as exc:
    st.error(f"No se pudo completar la auditoría: {exc}")
    st.stop()

if not report.get("matches_evaluated"):
    st.warning(report.get("reason", "No hay muestra suficiente."))
    st.stop()

st.subheader("Cobertura de la evaluación")
a, b, c, d = st.columns(4)
a.metric("Partidos históricos válidos", f"{valid_history_rows:,}")
b.metric("Pronósticos evaluados", f"{report['matches_evaluated']:,}")
c.metric("No evaluados", f"{report.get('matches_not_evaluated', 0):,}")
d.metric("Cobertura", f"{report['matches_evaluated'] / max(1, report.get('rows_with_valid_date_and_score', valid_history_rows)):.1%}")
st.caption(
    f"Periodo evaluado: {report.get('first_test_kickoff', 'N/D')} a "
    f"{report.get('last_test_kickoff', 'N/D')} · método walk-forward cronológico estricto."
)

st.subheader("Mercado 1X2")
model = report["model_1x2"]
baseline = report["baseline_1x2"]
metrics = pd.DataFrame([
    {"Métrica": "Acierto del resultado más probable", "EDGE": model["accuracy"], "Referencia histórica": baseline["accuracy"]},
    {"Métrica": "Log loss (menor es mejor)", "EDGE": model["log_loss"], "Referencia histórica": baseline["log_loss"]},
    {"Métrica": "Brier (menor es mejor)", "EDGE": model["brier"], "Referencia histórica": baseline["brier"]},
])
st.dataframe(metrics, use_container_width=True, hide_index=True)
st.caption("La referencia es la frecuencia 1X2 histórica previa de cada competición, con suavizado.")

st.subheader("Mercados de goles: probabilidad y calibración")
market_rows = []
for line, values in report.get("markets", {}).get("total_goals", {}).items():
    raw = values["over"]
    calibrated = values["over_rolling_calibrated"]
    under_raw = values["under"]
    under_cal = values["under_rolling_calibrated"]
    market_rows.append({
        "Línea": line,
        "Over Brier": raw["brier"],
        "Over Brier calibrado": calibrated["brier"],
        "Over Log loss": raw["log_loss"],
        "Over Log loss calibrado": calibrated["log_loss"],
        "Under Brier": under_raw["brier"],
        "Under Brier calibrado": under_cal["brier"],
    })
if market_rows:
    st.dataframe(pd.DataFrame(market_rows), use_container_width=True, hide_index=True)
    st.caption("Brier y log loss más bajos indican mejor puntuación probabilística. La calibración es secuencial y usa solo resultados anteriores.")

st.subheader("Goles por equipo: calibración histórica")
team_rows = []
for side, lines in report.get("markets", {}).get("team_goals", {}).items():
    side_label = "Local" if side == "home" else "Visitante"
    for line, details in lines.items():
        for direction in ("over", "under"):
            metrics = details[direction]
            team_rows.append({
                "Equipo": side_label,
                "Línea": line,
                "Selección": direction.upper(),
                "N": sum(bucket["matches"] for bucket in metrics.get("calibration", [])),
                "Acierto": metrics.get("accuracy"),
                "Brier": metrics.get("brier"),
                "Log loss": metrics.get("log_loss"),
            })
if team_rows:
    st.dataframe(pd.DataFrame(team_rows), use_container_width=True, hide_index=True)
    st.caption("Acierto = selección binaria más probable (>50%). Brier y log loss evalúan la calidad de las probabilidades completas.")

st.subheader("Márgenes de victoria: calibración histórica")
margin_rows = []
for outcome, metrics in report.get("markets", {}).get("winning_margin", {}).items():
    margin_rows.append({
        "Resultado": outcome.replace("_", " ").upper(),
        "N": sum(bucket["matches"] for bucket in metrics.get("calibration", [])),
        "Acierto": metrics.get("accuracy"),
        "Brier": metrics.get("brier"),
        "Log loss": metrics.get("log_loss"),
    })
if margin_rows:
    st.dataframe(pd.DataFrame(margin_rows), use_container_width=True, hide_index=True)
    st.caption("Cada margen se evalúa como evento binario frente a todos los demás resultados.")

st.subheader("Ambos equipos anotan")
btts = report["markets"]["btts_yes"]
btts_cal = report["markets"]["btts_yes_rolling_calibrated"]
st.dataframe(pd.DataFrame([
    {"Métrica": "Brier", "Sin calibrar": btts["brier"], "Calibración secuencial": btts_cal["brier"]},
    {"Métrica": "Log loss", "Sin calibrar": btts["log_loss"], "Calibración secuencial": btts_cal["log_loss"]},
    {"Métrica": "Acierto binario", "Sin calibrar": btts["accuracy"], "Calibración secuencial": btts_cal["accuracy"]},
]), use_container_width=True, hide_index=True)

st.subheader("Marcadores exactos")
score = report["scorelines"]
s1, s2, s3 = st.columns(3)
s1.metric("Marcador más probable acertado", f"{score['top1_hit_rate']:.1%}")
s2.metric("Resultado entre los 5 principales", f"{score['top5_hit_rate']:.1%}")
s3.metric("Probabilidad media asignada al marcador real", f"{score['mean_exact_score_probability']:.2%}")
st.caption("El marcador exacto es un mercado de baja probabilidad por naturaleza; estos porcentajes no deben confundirse con el acierto 1X2.")

with st.expander("Resultados por competición", expanded=False):
    rows = report.get("competition_breakdown_min_30", [])
    if rows:
        comp = pd.DataFrame(rows)
        comp["Acierto 1X2"] = comp["accuracy_1x2"].map(lambda x: f"{x:.1%}")
        comp["Log loss 1X2"] = comp["log_loss_1x2"].map(lambda x: f"{x:.4f}")
        comp["Marcador en top 5"] = comp["top_scoreline_hit_rate"].map(lambda x: f"{x:.1%}")
        st.dataframe(
            comp[["competition", "competition_code", "matches", "Acierto 1X2", "Log loss 1X2", "Marcador en top 5"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Todavía no hay competiciones con 30 o más pronósticos evaluados.")

with st.expander("Por qué se excluyeron partidos", expanded=False):
    skipped = report.get("skipped_reasons", {})
    if skipped:
        total_skipped = sum(skipped.values())
        st.write(f"Exclusiones clasificadas: {total_skipped:,}")
        st.dataframe(
            pd.DataFrame([
                {"Motivo": key.replace("_", " "), "Partidos": value}
                for key, value in sorted(skipped.items(), key=lambda x: -x[1])
            ]),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No se registraron exclusiones en las categorías del backtest.")

st.warning(
    "EDGE V2 sigue en fase experimental. Estas métricas no incorporan todavía "
    "cuotas históricas, margen de casa, rendimiento financiero ni validación prospectiva."
)
