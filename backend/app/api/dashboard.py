# -*- coding: utf-8 -*-
"""
API du tableau de bord executif — ERP AI Copilot / Sage X3.

POURQUOI CE MODULE
------------------
Le frontend avait besoin d'indicateurs. Deux voies etaient possibles :

  1. Ecrire des chiffres dans le frontend (ce que font toutes les maquettes
     de dashboard : "Total Revenue $28.7M"). C'est de la decoration.
  2. Recalculer chaque indicateur avec le MEME moteur que le chat, sur le
     MEME dossier SEED, et afficher "indisponible" quand Sage ne publie pas
     la donnee.

Ce module implemente la voie 2. Aucune valeur n'est ecrite en dur, aucune
valeur n'est estimee, aucune valeur n'est extrapolee. Un indicateur a donc
trois etats possibles et trois seulement :

    ok           -> la valeur vient de Sage X3 ou de PostgreSQL
    unavailable  -> Sage ne publie pas la donnee (la raison est affichee)
    error        -> l'appel a echoue (le type d'erreur est affiche)

CHEMIN D'EXECUTION
------------------
On reutilise exactement le chemin deterministe de test_reel_planner.py :

    build_spec(question, intent=None) -> build_plan -> validate_plan
                                      -> PlanExecutor().execute()

intent=None signifie : PAS D'APPEL A OLLAMA. Le dashboard est donc rapide
(quelques secondes) et reproductible, alors qu'une passe LLM couterait
~100 s par indicateur. Le modele llama3:8b n'est ni charge ni sollicite ici.

GET /api/dashboard          -> lecture (cache memoire de DASHBOARD_TTL s)
GET /api/dashboard?refresh=1 -> force le recalcul
"""

import logging
import os
import time
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter

from app.domain import capabilities, catalog, semantic
from app.pipeline import refine
from app.pipeline.plan_executor import PlanExecutor
from app.pipeline.planner import build_plan
from app.pipeline.spec_builder import build_spec
from app.pipeline.validator import validate_plan

logger = logging.getLogger("erp_copilot.api.dashboard")

router = APIRouter()

# Duree de vie du cache serveur. Un dashboard interroge Sage : on ne le
# recalcule pas a chaque rafraichissement de Streamlit.
DASHBOARD_TTL = int(os.getenv("DASHBOARD_TTL_SECONDS", "180"))

_CACHE: Dict[str, Any] = {"payload": None, "computed_at": 0.0}


# =====================================================================
# Indicateurs demandes au moteur
#
# Chaque question est posee EN FRANCAIS au meme moteur que le chat : si
# une question cesse de fonctionner ici, elle cesse aussi de fonctionner
# dans le chat. Le dashboard sert donc aussi de test de non-regression.
# =====================================================================
KPI_QUESTIONS: List[Tuple[str, str, str, str]] = [
    # cle,          libelle,                question posee au moteur,            icone
    ("clients", "Clients", "Combien de clients ?", "users"),
    ("invoices", "Factures client", "Combien de factures ?", "invoice"),
    ("products", "Articles", "Combien d'articles sont disponibles ?", "box"),
    ("contracts", "Contrats de service", "Combien de contrats ?", "contract"),
    ("suppliers", "Fournisseurs", "Combien de fournisseurs ?", "truck"),
    ("orders", "Commandes de vente", "Combien de commandes ?", "cart"),
]

# Listes servant aux graphiques. On ne redemande pas les comptes : les
# series sont derivees des enregistrements reellement renvoyes.
SERIES_QUESTIONS: List[Tuple[str, str, str]] = [
    ("invoices", "invoice", "Donne les factures"),
    ("contracts", "contract", "Donne les contrats"),
    ("suppliers", "supplier", "Donne les fournisseurs"),
    ("orders", "sales_order", "Donne les commandes"),
]

# Indicateurs qu'une maquette afficherait et que Sage NE PUBLIE PAS ici.
# Ils sont exposes explicitement : une absence declaree vaut mieux qu'un
# chiffre invente. La raison est celle constatee par describe_ws.py.
DECLARED_GAPS: List[Dict[str, str]] = [
    {
        "key": "revenue",
        "label": "Chiffre d'affaires",
        "icon": "money",
        "reason": (
            "La transaction de liste de la publication WSSIH ne renvoie que "
            "3 champs (NUM, BPCINV, INVDAT) : ni INVATI ni INVNOT. Le montant "
            "n'existe qu'a la lecture d'une facture precise. Ajouter INVATI, "
            "INVNOT, BPINAM et CUR a la transaction de liste dans Sage "
            "activera cet indicateur sans modifier une ligne de code."
        ),
    },
    {
        "key": "stock_value",
        "label": "Valeur du stock",
        "icon": "box",
        "reason": (
            "Le domaine STOCK est desactive (STOCK_ENABLED=false) : "
            + capabilities.unavailable_reason("stock")
        ),
    },
]


