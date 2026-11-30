
import streamlit as st

from datetime import date, datetime
from zoneinfo import ZoneInfo


def format_football_games(games):
    rows = []

    for game in games:
        fixture = game.get("fixture", {})
        teams = game.get("teams", {})
        goals = game.get("goals", {})
        league = game.get("league", {})

        match_date = fixture.get("date", "")

        try:
            local_date = datetime.fromisoformat(
                match_date
            ).astimezone(
                ZoneInfo("America/Mexico_City")
            )
            match_time = local_date.strftime("%d/%m/%Y %H:%M")
        except Exception:
            match_time = match_date

        home_score = goals.get("home")
        away_score = goals.get("away")

        score = (
            f"{home_score} - {away_score}"
            if home_score is not None and away_score is not None
            else "Por jugar"
        )

        rows.append({
            "Hora México": match_time,
            "Competición": league.get("name"),
            "Local": teams.get("home", {}).get("name"),
            "Visitante": teams.get("away", {}).get("name"),
            "Marcador": score,
            "Estado": fixture.get("status", {}).get("long")
        })

    return rows


def format_basketball_games(games):
    rows = []

    for game in games:
        teams = game.get("teams", {})
        scores = game.get("scores", {})
        league = game.get("league", {})

        match_date = game.get("date", "")

        try:
            local_date = datetime.fromisoformat(
                match_date
            ).astimezone(
                ZoneInfo("America/Mexico_City")
            )
            match_time = local_date.strftime("%d/%m/%Y %H:%M")
        except Exception:
            match_time = match_date

        home_score = scores.get("home", {}).get("total")
        away_score = scores.get("away", {}).get("total")

        score = (
            f"{home_score} - {away_score}"
            if home_score is not None and away_score is not None
            else "Por jugar"
        )

        rows.append({
            "Hora México": match_time,
            "Competición": league.get("name"),
            "Local": teams.get("home", {}).get("name"),
            "Visitante": teams.get("away", {}).get("name"),
            "Marcador": score,
            "Estado": game.get("status", {}).get("long")
        })

    return rows


from api_client import get_football_fixtures
from api_client import get_basketball_games

from football_model import predict_football
from basketball_model import predict_basketball
from value_engine import evaluate_odds

st.set_page_config(
    page_title="EDGE | Predictor deportivo",
    page_icon="📊",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: #0b1220;
    color: #e8eef8;
}
section[data-testid="stSidebar"] {
    background: #111c2e;
}
div[data-testid="stMetric"] {
    background: #142238;
    padding: 14px;
    border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)

st.title("📊 EDGE")
st.caption("PLATAFORMA DE ANÁLISIS Y PREDICCIÓN DEPORTIVA")

st.sidebar.title("EDGE")
sport = st.sidebar.radio(
    "Selecciona el deporte",
    ["Fútbol", "Baloncesto"]
)

st.sidebar.markdown("---")
st.sidebar.caption("Versión experimental 1.0")

st.warning(
    "Prototipo inicial: utiliza estadísticas verificadas. "
    "Todavía no hay conexión automática a partidos ni cuotas reales."
)

if sport == "Fútbol":

    st.header("⚽ MOTOR PREDICTIVO DE FÚTBOL")

    col1, col2 = st.columns(2)

    with col1:
        home = st.text_input("Equipo local", "Equipo local")
        hs = st.number_input(
            "Goles a favor por partido",
            0.0, 6.0, 1.6, 0.1
        )
        hc = st.number_input(
            "Goles recibidos por partido",
            0.0, 6.0, 1.0, 0.1
        )

    with col2:
        away = st.text_input("Equipo visitante", "Equipo visitante")
        aws = st.number_input(
            "Goles a favor por partido",
            0.0, 6.0, 1.2, 0.1
        )
        awc = st.number_input(
            "Goles recibidos por partido",
            0.0, 6.0, 1.4, 0.1
        )

    avg = st.number_input(
        "Promedio de goles por equipo en la competición",
        0.1, 4.0, 1.35, 0.05
    )

    if st.button("CALCULAR PRONÓSTICO", type="primary"):
        r = predict_football(hs, hc, aws, awc, avg)

        st.subheader(f"{home} vs {away}")

        a, b, c = st.columns(3)
        a.metric("Victoria local", f"{r['home_win']:.1%}")
        b.metric("Empate", f"{r['draw']:.1%}")
        c.metric("Victoria visitante", f"{r['away_win']:.1%}")

        a, b, c = st.columns(3)
        a.metric("Goles esperados local", f"{r['home_xg']:.2f}")
        b.metric("Goles esperados visitante", f"{r['away_xg']:.2f}")
        c.metric("Más de 2.5 goles", f"{r['over_25']:.1%}")

        st.metric("Ambos equipos anotan", f"{r['btts']:.1%}")

        st.caption(
            "Modelo Poisson básico. Aún no incluye Elo, "
            "lesiones, alineaciones ni ajuste Dixon-Coles."
        )

