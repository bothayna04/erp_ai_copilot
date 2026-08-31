# -*- coding: utf-8 -*-
"""
EXTRACTEUR DETERMINISTE
=======================

Recupere dans la question tout ce qu'un LLM n'a pas besoin de deviner :
codes Sage, dates, periodes, operateurs de comparaison, montants, mots
d'agregation, tri, limite, reprise de contexte.

Deux principes :

1. AUCUNE regle liee a une question. Ce module ne connait que des
   categories generiques (un code, une date, un operateur) et interroge le
   modele semantique pour savoir a quel champ les rattacher.

2. Il ne remplace pas le LLM : il le COMPLETE. llama3:8b reste responsable
   de l'intention et de l'entite ; l'extracteur fiabilise ce qui est
   purement syntaxique et que le LLM perd souvent (dates, operateurs,
   secondes entites).
"""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.domain import semantic
from app.domain.query_spec import (
    OP_BETWEEN, OP_EQ, OP_GT, OP_GTE, OP_LT, OP_LTE,
)

# --------------------------------------------------------------------------
# 1. CODES SAGE
# --------------------------------------------------------------------------
# Motifs verifies sur le dossier SEED :
#   clients   : ES007, AE002, FR001, PT006, DE004, ZA008   (2 lettres + 3 chiffres)
#   contrats  : CONPT0310002, CONFR0110002                 (prefixe CON)
#   factures  : SIN1901AE01100002, ZAINV1404ZA011000008    (long, mixte)
#   articles  : ASS001, BMS104, ALUMSHEET, SER005, BMSOL   (le reste)
CODE_PATTERNS: List[Tuple[str, str, str]] = [
    ("contract", "contract_number", r"^CON[A-Z0-9]{4,}$"),
    ("invoice", "invoice_number", r"^[A-Z]{2,6}[0-9]{2,}[A-Z0-9]{5,}$"),
    ("client", "client_code", r"^[A-Z]{2}[0-9]{3}$"),
    ("product", "item_code", r"^[A-Z][A-Z0-9._-]{2,}$"),
]

_CODE_CANDIDATE = re.compile(r"\b[A-Za-z]{2,8}[0-9][A-Za-z0-9._-]*\b|\b[A-Z]{4,}\b")

# Mots francais en majuscules qui ne sont pas des codes
_NOT_A_CODE = {
    "AUJOURD", "BONJOUR", "MERCI", "SAGE", "ERP", "TTC", "HT", "TVA", "MAD",
    "EUR", "USD", "AED", "NULL", "NONE", "COMBIEN", "AFFICHE", "MONTRE",
    "DONNE", "LISTE", "QUELS", "QUELLES", "CLIENT", "CLIENTS", "FACTURE",
    "FACTURES", "ARTICLE", "ARTICLES", "CONTRAT", "CONTRATS", "STOCK",
    "STOCKS", "TOTAL", "NOMBRE", "JANVIER", "FEVRIER", "MARS", "AVRIL",
    "JUIN", "JUILLET", "AOUT", "SEPTEMBRE", "OCTOBRE", "NOVEMBRE",
    "DECEMBRE", "EXPIRENT", "ACHETES", "QUANTITES",
}


@dataclass
class CodeHit:
    value: str
    entity: str
    field: str
    source_text: str = ""


def extract_codes(message: str) -> List[CodeHit]:
    """Retrouve les codes Sage et devine a quelle entite ils appartiennent."""
    if not message:
        return []

    mentioned = semantic.entities_mentioned(message)
    hits: List[CodeHit] = []
    seen = set()

    for raw in _CODE_CANDIDATE.findall(message):
        token = raw.strip(" .,;:!?'\"()").upper()
        if not token or token in _NOT_A_CODE or token in seen:
            continue
        if token.isdigit():
            continue

        matched: List[Tuple[str, str]] = []
        for entity_name, field_name, pattern in CODE_PATTERNS:
            if re.match(pattern, token):
                matched.append((entity_name, field_name))

        if not matched:
            continue

        # Le motif le plus specifique gagne (l'ordre de CODE_PATTERNS EST la
        # specificite : contrat > facture > client > article). Le contexte ne
        # sert que pour les codes qui ne correspondent qu'au motif generique.
        chosen = matched[0]
        if len(matched) == 1 and matched[0][0] == "product":
            cited = [
                name for name in mentioned
                if name in ("client", "invoice", "contract") and name != "product"
            ]
            if "product" not in mentioned and len(cited) == 1:
                entity_def = semantic.get_entity(cited[0])
                if entity_def is not None:
                    chosen = (cited[0], entity_def.key_field)

        seen.add(token)
        hits.append(CodeHit(value=token, entity=chosen[0], field=chosen[1], source_text=raw))

    return hits


# --------------------------------------------------------------------------
# 2. DATES ET PERIODES
# --------------------------------------------------------------------------
MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10,
    "novembre": 11, "decembre": 12,
}