# =====================================================================
# Appel du moteur
# =====================================================================
def _ask(question: str) -> Dict[str, Any]:
    """
    Pose une question au moteur compose, sans LLM.

    Retourne toujours un dictionnaire decrivant l'issue reelle : jamais
    d'exception remontee au client, jamais de valeur de repli inventee.
    """
    started = time.time()
    try:
        spec = build_spec(question, intent=None, session_id="dashboard")
        plan = build_plan(spec)

        if plan.blocked_reason:
            return {
                "status": "unavailable",
                "reason": plan.blocked_reason,
                "records": [],
                "elapsed_ms": round((time.time() - started) * 1000, 1),
            }

        validation = validate_plan(plan)
        if not validation.ok:
            return {
                "status": "unavailable",
                "reason": " ; ".join(validation.errors),
                "records": [],
                "elapsed_ms": round((time.time() - started) * 1000, 1),
            }

        execution = PlanExecutor().execute(plan)
        return {
            "status": "ok",
            "records": list(execution.records or []),
            "source": execution.source,
            "notes": list(execution.notes or []),
            "degraded": bool(execution.degraded),
            "elapsed_ms": round((time.time() - started) * 1000, 1),
            "spec": spec.describe(),
        }

    except Exception as error:  # le dashboard ne doit jamais faire tomber l'API
        logger.warning("Dashboard : '%s' a echoue (%s)", question, error)
        return {
            "status": "error",
            "reason": "{0} : {1}".format(type(error).__name__, error),
            "records": [],
            "elapsed_ms": round((time.time() - started) * 1000, 1),
        }


def _count_of(result: Dict[str, Any]) -> Optional[float]:
    """
    Extrait le compte d'un resultat d'agregation.

    On ne devine pas le nom de la colonne produite par l'agregateur : on
    prend la premiere valeur numerique du seul enregistrement renvoye.
    Si rien de numerique n'est present, on renvoie None et l'indicateur
    sera marque indisponible plutot qu'affiche a zero.
    """
    records = result.get("records") or []
    if not records or not isinstance(records[0], dict):
        return None
    for key, value in records[0].items():
        if key.startswith("_"):
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return value
        try:
            return float(str(value).replace(" ", "").replace(",", "."))
        except (TypeError, ValueError):
            continue
    return None


# =====================================================================
# Series derivees des enregistrements reels
# =====================================================================
_MONTHS_FR = (
    "janv.", "fevr.", "mars", "avr.", "mai", "juin",
    "juil.", "aout", "sept.", "oct.", "nov.", "dec.",
)


def _by_month(records: List[Dict[str, Any]], entity: str, field_name: str,
              limit: int = 12) -> List[Dict[str, Any]]:
    """Repartition par mois, derniers mois presents dans les donnees."""
    buckets: Dict[str, int] = {}
    for record in records:
        parsed = refine.to_date(refine.field_value(record, entity, field_name))
        if parsed is None:
            continue
        key = "{0:04d}-{1:02d}".format(parsed.year, parsed.month)
        buckets[key] = buckets.get(key, 0) + 1

    ordered = sorted(buckets.items())[-limit:]
    return [
        {
            "label": "{0} {1}".format(_MONTHS_FR[int(key[5:7]) - 1], key[:4]),
            "value": value,
        }
        for key, value in ordered
    ]


def _top_values(records: List[Dict[str, Any]], entity: str, field_name: str,
                limit: int = 6) -> List[Dict[str, Any]]:
    """Classement decroissant des valeurs les plus frequentes d'un champ."""
    buckets: Dict[str, int] = {}
    for record in records:
        value = refine.field_value(record, entity, field_name)
        if value in (None, ""):
            continue
        label = str(value).strip()
        if not label:
            continue
        buckets[label] = buckets.get(label, 0) + 1

    ordered = sorted(buckets.items(), key=lambda item: (-item[1], item[0]))
    return [{"label": label, "value": value} for label, value in ordered[:limit]]


