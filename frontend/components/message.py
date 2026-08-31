"""
components/message.py — Rendu d'un message unique.

L'alignement (utilisateur à droite, assistant à gauche) est piloté par un
marqueur invisible `.mk-user` / `.mk-assistant` inséré DANS LE MÊME
st.markdown() que le contenu, pour que la bulle n'ait qu'un seul enfant
et ne s'étire pas inutilement.
"""

from __future__ import annotations

import time
from typing import Any, Dict

import streamlit as st

from components.cards import source_footer
from config import LOGO_MARK_PATH

USER_AVATAR = "👤"
_TYPING_LIMIT = 1400   # au-delà, on affiche la réponse d'un bloc

# Marqueurs de contenu structure : un tableau Markdown revele mot par mot
# s'affiche en pipes brutes pendant l'animation. Ces reponses sortent d'un bloc.
_STRUCTURED_MARKERS = ("|---", "###", "<details>")


def _is_structured(text: str) -> bool:
    """Vrai si la reponse contient une carte metier ou un tableau."""
    return any(marker in text for marker in _STRUCTURED_MARKERS)
_CHUNK = 6             # mots révélés à chaque itération
_DELAY = 0.012         # seconde entre deux itérations


def assistant_avatar():
    """Marque S2M en avatar de l'assistant, emoji en repli."""
    return str(LOGO_MARK_PATH) if LOGO_MARK_PATH.exists() else "🤖"


def render_message(msg: Dict[str, Any]) -> None:
    """Affiche un message déjà présent dans l'historique."""
    role = msg["role"]
    avatar = USER_AVATAR if role == "user" else assistant_avatar()
    marker = "mk-user" if role == "user" else "mk-assistant"

    with st.chat_message(role, avatar=avatar):
        # Marqueur ET contenu dans le même markdown -> un seul enfant dans la bulle
        st.markdown(
            f'<span class="{marker}"></span>{msg["content"]}',
            unsafe_allow_html=True,
        )
        footer = source_footer(msg.get("source"), msg.get("elapsed"))
        if footer:
            st.markdown(footer, unsafe_allow_html=True)


def render_user_message(content: str) -> None:
    """Affiche immédiatement la question, avant l'appel au backend."""
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(
            f'<span class="mk-user"></span>{content}',
            unsafe_allow_html=True,
        )


def type_out(placeholder, text: str) -> None:
    """
    Animation de frappe dans un placeholder existant.
    Le texte final est toujours rendu en Markdown complet.
    Le marqueur .mk-assistant est déjà posé en amont (voir chat.py),
    donc on ne touche ici qu'au texte.
    """
    if not text:
        placeholder.markdown('<span class="mk-assistant"></span>_Réponse vide._', unsafe_allow_html=True)
        return

    if _is_structured(text) or len(text) > _TYPING_LIMIT:
        placeholder.markdown(f'<span class="mk-assistant"></span>{text}', unsafe_allow_html=True)
        return

    words = text.split(" ")
    shown = ""
    for i in range(0, len(words), _CHUNK):
        shown = " ".join(words[: i + _CHUNK])
        placeholder.markdown(
            f'<span class="mk-assistant"></span>{shown}<span class="caret"></span>',
            unsafe_allow_html=True,
        )
        time.sleep(_DELAY)
    placeholder.markdown(f'<span class="mk-assistant"></span>{text}', unsafe_allow_html=True)