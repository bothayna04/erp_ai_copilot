"""
services/api.py — Seul module qui parle au backend.

Le contrat est strictement identique à l'existant :
    POST /api/chat  {"message": "..."}  ->  {"response": "...", "source": "..."}

Aucune route, aucun schéma, aucune logique backend n'est modifié ici.
"""

from __future__ import annotations

import time
from typing import Any, Dict

import requests
import streamlit as st

from config import (
    CHAT_ENDPOINT,
    DASHBOARD_ENDPOINT,
    DASHBOARD_TIMEOUT,
    HEALTH_ENDPOINT,
    REQUEST_TIMEOUT,
)


class BackendError(Exception):
    """Erreur remontée par la couche réseau, avec un message affichable."""

    def __init__(self, title: str, detail: str):
        super().__init__(detail)
        self.title = title
        self.detail = detail


def send_message(message: str, session_id: str = "default") -> Dict[str, Any]:
    """
    Envoie une question au copilote et retourne la réponse du backend.

    Retour : {"response": str, "source": str, "elapsed": float}
    Lève   : BackendError si le backend est injoignable ou en erreur.
    """
    started = time.perf_counter()
    # session_id : la memoire conversationnelle du backend est cloisonnee par
    # session. Sans lui, toutes les conversations du frontend partageaient le
    # meme contexte "default" et une question de suite comme
    # "Et ses factures ?" pouvait repondre sur le client d'un autre onglet.
    payload = {"message": message, "session_id": session_id}

    try:
        r = requests.post(CHAT_ENDPOINT, json=payload, timeout=REQUEST_TIMEOUT)
    except requests.exceptions.ConnectionError:
        raise BackendError(
            "Backend injoignable",
            "Le serveur FastAPI ne répond pas sur <code>"
            + CHAT_ENDPOINT
            + "</code>. Lancez-le avec <code>uvicorn app.main:app --reload</code>, "
            "puis renvoyez votre question.",
        )
    except requests.exceptions.Timeout:
        raise BackendError(
            "Délai dépassé",
            f"Aucune réponse après {REQUEST_TIMEOUT} s. Le modèle local est peut-être "
            "en cours de chargement — réessayez dans un instant.",
        )
    except requests.exceptions.RequestException as exc:
        raise BackendError("Erreur réseau", str(exc))

    if r.status_code != 200:
        raise BackendError(
            f"Le backend a répondu {r.status_code}",
            _safe_detail(r) or "Consultez les logs du serveur FastAPI pour le détail.",
        )

    try:
        data = r.json()
    except ValueError:
        raise BackendError("Réponse illisible", "Le backend n'a pas renvoyé du JSON valide.")

    return {
        "response": data.get("response", ""),
        "source": data.get("source", ""),
        "elapsed": time.perf_counter() - started,
    }


@st.cache_data(ttl=20, show_spinner=False)
def check_health() -> Dict[str, Any]:
    """
    Interroge /health. Résultat mis en cache 20 s pour ne pas marteler le backend.

    Retour : {"online": bool, "payload": dict}
    """
    try:
        r = requests.get(HEALTH_ENDPOINT, timeout=4)
        if r.status_code == 200:
            payload = r.json() if r.content else {}
            return {"online": True, "payload": payload}
        return {"online": False, "payload": {}}
    except requests.exceptions.RequestException:
        return {"online": False, "payload": {}}


@st.cache_data(ttl=120, show_spinner=False)
def get_dashboard(nonce: int = 0) -> Dict[str, Any]:
    """
    Interroge GET /api/dashboard.

    Le backend recalcule chaque indicateur sur le dossier SEED avec le meme
    moteur que le chat, sans passer par le modele de langage. Le resultat est
    deja mis en cache cote serveur ; ce cache-ci evite un aller-retour a
    chaque rerun de Streamlit.

    `nonce` sert uniquement a invalider le cache quand l'utilisatrice clique
    sur « Actualiser ».

    Retour : {"data": dict | None, "error": str | None}
    """
    url = DASHBOARD_ENDPOINT + ("?refresh=1" if nonce else "")
    try:
        r = requests.get(url, timeout=DASHBOARD_TIMEOUT)
    except requests.exceptions.ConnectionError:
        return {
            "data": None,
            "error": "Le backend ne repond pas sur " + DASHBOARD_ENDPOINT
            + ". Lancez uvicorn app.main:app --reload.",
        }
    except requests.exceptions.Timeout:
        return {
            "data": None,
            "error": "Le calcul a depasse " + str(DASHBOARD_TIMEOUT)
            + " s. Sage X3 est peut-etre lent au premier appel (chargement du WSDL).",
        }
    except requests.exceptions.RequestException as exc:
        return {"data": None, "error": str(exc)}

    if r.status_code != 200:
        return {
            "data": None,
            "error": "Le backend a repondu " + str(r.status_code)
            + " : " + (_safe_detail(r) or "consultez les logs FastAPI."),
        }

    try:
        return {"data": r.json(), "error": None}
    except ValueError:
        return {"data": None, "error": "Reponse illisible du backend."}


def get_stats(nonce: int = 0) -> Dict[str, Any]:
    """
    Compteurs affiches dans la sidebar.

    Ils proviennent des indicateurs de /api/dashboard, donc de Sage X3 et de
    PostgreSQL. Une valeur indisponible vaut None et s'affiche « — » : on ne
    remplace jamais une mesure manquante par une valeur declarative.
    """
    payload = get_dashboard(nonce)
    data = payload.get("data") or {}

    stats: Dict[str, Any] = {"clients": None, "invoices": None, "products": None}
    for kpi in data.get("kpis") or []:
        key = kpi.get("key")
        if key in stats and kpi.get("status") == "ok":
            stats[key] = kpi.get("value")

    return stats


def _safe_detail(response: requests.Response) -> str:
    """Extrait le champ `detail` d'une erreur FastAPI, sans planter."""
    try:
        return str(response.json().get("detail", ""))
    except Exception:
        return ""
