import io
import csv
import time
import streamlit as st

from github_storage import (
    load_csv,
    save_csv,
    load_progress,
    save_progress
)
from datetime import date, datetime
from zoneinfo import ZoneInfo

from api_client import get_football_fixtures, get_basketball_games
from football_model import predict_football
from basketball_model import predict_basketball
from value_engine import evaluate_odds

import pandas as pd

from football_collector import collect_batch, collect_one_block

# ==========================================
# FUNCIONES PARA FORMATEAR LOS PARTIDOS
# ==========================================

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


# ==========================================
# CONFIGURACIÓN DE EDGE
# ==========================================

st.set_page_config(
    page_title="EDGE V2 | Desarrollo | Predictor deportivo",
    page_icon="📊",
    layout="wide"
)

from navigation_ui import render_back_to_top
render_back_to_top()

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

st.title("📊 EDGE V2 — DESARROLLO")
st.caption("PLATAFORMA DE ANÁLISIS Y PREDICCIÓN DEPORTIVA | ENTORNO DE DESARROLLO")

st.sidebar.title("EDGE V2 · DEV")

sport = st.sidebar.radio(
    "Selecciona el deporte",
    ["Fútbol", "Baloncesto"]
)

st.sidebar.markdown("---")
st.sidebar.caption("V2 · DESARROLLO")

st.info(
    "Los motores predictivos están en fase de desarrollo."
)


# ==========================================
# MOTOR DE FÚTBOL
# ==========================================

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


# ==========================================
# MOTOR DE BALONCESTO
# ==========================================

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


# ==========================================
# CONEXIÓN AUTOMÁTICA API-SPORTS
# ==========================================

st.divider()

st.header("🔌 CONEXIÓN API-SPORTS")

st.caption(
    "Consulta automática de partidos de fútbol y baloncesto."
)

api_date = st.date_input(
    "Selecciona la fecha de consulta",
    value=date.today(),
    format="DD/MM/YYYY",
    key="api_date"
)

api_date_string = api_date.strftime("%Y-%m-%d")

col1, col2 = st.columns(2)

