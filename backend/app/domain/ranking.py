# -*- coding: utf-8 -*-
"""
Classement et superlatifs : "le prochain contrat qui va finir", "le contrat
le plus cher", "l'article le plus recent"...

Pourquoi un module dedie
------------------------
Le pipeline savait faire trois choses : lister, lire une fiche, filtrer. Il ne
savait pas COMPARER des enregistrements entre eux. Une question comme "quel
contrat se termine le plus tot ?" n'est ni un list, ni un detail, ni un search :
c'est un tri suivi d'une selection.

Ce module est volontairement deterministe (aucun appel LLM) pour deux raisons :
  * la fiabilite : le LLM confondait deja "AFFICHER" avec un code article ;
  * la vitesse : zero seconde ajoutee aux ~170 s du pipeline.

Il est pilote par le catalogue : un domaine qui declare date_end_field gagne
automatiquement les questions d'echeance, sans une ligne de code en plus.
"""

import logging
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger("erp_copilot.ranking")


# =====================================================================
# DATES SAGE X3
# =====================================================================
# Piege reel observe sur WSCONT : le meme champ CONENDDAT arrive sous DEUX
# formats selon l'operation Sage appelee.
#   * query (liste)  -> '04/01/2022'   (JJ/MM/AAAA)
#   * read  (fiche)  -> '20220104'     (AAAAMMJJ)
# Comparer ces chaines telles quelles donnerait un classement faux.

_DATE_FORMATS = (
    "%Y%m%d",      # 20220104  (read)
    "%d/%m/%Y",    # 04/01/2022 (query)
    "%Y-%m-%d",    # 2022-01-04 (SData)
    "%d-%m-%Y",
    "%d.%m.%Y",
)

_DATES_VIDES = {"", "0", "00000000", "0000-00-00", "00/00/0000", "none", "null"}


