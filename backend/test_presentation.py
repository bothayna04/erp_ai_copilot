# -*- coding: utf-8 -*-
"""
tests/test_presentation.py — Valide les cartes metier sur les donnees reelles
renvoyees par Sage X3 (dossier SEED).

Aucune connexion Sage n'est necessaire : les enregistrements sont ceux
observes dans les logs de production.

    python tests\\test_presentation.py
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.version_info[0] >= 3:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.presentation.cards import (
    render_customer_card,
    render_invoice_card,
    render_not_found,
    render_object_card,
    render_object_list,
)
from app.presentation.labels import format_amount, format_date, human_label

echecs = []


def verifier(condition, libelle):
    if condition:
        print("OK   " + libelle)
    else:
        print("KO   " + libelle)
        echecs.append(libelle)


def bloc(titre):
    print("")
    print("=" * 68)
    print(titre)
    print("=" * 68)


# =====================================================================
bloc("1. FORMATAGE DE BASE")
# =====================================================================

verifier(format_date("20210128") == "28/01/2021", "date lecture 20210128 -> 28/01/2021")
verifier(format_date("04/01/2022") == "04/01/2022", "date query 04/01/2022 inchangee")
verifier(format_date("") is None, "date vide -> masquee")
verifier(format_date("0000-00-00") is None, "date zero -> masquee")

montant = format_amount(10000, "AED")
verifier("10" in montant and ",00" in montant and "AED" in montant,
         "montant 10000 -> '" + montant + "'")
verifier(format_amount(0.0, "EUR").startswith("0,00"), "montant 0.0 -> 0,00 EUR")

verifier(human_label("CONENDDAT") == "Date de fin", "CONENDDAT -> Date de fin")
verifier(human_label("ITMREF") == "R\u00e9f\u00e9rence", "ITMREF -> Reference")
verifier(human_label("BPCNUM") == "Code client", "BPCNUM -> Code client")


# =====================================================================
bloc("2. CONTRACT CARD — CONPT0310002 (donnees reelles du READ)")
# =====================================================================

contrat = {
    "_entity": "contract",
    "_id": "CONPT0310002",
    "_name": "Contrato de manuten\u00e7\u00e3o",
    "_amount": 0.0,
    "_currency": "EUR",
    "_date": "20210105",
    "_date_end": "20220104",
    "CONNUM": "CONPT0310002",
    "CONNAM": "Contrato de manuten\u00e7\u00e3o",
    "CONBPC": "PT006",
    "CONCAT": 3,
    "CONSTRDAT": "20210105",
    "CONENDDAT": "20220104",
    "CONAMT": 0.0,
    "CUR": "EUR",
    "NEXINVDAT": "20210105",
    "SALREP": "",
    "WW_MODUSER": "ADMIN",
    "WW_MODSTAMP": "20201221062406",
}

carte = render_object_card(contrat)
print(carte)
print("")

verifier("CONTRAT DE SERVICE" in carte, "titre metier present")
verifier("CONPT0310002" in carte, "reference affichee")
verifier("Date de fin" in carte, "libelle humain 'Date de fin'")
verifier("CONENDDAT" not in carte, "nom technique CONENDDAT absent")
verifier("CONBPC" not in carte, "nom technique CONBPC absent")
verifier("04/01/2022" in carte, "date convertie en 04/01/2022")
verifier("20220104" not in carte, "format brut 20220104 absent")
verifier("0,00 EUR" in carte, "montant formate 0,00 EUR")
verifier("Expir" in carte, "statut calcule : contrat expire")
verifier("calcul" in carte, "statut explicitement annonce comme calcule")
verifier("WW_MODUSER" not in carte, "champ technique WW_MODUSER masque")
verifier("SALREP" not in carte, "champ vide SALREP masque")
verifier("None" not in carte, "aucun 'None' affiche")


# =====================================================================
bloc("3. PRODUCT CARD — ASS001")
# =====================================================================

article = {
    "_entity": "product",
    "_id": "ASS001",
    "_name": "Serveur informatique",
    "ITMREF": "ASS001",
    "TCLCOD": "ASSET",
    "ITMSTA": "Actif",
    "EANCOD": "3782940199614",
    "SEAKEY": "",
}

carte = render_object_card(article)
print(carte)
print("")

verifier("ARTICLE" in carte, "titre ARTICLE")
verifier("Code-barres" in carte, "EANCOD -> Code-barres")
verifier("EANCOD" not in carte, "nom technique EANCOD absent")
verifier("Cat\u00e9gorie" in carte, "TCLCOD -> Categorie")
verifier("\U0001F7E2" in carte, "badge vert sur le statut Actif")
verifier("STOCK" in carte, "section STOCK prevue")
verifier("non disponible" in carte.lower(), "stock annonce comme non disponible")


# =====================================================================
bloc("4. INVOICE CARD — SIN1901AE01100002")
# =====================================================================

facture = {
    "numero": "SIN1901AE01100002",
    "client": "Al Zahra Computers",
    "client_code": "AE002",
    "date": "20210128",
    "montant_ht": 10000.0,
    "montant_ttc": 10000.0,
    "devise": "AED",
    "site": "AE011",
    "lignes": [
        {"ITMREF": "BMS104", "ITMDES": "Iphone 10", "QTY": 5.0, "NETPRI": 2000.0},
    ],
}

carte = render_invoice_card(facture)
print(carte)
print("")

verifier("FACTURE CLIENT" in carte, "titre FACTURE CLIENT")
verifier("Al Zahra Computers" in carte, "nom du client affiche")
verifier("28/01/2021" in carte, "date 20210128 -> 28/01/2021")
verifier("20210128" not in carte, "format brut de date absent")
verifier("ARTICLES FACTUR" in carte, "section des lignes")
verifier("Iphone 10" in carte, "designation de la ligne")
verifier("| 5 |" in carte, "quantite 5.0 affichee '5' et non '5.0'")
verifier("TOTAL" in carte, "total present")
verifier(",00 AED" in carte, "montants formates avec devise")


# =====================================================================
bloc("5. CUSTOMER CARD — ES007")
# =====================================================================

client = {"bpcnum": "ES007", "name": "Server Sistemas", "bpcsta": "Actif"}
carte = render_customer_card(client)
print(carte)
print("")

verifier("CLIENT" in carte, "titre CLIENT")
verifier("ES007" in carte, "code client affiche")
verifier("Server Sistemas" in carte, "nom du client affiche")
verifier("Code client" in carte, "libelle humain 'Code client'")
verifier("bpcnum" not in carte, "colonne technique bpcnum absente")
verifier("\U0001F7E2" in carte, "badge vert sur le statut")

# Colonnes inconnues : le nom ne doit pas etre invente
client_minimal = {"name": "Server Sistemas"}
carte_min = render_customer_card(client_minimal)
verifier("Server Sistemas" in carte_min, "client sans code : nom quand meme affiche")
verifier("None" not in carte_min, "client sans code : aucun 'None'")


# =====================================================================
bloc("6. LISTE DE CONTRATS (avec echeances du patch8)")
# =====================================================================

contrats = [
    {"_entity": "contract", "_id": "CONFR0110002", "_name": "Contract cofely garantie",
     "_amount": 0.0, "_currency": "EUR", "_date_end": "25/11/2026", "_days_left": 106},
    {"_entity": "contract", "_id": "CONDE0110004", "_name": "Wartungsvertrag",
     "_amount": 1200.0, "_currency": "EUR", "_date_end": "18/02/2024", "_days_left": -905},
]

tableau = render_object_list("contract", contrats)
print(tableau)
print("")

verifier("Date de fin" in tableau, "colonne Date de fin")
verifier("dans 106 j" in tableau, "echeance future lisible")
verifier("expir" in tableau.lower(), "contrat expire signale")
verifier("1\u202f200,00 EUR" in tableau or "1 200,00 EUR" in tableau,
         "montant 1200 formate avec separateur de milliers")


# =====================================================================
bloc("7. DONNEES MANQUANTES ET ERREURS")
# =====================================================================

vide = {
    "_entity": "contract",
    "_id": "CONXX0000001",
    "_name": None,
    "CONBPC": "",
    "CONENDDAT": "0000-00-00",
    "CONAMT": None,
    "IMG": {},
}
carte = render_object_card(vide)
verifier("None" not in carte, "aucun 'None' dans la carte")
verifier("null" not in carte, "aucun 'null' dans la carte")
verifier("{}" not in carte, "aucun '{}' dans la carte")
verifier("0000-00-00" not in carte, "date invalide masquee")
verifier("CONXX0000001" in carte, "la reference reste affichee")

introuvable = render_not_found("invoice", "SIN9999999999999")
print(introuvable)
print("")
verifier("introuvable" in introuvable.lower(), "message d'absence lisible")
verifier("SIN9999999999999" in introuvable, "reference rappelee")
verifier("SOAP" not in introuvable, "aucun jargon technique")
verifier("0 result" not in introuvable, "pas de '0 result(s)'")


# =====================================================================
bloc("BILAN")
# =====================================================================

if echecs:
    print("%d TEST(S) EN ECHEC :" % len(echecs))
    for e in echecs:
        print("   - " + e)
    sys.exit(1)

print("TOUS LES TESTS DE PRESENTATION PASSENT.")
