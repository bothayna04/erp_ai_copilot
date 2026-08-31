# -*- coding: utf-8 -*-
"""
DIAGNOSTIC WSSTOCK (objet ST3) — POURQUOI SAGE RENVOIE status=0
===============================================================

Contexte : WSSTOCK est le SEUL domaine encore ferme. Sage repond
status=0 avec messages=[] : erreur silencieuse, donc impossible de
deviner la cause depuis le code applicatif.

Ce script contourne la gestion d'erreur de SageX3SoapClient (qui leve une
RuntimeError des que status != 1) et appelle le service SOAP en direct,
pour afficher TOUT ce que Sage renvoie : status, statusCode, messages,
technicalInfos, resultXml.

Il essaie ensuite une matrice de variantes pour trouver laquelle passe :
    - getDescription (dit si la publication est complete et quelles cles
      la transaction de liste attend reellement) ;
    - query sans cle / avec ITMREF / avec STOFCY / avec les deux ;
    - read avec ITMREF ;
    - listSize reduit ;
    - langue FRA puis ENG.

AUCUNE donnee n'est inventee : tout ce qui est affiche vient de Sage.
Aucun fichier du projet n'est modifie par ce script.

Utilisation :
    python discover_stock.py
"""

import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# On veut voir nos propres traces, pas le bruit de zeep
logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(message)s")

from app.infrastructure.soap.sage_soap_client import SageX3SoapClient

POOL = os.getenv("SAGE_POOL", "PWS")
PUBLIC_NAME = "WSST"

# Articles reellement presents dans SEED (verifies via WSART)
ARTICLES = ["ASS001", "BMS104", "ALUMSHEET"]

# Codes site a sonder. Ce ne sont que des TENTATIVES : seuls ceux qui
# repondent seront retenus, rien n'est affirme a l'avance.
SITES = ["NA011", "NA012", "FR011", "FR012", "ES011", "ES012",
         "GB011", "DE011", "ZA011", "AE011", "PT011", "US011"]

SEPARATEUR = "-" * 70


def dump(result, limit=1500):
    """Affiche tout ce que l'objet reponse Sage contient."""
    status = getattr(result, "status", None)
    code = getattr(result, "statusCode", None)
    print("      status={0}  statusCode={1}".format(status, code))

    messages = getattr(result, "messages", None) or []
    if messages:
        for message in messages:
            print("      MESSAGE [{0}] {1}".format(
                getattr(message, "type", "?"),
                getattr(message, "message", str(message)),
            ))
    else:
        print("      messages=[] (erreur silencieuse)")

    infos = getattr(result, "technicalInfos", None)
    if infos is not None:
        for attribut in ("busy", "changeLanguage", "changeUserId", "errors",
                         "nbDataExchanged", "processingTime", "resultXmlSize",
                         "traceRequest", "userId"):
            valeur = getattr(infos, attribut, None)
            if valeur not in (None, "", 0, []):
                print("      technicalInfos.{0} = {1}".format(attribut, valeur))

    xml = getattr(result, "resultXml", None)
    if xml:
        texte = str(xml).replace("\n", " ")
        print("      resultXml ({0} car.) : {1}".format(
            len(str(xml)), texte[:limit]))
    else:
        print("      resultXml : VIDE")

    return status


def contexte(client, lang="FRA"):
    return {"codeLang": lang, "poolAlias": POOL, "poolId": "", "requestConfig": ""}


def tableau_de_cles(client, cles):
    """Construit l'ArrayOfCAdxParamKeyValue attendu par Sage."""
    try:
        Param = client.client.get_type("ns0:CAdxParamKeyValue")
        Array = client.client.get_type("ns0:ArrayOfCAdxParamKeyValue")
    except Exception:
        Param = client.client.get_type("CAdxParamKeyValue")
        Array = client.client.get_type("ArrayOfCAdxParamKeyValue")

    if cles:
        params = [Param(key=k, value=str(v)) for k, v in cles]
    else:
        params = [Param(key="", value="")]
    return Array(params)


def essai_query(client, libelle, cles, list_size=100, lang="FRA", public=PUBLIC_NAME):
    print("\n   > {0}".format(libelle))
    try:
        result = client.client.service.query(
            callContext=contexte(client, lang),
            publicName=public,
            objectKeys=tableau_de_cles(client, cles),
            listSize=list_size,
        )
    except Exception as error:
        print("      EXCEPTION {0}: {1}".format(type(error).__name__, error))
        return False
    return dump(result) == 1


def essai_read(client, libelle, cles, lang="FRA", public=PUBLIC_NAME):
    print("\n   > {0}".format(libelle))
    try:
        result = client.client.service.read(
            callContext=contexte(client, lang),
            publicName=public,
            objectKeys=tableau_de_cles(client, cles),
        )
    except Exception as error:
        print("      EXCEPTION {0}: {1}".format(type(error).__name__, error))
        return False
    return dump(result) == 1


