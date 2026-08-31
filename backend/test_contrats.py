# -*- coding: utf-8 -*-
"""
test_contrats.py — Valide le domaine CONTRATS sans passer par le LLM.

Pourquoi ce script
------------------
Poser la question "Affiche les contrats" dans le Copilot coute ~170 secondes,
dont ~160 d'inference Ollama. Pour verifier que WSCONT fonctionne, l'etage LLM
n'apporte rien : il faut tester la couche SOAP directement.

Ce script court-circuite understanding / decision / response_generator et
appelle GenericSoapService comme le ferait l'executor. Duree : ~10 secondes.

Les 3 operations testees sont exactement celles que le Copilot declenche :

    "Affiche les contrats de service"   -> list_all(CONTRACT)
    "Les contrats du client PT006"      -> search(CONTRACT, client_code=PT006)
    "Montre le contrat CONPT0310002"    -> get_one(CONTRACT, CONPT0310002)

Si les 3 passent ici, elles passeront dans le Copilot.

Utilisation
-----------
    python test_contrats.py
"""

import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%H:%M:%S",
)

from app.domain.enums import EntityType
from app.domain.catalog import get_spec
from app.infrastructure.soap.generic_service import GenericSoapService
from app.infrastructure.soap.sage_soap_client import SageX3SoapClient

CLIENT_TEST = os.getenv("CONTRAT_CLIENT_TEST", "PT006")
CONTRAT_TEST = os.getenv("CONTRAT_NUM_TEST", "CONPT0310002")

resultats = []


def titre(texte):
    print("\n" + "=" * 70)
    print(texte)
    print("=" * 70)


def afficher(record, prefixe="   "):
    """Affiche un contrat projete par _project()."""
    print("{0}{1} | {2} | client {3} | {4} {5} | du {6} au {7}".format(
        prefixe,
        record.get("_id") or "?",
        record.get("_name") or "(sans libelle)",
        record.get("_raw", {}).get("CONBPC") or "?",
        record.get("_amount") if record.get("_amount") is not None else "?",
        record.get("_currency") or "",
        record.get("_date") or "?",
        record.get("_date_end") or "?",
    ))


def executer(nom, fonction):
    """Lance un test, mesure sa duree, capture les erreurs."""
    debut = time.time()
    try:
        succes, detail = fonction()
    except Exception as error:
        succes, detail = False, "{0} : {1}".format(type(error).__name__, error)
    duree = (time.time() - debut) * 1000

    resultats.append((nom, succes, detail, duree))
    print("\n   --> {0} ({1:.0f} ms) : {2}".format(
        "OK" if succes else "ECHEC", duree, detail
    ))


