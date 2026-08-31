# -*- coding: utf-8 -*-
"""
cards.py — Cartes metier : ContractCard, ProductCard, InvoiceCard, CustomerCard,
StockCard.

Principe
--------
Entree  : un enregistrement deja projete par le pipeline (aucun appel Sage ici).
Sortie  : du Markdown, rendu tel quel par Streamlit.

Trois regles absolues :
  1. Ne jamais inventer une information absente de Sage X3.
  2. Ne jamais afficher None / null / {} : le champ est masque.
  3. Ne jamais exposer un nom technique Sage a l'utilisateur final.

Ajouter un domaine = ajouter une entree dans CARD_CONFIG. Aucune logique a ecrire.
"""

import logging
from datetime import date
from typing import Any, Dict, List, Optional

from app.domain.catalog import get_spec
from app.presentation.labels import (
    NON_DISPONIBLE,
    parse_sage_date,
    format_amount,
    format_date,
    format_quantity,
    format_value,
    human_label,
    is_empty,
    is_hidden,
    status_badge,
)

logger = logging.getLogger("erp_copilot.presentation")

SEPARATEUR = "---"


# =====================================================================
# CONFIGURATION PAR DOMAINE
# =====================================================================
# "main" = les champs vraiment utiles au metier, dans l'ordre d'affichage.
# Tout le reste part dans le repli "Informations complementaires" : on
# n'affiche pas 89 champs simplement parce que Sage les renvoie.

CARD_CONFIG = {
    "contract": {
        "icon": "\U0001F4C4",
        "title": "CONTRAT DE SERVICE",
        "main": ["CONBPC", "CONSTRDAT", "CONENDDAT", "CONAMT", "CUR",
                 "NEXINVDAT", "SALREP", "CONCAT"],
        "icons": {"CONBPC": "\U0001F464", "CONSTRDAT": "\U0001F4C5",
                  "CONENDDAT": "\U0001F4C5", "CONAMT": "\U0001F4B0",
                  "CUR": "\U0001F4B1", "NEXINVDAT": "\U0001F504"},
    },
    "product": {
        "icon": "\U0001F4E6",
        "title": "ARTICLE",
        "main": ["ITMREF", "TCLCOD", "EANCOD", "SEAKEY", "STU"],
        "icons": {},
        "status_field": "ITMSTA",
        "stock_placeholder": True,
    },
    "stock": {
        "icon": "\U0001F4CA",
        "title": "STOCK",
        "main": ["ITMREF", "STOFCY", "AVASTQ", "ALLQTY", "QTYSTU", "LOC", "LOT"],
        "icons": {"STOFCY": "\U0001F3E2", "AVASTQ": "\u2705", "ALLQTY": "\U0001F512"},
    },
    "invoice": {
        "icon": "\U0001F9FE",
        "title": "FACTURE CLIENT",
        "main": ["NUM", "BPCINV", "INVDAT", "CUR"],
        "icons": {"INVDAT": "\U0001F4C5", "BPCINV": "\U0001F464"},
    },
}

DEFAULT_CONFIG = {"icon": "\U0001F4CB", "title": "FICHE", "main": [], "icons": {}}

# Clés internes du pipeline : utiles au code, invisibles pour l'utilisateur.
CLES_INTERNES = {
    "_entity", "_label", "_id", "_name", "_amount", "_currency", "_date",
    "_date_end", "_quantity", "_raw", "_tab", "_image_url", "_days_left",
    "_rank", "_sort_date",
}


def _ligne(label: str, valeur: str, icone: str = "") -> str:
    """Une ligne du tableau a deux colonnes."""
    intitule = "{0} {1}".format(icone, label).strip()
    return "| {0} | {1} |".format(intitule, valeur)


def _tableau(lignes: List[str]) -> List[str]:
    """Enveloppe des lignes dans un tableau Markdown sans en-tete visible."""
    if not lignes:
        return []
    return ["| | |", "|---|---|"] + lignes


# =====================================================================
# CARTE GENERIQUE (contrats, articles, stocks)
# =====================================================================

