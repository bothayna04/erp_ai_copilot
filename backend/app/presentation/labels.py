# -*- coding: utf-8 -*-
"""
labels.py — Traduction des champs Sage X3 en langage metier + formatage.

Pourquoi ce fichier
-------------------
Le backend continue de manipuler CONNUM, CONENDDAT, ITMREF : ce sont les vrais
noms des champs Sage, et les changer casserait les web services. Mais
l'utilisateur final ne doit jamais les voir.

C'est le seul endroit ou la traduction a lieu. Ajouter un domaine = ajouter
des entrees dans FIELD_LABELS, sans toucher une ligne de logique.
"""

from typing import Any, Optional

from app.domain.ranking import parse_sage_date


# =====================================================================
# NOMS METIER DES CHAMPS SAGE X3
# =====================================================================

FIELD_LABELS = {
    # --- Contrats de service (WSCONT / CONT) ---
    "CONNUM": "Num\u00e9ro du contrat",
    "CONNAM": "Nom du contrat",
    "CONBPC": "Client",
    "CONBPCINV": "Client factur\u00e9",
    "CONBPCPYR": "Client payeur",
    "CONCAT": "Cat\u00e9gorie de contrat",
    "CONSTRDAT": "Date de d\u00e9but",
    "CONENDDAT": "Date de fin",
    "CONAMT": "Montant",
    "NEXINVDAT": "Prochaine facturation",
    "NEXSHIINV": "Prochaine \u00e9ch\u00e9ance",
    "NEXINVAMT": "Montant \u00e0 facturer",
    "SALREP": "Repr\u00e9sentant",
    "SALFCY": "Site de vente",
    "INVFRY": "P\u00e9riodicit\u00e9 de facturation",
    "REWFRY": "P\u00e9riodicit\u00e9 de renouvellement",
    "PTE": "Conditions de paiement",
    "SIUDAT": "Date de signature",
    "CPY": "Soci\u00e9t\u00e9",

    # --- Articles (WSART / ITM) ---
    "ITMREF": "R\u00e9f\u00e9rence",
    "ITMDES": "D\u00e9signation",
    "ITMDES1": "D\u00e9signation",
    "DES1AXX": "D\u00e9signation",
    "C2": "D\u00e9signation",
    "TCLCOD": "Cat\u00e9gorie",
    "ITMSTA": "Statut",
    "EANCOD": "Code-barres",
    "SEAKEY": "Cl\u00e9 de recherche",
    "TSICOD": "Famille statistique",
    "STU": "Unit\u00e9 de stock",
    "SAU": "Unit\u00e9 de vente",

    # --- Factures (WSSIH / SIH) ---
    "NUM": "Num\u00e9ro de facture",
    "INVREF": "R\u00e9f\u00e9rence externe",
    "INVDAT": "Date de facture",
    "BPCINV": "Client",
    "BPSINV": "Fournisseur",
    "BPINAM": "Nom du client",
    "BPR": "Tiers",
    "AMTNOT": "Montant HT",
    "AMTATI": "Montant TTC",
    "ATI": "Montant TTC",
    "NETPRI": "Prix unitaire",
    "QTY": "Quantit\u00e9",
    "CUR": "Devise",
    "SALFCY_INV": "Site",
    "FCY": "Site",

    # --- Clients (BPCUSTOMER) ---
    "BPCNUM": "Code client",
    "BPCNAM": "Nom du client",
    "BPCSTA": "Statut",
    "BPRNAM": "Raison sociale",
    "CRY": "Pays",
    "CTY": "Ville",
    "WEB": "Site web",
    "TEL": "T\u00e9l\u00e9phone",
    "MAIL": "E-mail",

    # --- Stocks (prepare pour STOCK / STOJOU) ---
    "QTYSTU": "Quantit\u00e9 en stock",
    "AVASTQ": "Quantit\u00e9 disponible",
    "ALLQTY": "Quantit\u00e9 r\u00e9serv\u00e9e",
    "STOFCY": "Site de stockage",
    "LOC": "Emplacement",
    "LOT": "Lot",
    "IPTDAT": "Date de mouvement",
    "TRSTYP": "Type de mouvement",
}


# Champs a ne jamais afficher : techniques, redondants ou vides de sens metier.
HIDDEN_FIELDS = {
    "WW_MODSTAMP", "WW_MODUSER", "AUUID", "UPDTICK", "CREDATTIM", "UPDDATTIM",
    "CREUSR", "UPDUSR", "ROWID", "$uuid", "$etag",
}