def main():
    print("DIAGNOSTIC WSST / STO — dossier SEED, pool {0}".format(POOL))
    print(SEPARATEUR)

    client = SageX3SoapClient()
    gagnants = []

    # ---------------------------------------------------------------- 0
    print("\n[0] OPERATIONS DISPONIBLES DANS LE WSDL")
    try:
        for service, ports in client.discover().items():
            for port, operations in ports.items():
                print("   {0}.{1} : {2}".format(service, port, ", ".join(operations)))
    except Exception as error:
        print("   EXCEPTION : {0}".format(error))

    # ---------------------------------------------------------------- 1
    # La reponse la plus utile : Sage decrit lui-meme la publication.
    print("\n[1] getDescription(WSST) — la publication est-elle complete ?")
    for nom in ("getDescription", "getDataFromXml"):
        operation = getattr(client.client.service, nom, None)
        if operation is None:
            print("   {0} : absent du WSDL".format(nom))
            continue
        try:
            result = operation(callContext=contexte(client), publicName=PUBLIC_NAME)
            print("   {0} :".format(nom))
            dump(result, limit=4000)
        except Exception as error:
            print("   {0} EXCEPTION {1}: {2}".format(nom, type(error).__name__, error))

    # ---------------------------------------------------------------- 2
    print("\n" + SEPARATEUR)
    print("[2] TEMOIN : WSART repond-il en ce moment ? (verifie le badge)")
    if essai_query(client, "query WSART sans cle, listSize=5", [], list_size=5, public="WSART"):
        print("      => OUI. La session SOAP est saine : le probleme est propre a WSSTOCK.")
    else:
        print("      => NON. Probleme global (badge / pool) : lance check_sage_access.py")
        print("         et deconnecte-toi de l'interface web Sage X3 avant de continuer.")

    # ---------------------------------------------------------------- 3
    print("\n" + SEPARATEUR)
    print("[3] WSSTOCK — VARIANTES D'APPEL")

    if essai_query(client, "query sans cle, listSize=100 (appel actuel du Copilot)", []):
        gagnants.append("query sans cle")

    if essai_query(client, "query sans cle, listSize=1 (transaction saturee ?)", [], list_size=1):
        gagnants.append("query sans cle, listSize=1")

    if essai_query(client, "query sans cle en anglais (menu local manquant en FRA ?)",
                   [], list_size=10, lang="ENG"):
        gagnants.append("query sans cle, lang=ENG")

    for article in ARTICLES:
        if essai_query(client, "query ITMREF={0}".format(article),
                       [("ITMREF", article)], list_size=50):
            gagnants.append("query ITMREF={0}".format(article))
            break

    for site in SITES:
        if essai_query(client, "query STOFCY={0}".format(site),
                       [("STOFCY", site)], list_size=50):
            gagnants.append("query STOFCY={0}".format(site))
            break

    if essai_query(client, "query ITMREF=ASS001 + STOFCY=NA011",
                   [("ITMREF", "ASS001"), ("STOFCY", "NA011")], list_size=50):
        gagnants.append("query ITMREF+STOFCY")

    if essai_read(client, "read ITMREF=ASS001", [("ITMREF", "ASS001")]):
        gagnants.append("read ITMREF")

    # ---------------------------------------------------------------- 4
    print("\n" + SEPARATEUR)
    print("[4] AUTRES NOMS PUBLIES POSSIBLES POUR LE STOCK")
    print("    (une erreur 'web service inconnu' est une reponse utile :")
    print("     elle prouve que Sage repond et que le nom n'existe pas)")
    for nom in ("WSITF", "WSSTO", "WSSTO", "WSITMFACILIT"):
        essai_query(client, "query {0} sans cle".format(nom), [], list_size=5, public=nom)

    # ---------------------------------------------------------------- 5
    print("\n" + SEPARATEUR)
    print("CONCLUSION")
    print(SEPARATEUR)
    if gagnants:
        print("Appels qui FONCTIONNENT (status=1) :")
        for gagnant in gagnants:
            print("   - " + gagnant)
        print("\nEnvoie-moi cette liste + le resultXml correspondant :")
        print("j'activerai le stock en modifiant UNIQUEMENT catalog.py et")
        print("capabilities.py (available=True), sans toucher au moteur.")
    else:
        print("Aucune variante ne passe : le probleme est cote parametrage Sage X3,")
        print("pas cote Python. Regarde dans ce cas, dans Sage X3 :")
        print("   1. Developpement > Utilitaires > Web services > WSSTOCK :")
        print("      le service doit etre ACTIF et PUBLIE (voyant vert).")
        print("   2. La TRANSACTION de consultation associee doit etre saisie")
        print("      (champ 'Code transaction' vide = status 0 silencieux).")
        print("   3. Le pool {0} doit etre RECHARGE apres toute modification".format(POOL))
        print("      (Administration > Serveur > Pools de connexion > Recharger).")
        print("   4. L'objet ST3 doit exister dans Developpement > Dictionnaire")
        print("      donnees > Objets. Sinon, publie plutot l'objet ITF")
        print("      (table ITMFACILIT, article/site) sous le nom WSITF.")
    print("\nColle-moi la sortie complete de ce script.")


if __name__ == "__main__":
    main()