def render_object_card(record: Dict[str, Any]) -> str:
    """
    Fiche detaillee d'un enregistrement generique.
    Pilotee par CARD_CONFIG + le catalogue : aucun code par domaine.
    """
    entity = record.get("_entity", "")
    config = CARD_CONFIG.get(entity, DEFAULT_CONFIG)
    spec = get_spec(entity)
    devise = record.get("_currency") or ""

    # ---- En-tete : icone, type, reference, libelle ----
    lignes = ["### {0} {1}".format(config["icon"], config["title"]), ""]

    reference = record.get("_id")
    if not is_empty(reference):
        lignes.append("**{0}**".format(reference))
    nom = record.get("_name")
    if not is_empty(nom) and str(nom) != str(reference):
        lignes.append(str(nom))
    lignes.append("")

    # ---- Statut, uniquement s'il vient reellement de Sage ----
    champ_statut = config.get("status_field")
    if champ_statut and not is_empty(record.get(champ_statut)):
        lignes.append(status_badge(record[champ_statut]))
        lignes.append("")

    # ---- Image (articles) ----
    if record.get("_image_url"):
        lignes.append("![{0}]({1})".format(reference, record["_image_url"]))
        lignes.append("")

    lignes.append(SEPARATEUR)
    lignes.append("")

    # ---- Informations principales ----
    principales = []
    deja_vus = set()

    for champ in config["main"]:
        if champ in deja_vus:
            continue
        valeur = format_value(champ, record.get(champ), devise)
        if valeur is None:
            continue
        deja_vus.add(champ)
        principales.append(_ligne(human_label(champ), valeur,
                                  config["icons"].get(champ, "")))

    # Montant normalise par le catalogue (si absent des champs principaux)
    if "CONAMT" not in deja_vus and not is_empty(record.get("_amount")):
        principales.append(_ligne("Montant",
                                  format_amount(record["_amount"], devise),
                                  "\U0001F4B0"))
    if not is_empty(record.get("_quantity")):
        principales.append(_ligne("Quantit\u00e9",
                                  format_quantity(record["_quantity"]), "\U0001F4E6"))

    lignes.extend(_tableau(principales))
    lignes.append("")

    # ---- Statut calcule a partir des dates (contrats) ----
    statut_calcule = _statut_par_dates(record, spec)
    if statut_calcule:
        lignes.append(SEPARATEUR)
        lignes.append("")
        lignes.extend(_tableau([_ligne("Statut", statut_calcule)]))
        lignes.append("")

    # ---- Emplacement reserve pour STOCK / STOJOU ----
    if config.get("stock_placeholder"):
        lignes.append(SEPARATEUR)
        lignes.append("")
        lignes.append("\U0001F4CA **STOCK**")
        lignes.append("")
        lignes.append("_{0} \u2014 le domaine STOCK n'est pas encore "
                      "raccord\u00e9._".format(NON_DISPONIBLE))
        lignes.append("")

    # ---- Champs secondaires, replies ----
    secondaires = []
    for cle, valeur in record.items():
        if cle in CLES_INTERNES or cle in deja_vus or cle == champ_statut:
            continue
        if is_hidden(cle):
            continue
        mise_en_forme = format_value(cle, valeur, devise)
        if mise_en_forme is None:
            continue
        secondaires.append(_ligne(human_label(cle), mise_en_forme))

    if secondaires:
        lignes.append("<details><summary>Informations compl\u00e9mentaires</summary>")
        lignes.append("")
        lignes.extend(_tableau(secondaires))
        lignes.append("")
        lignes.append("</details>")

    return "\n".join(lignes).rstrip()


