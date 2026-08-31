"""
components/header.py — Bandeau supérieur de l'application.

Logo S2M · titre · sous-titre · état du backend, du modèle IA et de Sage X3.
"""

from __future__ import annotations

from typing import Dict

import streamlit as st

from components.cards import status_pill
from config import APP_NAME, APP_SUBTITLE, COMPANY, LOGO_PATH
from styles.style import image_to_data_uri


def render_header(health: Dict) -> None:
    """Affiche le header. `health` provient de services.api.check_health()."""
    online = bool(health.get("online"))

    logo_uri = image_to_data_uri(LOGO_PATH)
    if logo_uri:
        logo_html = f'<div class="app-header__logo"><img src="{logo_uri}" alt="{COMPANY}"></div>'
    else:
        logo_html = f'<div class="app-header__logo-fallback">{COMPANY}</div>'

    pills = "".join(
        [
            status_pill("Backend", "ok" if online else "off",
                        "connecté" if online else "hors ligne"),
            status_pill("Modèle IA", "ok" if online else "off", "llama3:8b"),
            status_pill("Sage X3 v12", "ok" if online else "off",
                        "SOAP" if online else "en attente"),
        ]
    )

    st.markdown(
        f"""
        <div class="app-header">
          {logo_html}
          <div class="app-header__divider"></div>
          <div class="app-header__titles">
            <div class="app-header__title">{APP_NAME}</div>
            <div class="app-header__subtitle">{APP_SUBTITLE}</div>
          </div>
          <div class="app-header__status">{pills}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
