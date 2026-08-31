# -*- coding: utf-8 -*-
"""
DESCRIPTEUR DE PUBLICATION SAGE X3
==================================

Outil generique et reutilisable : il repond a UNE question, pour n'importe
quel web service publie dans Sage X3 :

    "Cette publication expose-t-elle les champs dont le Copilot a besoin ?"

Pour chaque nom public passe en argument, le script affiche :
  [1] getDescription : les champs DECLARES par la publication, avec leur
      libelle francais, leur type et le groupe auquel ils appartiennent.
      C'est Sage qui parle : rien n'est devine.
  [2] query listSize=3 : les champs REELLEMENT renvoyes par la transaction
      de liste (ce sont eux, et eux seuls, qui sont exploitables).
  [3] un verdict : les champs cles recherches sont-ils presents ?

Aucune donnee n'est inventee. Aucun fichier du projet n'est modifie.

Utilisation :
    python describe_ws.py WSITF
    python describe_ws.py WSITF WSSTOCK WSST
    python describe_ws.py WSITF --cles ITMREF STOFCY

Si aucun nom n'est donne, le script decrit les 4 publications connues du
projet, ce qui sert de reference de comparaison.
"""

import logging
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(message)s")

from app.infrastructure.soap.sage_soap_client import SageX3SoapClient

POOL = os.getenv("SAGE_POOL", "PWS")
BARRE = "=" * 74
TIRETS = "-" * 74

# Champs qui interessent le Copilot pour le domaine stock. Ce ne sont que
# des champs RECHERCHES : le script dit s'ils sont la, il n'affirme rien.
CLES_PAR_DEFAUT = ["ITMREF", "STOFCY", "QTYSTU", "STU", "LOT", "STA"]

PUBLICATIONS_CONNUES = ["WSART", "WSCONT", "WSSIH", "WSST"]


def contexte(lang="FRA"):
    return {"codeLang": lang, "poolAlias": POOL, "poolId": "", "requestConfig": ""}


def tableau_de_cles(client, cles=None):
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


def xml_de(result):
    """Renvoie (status, resultXml) sans jamais lever d'exception."""
    status = getattr(result, "status", None)
    xml = getattr(result, "resultXml", None)
    return status, (str(xml) if xml else "")


# --------------------------------------------------------------------- [1]
def champs_declares(xml):
    """
    Extrait les champs declares du XML de getDescription.

    On lit les balises <GRP NAM="..." TYB="..."> et <FLD NAM="..." TYP="..."
    MOD="..." C_FRA="..."/>. On utilise une expression sur les attributs
    plutot qu'un parseur strict, car le XML renvoye par Sage est parfois
    tronque par le serveur sur les grosses publications.
    """
    resultat = []
    groupe_courant = ("?", "?")
    for balise in re.finditer(r"<(GRP|FLD)\s([^>]*?)/?>", xml):
        genre = balise.group(1)
        attributs = dict(re.findall(r'(\w+)="([^"]*)"', balise.group(2)))
        if genre == "GRP":
            groupe_courant = (attributs.get("NAM", "?"), attributs.get("TYB", "?"))
            continue
        resultat.append({
            "groupe": groupe_courant[0],
            "type_groupe": groupe_courant[1],
            "nom": attributs.get("NAM", "?"),
            "type": attributs.get("TYP", "?"),
            "mode": attributs.get("MOD", "?"),
            "libelle": attributs.get("C_FRA", ""),
        })
    return resultat


def entete_publication(xml):
    """Lit les attributs de l'entete ADXDOC : objet, dossier, ecran."""
    balise = re.search(r"<ADXDOC\s([^>]*?)>", xml)
    if not balise:
        return {}
    return dict(re.findall(r'(\w+)="([^"]*)"', balise.group(1)))