def _statut_par_dates(record: Dict[str, Any], spec) -> Optional[str]:
    """
    Deduit un statut de la date de fin. C'est un calcul, pas une invention :
    le libelle le precise explicitement.
    """
    if spec is None or not getattr(spec, "date_end_field", None):
        return None

    fin = parse_sage_date(record.get("_date_end"))
    if fin is None:
        return None

    aujourdhui = date.today()
    if fin < aujourdhui:
        return "\U0001F534 Expir\u00e9 depuis le {0} (calcul\u00e9)".format(
            fin.strftime("%d/%m/%Y"))
    restant = (fin - aujourdhui).days
    if restant <= 30:
        return "\U0001F7E0 Expire dans {0} jour(s) (calcul\u00e9)".format(restant)
    return "\U0001F7E2 En cours \u2014 jusqu'au {0} (calcul\u00e9)".format(
        fin.strftime("%d/%m/%Y"))


# =====================================================================
# CARTE FACTURE
# =====================================================================

def render_invoice_card(invoice: Dict[str, Any]) -> str:
    """
    Facture : en-tete, montants, puis tableau des lignes facturees.
    Structure produite par invoice_service (numero, client, lignes...).
    """
    devise = invoice.get("devise") or ""
    numero = invoice.get("numero") or ""

    lignes = ["### \U0001F9FE FACTURE CLIENT", ""]
    if numero:
        lignes.append("**{0}**".format(numero))

    nom_client = invoice.get("client")
    code_client = invoice.get("client_code")
    if not is_empty(nom_client):
        lignes.append(str(nom_client))
    if not is_empty(code_client) and str(code_client) != str(nom_client):
        lignes.append("`{0}`".format(code_client))
    lignes.append("")
    lignes.append(SEPARATEUR)
    lignes.append("")

    infos = []
    date_facture = format_date(invoice.get("date"))
    if date_facture:
        infos.append(_ligne("Date", date_facture, "\U0001F4C5"))
    if not is_empty(invoice.get("site")):
        infos.append(_ligne("Site", str(invoice["site"]), "\U0001F3E2"))
    if not is_empty(invoice.get("montant_ht")):
        infos.append(_ligne("Montant HT",
                            format_amount(invoice["montant_ht"], devise), "\U0001F4B0"))
    if not is_empty(invoice.get("montant_ttc")):
        infos.append(_ligne("Montant TTC",
                            format_amount(invoice["montant_ttc"], devise), "\U0001F4B0"))
    lignes.extend(_tableau(infos))
    lignes.append("")

    # ---- Lignes de facture ----
    detail = invoice.get("lignes") or []
    if detail:
        lignes.append(SEPARATEUR)
        lignes.append("")
        lignes.append("**ARTICLES FACTUR\u00c9S**")
        lignes.append("")
        lignes.append("| R\u00e9f\u00e9rence | D\u00e9signation | Qt\u00e9 | Prix unitaire |")
        lignes.append("|---|---|---:|---:|")
        for article in detail[:50]:
            reference = article.get("ITMREF") or "\u2014"
            designation = article.get("ITMDES") or "\u2014"
            quantite = format_quantity(article.get("QTY", ""))
            prix = article.get("NETPRI")
            prix_affiche = format_amount(prix, devise) if not is_empty(prix) else "\u2014"
            lignes.append("| {0} | {1} | {2} | {3} |".format(
                reference, designation, quantite, prix_affiche))
        if len(detail) > 50:
            lignes.append("")
            lignes.append("_... et {0} autre(s) ligne(s)._".format(len(detail) - 50))
        lignes.append("")

    # ---- Total ----
    total = invoice.get("montant_ttc") or invoice.get("montant_ht")
    if not is_empty(total):
        lignes.append(SEPARATEUR)
        lignes.append("")
        lignes.append("**TOTAL : {0}**".format(format_amount(total, devise)))

    return "\n".join(lignes).rstrip()


# =====================================================================
# CARTE CLIENT (resultats SQL)
# =====================================================================

# Les colonnes de erp_staging varient selon la synchro : on cherche par alias
# plutot que d'imposer un nom unique.
_ALIAS_CODE = ("bpcnum", "BPCNUM", "code", "client_code", "customer_code", "id")
_ALIAS_NOM = ("bpcnam", "BPCNAM", "name", "nom", "bprnam", "BPRNAM", "raison_sociale")
_ALIAS_STATUT = ("bpcsta", "BPCSTA", "statut", "status", "actif")