with col1:

    if st.button("⚽ CONSULTAR FÚTBOL"):

        try:
            with st.spinner("Consultando partidos de fútbol..."):

                data = get_football_fixtures(api_date_string)
                games = data.get("response", [])

            st.success(
                f"Conexión correcta. Partidos encontrados: {len(games)}"
            )

            if games:
                st.dataframe(
                    format_football_games(games),
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.info("No hay partidos disponibles para esta fecha.")

        except Exception as e:
            st.error(f"Error en fútbol: {e}")


with col2:

    if st.button("🏀 CONSULTAR BALONCESTO"):

        try:
            with st.spinner("Consultando partidos de baloncesto..."):

                data = get_basketball_games(api_date_string)
                games = data.get("response", [])

            st.success(
                f"Conexión correcta. Partidos encontrados: {len(games)}"
            )

            if games:
                st.dataframe(
                    format_basketball_games(games),
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.info("No hay partidos disponibles para esta fecha.")

        except Exception as e:
            st.error(f"Error en baloncesto: {e}")
            
            

# ==========================================
# PRUEBAS DE CONEXION FOOTBALL-DATA.ORG
# ==========================================

from football_data_client import get_competitions, get_matches

st.divider()
st.header("FUENTE DE DATOS: FOOTBALL-DATA.ORG")


# ==========================================
# 1. CONSULTAR COMPETICIONES
# ==========================================

st.subheader("1. Competiciones disponibles")

if st.button("Consultar competiciones disponibles"):
    try:
        data = get_competitions()
        competitions = data.get("competitions", [])

        st.success(
            f"Conexión correcta. Competiciones recibidas: {len(competitions)}"
        )

        if competitions:
            rows = []

            for comp in competitions:
                rows.append({
                    "Competición": comp.get("name"),
                    "Código": comp.get("code"),
                    "País": comp.get("area", {}).get("name")
                })

            st.dataframe(
                rows,
                use_container_width=True,
                hide_index=True
            )
        else:
            st.warning("La API no devolvió competiciones.")

    except Exception as e:
        st.error(f"Error de conexión: {e}")


# ==========================================
# 2. CONSULTAR PARTIDOS DE UN DIA
# ==========================================

st.divider()
st.subheader("2. Consulta de partidos por fecha")

fecha_prueba = st.date_input(
    "Selecciona una fecha",
    value=date.today(),
    format="DD/MM/YYYY",
    key="fecha_prueba"
)

if st.button("Consultar partidos de esa fecha"):
    try:
        fecha = fecha_prueba.strftime("%Y-%m-%d")

        data = get_matches(fecha, fecha)
        matches = data.get("matches", [])

        st.success(f"Partidos recibidos: {len(matches)}")

        if matches:
            rows = []

            for match in matches:
                score = match.get("score", {})
                full_time = score.get("fullTime", {})

                rows.append({
                    "Fecha UTC": match.get("utcDate"),
                    "Competición": match.get("competition", {}).get("name"),
                    "Local": match.get("homeTeam", {}).get("name"),
                    "Visitante": match.get("awayTeam", {}).get("name"),
                    "Estado": match.get("status"),
                    "Goles local": full_time.get("home"),
                    "Goles visitante": full_time.get("away")
                })

            st.dataframe(
                rows,
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No se encontraron partidos para esa fecha.")

    except Exception as e:
        st.error(f"Error consultando partidos: {e}")


# ==========================================
# 3. CONSULTA DE COBERTURA SEMANAL
# ==========================================

st.divider()
st.subheader("3. Prueba de cobertura semanal")

fecha_inicio = st.date_input(
    "Fecha inicial",
    value=date(2026, 11, 23),
    format="DD/MM/YYYY",
    key="fecha_inicio_semanal"
)

fecha_final = st.date_input(
    "Fecha final",
    value=date(2026, 11, 29),
    format="DD/MM/YYYY",
    key="fecha_final_semanal"
)

if st.button("Consultar semana completa"):

    if fecha_final < fecha_inicio:
        st.error("La fecha final no puede ser anterior a la inicial.")

    elif (fecha_final - fecha_inicio).days > 9:
        st.error("Selecciona un rango máximo de 10 días.")

    else:
        try:
            data = get_matches(
                fecha_inicio.strftime("%Y-%m-%d"),
                fecha_final.strftime("%Y-%m-%d")
            )

            matches = data.get("matches", [])

            st.success(
                f"Partidos encontrados: {len(matches)}"
            )

            st.write("Resumen de la consulta:")
            st.json(data.get("resultSet", {}))

            if matches:
                rows = []

                for match in matches:
                    score = match.get("score", {})
                    full_time = score.get("fullTime", {})

                    rows.append({
                        "Fecha UTC": match.get("utcDate"),
                        "Competición": match.get("competition", {}).get("name"),
                        "Local": match.get("homeTeam", {}).get("name"),
                        "Visitante": match.get("awayTeam", {}).get("name"),
                        "Estado": match.get("status"),
                        "Goles local": full_time.get("home"),
                        "Goles visitante": full_time.get("away")
                    })

                st.dataframe(
                    rows,
                    use_container_width=True,
                    hide_index=True
                )

            else:
                st.warning("No se encontraron partidos en ese periodo.")

        except Exception as e:
            st.error(f"Error consultando la semana: {e}")


# ==========================================
# CENTRO DE DATOS HISTORICOS EDGE
# ==========================================

st.divider()

st.header("🗄️ CENTRO DE DATOS HISTÓRICOS")

st.write(
    "Recopilación de partidos de todas las competiciones "
    "disponibles en Football-Data.org."
)


# ==========================================
# INICIALIZAR ALMACENAMIENTO DE SESION
# ==========================================

if "edge_football_rows" not in st.session_state:
    st.session_state.edge_football_rows = []

if "edge_next_date" not in st.session_state:
    st.session_state.edge_next_date = None

if "edge_collection_finished" not in st.session_state:
    st.session_state.edge_collection_finished = False

if "edge_restricted_periods" not in st.session_state:
    st.session_state.edge_restricted_periods = []

if "edge_progress_start" not in st.session_state:
    st.session_state.edge_progress_start = None

if "edge_progress_end" not in st.session_state:
    st.session_state.edge_progress_end = None


# ==========================================
# RECUPERAR BASE HISTORICA DESDE GITHUB
# ==========================================

if "edge_github_loaded" not in st.session_state:

    try:
        github_csv = load_csv()

        if github_csv:

            github_df = pd.read_csv(
                io.StringIO(github_csv)
            )

            if "ID partido" not in github_df.columns:
                raise ValueError(
                    "El CSV de GitHub no contiene la columna ID partido."
                )

            github_rows = github_df.to_dict("records")

            st.session_state.edge_football_rows = github_rows

            st.success(
                f"Base histórica recuperada desde GitHub: "
                f"{len(github_rows)} partidos."
            )

        else:
            st.info(
                "Todavía no existe una base histórica en GitHub."
            )

        st.session_state.edge_github_loaded = True

    except Exception as error:
        st.error(
            f"No se pudo recuperar la base desde GitHub: {error}"
        )


# ==========================================
# RECUPERAR PROGRESO DE RECOPILACION
# ==========================================

if "edge_progress_loaded" not in st.session_state:

    try:
        saved_progress = load_progress()

        if saved_progress:

            next_date = saved_progress.get("next_date")

            if next_date:
                st.session_state.edge_next_date = date.fromisoformat(
                    next_date
                )

            st.session_state.edge_progress_start = (
                saved_progress.get("start_date")
            )

            st.session_state.edge_progress_end = (
                saved_progress.get("end_date")
            )

            st.session_state.edge_collection_finished = (
                saved_progress.get("finished", False)
            )

            st.session_state.edge_restricted_periods = (
                saved_progress.get("restricted_periods", [])
            )

            st.success(
                "Progreso de recopilación recuperado desde GitHub."
            )

        st.session_state.edge_progress_loaded = True

    except Exception as error:
        st.error(
            f"No se pudo recuperar el progreso: {error}"
        )



# Selección del periodo

col1, col2 = st.columns(2)

with col1:
    historical_start = st.date_input(
        "Fecha inicial histórica",
        value=date(2023, 10, 1),
        format="DD/MM/YYYY",
        key="historical_start"
    )

with col2:
    historical_end = st.date_input(
        "Fecha final histórica",
        value=date.today(),
        format="DD/MM/YYYY",
        key="historical_end"
    )

# COMPROBACION TEMPORAL DEL PROGRESO

st.subheader("🔍 Diagnóstico del progreso")

st.write(
    "Inicio guardado:",
    st.session_state.get("edge_progress_start")
)

st.write(
    "Final guardado:",
    st.session_state.get("edge_progress_end")
)

st.write(
    "Inicio seleccionado:",
    historical_start.isoformat()
)

st.write(
    "Final seleccionado:",
    historical_end.isoformat()
)

st.write(
    "Próxima fecha:",
    st.session_state.get("edge_next_date")
)

st.divider()
st.subheader("💾 Respaldo permanente en GitHub")

if st.button("GUARDAR BASE HISTÓRICA EN GITHUB", type="primary"):

    rows = st.session_state.edge_football_rows

    if not rows:
        st.error(
            "La base está vacía. No se guardó nada en GitHub."
        )

    else:
        try:
            historical_df = pd.DataFrame(rows)

            csv_content = historical_df.to_csv(
                index=False
            )

            save_csv(csv_content)

            st.success(
                f"Respaldo guardado correctamente. "
                f"Partidos almacenados: {len(historical_df)}."
            )

        except Exception as error:
            st.error(
                f"No se pudo guardar el respaldo: {error}"
            )


# ==========================================
# IMPORTAR Y FUSIONAR BASE HISTÓRICA ANTERIOR
# ==========================================

st.subheader("📂 Recuperar base histórica anterior")

uploaded_csv = st.file_uploader(
    "Selecciona tu archivo EDGE_futbol_historico.csv",
    type=["csv"],
    key="edge_upload_csv"
)


def is_empty(value):
    """Detecta valores vacíos, incluyendo NaN."""
    if value is None:
        return True

    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass

    return isinstance(value, str) and value.strip() == ""


def normalize_match_id(value):
    """Normaliza el ID para evitar diferencias entre 535190 y 535190.0."""
    if is_empty(value):
        return None

    value = str(value).strip()

    try:
        numeric_value = float(value)

        if numeric_value.is_integer():
            return str(int(numeric_value))

    except (ValueError, TypeError):
        pass

    return value


if uploaded_csv is not None:

    if st.button("IMPORTAR Y FUSIONAR BASE HISTÓRICA"):

        try:
            imported_df = pd.read_csv(uploaded_csv)
            imported_rows = imported_df.to_dict("records")

            existing_rows = st.session_state.edge_football_rows

            # Crear índice de partidos que EDGE ya tiene
            existing_keys = {}

            for index, row in enumerate(existing_rows):
                key = normalize_match_id(row.get("ID partido"))

                if key is not None:
                    existing_keys[key] = index

            added = 0
            updated = 0
            unchanged = 0

            for imported_row in imported_rows:

                key = normalize_match_id(
                    imported_row.get("ID partido")
                )

                if key is None:
                    continue

                # Si el partido no existe, agregarlo
                if key not in existing_keys:

                    existing_rows.append(imported_row)
                    existing_keys[key] = len(existing_rows) - 1
                    added += 1

                else:
                    # Si existe, completar únicamente campos vacíos
                    index = existing_keys[key]
                    current_row = existing_rows[index]

                    changed = False

                    for field, value in imported_row.items():

                        if (
                            is_empty(current_row.get(field))
                            and not is_empty(value)
                        ):
                            current_row[field] = value
                            changed = True

                    if changed:
                        updated += 1
                    else:
                        unchanged += 1

            st.session_state.edge_football_rows = existing_rows

            st.success("Fusión de base histórica terminada.")

            col1, col2, col3 = st.columns(3)

            col1.metric("Partidos agregados", added)
            col2.metric("Partidos actualizados", updated)
            col3.metric("Sin cambios", unchanged)

            st.info(
                f"Total acumulado en EDGE: "
                f"{len(existing_rows)} partidos."
            )

        except Exception as error:
            st.error(
                f"No se pudo importar la base histórica: {error}"
            )

# Mostrar estadísticas

st.divider()

total_matches = len(st.session_state.edge_football_rows)

st.metric(
    "Partidos acumulados en esta sesión",
    total_matches
)

if st.session_state.edge_next_date:
    st.info(
        "Próxima fecha pendiente: "
        + st.session_state.edge_next_date.strftime("%d/%m/%Y")
    )


# Iniciar o continuar recopilación

# ==========================================
# RECOPILACION AUTOMATICA EDGE
# ==========================================

st.divider()
st.header("🚀 RECOPILACIÓN AUTOMÁTICA")

st.write(
    "EDGE recopilará los partidos históricos por bloques, "
    "guardará cada avance en GitHub y podrá continuar "
    "desde la última fecha pendiente."
)

st.caption(
    "Cada ejecución procesa hasta 4 bloques de máximo 10 días."
)

if st.button(
    "🚀 INICIAR / CONTINUAR RECOPILACIÓN AUTOMÁTICA",
    type="primary"
):

    if historical_end < historical_start:

        st.error(
            "La fecha final no puede ser anterior a la inicial."
        )

    else:

        selected_start = historical_start.isoformat()
        selected_end = historical_end.isoformat()

        # Detectar si se está trabajando con un periodo diferente

        st.write("DEBUG - Inicio guardado:", st.session_state.edge_progress_start)
        st.write("DEBUG - Final guardado:", st.session_state.edge_progress_end)
        st.write("DEBUG - Inicio seleccionado:", selected_start)
        st.write("DEBUG - Final seleccionado:", selected_end)
        st.write("DEBUG - Próxima fecha:", st.session_state.edge_next_date)

        different_period = (
            st.session_state.edge_progress_start != selected_start
            or st.session_state.edge_progress_end != selected_end
        )

        different_period = (
            st.session_state.edge_progress_start != selected_start
            or st.session_state.edge_progress_end != selected_end
        )

        if different_period:

            st.session_state.edge_progress_start = selected_start
            st.session_state.edge_progress_end = selected_end
            st.session_state.edge_next_date = historical_start
            st.session_state.edge_collection_finished = False
            st.session_state.edge_restricted_periods = []

        elif st.session_state.edge_next_date is None:

            st.session_state.edge_next_date = historical_start

        current_date = st.session_state.edge_next_date

        total_new = 0
        total_updated = 0
        processed_blocks = 0
        errors = []

        if current_date > historical_end:

            st.success(
                "El periodo seleccionado ya está recopilado."
            )

        else:

            progress_bar = st.progress(0)

            status_text = st.empty()

            with st.spinner(
                "EDGE está recopilando y guardando los partidos..."
            ):

                while (
                    current_date <= historical_end
                    and processed_blocks < 4
                ):

                    block_end = min(
                        historical_end,
                        current_date + pd.Timedelta(days=9)
                    )

                    status_text.write(
                        f"Consultando del {current_date} "
                        f"al {block_end}..."
                    )

                    try:

                        result = collect_one_block(
                            start_date=current_date,
                            end_date=historical_end,
                            existing_rows=(
                                st.session_state.edge_football_rows
                            )
                        )

                        # Preparar los nuevos datos sin avanzar todavía el cursor

                        new_rows = result["rows"]

                        historical_df = pd.DataFrame(new_rows)

                        # Primero guardar los partidos en GitHub

                        save_csv(
                            historical_df.to_csv(index=False)
                        )

                        # Solo después de confirmar el guardado, actualizar la sesión

                        st.session_state.edge_football_rows = new_rows

                        total_new += result["new_matches"]
                        total_updated += result["updated_matches"]

                        current_date = result["next_date"]

                        st.session_state.edge_next_date = current_date

                        processed_blocks += 1

                        # Guardar progreso después de cada bloque

                        progress_data = {
                            "start_date": selected_start,
                            "end_date": selected_end,
                            "next_date": current_date.isoformat(),
                            "finished": current_date > historical_end,
                            "restricted_periods": (
                                st.session_state.edge_restricted_periods
                            )
                        }

                        save_progress(progress_data)

                        st.session_state.edge_collection_finished = (
                            current_date > historical_end
                        )

                        progress_bar.progress(
                            min(
                                processed_blocks / 4,
                                1.0
                            )
                        )

                        if current_date <= historical_end:
                            time.sleep(7)

                    
                    except Exception as error:

                        errors.append(
                            f"El bloque que comienza el "
                            f"{current_date} NO se completó. "
                            f"EDGE conserva esta fecha para reintentar. "
                            f"Detalle: {error}"
                        )

                        # MUY IMPORTANTE:
                        # No avanzar la fecha.
                        # No marcar el bloque como completado.
                        # No guardar un progreso que lo salte.

                        st.session_state.edge_next_date = current_date

                        break

            # ==========================================
            # RESUMEN DE LA EJECUCION
            # ==========================================

            st.divider()

            st.subheader("Resultado de la recopilación")

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Bloques procesados",
                processed_blocks
            )

            col2.metric(
                "Partidos nuevos",
                total_new
            )

            col3.metric(
                "Partidos actualizados",
                total_updated
            )

            st.metric(
                "Total de partidos en EDGE",
                len(st.session_state.edge_football_rows)
            )

            for error_message in errors:
                st.warning(error_message)

            if current_date > historical_end:

                st.session_state.edge_collection_finished = True

                st.success(
                    "¡Periodo histórico completado!"
                )

            else:

                st.info(
                    "Recopilación pausada. "
                    f"La próxima fecha pendiente es "
                    f"{current_date.strftime('%d/%m/%Y')}."
                )

            # Actualizar el progreso final

            try:

                progress_data = {
                    "start_date": selected_start,
                    "end_date": selected_end,
                    "next_date": current_date.isoformat(),
                    "finished": current_date > historical_end,
                    "restricted_periods": (
                        st.session_state.edge_restricted_periods
                    )
                }

                save_progress(progress_data)

                st.success(
                    "💾 Avance y base histórica respaldados en GitHub."
                )

            except Exception as error:

                st.error(
                    f"No se pudo guardar el progreso final: {error}"
                )


# ==========================================
# RECOPILACION MANUAL ANTERIOR
# ==========================================

with st.expander("Recopilación manual anterior"):

    
    if st.button("🔎 VERIFICAR PERIODO SIN MODIFICAR LA BASE"):

        if historical_end < historical_start:
            st.error("La fecha final no puede ser anterior a la inicial.")

        elif (historical_end - historical_start).days > 9:
            st.warning("Selecciona un periodo máximo de 10 días.")

        else:
            try:
                with st.spinner("Consultando directamente la API..."):

                    result = collect_one_block(
                        start_date=historical_start,
                        end_date=historical_end,
                        existing_rows=[]
                    )

                st.success(
                    f"Consulta terminada. "
                    f"Partidos encontrados: {result['found_matches']}"
                )

                if result["rows"]:
                    st.dataframe(
                        pd.DataFrame(result["rows"]),
                        use_container_width=True
                    )
                else:
                    st.warning("La API no devolvió partidos para este periodo.")

            except Exception as error:
                st.error(f"Error durante la verificación: {error}")


    # ==========================================
    # RECUPERAR PERIODOS HISTORICOS FALTANTES
    # Esta herramienta NO modifica football_progress.json.
    # ==========================================

    st.divider()
    st.subheader("🔧 Recuperar periodos históricos faltantes")
    st.caption(
        "Consulta un periodo de hasta 10 días, fusiona los partidos "
        "por ID y guarda el CSV solo si hay cambios. "
        "No modifica la próxima fecha de recopilación."
    )

    recovery_periods = {
        "Julio 2025 (11 al 20)": (date(2025, 7, 11), date(2025, 7, 20)),
        "Julio 2025 (21 al 30)": (date(2025, 7, 21), date(2025, 7, 30)),
        "Agosto 2025 (10 al 19)": (date(2025, 8, 10), date(2025, 8, 19)),
        "Agosto 2025 (20 al 29)": (date(2025, 8, 20), date(2025, 8, 29)),
        "Agosto 28 a septiembre 6 de 2025": (date(2025, 8, 28), date(2025, 9, 6)),
        "Septiembre 2025 (17 al 26)": (date(2025, 9, 17), date(2025, 9, 26)),
        "Septiembre 27 a octubre 6 de 2025": (date(2025, 9, 27), date(2025, 10, 6)),
        "Octubre 2025 (17 al 26)": (date(2025, 10, 17), date(2025, 10, 26)),
        "Octubre 27 a noviembre 5 de 2025": (date(2025, 10, 27), date(2025, 11, 5)),
        "Noviembre 2025 (6 al 15)": (date(2025, 11, 6), date(2025, 11, 15)),
        "Noviembre 2025 (16 al 25)": (date(2025, 11, 16), date(2025, 11, 25)),
        "Noviembre 26 a diciembre 5 de 2025": (date(2025, 11, 26), date(2025, 12, 5)),
        "Diciembre 2025 (6 al 15)": (date(2025, 12, 6), date(2025, 12, 15)),
    }

    selected_recovery_period = st.selectbox(
        "Selecciona el periodo que quieres recuperar",
        list(recovery_periods.keys()),
        key="edge_selected_recovery_period"
    )

    if st.button(
        "🔧 CONSULTAR Y RECUPERAR ESTE PERIODO",
        key="edge_recover_historical_period"
    ):
        recovery_start, recovery_end = recovery_periods[
            selected_recovery_period
        ]

        try:
            with st.spinner(
                f"Consultando del {recovery_start} al {recovery_end}..."
            ):
                recovery_result = collect_one_block(
                    start_date=recovery_start,
                    end_date=recovery_end,
                    existing_rows=st.session_state.edge_football_rows
                )

            if recovery_result.get("validated") is not True:
                raise RuntimeError(
                    "La consulta no superó la validación. "
                    "No se guardó ningún cambio."
                )

            added_count = recovery_result["new_matches"]
            updated_count = recovery_result["updated_matches"]

            if added_count > 0 or updated_count > 0:
                recovered_df = pd.DataFrame(recovery_result["rows"])
                save_csv(recovered_df.to_csv(index=False))
                st.session_state.edge_football_rows = recovery_result["rows"]

                st.success(
                    f"Periodo recuperado y guardado en GitHub. "
                    f"Partidos encontrados por la API: "
                    f"{recovery_result['found_matches']}. "
                    f"Nuevos: {added_count}. "
                    f"Actualizados: {updated_count}."
                )
            else:
                st.info(
                    f"Consulta validada. La API encontró "
                    f"{recovery_result['found_matches']} partidos, "
                    "pero no hubo registros nuevos ni campos por completar. "
                    "El CSV no necesitó cambios."
                )

            st.write(
                "Próxima fecha de la recopilación principal:",
                st.session_state.edge_next_date
            )
            st.caption(
                "El archivo de progreso no fue modificado."
            )

        except Exception as error:
            st.error(
                f"No se pudo completar la recuperación de este periodo: "
                f"{error}. No se avanzó el progreso principal."
            )


    if st.button("RECOPILAR SIGUIENTE TANDA"):

        if historical_end < historical_start:

            st.error(
                "La fecha final no puede ser anterior a la inicial."
            )

        else:

            if st.session_state.edge_next_date is None:
                start_to_collect = historical_start
            else:
                start_to_collect = st.session_state.edge_next_date

            if start_to_collect > historical_end:

                st.success(
                    "El periodo seleccionado ya está recopilado."
                )

            else:

                with st.spinner(
                    "Recopilando partidos históricos..."
                ):

                    result = collect_batch(
                        start_date=start_to_collect,
                        end_date=historical_end,
                        existing_rows=(
                            st.session_state.edge_football_rows
                        ),
                        max_blocks=3,
                        delay_seconds=7
                    )

                st.session_state.edge_football_rows = result["rows"]

                st.session_state.edge_next_date = result["next_date"]

                st.session_state.edge_collection_finished = (
                    result["finished"]
                )

                st.success(
                    f"Tanda terminada. "
                    f"Partidos nuevos: {result['new_matches']}"
                )

                for message in result["messages"]:
                    st.write("• " + message)

                if result["finished"]:
                    st.success("¡Periodo histórico completado!")

                elif result["stopped"]:
                    st.warning(
                        "La recopilación se detuvo. "
                        "Revisa los mensajes antes de continuar."
                    )

                if st.session_state.edge_football_rows:

                    try:

                        historical_df = pd.DataFrame(
                            st.session_state.edge_football_rows
                        )

                        save_csv(
                            historical_df.to_csv(index=False)
                        )

                        st.success(
                            "Base histórica respaldada automáticamente "
                            "en GitHub."
                        )

                    except Exception as error:

                        st.warning(
                            f"No se pudo guardar el respaldo: {error}"
                        )


# Vista ligera de la base histórica y exportación íntegra

if st.session_state.edge_football_rows:

    st.divider()
    st.subheader("📊 Base histórica recopilada")
    total_history_rows = len(st.session_state.edge_football_rows)
    st.caption(
        f"Total conservado: {total_history_rows:,} partidos. "
        "Para reducir memoria, aquí se muestran únicamente los 250 registros más recientes."
    )

    recent_history = pd.DataFrame(
        st.session_state.edge_football_rows[-250:]
    )
    st.dataframe(
        recent_history,
        use_container_width=True,
        hide_index=True,
        height=420,
    )

    # La exportación completa se prepara solo cuando se solicita para no
    # reconstruir el CSV de toda la base en cada rerun de Streamlit.
    history_signature = (
        total_history_rows,
        str(st.session_state.edge_football_rows[-1].get("ID partido", "")),
        str(st.session_state.edge_football_rows[-1].get("Estado", "")),
        str(st.session_state.edge_football_rows[-1].get("Goles local", "")),
        str(st.session_state.edge_football_rows[-1].get("Goles visitante", "")),
    )
    if st.session_state.get("edge_history_export_signature") != history_signature:
        st.session_state.pop("edge_history_csv_download", None)
        st.session_state["edge_history_export_signature"] = history_signature

    if st.button("Preparar descarga completa CSV", key="prepare_full_history_export"):
        csv_buffer = io.StringIO()
        history_fields = list(st.session_state.edge_football_rows[0].keys())
        history_writer = csv.DictWriter(
            csv_buffer, fieldnames=history_fields, extrasaction="ignore"
        )
        history_writer.writeheader()
        history_writer.writerows(st.session_state.edge_football_rows)
        st.session_state["edge_history_csv_download"] = csv_buffer.getvalue().encode("utf-8-sig")

    if st.session_state.get("edge_history_csv_download"):
        st.download_button(
            label="⬇️ DESCARGAR BASE HISTÓRICA COMPLETA CSV",
            data=st.session_state["edge_history_csv_download"],
            file_name="EDGE_futbol_historico.csv",
            mime="text/csv",
        )


# Reiniciar recopilación

if st.button("Reiniciar recopilación de esta sesión"):

    st.session_state.edge_football_rows = []
    st.session_state.edge_next_date = None
    st.session_state.edge_collection_finished = False

    st.rerun()