_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_FR_DATE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")


@dataclass
class DateHit:
    operator: str
    value: Any
    source_text: str = ""


def _month_range(year: int, month: int) -> List[str]:
    last = calendar.monthrange(year, month)[1]
    return [
        date(year, month, 1).isoformat(),
        date(year, month, last).isoformat(),
    ]


def extract_dates(message: str) -> List[DateHit]:
    """Dates exactes, mois nommes, annees, intervalles."""
    if not message:
        return []

    text = semantic.normalize(message)
    hits: List[DateHit] = []

    # 2.a date exacte ISO ou francaise
    for match in _ISO_DATE.finditer(message):
        hits.append(DateHit(OP_EQ, match.group(0), match.group(0)))
    for match in _FR_DATE.finditer(message):
        day, month, year = match.groups()
        try:
            hits.append(DateHit(
                OP_EQ,
                date(int(year), int(month), int(day)).isoformat(),
                match.group(0),
            ))
        except ValueError:
            continue
    if hits:
        return hits

    years = [int(m.group(0)) for m in _YEAR.finditer(text)]

    # 2.b mois nomme (+ annee eventuelle)
    for name, number in MONTHS.items():
        if name not in text:
            continue
        year = years[0] if years else date.today().year
        hits.append(DateHit(
            OP_BETWEEN, _month_range(year, number), "{0} {1}".format(name, year)
        ))
        return hits

    # 2.c intervalle explicite "entre 2021 et 2023"
    if len(years) >= 2 and (" entre " in " " + text or " de " in text):
        first, second = sorted(years[:2])
        hits.append(DateHit(
            OP_BETWEEN,
            [date(first, 1, 1).isoformat(), date(second, 12, 31).isoformat()],
            "{0}-{1}".format(first, second),
        ))
        return hits

    # 2.d annee seule
    if years:
        year = years[0]
        hits.append(DateHit(
            OP_BETWEEN,
            [date(year, 1, 1).isoformat(), date(year, 12, 31).isoformat()],
            str(year),
        ))

    return hits


def detect_date_field(entity_name: str, message: str) -> Optional[str]:
    """
    Quel champ de date la question vise-t-elle ?

    'contrats qui expirent en 2026' -> end_date (synonyme 'expirent')
    'factures de janvier 2021'      -> None (le planner prendra la date
                                       par defaut de l'entite)
    """
    entity = semantic.get_entity(entity_name)
    if entity is None:
        return None

    text = semantic.normalize(message)
    best: Optional[str] = None
    best_len = 0
    for field_def in entity.fields.values():
        if field_def.type != "date":
            continue
        for synonym in field_def.synonyms:
            norm = semantic.normalize(synonym)
            if norm and norm in text and len(norm) > best_len:
                best, best_len = field_def.name, len(norm)
    return best


# --------------------------------------------------------------------------
# 3. COMPARAISONS NUMERIQUES
# --------------------------------------------------------------------------
_COMPARISONS: List[Tuple[str, str]] = [
    (r"(?:superieur(?:e|es|s)?\s+ou\s+egal|au\s+moins|a\s+partir\s+de|>=)", OP_GTE),
    (r"(?:inferieur(?:e|es|s)?\s+ou\s+egal|au\s+plus|<=)", OP_LTE),
    (r"(?:superieur(?:e|es|s)?|plus\s+de|plus\s+grand|depasse(?:nt)?|>)", OP_GT),
    (r"(?:inferieur(?:e|es|s)?|moins\s+de|plus\s+petit|<)", OP_LT),
]

_NUMBER = re.compile(r"\b(\d+(?:[ .,]\d{3})*(?:[.,]\d+)?)\b")


@dataclass
class AmountHit:
    operator: str
    value: float
    source_text: str = ""


def _to_float(raw: str) -> Optional[float]:
    cleaned = raw.replace(" ", "").replace("\u202f", "")
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def extract_amount(message: str) -> Optional[AmountHit]:
    """'factures superieures a 5000' -> (gt, 5000.0)."""
    if not message:
        return None
    text = semantic.normalize(message)

    for pattern, operator in _COMPARISONS:
        match = re.search(pattern, text)
        if not match:
            continue
        tail = text[match.end():]
        number = _NUMBER.search(tail)
        if not number:
            continue
        value = _to_float(number.group(1))
        if value is None:
            continue
        # une annee n'est pas un montant
        if 1900 <= value <= 2100 and len(number.group(1)) == 4:
            continue
        return AmountHit(operator, value, match.group(0) + " " + number.group(1))
    return None


# --------------------------------------------------------------------------
# 4. AGREGATIONS / TRI / LIMITE
# --------------------------------------------------------------------------
_COUNT_WORDS = ("combien", "nombre de", "nombre d", "quantite de dossiers", "total de")
_SUM_WORDS = ("somme", "total des", "montant total", "chiffre d affaires", "ca total",
              "en quelles quantites", "quelles quantites", "quantites")