def parse_sage_date(value: Any) -> Optional[date]:
    """Convertit une date Sage X3 en date Python, quel que soit son format."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    texte = str(value).strip()
    if texte.lower() in _DATES_VIDES:
        return None

    for gabarit in _DATE_FORMATS:
        try:
            return datetime.strptime(texte, gabarit).date()
        except ValueError:
            continue

    logger.debug("Date Sage non reconnue : %r", value)
    return None


def format_date_fr(valeur: Any) -> str:
    """Affiche une date Sage au format francais, quel que soit son format source."""
    parsed = parse_sage_date(valeur)
    return parsed.strftime("%d/%m/%Y") if parsed else str(valeur or "?")


# =====================================================================
# DETECTION DE LA QUESTION
# =====================================================================
# Chaque regle : (expression reguliere, champ trie, sens, futur seulement)
#
# Les expressions tolerent les fautes de frappe frequentes ("prchein"),
# les accents manquants ("echeance") et les tournures multiples.

_REGLES = [
    # --- echeance a venir : "le prochain contrat qui va finir" -----------
    (
        r"(proch|prchei|prochai|bient|va\s+(bient[oô]t\s+)?(finir|expirer|se\s+terminer)"
        r"|arrive\s+[àa]\s+[ée]ch[ée]ance|[ée]ch[ée]ance\s+la\s+plus\s+proche"
        r"|se\s+termine\s+le\s+plus\s+t[ôo]t|expire\s+le\s+premier)",
        "_date_end", "asc", True,
        "date de fin la plus proche",
    ),
    # --- deja expires ----------------------------------------------------
    (
        r"(expir[ée]s?|p[ée]rim[ée]s?|termin[ée]s?\s+(depuis|d[ée]j[àa])|"
        r"d[ée]j[àa]\s+(fini|termin))",
        "_date_end", "desc", False,
        "contrats deja arrives a echeance",
    ),
    # --- montant ---------------------------------------------------------
    (
        r"(plus\s+(cher|[ée]lev[ée]|gros|important|grand)|montant\s+le\s+plus"
        r"|le\s+plus\s+co[ûu]teux|maximum\s+de\s+montant)",
        "_amount", "desc", False,
        "montant le plus eleve",
    ),
    (
        r"(moins\s+cher|plus\s+(petit|faible|bas)\s+montant|montant\s+le\s+plus\s+faible)",
        "_amount", "asc", False,
        "montant le plus faible",
    ),
    # --- anciennete ------------------------------------------------------
    (
        r"(plus\s+r[ée]cent|dernier\s+en\s+date|le\s+plus\s+nouveau|nouvellement\s+cr)",
        "_date", "desc", False,
        "date de debut la plus recente",
    ),
    (
        r"(plus\s+ancien|premier\s+en\s+date|le\s+plus\s+vieux)",
        "_date", "asc", False,
        "date de debut la plus ancienne",
    ),
]

# Un superlatif seul ("le plus...") ne suffit pas : il faut que la question
# porte sur une comparaison. Ce garde-fou evite de transformer
# "affiche les contrats" en classement.
_MOTS_COMPARAISON = re.compile(
    r"(quel|lequel|le\s+plus|la\s+plus|proch|prchei|prochai|bient[oô]t|"
    r"premier|dernier|expir|[ée]ch[ée]ance|classe|trie?|ordonne)",
    re.IGNORECASE,
)

_NOMBRE_DEMANDE = re.compile(
    r"\b(?:les\s+)?(\d{1,2})\s+(?:prochains?|premiers?|derniers?|plus\b)", re.IGNORECASE
)


def detect_ranking(message: str, spec) -> Optional[Dict[str, Any]]:
    """
    Analyse la question et renvoie les consignes de tri, ou None.

    spec : le DomainSpec du domaine vise. Une regle n'est retenue que si le
    catalogue declare bien le champ correspondant : demander "le plus cher"
    sur un domaine sans amount_field n'a aucun sens.
    """
    if not message or spec is None:
        return None

    texte = message.lower()

    if not _MOTS_COMPARAISON.search(texte):
        return None

    # Le catalogue dit quels tris sont possibles pour ce domaine
    champs_disponibles = {
        "_date_end": getattr(spec, "date_end_field", None),
        "_date": getattr(spec, "date_field", None),
        "_amount": getattr(spec, "amount_field", None),
    }

    for motif, champ, sens, futur_seulement, libelle in _REGLES:
        if not re.search(motif, texte, re.IGNORECASE):
            continue
        if not champs_disponibles.get(champ):
            logger.info(
                "Question de classement detectee (%s) mais le domaine %s ne "
                "declare pas ce champ : on ignore.",
                libelle, spec.entity.value,
            )
            continue

        correspondance = _NOMBRE_DEMANDE.search(texte)
        limite = int(correspondance.group(1)) if correspondance else 3

        logger.info(
            "Classement detecte : %s (%s %s, futur=%s, top %s)",
            libelle, champ, sens, futur_seulement, limite,
        )
        return {
            "sort_field": champ,
            "direction": sens,
            "only_future": futur_seulement,
            "limit": max(1, min(limite, 20)),
            "criterion_label": libelle,
        }

    return None


# =====================================================================
# TRI
# =====================================================================

def rank_records(
    records: List[Dict[str, Any]],
    sort_field: str = "_date_end",
    direction: str = "asc",
    only_future: bool = False,
    limit: int = 3,
    reference: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """
    Trie les enregistrements projetes et renvoie les N premiers.

    Les enregistrements sans valeur exploitable sont ecartes plutot que
    classes en tete : une date vide n'est pas "la plus proche".

    Chaque resultat est enrichi de :
      _days_left : nombre de jours (negatif si la date est passee)
      _rank      : rang dans le classement, a partir de 1
    """
    if not records:
        return []

    aujourdhui = reference or date.today()
    tri_par_date = sort_field in ("_date_end", "_date")
    classables = []

    for record in records:
        brut = record.get(sort_field)

        if tri_par_date:
            valeur = parse_sage_date(brut)
            if valeur is None:
                continue
            if only_future and valeur < aujourdhui:
                continue
            cle = valeur.toordinal()
        else:
            try:
                cle = float(brut)
            except (TypeError, ValueError):
                continue
            valeur = None

        enrichi = dict(record)
        if valeur is not None:
            enrichi["_days_left"] = (valeur - aujourdhui).days
            enrichi["_sort_date"] = valeur.strftime("%d/%m/%Y")
        classables.append((cle, enrichi))

    if not classables:
        logger.info(
            "Classement sur %s : aucun enregistrement exploitable sur %s "
            "(only_future=%s)", sort_field, len(records), only_future,
        )
        return []

    classables.sort(key=lambda paire: paire[0], reverse=(direction == "desc"))

    resultat = []
    for rang, (_, record) in enumerate(classables[:limit], 1):
        record["_rank"] = rang
        resultat.append(record)

    logger.info(
        "Classement %s %s : %s retenu(s) sur %s exploitable(s)",
        sort_field, direction, len(resultat), len(classables),
    )
    return resultat
