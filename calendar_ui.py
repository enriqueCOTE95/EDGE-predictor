"""Calendario mensual compartido para las pantallas de partidos de EDGE V2."""
import calendar
from datetime import date
import streamlit as st

MONTHS_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

def render_month_calendar(dates, *, date_key="edge_selected_date", month_key="edge_calendar_month",
                          view_key=None, default_date=None, title="Calendario de partidos"):
    """Renderiza un calendario mensual con conteos y devuelve la fecha seleccionada."""
    today = date.today()
    default_date = default_date or today
    if date_key not in st.session_state:
        st.session_state[date_key] = default_date
    if month_key not in st.session_state:
        st.session_state[month_key] = st.session_state[date_key].replace(day=1)

    counts = {}
    for value in dates:
        if value is None:
            continue
        try:
            if hasattr(value, "date") and not isinstance(value, date):
                value = value.date()
            if isinstance(value, date):
                counts[value] = counts.get(value, 0) + 1
        except (TypeError, ValueError):
            continue

    def select_day(value):
        st.session_state[date_key] = value
        st.session_state[month_key] = value.replace(day=1)
        if view_key:
            st.session_state[view_key] = "Calendario"

    def shift_month(delta):
        current = st.session_state[month_key]
        index = current.year * 12 + current.month - 1 + delta
        year, month_zero = divmod(index, 12)
        st.session_state[month_key] = date(year, month_zero + 1, 1)

    st.markdown(f"### 📅 {title}")
    month_value = st.session_state[month_key]
    left, heading, right = st.columns([1, 4, 1])
    with left:
        st.button("‹", key=f"{month_key}_prev", on_click=shift_month, args=(-1,),
                  use_container_width=True, help="Mes anterior")
    with heading:
        st.markdown(
            f"<div style='text-align:center;font-weight:650;padding:.35rem 0'>"
            f"{MONTHS_ES[month_value.month - 1].capitalize()} {month_value.year}</div>",
            unsafe_allow_html=True,
        )
    with right:
        st.button("›", key=f"{month_key}_next", on_click=shift_month, args=(1,),
                  use_container_width=True, help="Mes siguiente")

    weekdays = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    cols = st.columns(7)
    for col, name in zip(cols, weekdays):
        col.markdown(
            f"<div style='text-align:center;font-size:.72rem;font-weight:650'>{name}</div>",
            unsafe_allow_html=True,
        )
    for week in calendar.monthcalendar(month_value.year, month_value.month):
        cols = st.columns(7)
        for col, number in zip(cols, week):
            if not number:
                col.markdown("<div style='height:2.5rem'></div>", unsafe_allow_html=True)
                continue
            day = date(month_value.year, month_value.month, number)
            count = counts.get(day, 0)
            selected = day == st.session_state[date_key]
            label = f"{number} · {count}" if count else str(number)
            col.button(
                label, key=f"{month_key}_{day.isoformat()}",
                on_click=select_day, args=(day,), use_container_width=True,
                type="primary" if selected else "secondary",
                help=f"{day.strftime('%d/%m/%Y')} · {count} partidos",
            )
    selected = st.session_state[date_key]
    st.caption(f"Fecha seleccionada: {selected.strftime('%d/%m/%Y')} · {counts.get(selected, 0)} partidos")
    return selected