_AVG_WORDS = ("moyenne", "en moyenne", "moyen")
_MAX_WORDS = ("maximum", "le plus eleve", "le plus cher", "le plus grand")
_MIN_WORDS = ("minimum", "le moins cher", "le plus petit", "le plus faible")


def detect_aggregation(message: str) -> Optional[str]:
    text = " " + semantic.normalize(message) + " "
    for word in _COUNT_WORDS:
        if word in text:
            return "count"
    for word in _SUM_WORDS:
        if word in text:
            return "sum"
    for word in _AVG_WORDS:
        if word in text:
            return "avg"
    for word in _MAX_WORDS:
        if word in text:
            return "max"
    for word in _MIN_WORDS:
        if word in text:
            return "min"
    return None


_SORT_ASC_WORDS = ("prochain", "prochaine", "le plus proche", "bientot", "plus tot",
                   "croissant", "le moins cher", "le plus ancien")
_SORT_DESC_WORDS = ("dernier", "derniere", "plus recent", "recent", "decroissant",
                    "le plus cher", "le plus eleve", "le plus grand")


def detect_sort(entity_name: str, message: str) -> Optional[Tuple[str, str]]:
    """Retourne (champ, direction) ou None."""
    entity = semantic.get_entity(entity_name)
    if entity is None:
        return None
    text = " " + semantic.normalize(message) + " "

    direction = None
    for word in _SORT_ASC_WORDS:
        if word in text:
            direction = "asc"
            break
    if direction is None:
        for word in _SORT_DESC_WORDS:
            if word in text:
                direction = "desc"
                break
    if direction is None:
        return None

    # champ explicite ("date de fin", "montant") sinon champ par defaut
    explicit = detect_date_field(entity_name, message)
    if explicit:
        return explicit, direction

    money_words = ("cher", "montant", "eleve", "prix")
    if entity.amount_field and any(w in text for w in money_words):
        return entity.amount_field, direction

    for candidate in ("end_date", entity.date_field, "invoice_date", "start_date"):
        if candidate and entity.field(candidate):
            return candidate, direction
    return None


_LIMIT = re.compile(r"\b(?:top|les|le|la)?\s*(\d{1,3})\s*(?:premiers?|premieres?|meilleurs?)\b")


def detect_limit(message: str) -> Optional[int]:
    text = semantic.normalize(message)
    match = _LIMIT.search(text)
    if match:
        value = int(match.group(1))
        return max(1, min(value, 100))
    if re.search(r"\b(?:le|la)\s+(?:prochain|prochaine|dernier|derniere)\b", text):
        return 1
    return None


# --------------------------------------------------------------------------
# 5. REPRISE DE CONTEXTE
# --------------------------------------------------------------------------
_FOLLOWUP = re.compile(
    r"^\s*(?:et|puis|aussi|ok|d accord)?\s*"
    r"(?:ses|leurs|son|sa|ces|celles|ceux|celui|celle|les siennes|le sien)\b"
    r"|^\s*et\s+(?:les|le|la|pour)\b"
    r"|\b(?:de|pour)\s+(?:ce|cette|cet)\s+(?:client|facture|article|contrat)\b"
    r"|\bcette\s+facture\b|\bce\s+client\b|\bcet\s+article\b|\bce\s+contrat\b"
)


def is_followup(message: str) -> bool:
    """'Et ses contrats ?' -> True."""
    if not message:
        return False
    text = semantic.normalize(message)
    if _FOLLOWUP.search(text):
        return True
    # question tres courte sans aucun code : probablement un rebond
    return len(text.split()) <= 4 and not extract_codes(message)


# --------------------------------------------------------------------------
# 6. SYNTHESE
# --------------------------------------------------------------------------
@dataclass
class Extraction:
    codes: List[CodeHit] = field(default_factory=list)
    dates: List[DateHit] = field(default_factory=list)
    amount: Optional[AmountHit] = None
    aggregation: Optional[str] = None
    limit: Optional[int] = None
    entities: List[str] = field(default_factory=list)
    followup: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "codes": [(c.value, c.entity, c.field) for c in self.codes],
            "dates": [(d.operator, d.value) for d in self.dates],
            "amount": (self.amount.operator, self.amount.value) if self.amount else None,
            "aggregation": self.aggregation,
            "limit": self.limit,
            "entities": list(self.entities),
            "followup": self.followup,
        }


def extract(message: str) -> Extraction:
    """Analyse syntaxique complete d'une question."""
    return Extraction(
        codes=extract_codes(message),
        dates=extract_dates(message),
        amount=extract_amount(message),
        aggregation=detect_aggregation(message),
        limit=detect_limit(message),
        entities=semantic.entities_mentioned(message),
        followup=is_followup(message),
    )