def _premier(row: Dict[str, Any], alias) -> Optional[Any]:
    for cle in alias:
        if cle in row and not is_empty(row[cle]):
            return row[cle]
    return None


def render_customer_card(row: Dict[str, Any]) -> str:
    """Fiche client issue de PostgreSQL (erp_staging)."""
    code = _premier(row, _ALIAS_CODE)
    nom = _premier(row, _ALIAS_NOM)
    statut = _premier(row, _ALIAS_STATUT)

    lignes = ["### \U0001F464 CLIENT", ""]
    if not is_empty(code):
        lignes.append("**{0}**".format(code))
    if not is_empty(nom):
        lignes.append(str(nom))
    lignes.append("")
    lignes.append(SEPARATEUR)
    lignes.append("")

    principales = []
    if not is_empty(code):
        principales.append(_ligne("Code client", str(code)))
    if not is_empty(nom):
        principales.append(_ligne("Nom", str(nom)))
    if not is_empty(statut):
        principales.append(_ligne("Statut", status_badge(statut)))

    lignes.extend(_tableau(principales))
    lignes.append("")

    # Champs restants, replies
    connus = set(_ALIAS_CODE) | set(_ALIAS_NOM) | set(_ALIAS_STATUT)
    secondaires = []
    for cle, valeur in row.items():
        if cle in connus or cle == "_raw" or is_hidden(cle):
            continue
        mise_en_forme = format_value(cle, valeur)
        if mise_en_forme is None:
            continue
        secondaires.append(_ligne(human_label(cle), mise_en_forme))

    if secondaires:
        lignes.append("<details><summary>Informations compl\u00e9mentaires</summary>")
        lignes.append("")
        lignes.extend(_tableau(secondaires))
        lignes.append("")
        lignes.append("</details>")

    return "\n".join(lignes).rstrip()


# =====================================================================
# LISTES
# =====================================================================

def render_object_list(entity: str, records: List[Dict[str, Any]]) -> str:
    """Liste d'enregistrements en tableau, avec noms de colonnes metier."""
    spec = get_spec(entity)
    config = CARD_CONFIG.get(entity, DEFAULT_CONFIG)
    libelle = spec.label_plural if spec else entity

    if not records:
        return "Aucun r\u00e9sultat pour les {0}.".format(libelle)

    lignes = [
        "### {0} {1} {2}".format(config["icon"], len(records), libelle.upper()),
        "",
    ]

    # Colonnes retenues selon ce que les donnees contiennent reellement
    montre_montant = any(not is_empty(r.get("_amount")) for r in records)
    montre_quantite = any(not is_empty(r.get("_quantity")) for r in records)
    montre_fin = any(not is_empty(r.get("_date_end")) for r in records)
    montre_delai = any(r.get("_days_left") is not None for r in records)

    entetes = ["R\u00e9f\u00e9rence", "D\u00e9signation"]
    if montre_montant:
        entetes.append("Montant")
    if montre_quantite:
        entetes.append("Quantit\u00e9")
    if montre_fin:
        entetes.append("Date de fin")
    if montre_delai:
        entetes.append("\u00c9ch\u00e9ance")

    lignes.append("| " + " | ".join(entetes) + " |")
    lignes.append("|" + "---|" * len(entetes))

    for record in records[:20]:
        devise = record.get("_currency") or ""
        cellules = [
            str(record.get("_id") or "\u2014"),
            str(record.get("_name") or "\u2014"),
        ]
        if montre_montant:
            valeur = record.get("_amount")
            cellules.append(format_amount(valeur, devise) if not is_empty(valeur) else "\u2014")
        if montre_quantite:
            valeur = record.get("_quantity")
            cellules.append(format_quantity(valeur) if not is_empty(valeur) else "\u2014")
        if montre_fin:
            cellules.append(format_date(record.get("_date_end")) or "\u2014")
        if montre_delai:
            cellules.append(_delai(record.get("_days_left")))
        lignes.append("| " + " | ".join(cellules) + " |")

    if len(records) > 20:
        lignes.append("")
        lignes.append("_... et {0} autre(s)._".format(len(records) - 20))

    return "\n".join(lignes)


