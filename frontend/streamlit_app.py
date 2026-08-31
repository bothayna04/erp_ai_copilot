"""
streamlit_app.py — Point d'entrée du frontend ERP AI Copilot.

Lancement :
    cd frontend
    streamlit run streamlit_app.py

Le backend n'est jamais modifié : l'application consomme uniquement
POST /api/chat et GET /health.
"""

import sys
from pathlib import Path

import streamlit as st

# Rend les paquets locaux importables quel que soit le dossier de lancement
sys.path.insert(0, str(Path(__file__).resolve().parent))

from components.chat import handle_prompt, render_conversation, render_welcome  # noqa: E402
from components.dashboard import render_dashboard  # noqa: E402
from components.footer import render_footer  # noqa: E402
from components.header import render_header  # noqa: E402
from components.sidebar import render_sidebar  # noqa: E402
from config import APP_NAME, FAVICON_PATH, PAGE_DASHBOARD  # noqa: E402
from services import api  # noqa: E402
from styles.style import inject_styles  # noqa: E402
from utils import session  # noqa: E402


def main() -> None:
    st.set_page_config(
        page_title=APP_NAME,
        page_icon=str(FAVICON_PATH) if FAVICON_PATH.exists() else "🤖",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    inject_styles()
    session.init_session()

    health = api.check_health()
    nonce = session.dashboard_nonce()

    # Les compteurs de la sidebar viennent du tableau de bord : ils sont donc
    # mesures sur Sage X3, plus jamais ecrits en dur. Si le backend est hors
    # ligne, ils valent None et s'affichent « — ».
    stats = api.get_stats(nonce) if health.get("online") else {}

    render_sidebar(health, stats)
    render_header(health)

    if session.current_page() == PAGE_DASHBOARD:
        _dashboard_page(nonce)
    else:
        _chat_page()

    render_footer()


def _chat_page() -> None:
    """Page conversationnelle : accueil ou fil de messages, puis saisie."""
    if session.is_empty():
        render_welcome()
    else:
        render_conversation()

    # Une action rapide ou une suggestion a été cliquée au rerun précédent
    pending = session.pop_pending()
    prompt = st.chat_input("Posez une question sur Sage X3…") or pending

    if prompt:
        handle_prompt(prompt)
        st.rerun()


def _dashboard_page(nonce: int) -> None:
    """
    Page d'indicateurs.

    Aucun calcul ici : tout provient de GET /api/dashboard, qui rejoue les
    memes questions que le chat sur le dossier SEED, sans le modele de
    langage. st.chat_input n'est volontairement pas affiche sur cette page
    (Streamlit n'autorise qu'une seule barre de saisie, et elle appartient
    au copilote).
    """
    with st.spinner("Interrogation de Sage X3 en cours…"):
        payload = api.get_dashboard(nonce)

    render_dashboard(payload.get("data"), payload.get("error"))


if __name__ == "__main__":
    main()