# Champs contenant une date : declenchent le reformatage JJ/MM/AAAA.
_DATE_SUFFIXES = ("DAT", "DATE")
_DATE_FIELDS = {"date", "start_date", "end_date", "invdat"}


def human_label(field_name: str) -> str:
    """Nom metier d'un champ Sage. Repli lisible si le champ est inconnu."""
    if not field_name:
        return ""
    direct = FIELD_LABELS.get(field_name) or FIELD_LABELS.get(field_name.upper())
    if direct:
        return direct
    # Champ inconnu : on evite le jargon brut sans inventer de sens.
    return field_name.replace("_", " ").capitalize()


def is_hidden(field_name: str) -> bool:
    return field_name.upper() in HIDDEN_FIELDS or field_name.startswith("$")


def is_date_field(field_name: str) -> bool:
    upper = field_name.upper()
    return upper.endswith(_DATE_SUFFIXES) or field_name.lower() in _DATE_FIELDS


# =====================================================================
# FORMATAGE DES VALEURS
# =====================================================================

def format_amount(value: Any, currency: str = "") -> str:
    """10000 -> '10 000,00 AED'. Espace insecable fine pour les milliers."""
    try:
        nombre = float(value)
    except (TypeError, ValueError):
        return str(value)

    entier, decimales = "{:,.2f}".format(nombre).split(".")
    entier = entier.replace(",", "\u202f")
    texte = "{0},{1}".format(entier, decimales)
    return "{0} {1}".format(texte, currency).strip()


def format_quantity(value: Any) -> str:
    """5.0 -> '5' ; 2.5 -> '2,5'. Une quantite entiere ne montre pas '.0'."""
    try:
        nombre = float(value)
    except (TypeError, ValueError):
        return str(value)
    if nombre == int(nombre):
        return str(int(nombre))
    return str(nombre).replace(".", ",")


def format_date(value: Any) -> Optional[str]:
    """'20210128' ou '28/01/2021' -> '28/01/2021'. None si la date est vide."""
    parsed = parse_sage_date(value)
    return parsed.strftime("%d/%m/%Y") if parsed else None


def is_empty(value: Any) -> bool:
    """Valeur a ne pas afficher : jamais 'None', 'null' ou '{}' a l'ecran."""
    if value is None:
        return True
    if isinstance(value, (dict, list, tuple, set)):
        return len(value) == 0
    texte = str(value).strip()
    return texte in ("", "None", "null", "{}", "[]", "0000-00-00", "00000000")


def format_value(field_name: str, value: Any, currency: str = "") -> Optional[str]:
    """
    Met en forme une valeur selon la nature du champ.
    Renvoie None si la valeur ne doit pas etre affichee.
    """
    if is_empty(value):
        return None

    if is_date_field(field_name):
        # Une date illisible vaut mieux masquee qu'affichee en '20220104'
        return format_date(value)

    upper = field_name.upper()
    if upper.endswith("AMT") or upper in ("AMTNOT", "AMTATI", "ATI", "NETPRI"):
        return format_amount(value, currency)
    if upper in ("QTY", "QTYSTU", "AVASTQ", "ALLQTY"):
        return format_quantity(value)

    return str(value)


# =====================================================================
# BADGES DE STATUT
# =====================================================================

_STATUS_ICONS = {
    "actif": "\U0001F7E2",
    "active": "\U0001F7E2",
    "en cours": "\U0001F7E2",
    "inactif": "\U0001F534",
    "expir\u00e9": "\U0001F534",
    "ferm\u00e9": "\U0001F534",
    "non utilisable": "\U0001F534",
    "en sommeil": "\U0001F7E0",
    "a supprimer": "\U0001F7E0",
}

NON_DISPONIBLE = "Information non disponible"


def status_badge(text: Any) -> str:
    """Ajoute une pastille de couleur devant un statut, sans en inventer un."""
    if is_empty(text):
        return NON_DISPONIBLE
    texte = str(text).strip()
    icone = _STATUS_ICONS.get(texte.lower())
    if not icone:
        for cle, valeur in _STATUS_ICONS.items():
            if cle in texte.lower():
                icone = valeur
                break
    return "{0} {1}".format(icone, texte) if icone else texte