def _delai(jours: Optional[int]) -> str:
    if jours is None:
        return "\u2014"
    if jours > 0:
        return "dans {0} j".format(jours)
    if jours == 0:
        return "aujourd'hui"
    return "expir\u00e9 ({0} j)".format(abs(jours))


def _montant_publie(valeur: Any) -> bool:
    """
    Un montant est-il REELLEMENT publie par Sage ?

    is_empty() ne traite pas "0" comme une valeur vide, et c'est correct :
    un contrat a 0 EUR existe vraiment dans SEED. Mais la transaction de
    liste de WSSIH ne publie NI INVNOT NI INVATI : le montant arrive donc
    absent, et un zero s'affichait alors comme "0,00" - une valeur inventee,
    indiscernable d'une facture reellement soldee.

    Regle : sur une LISTE de factures, un zero est traite comme non publie.
    Le montant reel reste affiche sur la fiche unitaire (lecture Sage
    complete), ou il est bien present.
    """
    if is_empty(valeur):
        return False
    try:
        return float(valeur) != 0.0
    except (TypeError, ValueError):
        return True


def render_invoice_list(invoices: List[Dict[str, Any]]) -> str:
    """Liste de factures en tableau."""
    if not invoices:
        return "Aucune facture trouv\u00e9e."

    # La colonne n'apparait que si AU MOINS une facture porte un montant
    # reellement publie. Sinon elle est supprimee et remplacee par une
    # note explicite : mieux vaut une colonne absente qu'une colonne fausse.
    montre_montant = any(
        _montant_publie(facture.get("montant_ttc")) for facture in invoices
    )

    entetes = "| Num\u00e9ro | Client | Date | Montant TTC |" if montre_montant \
        else "| Num\u00e9ro | Client | Date |"
    separateur = "|---|---|---|---:|" if montre_montant else "|---|---|---|"

    lignes = [
        "### \U0001F9FE {0} FACTURE(S)".format(len(invoices)),
        "",
        entetes,
        separateur,
    ]
    for facture in invoices[:20]:
        devise = facture.get("devise") or ""
        montant = facture.get("montant_ttc")
        cellules = [
            facture.get("numero") or "\u2014",
            facture.get("client") or facture.get("client_code") or "\u2014",
            format_date(facture.get("date")) or "\u2014",
        ]
        if montre_montant:
            cellules.append(
                format_amount(montant, devise)
                if _montant_publie(montant) else "\u2014"
            )
        lignes.append("| " + " | ".join(str(c) for c in cellules) + " |")

    if len(invoices) > 20:
        lignes.append("")
        lignes.append("_... et {0} autre(s) facture(s)._".format(len(invoices) - 20))

    if not montre_montant:
        lignes.append("")
        lignes.append(
            "_Le montant n'est pas publi\u00e9 par la transaction de liste "
            "Sage : demandez une facture pr\u00e9cise pour l'obtenir._"
        )

    return "\n".join(lignes)


# =====================================================================
# ERREURS ET RESULTATS VIDES
# =====================================================================

def render_not_found(entity: str, reference: str = "") -> str:
    """Message d'absence lisible, sans jargon technique."""
    spec = get_spec(entity)
    libelle = spec.label if spec else "enregistrement"
    config = CARD_CONFIG.get(entity, DEFAULT_CONFIG)

    lignes = ["### \U0001F50E {0} introuvable".format(libelle.capitalize()), ""]
    if reference:
        lignes.append(
            "{0} **{1}** n'a pas \u00e9t\u00e9 trouv\u00e9 dans Sage X3 "
            "(dossier SEED).".format(config["icon"], reference)
        )
        lignes.append("")
        lignes.append("V\u00e9rifiez la r\u00e9f\u00e9rence et r\u00e9essayez.")
    else:
        lignes.append("Aucun {0} ne correspond \u00e0 votre recherche "
                      "dans Sage X3.".format(libelle))
    return "\n".join(lignes)
