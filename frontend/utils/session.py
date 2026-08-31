"""
utils/session.py — État applicatif (st.session_state).

Modèle de données :
    conversations : list[dict]  { id, title, created, messages }
    messages      : list[dict]  { role, content, source, elapsed }
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import streamlit as st


# ─────────────────────────────────────────────────────────────
#  Initialisation
# ─────────────────────────────────────────────────────────────
def init_session() -> None:
    """Prépare l'état au premier chargement. Idempotent."""
    if "conversations" not in st.session_state:
        st.session_state.conversations = []
    if "active_id" not in st.session_state:
        st.session_state.active_id = None
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = None
    if "page" not in st.session_state:
        st.session_state.page = "chat"
    if "dash_nonce" not in st.session_state:
        st.session_state.dash_nonce = 0
    if not st.session_state.conversations:
        new_conversation()


def new_conversation() -> str:
    """Crée une conversation vide et l'active. Retourne son identifiant."""
    cid = uuid.uuid4().hex[:8]
    st.session_state.conversations.insert(
        0,
        {
            "id": cid,
            "title": "Nouvelle conversation",
            "created": datetime.now(),
            "messages": [],
        },
    )
    st.session_state.active_id = cid
    st.session_state.pending_prompt = None
    return cid


# ─────────────────────────────────────────────────────────────
#  Lecture
# ─────────────────────────────────────────────────────────────
def current_conversation() -> Dict[str, Any]:
    """Retourne la conversation active (en la recréant si besoin)."""
    for conv in st.session_state.conversations:
        if conv["id"] == st.session_state.active_id:
            return conv
    new_conversation()
    return st.session_state.conversations[0]


def messages() -> List[Dict[str, Any]]:
    return current_conversation()["messages"]


def is_empty() -> bool:
    return len(messages()) == 0


def history() -> List[Dict[str, Any]]:
    """Conversations contenant au moins un échange, les plus récentes d'abord."""
    return [c for c in st.session_state.conversations if c["messages"]]


def avg_response_time() -> Optional[float]:
    """Temps de réponse moyen mesuré sur toutes les conversations de la session."""
    times = [
        m["elapsed"]
        for conv in st.session_state.get("conversations", [])
        for m in conv["messages"]
        if m.get("elapsed")
    ]
    return sum(times) / len(times) if times else None


# ─────────────────────────────────────────────────────────────
#  Écriture
# ─────────────────────────────────────────────────────────────
def add_message(
    role: str,
    content: str,
    source: Optional[str] = None,
    elapsed: Optional[float] = None,
) -> None:
    """Ajoute un message à la conversation active et met à jour son titre."""
    conv = current_conversation()
    conv["messages"].append(
        {"role": role, "content": content, "source": source, "elapsed": elapsed}
    )
    if role == "user" and conv["title"] == "Nouvelle conversation":
        conv["title"] = _make_title(content)


def switch_conversation(cid: str) -> None:
    st.session_state.active_id = cid
    st.session_state.pending_prompt = None


def delete_conversation(cid: str) -> None:
    st.session_state.conversations = [
        c for c in st.session_state.conversations if c["id"] != cid
    ]
    if st.session_state.active_id == cid:
        if st.session_state.conversations:
            st.session_state.active_id = st.session_state.conversations[0]["id"]
        else:
            new_conversation()


# ─────────────────────────────────────────────────────────────
#  Navigation (copilote / tableau de bord)
# ─────────────────────────────────────────────────────────────
def current_page() -> str:
    return st.session_state.get("page", "chat")


def set_page(page: str) -> None:
    st.session_state.page = page


def dashboard_nonce() -> int:
    """Jeton d'invalidation du cache du tableau de bord."""
    return int(st.session_state.get("dash_nonce", 0))


def session_id() -> str:
    """
    Identifiant transmis au backend pour cloisonner la memoire de contexte.

    Une conversation du frontend = une session cote moteur. C'est ce qui
    permet a « Et ses factures ? » de porter sur le bon client.
    """
    return str(current_conversation()["id"])


# ─────────────────────────────────────────────────────────────
#  Saisie en attente (boutons d'action rapide / suggestions)
# ─────────────────────────────────────────────────────────────
def set_pending(prompt: str) -> None:
    """Un bouton a proposé une question : elle sera traitée au rerun suivant."""
    st.session_state.pending_prompt = prompt


def pop_pending() -> Optional[str]:
    prompt = st.session_state.get("pending_prompt")
    st.session_state.pending_prompt = None
    return prompt


# ─────────────────────────────────────────────────────────────
#  Interne
# ─────────────────────────────────────────────────────────────
def _make_title(text: str, limit: int = 38) -> str:
    clean = " ".join(text.split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"