def afficher_declaration(client, public_name):
    print("\n[1] CHAMPS DECLARES PAR LA PUBLICATION (getDescription)")
    try:
        result = client.client.service.getDescription(
            callContext=contexte(), publicName=public_name
        )
    except Exception as error:
        print("    EXCEPTION {0}: {1}".format(type(error).__name__, error))
        return []

    status, xml = xml_de(result)
    if status != 1 or not xml:
        print("    status={0} : publication inconnue ou non publiee.".format(status))
        return []

    entete = entete_publication(xml)
    if entete:
        print("    objet Sage   : {0}".format(entete.get("OBJ", "?")))
        print("    ecran / NAM  : {0}".format(entete.get("NAM", "?")))
        print("    dossier      : {0}".format(entete.get("FOL", "?")))
        print("    solution     : {0}".format(entete.get("SOL", "?")))

    champs = champs_declares(xml)
    if not champs:
        print("    aucun champ declare lisible dans la reponse.")
        return []

    print("    {0} champ(s) declare(s) :".format(len(champs)))
    print("")
    print("    {0:<12} {1:<12} {2:<9} {3:<8} {4}".format(
        "CHAMP", "GROUPE", "TYPE", "MODE", "LIBELLE FRANCAIS"))
    print("    " + "-" * 66)
    for champ in champs:
        print("    {0:<12} {1:<12} {2:<9} {3:<8} {4}".format(
            champ["nom"][:12],
            "{0} ({1})".format(champ["groupe"], champ["type_groupe"][:3])[:12],
            champ["type"][:9],
            champ["mode"][:8],
            champ["libelle"],
        ))
    return champs


# --------------------------------------------------------------------- [2]
def champs_renvoyes(xml):
    """Extrait les noms de champs reellement presents dans un RESULT."""
    noms = []
    for nom in re.findall(r'<FLD[^>]*NAME="([^"]+)"', xml):
        if nom not in noms:
            noms.append(nom)
    return noms


def premiere_ligne(xml):
    """
    Renvoie les couples (champ, valeur) de la premiere ligne renvoyee.

    Une balise <FLD> vide s'ecrit <FLD NAME="X"/> et non <FLD NAME="X"></FLD> :
    il faut donc traiter les deux formes dans la MEME expression, sinon la
    valeur d'un champ absorbe les balises suivantes.
    """
    bloc = re.search(r"<LIN[^>]*>(.*?)</LIN>", xml, re.DOTALL)
    zone = bloc.group(1) if bloc else xml
    lignes = []
    for balise in re.finditer(r"<FLD([^>]*?)(/>|>(.*?)</FLD>)", zone, re.DOTALL):
        attributs = dict(re.findall(r'(\w+)="([^"]*)"', balise.group(1)))
        nom = attributs.get("NAME")
        if not nom:
            continue
        lignes.append((nom, (balise.group(3) or "").strip()))
    return lignes


def decoder_colonnes_generiques(declares, renvoyes):
    """
    Traduit les colonnes 'Cn' grace aux libelles declares.

    Une colonne sans nom reste declaree dans la publication avec son libelle
    francais : c'est le seul moyen fiable de savoir ce que C7 contient
    reellement, sans le deviner d'apres les valeurs.
    """
    libelles = {}
    for champ in declares:
        if champ["libelle"]:
            libelles.setdefault(champ["nom"], champ["libelle"])
    return [
        (nom, libelles.get(nom, "libelle non declare"))
        for nom in renvoyes
        if re.match(r"^C\d+$", nom)
    ]