def _contract_status(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Contrats en cours / expires / sans echeance.

    Le statut est CALCULE a partir de la date de fin publiee par Sage,
    exactement comme la carte de contrat du chat. Ce n'est pas une donnee
    inventee : c'est une comparaison de dates, et elle est signalee comme
    calculee dans le libelle du panneau.
    """
    today = date.today()
    en_cours = expires = sans_date = 0

    for record in records:
        parsed = refine.to_date(refine.field_value(record, "contract", "end_date"))
        if parsed is None:
            sans_date += 1
        elif parsed >= today:
            en_cours += 1
        else:
            expires += 1

    series = [
        {"label": "En cours", "value": en_cours, "tone": "ok"},
        {"label": "Expires", "value": expires, "tone": "off"},
    ]
    if sans_date:
        series.append({"label": "Sans echeance", "value": sans_date, "tone": "warn"})
    return series


# =====================================================================
# Etat des domaines raccordes
# =====================================================================
def _domains() -> List[Dict[str, Any]]:
    """
    Domaines du catalogue, avec leur publication Sage et leur disponibilite.

    Tout est lu dans le catalogue declaratif et dans capabilities : ajouter
    un domaine demain le fera apparaitre ici sans toucher ce fichier.
    """
    rows: List[Dict[str, Any]] = []

    for entity in semantic.entity_names():
        capability = capabilities.get_capability(entity)
        if capability is None:
            continue

        entity_def = semantic.get_entity(entity)
        spec = catalog.get_spec(entity)
        available = capabilities.is_available(entity)

        rows.append({
            "entity": entity,
            "label": (entity_def.label_plural if entity_def else entity).capitalize(),
            "source": capability.source,
            "publication": spec.public_name if spec else None,
            "sage_object": spec.sage_object if spec else None,
            "available": available,
            "reason": "" if available else capabilities.unavailable_reason(entity),
        })

    rows.sort(key=lambda row: (not row["available"], row["label"]))
    return rows


# =====================================================================
# Construction du tableau de bord
# =====================================================================
def _build() -> Dict[str, Any]:
    started = time.time()

    # --- Indicateurs chiffres -------------------------------------
    kpis: List[Dict[str, Any]] = []
    for key, label, question, icon in KPI_QUESTIONS:
        result = _ask(question)
        entry: Dict[str, Any] = {
            "key": key,
            "label": label,
            "icon": icon,
            "question": question,
            "elapsed_ms": result.get("elapsed_ms"),
            "source": result.get("source"),
        }

        if result["status"] == "ok":
            value = _count_of(result)
            if value is None:
                entry["status"] = "unavailable"
                entry["reason"] = (
                    "Le moteur a repondu sans compte exploitable pour cette "
                    "question."
                )
            else:
                entry["status"] = "ok"
                entry["value"] = int(value) if float(value).is_integer() else value
        else:
            entry["status"] = result["status"]
            entry["reason"] = result.get("reason", "")

        kpis.append(entry)

    # --- Listes servant aux graphiques ----------------------------
    lists: Dict[str, Dict[str, Any]] = {}
    for key, entity, question in SERIES_QUESTIONS:
        lists[key] = _ask(question)
        lists[key]["entity"] = entity

    panels: List[Dict[str, Any]] = []

    def add_panel(key: str, title: str, subtitle: str, kind: str,
                  source_key: str, builder) -> None:
        """Ajoute un panneau, ou son motif d'indisponibilite."""
        result = lists.get(source_key, {})
        panel: Dict[str, Any] = {
            "key": key, "title": title, "subtitle": subtitle, "kind": kind,
        }
        if result.get("status") != "ok":
            panel["status"] = result.get("status", "error")
            panel["reason"] = result.get("reason", "source indisponible")
            panels.append(panel)
            return

        series = builder(result.get("records") or [])
        if not series:
            panel["status"] = "unavailable"
            panel["reason"] = (
                "Sage a renvoye des enregistrements, mais aucun ne porte le "
                "champ necessaire a ce graphique."
            )
        else:
            panel["status"] = "ok"
            panel["series"] = series
            panel["total"] = len(result.get("records") or [])
            panel["source"] = result.get("source")
        panels.append(panel)

    add_panel(
        "invoices_by_month", "Factures par mois",
        "Nombre de factures client, date publiee par Sage", "bars", "invoices",
        lambda records: _by_month(records, "invoice", "invoice_date"),
    )
    add_panel(
        "top_clients", "Clients les plus factures",
        "Nombre de factures par client", "ranking", "invoices",
        lambda records: _top_values(records, "invoice", "client_code"),
    )
    add_panel(
        "contracts_status", "Contrats de service",
        "Statut calcule a partir de la date de fin", "donut", "contracts",
        _contract_status,
    )
    add_panel(
        "suppliers_by_country", "Fournisseurs par pays",
        "Champ CRY publie par WSF", "ranking", "suppliers",
        lambda records: _top_values(records, "supplier", "country"),
    )
    add_panel(
        "orders_by_month", "Commandes par mois",
        "Date de commande publiee par WSCO", "bars", "orders",
        lambda records: _by_month(records, "sales_order", "order_date"),
    )

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_ms": round((time.time() - started) * 1000, 1),
        "engine": "planner deterministe (sans LLM)",
        "sage_url": os.getenv("SAGE_X3_URL", ""),
        "kpis": kpis,
        "gaps": DECLARED_GAPS,
        "panels": panels,
        "domains": _domains(),
    }


@router.get("/dashboard")
async def dashboard(refresh: int = 0) -> Dict[str, Any]:
    """
    Tableau de bord executif calcule sur les donnees reelles du dossier.

    Le resultat est mis en cache DASHBOARD_TTL secondes : un dashboard
    interroge Sage, il ne doit pas etre recalcule a chaque rerun Streamlit.
    """
    age = time.time() - float(_CACHE.get("computed_at") or 0)
    cached = _CACHE.get("payload")

    if cached and not refresh and age < DASHBOARD_TTL:
        payload = dict(cached)
        payload["cached"] = True
        payload["cache_age_s"] = round(age, 1)
        return payload

    payload = _build()
    _CACHE["payload"] = payload
    _CACHE["computed_at"] = time.time()

    result = dict(payload)
    result["cached"] = False
    result["cache_age_s"] = 0.0
    return result
