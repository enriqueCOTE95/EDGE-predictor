"""Selector de fecha desplegable compartido para las pantallas de EDGE V2."""
from datetime import date, datetime

import streamlit as st


def render_date_picker(dates, *, date_key="edge_shared_calendar_date",
                       view_key=None, default_date=None,
                       title="Consultar fecha"):
    """Muestra un selector desplegable día/mes/año y devuelve la fecha elegida."""
    default_date = default_date or date.today()
    if isinstance(default_date, datetime):
        default_date = default_date.date()

    if date_key not in st.session_state:
        st.session_state[date_key] = default_date

    counts = {}
    for value in dates:
        if value is None:
            continue
        try:
            if isinstance(value, datetime):
                value = value.date()
            elif hasattr(value, "date") and not isinstance(value, date):
                value = value.date()
            if isinstance(value, date):
                counts[value] = counts.get(value, 0) + 1
        except (TypeError, ValueError):
            continue

    def on_date_change():
        if view_key:
            st.session_state[view_key] = "Calendario"

    selected = st.date_input(
        title,
        key=date_key,
        format="DD/MM/YYYY",
        on_change=on_date_change if view_key else None,
        help="Abre el selector para elegir día, mes y año.",
    )
    st.caption(
        f"{counts.get(selected, 0)} partidos en la fecha seleccionada · "
        f"{selected.strftime('%d/%m/%Y')}"
    )
    return selected