def main():
    titre("CONFIGURATION DU DOMAINE CONTRATS (catalog.py)")

    spec = get_spec(EntityType.CONTRACT)
    if spec is None:
        print("ECHEC : EntityType.CONTRACT absent du catalogue.")
        return 2

    print("Web service    : {0}".format(spec.public_name))
    print("Objet Sage     : {0}".format(spec.sage_object))
    print("Cle de lecture : {0}".format(spec.read_key))
    print("Cles de filtre : {0}".format(spec.search_keys))
    print("Champs affiches: {0}".format(", ".join(spec.display_fields)))

    titre("CONNEXION SOAP")
    client = SageX3SoapClient(
        base_url=os.getenv("SAGE_X3_URL", "http://192.168.254.131:8124"),
        username=os.getenv("SAGE_USER", "admin"),
        password=os.getenv("SAGE_PASSWORD", "admin"),
        timeout=int(os.getenv("SAGE_TIMEOUT", "60")),
    )
    service = GenericSoapService(client, pool=os.getenv("SAGE_POOL", "PWS"))
    print("WSDL charge, service pret.")

    # ------------------------------------------------------------------
    titre("TEST 1/3 : \"Affiche les contrats de service\"  ->  list_all")

    def test_liste():
        records = service.list_all(EntityType.CONTRACT)
        if not records:
            return False, "Sage n'a renvoye aucun contrat."
        print("\n{0} contrat(s) recupere(s). Les 5 premiers :\n".format(len(records)))
        for record in records[:5]:
            afficher(record)
        manquants = [
            champ for champ in ("_id", "_name", "_amount")
            if records[0].get(champ) in (None, "")
        ]
        if manquants:
            return True, "{0} contrats, mais champs vides : {1}".format(
                len(records), ", ".join(manquants)
            )
        return True, "{0} contrats, projection complete".format(len(records))

    executer("list_all", test_liste)

    # ------------------------------------------------------------------
    titre("TEST 2/3 : \"Les contrats du client {0}\"  ->  search".format(CLIENT_TEST))
    print("Attendu dans les logs : keys=[{'key': 'CONBPC', 'value': '%s'}]" % CLIENT_TEST)

    def test_recherche():
        records = service.search(
            EntityType.CONTRACT, {"client_code": CLIENT_TEST}
        )
        if not records:
            return False, "Aucun contrat pour {0} (ni cote Sage, ni en filtrage local).".format(
                CLIENT_TEST
            )
        print("\n{0} contrat(s) pour {1} :\n".format(len(records), CLIENT_TEST))
        for record in records[:5]:
            afficher(record)

        # Verifie que le filtre a reellement filtre
        etrangers = [
            r for r in records
            if str(r.get("_raw", {}).get("CONBPC", "")).upper() != CLIENT_TEST.upper()
        ]
        if etrangers:
            return False, (
                "{0} contrat(s) ne concernent PAS {1} : le filtre CONBPC "
                "est ignore par Sage ET par le repli local.".format(
                    len(etrangers), CLIENT_TEST
                )
            )
        return True, "{0} contrat(s), tous rattaches a {1}".format(
            len(records), CLIENT_TEST
        )

    executer("search client_code", test_recherche)

    # ------------------------------------------------------------------
    titre("TEST 3/3 : \"Montre le contrat {0}\"  ->  get_one".format(CONTRAT_TEST))

    def test_lecture():
        record = service.get_one(EntityType.CONTRACT, CONTRAT_TEST)
        if not record:
            return False, "Contrat {0} introuvable.".format(CONTRAT_TEST)

        print("\nFiche reconstituee :\n")
        afficher(record, prefixe="   ")
        print("\nChamps bruts renvoyes par Sage :\n")
        for cle, valeur in sorted((record.get("_raw") or {}).items()):
            print("   {0:<14} = {1!r}".format(cle, valeur))

        if str(record.get("_id", "")).upper() != CONTRAT_TEST.upper():
            return False, (
                "Sage a renvoye {0} au lieu de {1} : le READ ramene la mauvaise "
                "fiche (probleme de cle CONNUM).".format(record.get("_id"), CONTRAT_TEST)
            )
        return True, "Fiche {0} correctement lue".format(CONTRAT_TEST)

    executer("get_one", test_lecture)

    # ------------------------------------------------------------------
    titre("BILAN")

    for nom, succes, detail, duree in resultats:
        print("{0:<8} {1:<20} {2:>7.0f} ms   {3}".format(
            "OK" if succes else "ECHEC", nom, duree, detail
        ))

    echecs = [r for r in resultats if not r[1]]
    print("")
    if not echecs:
        print("LES 3 OPERATIONS CONTRATS FONCTIONNENT.")
        print("Tu peux poser les questions dans le Copilot en confiance :")
        print("   - Affiche les contrats de service")
        print("   - Les contrats du client {0}".format(CLIENT_TEST))
        print("   - Montre le contrat {0}".format(CONTRAT_TEST))
        print("")
        print("Cela porte le Copilot a 4 domaines : clients, articles,")
        print("factures, contrats.")
        return 0

    print("{0} operation(s) en echec. Envoie-moi cette sortie complete :".format(
        len(echecs)))
    print("les logs GenericSoap ci-dessus me diront si le probleme vient de la")
    print("publication du web service ou de la projection des champs.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
