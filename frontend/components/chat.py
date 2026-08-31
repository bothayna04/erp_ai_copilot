"""
components/chat.py — Zone principale de conversation.

Responsabilités :
  · écran d'accueil et suggestions de démarrage ;
  · rendu du fil de messages ;
  · exécution d'une question (rail du pipeline, animation, badge de source).

Le contrat réseau reste celui de services/api.py : POST /api/chat.
"""

from __future__ import annotations

import html
import re
import time
from concurrent.futures import ThreadPoolExecutor

import streamlit as st

from components.cards import alert, pipeline_rail, source_footer
from components.message import assistant_avatar, render_message, render_user_message, type_out
from config import APP_NAME, LOGO_MARK_PATH, PIPELINE_STEPS, SUGGESTION_CARDS
from services import api
from styles.style import image_to_data_uri
from utils import session

_STEP_DURATION = 0.85  # secondes par étape affichée dans le rail


# ─────────────────────────────────────────────────────────────
#  Écran d'accueil
# ─────────────────────────────────────────────────────────────
def render_welcome() -> None:
    """Accueil affiché tant qu'aucune question n'a été posée."""
    mark = image_to_data_uri(LOGO_MARK_PATH)
    inner = f'<img src="{mark}" alt="">' if mark else ""

    st.markdown(
        f"""
        <div class="hero">
          <div class="hero__mark">{inner}</div>
          <div class="hero__title">Posez votre question à <em>{APP_NAME}</em></div>
          <div class="hero__lead">
            Interrogez Sage X3 en français : données clients, factures et commandes,
            signification des champs, fonctionnement des écrans standards.
            Le copilote choisit lui-même la bonne source et exécute l'action.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="sug-label" style="text-align:center">Par où commencer</div>',
        unsafe_allow_html=True,
    )
    _suggestion_grid()


def _suggestion_grid() -> None:
    """Cartes cliquables en grille : icône, titre, sous-ligne."""
    rows = [SUGGESTION_CARDS[:3], SUGGESTION_CARDS[3:]]
    for r, row in enumerate(rows):
        if not row:
            continue
        cols = st.columns(3, gap="small")
        for c, (icon, title, desc, prompt) in enumerate(row):
            with cols[c]:
                if st.button(
                    f"{icon}\n\n**{title}**  \n{desc}",
                    key=f"sug_{r}_{c}",
                    use_container_width=True,
                ):
                    session.set_pending(prompt)
                    st.rerun()


# ─────────────────────────────────────────────────────────────
#  Fil de conversation
# ─────────────────────────────────────────────────────────────
def render_conversation() -> None:
    for msg in session.messages():
        render_message(msg)


# ─────────────────────────────────────────────────────────────
#  Traitement d'une question
# ─────────────────────────────────────────────────────────────
def handle_prompt(prompt: str) -> None:
    """
    Cycle complet : question affichée → rail du pipeline → réponse animée.
    L'échange est ensuite persisté dans la conversation active.
    """
    session.add_message("user", prompt)
    render_user_message(prompt)

    # La conversation active devient la session du moteur : le contexte
    # ("Et ses factures ?") reste donc cloisonne par conversation.
    session_key = session.session_id()

    with st.chat_message("assistant", avatar=assistant_avatar()):
        slot = st.empty()
        # Marqueur posé une première fois pour l'alignement pendant le rail
        slot.markdown('<span class="mk-assistant"></span>', unsafe_allow_html=True)

        try:
            result = _run_with_rail(slot, prompt, session_key)
        except api.BackendError as exc:
            slot.markdown(
                f'<span class="mk-assistant"></span>{alert(exc.title, exc.detail)}',
                unsafe_allow_html=True,
            )
            session.add_message("assistant", f"**{exc.title}** — {_plain(exc.detail)}")
            return

        type_out(slot, result["response"])
        footer = source_footer(result["source"], result["elapsed"])
        if footer:
            st.markdown(footer, unsafe_allow_html=True)

    session.add_message(
        "assistant", result["response"], result["source"], result["elapsed"]
    )

def _run_with_rail(slot, prompt: str, session_key: str = "default") -> dict:
    """
    Lance l'appel backend dans un thread et anime le rail des étapes
    tant que la réponse n'est pas revenue.
    """
    last = len(PIPELINE_STEPS) - 1

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(api.send_message, prompt, session_key)
        step = 0
        started = time.perf_counter()

        while not future.done():
            slot.markdown(pipeline_rail(step), unsafe_allow_html=True)
            time.sleep(0.12)
            if time.perf_counter() - started > (step + 1) * _STEP_DURATION:
                step = min(step + 1, last)

        result = future.result()  # propage BackendError

    slot.markdown(pipeline_rail(last + 1, "Réponse prête"), unsafe_allow_html=True)
    time.sleep(0.18)
    return result


def _plain(text_html: str) -> str:
    """Retire les balises d'un message d'erreur pour le stocker en Markdown."""
    return html.unescape(re.sub(r"<[^>]+>", "`", text_html)).replace("``", "")
