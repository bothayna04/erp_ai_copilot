"""
components/cards.py — Briques visuelles réutilisables.

Chaque fonction retourne du HTML (str) : l'appelant décide où l'afficher.
Aucune fonction n'appelle le backend.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Optional

from config import DEFAULT_BADGE, PIPELINE_STEPS, SOURCE_BADGES, STATS_CARDS

# ─────────────────────────────────────────────────────────────
#  Icônes (SVG inline, 13px, couleur héritée du badge)
# ─────────────────────────────────────────────────────────────
_SVG_OPEN = (
    "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' "
    "stroke-linecap='round' stroke-linejoin='round'>"
)

ICONS = {
    # base de données
    "database": _SVG_OPEN + "<ellipse cx='12' cy='5' rx='9' ry='3'/>"
    "<path d='M3 5v14c0 1.7 4 3 9 3s9-1.3 9-3V5'/><path d='M3 12c0 1.7 4 3 9 3s9-1.3 9-3'/></svg>",
    # document / recherche
    "document": _SVG_OPEN + "<path d='M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z'/>"
    "<path d='M14 2v6h6'/><circle cx='11.5' cy='14.5' r='2.5'/><path d='m16 19-2.7-2.7'/></svg>",
    # connexion / API
    "plug": _SVG_OPEN + "<path d='M9 2v6'/><path d='M15 2v6'/>"
    "<path d='M6 8h12v3a6 6 0 0 1-6 6 6 6 0 0 1-6-6z'/><path d='M12 17v5'/></svg>",
    # flux / process
    "flow": _SVG_OPEN + "<rect x='2' y='4' width='7' height='6' rx='1.5'/>"
    "<rect x='15' y='14' width='7' height='6' rx='1.5'/>"
    "<path d='M9 7h5a4 4 0 0 1 4 4v3'/></svg>",
}


# ─────────────────────────────────────────────────────────────
#  Pastilles d'état (header)
# ─────────────────────────────────────────────────────────────
def status_pill(label: str, state: str = "ok", value: Optional[str] = None) -> str:
    """state : "ok" | "warn" | "off"."""
    modifier = {"ok": "pill--ok", "warn": "pill--warn"}.get(state, "pill--off")
    text = escape(label) + (f" · {escape(value)}" if value else "")
    return f'<span class="pill {modifier}"><span class="pill__dot"></span>{text}</span>'


# ─────────────────────────────────────────────────────────────
#  Badge de source + temps de réponse
# ─────────────────────────────────────────────────────────────
def source_footer(source: Optional[str], elapsed: Optional[float] = None) -> str:
    """Ligne « Source » affichée au bas d'une réponse de l'assistant."""
    if not source:
        return ""

    key = str(source).strip().lower()
    badge = DEFAULT_BADGE
    for token, cfg in SOURCE_BADGES.items():
        if token in key:
            badge = cfg
            break

    label = badge["label"] if badge is not DEFAULT_BADGE else str(source)
    icon = ICONS.get(badge["icon"], ICONS["flow"])
    time_html = (
        f'<span class="src__time">{elapsed:.1f}'.replace(".", ",") + " s</span>"
        if elapsed
        else ""
    )

    return (
        '<div class="src">Source'
        f'<span class="src__badge {badge["class"]}">{icon}{escape(label)}</span>'
        f"{time_html}</div>"
    )


# ─────────────────────────────────────────────────────────────
#  Mini-cartes de statistiques (sidebar)
# ─────────────────────────────────────────────────────────────
def stats_grid(stats: Dict[str, Any]) -> str:
    """Grille 2x2 : documents indexés, chunks, web services, temps moyen."""
    cells = []
    for key, icon, label in STATS_CARDS:
        value = stats.get(key)
        display = "—" if value in (None, "") else _fmt(key, value)
        cells.append(
            '<div class="stat">'
            f'<div class="stat__top"><span class="stat__icon">{icon}</span>'
            f'<span class="stat__value">{display}</span></div>'
            f'<div class="stat__label">{escape(label)}</div>'
            "</div>"
        )
    return f'<div class="stats">{"".join(cells)}</div>'


def _fmt(key: str, value: Any) -> str:
    if key == "avg_latency":
        return f"{float(value):.1f}".replace(".", ",") + " s"
    try:
        return f"{int(value):,}".replace(",", " ")
    except (TypeError, ValueError):
        return escape(str(value))


# ─────────────────────────────────────────────────────────────
#  Rail du pipeline (pendant le traitement)
# ─────────────────────────────────────────────────────────────
def pipeline_rail(active_index: int, headline: str = "Analyse de votre demande…") -> str:
    """Rail vertical des 4 étapes ; les précédentes sont marquées faites."""
    rows = []
    last = len(PIPELINE_STEPS) - 1

    for i, (name, desc) in enumerate(PIPELINE_STEPS):
        if i < active_index:
            state = "rail__step--done"
        elif i == active_index:
            state = "rail__step--active"
        else:
            state = ""
        line = "" if i == last else '<span class="rail__line"></span>'
        rows.append(
            f'<div class="rail__step {state}">'
            f'<span class="rail__marker"><span class="rail__bullet"></span>{line}</span>'
            f'<span class="rail__body">'
            f'<div class="rail__name">{escape(name)}</div>'
            f'<div class="rail__desc">{escape(desc)}</div>'
            "</span></div>"
        )

    return (
        '<div class="rail">'
        f'<div class="rail__head"><span class="rail__spinner"></span>{escape(headline)}</div>'
        + "".join(rows)
        + "</div>"
    )


# ─────────────────────────────────────────────────────────────
#  Alerte
# ─────────────────────────────────────────────────────────────
def alert(title: str, text_html: str) -> str:
    """Bandeau d'erreur. `text_html` peut contenir du <code>."""
    return (
        '<div class="alert"><div>'
        f'<div class="alert__title">{escape(title)}</div>'
        f'<div class="alert__text">{text_html}</div>'
        "</div></div>"
    )
