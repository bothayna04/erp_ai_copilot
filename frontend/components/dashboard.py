from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional

import streamlit as st

from components.cards import alert
from config import DASHBOARD_ICONS, SOURCE_BADGES

# Couleurs de series, reprises de la charte bleu-violet
_SERIES_COLORS = (
    "#2F5AF5", "#8B3DF0", "#3E8BFF", "#A855F7", "#1E2A78", "#C084FC",
)
_TONE_COLORS = {"ok": "#16A34A", "warn": "#D97706", "off": "#DC2626"}


# ─────────────────────────────────────────────────────────────
#  Entree publique
# ─────────────────────────────────────────────────────────────
def render_dashboard(data: Optional[Dict[str, Any]], error: Optional[str] = None) -> None:
    """Affiche le tableau de bord complet."""
    _toolbar(data)

    if error:
        st.markdown(
            alert("Tableau de bord indisponible", escape(error)),
            unsafe_allow_html=True,
        )
        return

    if not data:
        st.markdown(
            alert(
                "Aucune donnee",
                "Le backend n'a renvoye aucun indicateur. Verifiez que "
                "<code>uvicorn app.main:app</code> est demarre.",
            ),
            unsafe_allow_html=True,
        )
        return

    st.markdown(_kpi_section(data), unsafe_allow_html=True)
    st.markdown(_panels_section(data.get("panels") or []), unsafe_allow_html=True)
    st.markdown(_domains_section(data.get("domains") or []), unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────
#  Barre d'outils
# ─────────────────────────────────────────────────────────────
def _toolbar(data: Optional[Dict[str, Any]]) -> None:
    """Titre, fraicheur de la donnee et bouton de recalcul."""
    left, right = st.columns([5, 1], gap="small")

    with left:
        meta = ""
        if data:
            moment = escape(str(data.get("generated_at", ""))).replace("T", " à ")
            cached = data.get("cached")
            age = data.get("cache_age_s")
            fresh = (
                f"cache · {int(age)} s" if cached and age is not None else "recalculé"
            )
            elapsed = data.get("elapsed_ms")
            duration = f" · {float(elapsed) / 1000:.1f} s".replace(".", ",") if elapsed else ""
            meta = (
                f'<div class="dash-head__meta">Calculé le {moment} · {fresh}{duration}'
                f" · {escape(str(data.get('engine', '')))}</div>"
            )

        st.markdown(
            '<div class="dash-head">'
            '<div class="dash-head__title">Vue d\'ensemble du dossier SEED</div>'
            f"{meta}</div>",
            unsafe_allow_html=True,
        )

    with right:
        if st.button("⟳  Actualiser", use_container_width=True, key="dash_refresh"):
            st.session_state["dash_nonce"] = st.session_state.get("dash_nonce", 0) + 1
            st.rerun()


# ─────────────────────────────────────────────────────────────
#  Indicateurs
# ─────────────────────────────────────────────────────────────
def _kpi_section(data: Dict[str, Any]) -> str:
    """Affiche uniquement les indicateurs disponibles et fonctionnels."""
    cards = [
        _kpi_card(kpi)
        for kpi in data.get("kpis") or []
        if kpi.get("status") == "ok"
    ]

    return f'<div class="dash-kpis">{"".join(cards)}</div>'


def _kpi_card(kpi: Dict[str, Any]) -> str:
    icon = DASHBOARD_ICONS.get(str(kpi.get("icon")), "◆")
    label = escape(str(kpi.get("label", "")))

    if kpi.get("status") == "ok":
        value = _number(kpi.get("value"))
        source = _source_chip(kpi.get("source"))
        latency = kpi.get("elapsed_ms")
        meta = f"{int(latency)} ms" if latency else ""
        return (
            '<div class="dash-kpi">'
            f'<div class="dash-kpi__top"><span class="dash-kpi__icon">{icon}</span>{source}</div>'
            f'<div class="dash-kpi__value">{value}</div>'
            f'<div class="dash-kpi__label">{label}</div>'
            f'<div class="dash-kpi__meta">{escape(meta)}</div>'
            "</div>"
        )

    reason = escape(str(kpi.get("reason", "")))
    return (
        '<div class="dash-kpi dash-kpi--off">'
        f'<div class="dash-kpi__top"><span class="dash-kpi__icon">{icon}</span>'
        '<span class="dash-chip dash-chip--off">non publié</span></div>'
        '<div class="dash-kpi__value dash-kpi__value--off">—</div>'
        f'<div class="dash-kpi__label">{label}</div>'
        f'<div class="dash-kpi__reason" title="{reason}">{reason}</div>'
        "</div>"
    )


def _gap_card(gap: Dict[str, Any]) -> str:
    """Indicateur qu'une maquette afficherait et que Sage ne publie pas."""
    icon = DASHBOARD_ICONS.get(str(gap.get("icon")), "◆")
    return (
        '<div class="dash-kpi dash-kpi--gap">'
        f'<div class="dash-kpi__top"><span class="dash-kpi__icon">{icon}</span>'
        '<span class="dash-chip dash-chip--warn">source absente</span></div>'
        '<div class="dash-kpi__value dash-kpi__value--off">—</div>'
        f'<div class="dash-kpi__label">{escape(str(gap.get("label", "")))}</div>'
        f'<div class="dash-kpi__reason">{escape(str(gap.get("reason", "")))}</div>'
        "</div>"
    )


# ─────────────────────────────────────────────────────────────
#  Graphiques
# ─────────────────────────────────────────────────────────────
def _panels_section(panels: List[Dict[str, Any]]) -> str:
    if not panels:
        return ""
    return f'<div class="dash-grid">{"".join(_panel(p) for p in panels)}</div>'


def _panel(panel: Dict[str, Any]) -> str:
    title = escape(str(panel.get("title", "")))
    subtitle = escape(str(panel.get("subtitle", "")))
    wide = " dash-panel--wide" if panel.get("kind") == "bars" else ""

    head = (
        '<div class="dash-panel__head">'
        f'<div class="dash-panel__title">{title}</div>'
        f'<div class="dash-panel__sub">{subtitle}</div>'
        "</div>"
    )

    if panel.get("status") != "ok":
        body = (
            '<div class="dash-empty">'
            '<div class="dash-empty__mark">∅</div>'
            '<div class="dash-empty__text">Donnée non disponible dans Sage X3</div>'
            f'<div class="dash-empty__why">{escape(str(panel.get("reason", "")))}</div>'
            "</div>"
        )
        return f'<div class="dash-panel{wide}">{head}{body}</div>'

    series = panel.get("series") or []
    kind = panel.get("kind")
    if kind == "bars":
        body = _bars(series)
    elif kind == "donut":
        body = _donut(series)
    else:
        body = _ranking(series)

    total = panel.get("total")
    foot = (
        f'<div class="dash-panel__foot">{_number(total)} enregistrement(s) lus · '
        f'{escape(str(panel.get("source", "")))}</div>'
        if total
        else ""
    )
    return f'<div class="dash-panel{wide}">{head}{body}{foot}</div>'


def _bars(series: List[Dict[str, Any]]) -> str:
    """Histogramme vertical en CSS pur (aucune dependance graphique)."""
    top = max([float(item.get("value") or 0) for item in series] + [1.0])
    columns = []
    for item in series:
        value = float(item.get("value") or 0)
        height = max(4.0, value / top * 100.0)
        columns.append(
            '<div class="dash-bar">'
            f'<span class="dash-bar__val">{_number(item.get("value"))}</span>'
            f'<span class="dash-bar__col" style="height:{height:.1f}%"></span>'
            f'<span class="dash-bar__lab">{escape(str(item.get("label", "")))}</span>'
            "</div>"
        )
    return f'<div class="dash-bars">{"".join(columns)}</div>'


def _ranking(series: List[Dict[str, Any]]) -> str:
    """Classement horizontal, une barre proportionnelle par ligne."""
    top = max([float(item.get("value") or 0) for item in series] + [1.0])
    rows = []
    for index, item in enumerate(series):
        value = float(item.get("value") or 0)
        width = max(3.0, value / top * 100.0)
        color = _SERIES_COLORS[index % len(_SERIES_COLORS)]
        rows.append(
            '<div class="dash-rank">'
            f'<span class="dash-rank__lab">{escape(str(item.get("label", "")))}</span>'
            '<span class="dash-rank__track">'
            f'<span class="dash-rank__fill" style="width:{width:.1f}%;background:{color}"></span>'
            "</span>"
            f'<span class="dash-rank__val">{_number(item.get("value"))}</span>'
            "</div>"
        )
    return f'<div class="dash-ranks">{"".join(rows)}</div>'


def _donut(series: List[Dict[str, Any]]) -> str:
    """Anneau en conic-gradient, avec legende chiffree."""
    total = sum(float(item.get("value") or 0) for item in series)
    if total <= 0:
        return (
            '<div class="dash-empty"><div class="dash-empty__mark">∅</div>'
            '<div class="dash-empty__text">Aucun enregistrement à répartir</div></div>'
        )

    stops, legend, cursor = [], [], 0.0
    for index, item in enumerate(series):
        value = float(item.get("value") or 0)
        share = value / total * 100.0
        color = _TONE_COLORS.get(str(item.get("tone")), _SERIES_COLORS[index % len(_SERIES_COLORS)])
        stops.append(f"{color} {cursor:.2f}% {cursor + share:.2f}%")
        cursor += share
        legend.append(
            '<div class="dash-legend__row">'
            f'<span class="dash-legend__dot" style="background:{color}"></span>'
            f'<span class="dash-legend__lab">{escape(str(item.get("label", "")))}</span>'
            f'<span class="dash-legend__val">{_number(item.get("value"))}'
            f' · {share:.0f} %</span>'
            "</div>"
        )

    return (
        '<div class="dash-donut">'
        f'<div class="dash-donut__ring" style="background:conic-gradient({", ".join(stops)})">'
        f'<div class="dash-donut__hole"><span>{_number(int(total))}</span><small>total</small></div>'
        "</div>"
        f'<div class="dash-legend">{"".join(legend)}</div>'
        "</div>"
    )


# ─────────────────────────────────────────────────────────────
#  Domaines raccordes
# ─────────────────────────────────────────────────────────────
def _domains_section(domains: List[Dict[str, Any]]) -> str:
    """Affiche uniquement les domaines réellement raccordés à Sage X3."""
    if not domains:
        return ""

    rows = []

    for domain in domains:
        # Ne pas afficher les domaines non raccordés
        if not domain.get("available"):
            continue

        publication = domain.get("publication")
        obj = domain.get("sage_object")

        origin = (
            f"{escape(str(publication))} · {escape(str(obj))}"
            if publication
            else escape(str(domain.get("source", "")))
        )

        state = '<span class="dash-chip dash-chip--ok">raccordé</span>'

        rows.append(
            '<div class="dash-dom">'
            f'<span class="dash-dom__name">{escape(str(domain.get("label", "")))}</span>'
            f'<span class="dash-dom__src">{origin}</span>'
            f'<span class="dash-dom__state">{state}</span>'
            '</div>'
        )

    # Si aucun domaine n'est disponible, ne rien afficher
    if not rows:
        return ""

    return (
        '<div class="dash-panel dash-panel--wide">'
        '<div class="dash-panel__head">'
        '<div class="dash-panel__title">Domaines raccordés à Sage X3</div>'
        '<div class="dash-panel__sub">'
        'Domaines actuellement disponibles dans le moteur du copilote'
        '</div>'
        '</div>'
        f'<div class="dash-doms">{"".join(rows)}</div>'
        '</div>'
    )


# ─────────────────────────────────────────────────────────────
#  Utilitaires
# ─────────────────────────────────────────────────────────────
def _number(value: Any) -> str:
    """Formate un nombre a la francaise : 10 000. Jamais de valeur inventee."""
    if value in (None, ""):
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return escape(str(value))
    if number.is_integer():
        return f"{int(number):,}".replace(",", "\u202f")
    return f"{number:,.2f}".replace(",", "\u202f").replace(".", ",")


def _source_chip(source: Optional[str]) -> str:
    """Petite etiquette SQL / SOAP / SOAP+SQL, comme au bas des reponses."""
    if not source:
        return ""
    key = str(source).strip().lower()
    for token, cfg in SOURCE_BADGES.items():
        if token in key:
            return f'<span class="dash-chip dash-chip--src">{escape(str(source))}</span>'
    return f'<span class="dash-chip dash-chip--src">{escape(str(source))}</span>'