def afficher_liste(client, public_name, declares=None):
    print("\n[2] CHAMPS REELLEMENT RENVOYES PAR LA TRANSACTION DE LISTE (query)")
    try:
        result = client.client.service.query(
            callContext=contexte(),
            publicName=public_name,
            objectKeys=tableau_de_cles(client, None),
            listSize=3,
        )
    except Exception as error:
        print("    EXCEPTION {0}: {1}".format(type(error).__name__, error))
        return []

    status, xml = xml_de(result)
    if status != 1 or not xml:
        print("    status={0} : la transaction de liste ne repond pas.".format(status))
        return []

    noms = champs_renvoyes(xml)
    print("    {0} champ(s) : {1}".format(len(noms), ", ".join(noms)))

    generiques = [nom for nom in noms if re.match(r"^C\d+$", nom)]
    if generiques:
        print("")
        print("    ATTENTION : {0} colonne(s) sans nom ({1}).".format(
            len(generiques), ", ".join(generiques)))
        print("    Une colonne 'Cn' est une colonne de grille non nommee :")
        print("    elle est inexploitable pour filtrer ou identifier une ligne.")
        traduction = decoder_colonnes_generiques(declares or [], noms)
        if traduction:
            print("")
            print("    SIGNIFICATION REELLE DE CES COLONNES (libelle declare) :")
            for nom, libelle in traduction:
                print("      {0:<6} = {1}".format(nom, libelle))

    print("\n    PREMIERE LIGNE RENVOYEE :")
    for nom, valeur in premiere_ligne(xml):
        print("      {0:<14} = {1}".format(nom, valeur))
    return noms


# --------------------------------------------------------------------- [3]
def verdict(public_name, declares, renvoyes, cles):
    print("\n[3] VERDICT POUR LES CHAMPS RECHERCHES")
    noms_declares = set(champ["nom"] for champ in declares)
    noms_renvoyes = set(renvoyes)

    exploitables = []
    for cle in cles:
        dans_liste = cle in noms_renvoyes
        dans_declaration = cle in noms_declares
        if dans_liste:
            etat = "EXPLOITABLE   (present dans la liste)"
            exploitables.append(cle)
        elif dans_declaration:
            etat = "DECLARE SEUL  (absent de la transaction de liste)"
        else:
            etat = "ABSENT        (ni declare, ni renvoye)"
        print("    {0:<10} {1}".format(cle, etat))

    print("")
    if len(exploitables) == len(cles):
        print("    => {0} expose tous les champs recherches.".format(public_name))
        print("       Le domaine peut etre declare dans catalog.py.")
    elif exploitables:
        print("    => {0} expose une PARTIE des champs : {1}.".format(
            public_name, ", ".join(exploitables)))
        print("       Utilisable en mode degrade seulement.")
    else:
        print("    => {0} n'expose AUCUN des champs recherches.".format(public_name))
        print("       Cette publication ne convient pas au besoin.")


def decrire(client, public_name, cles):
    print("\n" + BARRE)
    print("PUBLICATION : {0}    (dossier via pool {1})".format(public_name, POOL))
    print(BARRE)
    declares = afficher_declaration(client, public_name)
    renvoyes = afficher_liste(client, public_name, declares)
    verdict(public_name, declares, renvoyes, cles)


def main():
    arguments = sys.argv[1:]
    cles = list(CLES_PAR_DEFAUT)
    noms = []

    if "--cles" in arguments:
        coupure = arguments.index("--cles")
        noms = arguments[:coupure]
        cles = [cle.upper() for cle in arguments[coupure + 1:]] or cles
    else:
        noms = arguments

    if not noms:
        noms = PUBLICATIONS_CONNUES
        print("Aucun nom fourni : description des publications connues du projet.")

    print("DESCRIPTEUR DE PUBLICATION SAGE X3")
    print("Champs recherches : {0}".format(", ".join(cles)))

    client = SageX3SoapClient()
    for nom in noms:
        try:
            decrire(client, nom.upper(), cles)
        except Exception as error:
            print("\n{0} : EXCEPTION {1}: {2}".format(
                nom, type(error).__name__, error))

    print("\n" + TIRETS)
    print("Colle-moi la section [2] et le [3] VERDICT de la publication")
    print("qui t'interesse : si les champs sont exploitables, l'activation")
    print("se limite a catalog.py et capabilities.py.")


if __name__ == "__main__":
    main()
