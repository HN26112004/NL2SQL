from __future__ import annotations

from pathlib import Path

import streamlit as st


def apply_page_config() -> None:
    st.set_page_config(
        page_title="Trợ lý dữ liệu bệnh viện",
        page_icon="🏥",
        layout="wide",
        initial_sidebar_state="collapsed",
    )


def apply_css() -> None:
    css_path = Path(__file__).resolve().parents[1] / "assets" / "style.css"
    if css_path.exists():
        css = css_path.read_text(encoding="utf-8")
    else:
        css = """
        .main .block-container { max-width: 920px; padding-top: 2rem; }
        .nl2sql-title { text-align: center; margin: 2rem 0 1rem 0; }
        """
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
