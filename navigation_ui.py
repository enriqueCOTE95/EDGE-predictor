"""Elementos de navegación compartidos por todas las páginas de EDGE V2."""
import streamlit as st


def render_back_to_top():
    """Muestra un acceso fijo al inicio, separado de los controles de Streamlit Cloud."""
    st.markdown('<div id="edge-page-top"></div>', unsafe_allow_html=True)
    st.markdown(
        """
        <style>
        .edge-back-to-top {
            position: fixed;
            right: 18px;
            bottom: 82px;
            z-index: 99999;
            background: #24364f;
            color: #fff !important;
            border: 1px solid #526782;
            border-radius: 999px;
            padding: 9px 13px;
            text-decoration: none !important;
            font-size: 13px;
            font-weight: 700;
            box-shadow: 0 3px 12px rgba(0,0,0,.35);
        }
        .edge-back-to-top:hover { background: #365477; }
        @media (max-width: 700px) {
            .edge-back-to-top { right: 12px; bottom: 86px; padding: 8px 11px; }
        }
        </style>
        <a class="edge-back-to-top" href="#edge-page-top" aria-label="Volver al inicio">↑ Arriba</a>
        """,
        unsafe_allow_html=True,
    )
