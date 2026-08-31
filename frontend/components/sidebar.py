"""
components/sidebar.py — Panneau latéral.

Hiérarchie : marque · nouvelle conversation · informations système ·
statistiques temps réel · actions rapides · historique navigable.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict

import streamlit as st

from components.cards import stats_grid
from config import (
    APP_NAME,
    APP_VERSION,
    LOGO_MARK_PATH,
    NAV_ITEMS,
    QUICK_ACTIONS,
    SYSTEM_INFO,
)
from styles.style import image_to_data_uri
from utils import session


def render_sidebar(health: Dict, stats: Dict[str, Any]) -> None:
    """Affiche la sidebar complète."""
    online = bool(health.get("online"))

    with st.sidebar:
        _brand()

        _navigation()

        if st.button("＋  Nouvelle conversation", type="primary", use_container_width=True):
            session.set_page("chat")
            session.new_conversation()
            st.rerun()

        _system_info(online)
        _stats(stats)
        _quick_actions()
        _history()


def _navigation() -> None:
    """Bascule entre le copilote conversationnel et le tableau de bord."""
    st.markdown('<div class="sb-label">Navigation</div>', unsafe_allow_html=True)

    active = session.current_page()
    columns = st.columns(len(NAV_ITEMS), gap="small")
    for column, (page, icon, label) in zip(columns, NAV_ITEMS):
        with column:
            if st.button(
                f"{icon}  {label}",
                key=f"nav_{page}",
                use_container_width=True,
                type="primary" if page == active else "secondary",
            ):
                session.set_page(page)
                st.rerun()


# ─────────────────────────────────────────────────────────────
#  Blocs
# ─────────────────────────────────────────────────────────────
def _brand() -> None:
    mark = image_to_data_uri(LOGO_MARK_PATH)
    img = f'<img src="{mark}" alt="S2M">' if mark else ""
    st.markdown(
        f"""
        <div class="sb-brand">
          {img}
          <div>
            <div class="sb-brand__name">{APP_NAME}</div>
            <div class="sb-brand__tag">S2M · Sage X3 {APP_VERSION}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _system_info(online: bool) -> None:
    st.markdown('<div class="sb-label">Informations système</div>', unsafe_allow_html=True)

    backend_class = "sb-row__v--ok" if online else "sb-row__v--off"
    backend_text = "🟢 Connecté" if online else "🔴 Hors ligne"

    rows = [
        f'<div class="sb-row"><span class="sb-row__k">Backend</span>'
        f'<span class="sb-row__v {backend_class}">{backend_text}</span></div>'
    ]
    for label, value in SYSTEM_INFO:
        rows.append(
            f'<div class="sb-row"><span class="sb-row__k">{escape(label)}</span>'
            f'<span class="sb-row__v">{escape(value)}</span></div>'
        )

    st.markdown(f'<div class="sb-card">{"".join(rows)}</div>', unsafe_allow_html=True)


def _stats(stats: Dict[str, Any]) -> None:
    st.markdown('<div class="sb-label">Statistiques système</div>', unsafe_allow_html=True)
    data = dict(stats)
    data["avg_latency"] = session.avg_response_time()
    st.markdown(stats_grid(data), unsafe_allow_html=True)


def _quick_actions() -> None:
    st.markdown('<div class="sb-label">Actions rapides</div>', unsafe_allow_html=True)
    for i, (label, prompt) in enumerate(QUICK_ACTIONS):
        if st.button(label, key=f"qa_{i}", use_container_width=True):
            # Une action rapide est une question : on revient au copilote.
            session.set_page("chat")
            session.set_pending(prompt)
            st.rerun()


def _history() -> None:
    st.markdown('<div class="sb-label">Historique</div>', unsafe_allow_html=True)

    convs = session.history()
    if not convs:
        st.markdown(
            '<div class="sb-card"><div class="sb-row">'
            '<span class="sb-row__k">Vos conversations apparaîtront ici.</span>'
            "</div></div>",
            unsafe_allow_html=True,
        )
        return

    active = st.session_state.active_id
    for conv in convs:
        marker = "◆" if conv["id"] == active else "◇"
        col_open, col_del = st.columns([6, 1], gap="small")
        with col_open:
            if st.button(
                f"{marker}  {conv['title']}",
                key=f"hist_{conv['id']}",
                use_container_width=True,
            ):
                session.set_page("chat")
                session.switch_conversation(conv["id"])
                st.rerun()
        with col_del:
            if st.button("✕", key=f"del_{conv['id']}", help="Supprimer"):
                session.delete_conversation(conv["id"])
                st.rerun()
