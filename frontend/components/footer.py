"""
components/footer.py — Pied de page applicatif.
"""

from __future__ import annotations

import streamlit as st

from config import APP_NAME, APP_VERSION, COMPANY, POWERED_BY


def render_footer() -> None:
    chips = "".join(f'<span class="foot__chip">{tech}</span>' for tech in POWERED_BY)
    st.markdown(
        f"""
        <div class="foot">
          <span class="foot__brand">{APP_NAME}</span>
          <span class="foot__sep">|</span>
          <span>{COMPANY} · {APP_VERSION}</span>
          <div class="foot__stack">
            <span>Propulsé par</span>{chips}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