else:

    st.header("🏀 MOTOR PREDICTIVO DE BALONCESTO")

    col1, col2 = st.columns(2)

    with col1:
        home = st.text_input(
            "Equipo local", "Equipo local", key="bh"
        )
        hf = st.number_input(
            "Puntos anotados por partido",
            40.0, 160.0, 84.0, 1.0
        )
        ha = st.number_input(
            "Puntos recibidos por partido",
            40.0, 160.0, 78.0, 1.0
        )

    with col2:
        away = st.text_input(
            "Equipo visitante", "Equipo visitante", key="ba"
        )
        af = st.number_input(
            "Puntos anotados por partido",
            40.0, 160.0, 80.0, 1.0
        )
        aa = st.number_input(
            "Puntos recibidos por partido",
            40.0, 160.0, 83.0, 1.0
        )

    pace = st.slider(
        "Ajuste de ritmo",
        0.85, 1.15, 1.0, 0.01
    )

    if st.button("CALCULAR PRONÓSTICO", type="primary"):
        r = predict_basketball(hf, ha, af, aa, pace)

        st.subheader(f"{home} vs {away}")

        a, b, c = st.columns(3)
        a.metric("Probabilidad local", f"{r['home_win']:.1%}")
        b.metric("Probabilidad visitante", f"{r['away_win']:.1%}")
        c.metric("Total esperado", f"{r['total']:.1f}")

        a, b = st.columns(2)
        a.metric("Puntos local", f"{r['home_points']:.1f}")
        b.metric("Puntos visitante", f"{r['away_points']:.1f}")

        st.caption(
            "Modelo inicial de promedios ofensivos y defensivos. "
            "Todavía no incorpora descanso, lesiones ni ritmo real."
        )

st.divider()

st.header("💹 EVALUADOR DE CUOTAS")

col1, col2 = st.columns(2)

with col1:
    probability = st.number_input(
        "Probabilidad estimada (%)",
        1, 99, 60
    ) / 100

with col2:
    odds = st.number_input(
        "Cuota decimal",
        1.01, 100.0, 1.80, 0.01
    )

if st.button("EVALUAR CUOTA"):
    ev = evaluate_odds(probability, odds)

    st.metric("Valor esperado", f"{ev:+.1%}")
    st.metric("Probabilidad de equilibrio", f"{1 / odds:.1%}")

    if ev > 0:
        st.success(
            "Valor esperado positivo según la probabilidad introducida. "
            "No garantiza ganancias."
        )
    else:
        st.info("No hay valor esperado positivo con estos datos.")

st.divider()
st.caption(
    "EDGE · Herramienta experimental de investigación deportiva. "
    "No realiza apuestas ni garantiza resultados."
)


st.divider()

st.header("🔌 CONEXIÓN API-SPORTS")

st.caption(
    "Consulta automática de partidos mediante API-Sports."
)

api_date = st.date_input(
    "Selecciona la fecha de consulta",
    value=date.today(),
    key="api_date"
)

api_date_string = api_date.strftime("%Y-%m-%d")

col1, col2 = st.columns(2)

with col1:
    if st.button("CONSULTAR FÚTBOL"):
        try:
            data = get_football_fixtures(api_date_string)
            games = data.get("response", [])

            st.success(
                f"Conexión correcta. Partidos encontrados: {len(games)}"
            )

            if games:
                st.json(games[:5])
            else:
                st.info("No hay partidos disponibles para esta fecha.")

        except Exception as e:
            st.error(f"Error en fútbol: {e}")

with col2:
    if st.button("CONSULTAR BALONCESTO"):
        try:
            data = get_basketball_games(api_date_string)
            games = data.get("response", [])

            st.success(
                f"Conexión correcta. Partidos encontrados: {len(games)}"
            )

            if games:
                st.json(games[:5])
            else:
                st.info("No hay partidos disponibles para esta fecha.")

        except Exception as e:
            st.error(f"Error en baloncesto: {e}")

