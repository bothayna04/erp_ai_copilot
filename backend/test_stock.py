# -*- coding: utf-8 -*-
"""
TEST DU DOMAINE STOCK — WSST / objet STO, SANS OLLAMA
=====================================================

Trois phases, de la plus basse a la plus haute :

  PHASE A — SOAP brut : WSST repond-il, et QUELS champs renvoie-t-il
            reellement ? (c'est cette phase qui remplace toute supposition
            sur les noms de colonnes)
  PHASE B — recherche filtree par article puis par site, avec verification
            que le filtre est bien applique (par Sage ou en repli local).
  PHASE C — moteur composé complet : question en francais -> QuerySpec ->
            Planner -> Executor -> reponse presentee.

Aucune donnee n'est fabriquee : tout provient du dossier SEED.
Ollama n'est pas appele (build_spec avec intent=None).

Utilisation :
    python test_stock.py
"""

import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

from app.domain import capabilities, semantic
from app.domain.catalog import get_spec
from app.tools import soap_tool
from app.pipeline.plan_executor import PlanExecutor
from app.pipeline.planner import build_plan
from app.pipeline.spec_builder import build_spec
from app.pipeline.validator import validate_plan
from app.presentation.plan_render import render_plan_result

BARRE = "=" * 74
SESSION = "test-stock"

# Article present dans SEED (verifie via WSART). Sert de filtre de test.
ARTICLE_TEST = os.getenv("STOCK_TEST_ITEM", "ASS001")

resultats = []


def titre(texte):
    print("\n" + BARRE)
    print(texte)
    print(BARRE)


def verdict(libelle, ok, detail=""):
    resultats.append((libelle, ok))
    print("  {0} {1}".format("OK   " if ok else "ECHEC", libelle))
    if detail:
        print("        " + str(detail)[:400])


# ======================================================================
# PHASE A — SOAP BRUT : QUE RENVOIE VRAIMENT WSST ?
# ======================================================================
titre("PHASE A — WSST / STO : APPEL SOAP BRUT")

spec_stock = get_spec("stock")
print("  Catalogue : public_name={0}  objet={1}  requires_filter={2}".format(
    spec_stock.public_name, spec_stock.sage_object, spec_stock.requires_filter))
print("  Capacite  : available={0}  operations={1}".format(
    capabilities.is_available("stock"),
    ", ".join(sorted(capabilities.get_capability("stock").operations))))

lignes = []
try:
    debut = time.time()
    lignes = soap_tool.list_objects("stock", limit=10)
    duree = (time.time() - debut) * 1000
    verdict("WSST repond (liste)", True,
            "{0} ligne(s) en {1:.0f} ms".format(len(lignes), duree))
except Exception as error:
    verdict("WSST repond (liste)", False,
            "{0}: {1}".format(type(error).__name__, error))
    print("\n  --> Si le message contient 'Statut 0', la publication WSST n'est")
    print("      pas complete : verifie la transaction de consultation, puis")
    print("      RECHARGE le pool PWS (Administration > Serveur > Pools).")

champs_reels = []
if lignes:
    brut = lignes[0].get("_raw") or {}
    champs_reels = sorted(brut.keys())

    print("\n  CHAMPS REELLEMENT RENVOYES PAR WSST ({0}) :".format(len(champs_reels)))
    print("     " + ", ".join(champs_reels))

    print("\n  PREMIERE LIGNE BRUTE :")
    for cle in champs_reels:
        print("     {0:12s} = {1}".format(cle, brut.get(cle)))

    print("\n  APRES PROJECTION COPILOT :")
    for cle in ("_entity", "_id", "_quantity", "ITMREF", "STOFCY", "QTYSTU"):
        if cle in lignes[0]:
            print("     {0:12s} = {1}".format(cle, lignes[0][cle]))

    # --- Controle des declarations : c'est ici qu'on detecte une erreur
    #     de nom de champ, au lieu de la decouvrir dans Streamlit.
    verdict("identity_field '{0}' present dans la reponse".format(
        spec_stock.identity_field),
        spec_stock.identity_field in brut,
        "sinon : corrige identity_field dans catalog.py")

    verdict("quantity_field '{0}' present dans la reponse".format(
        spec_stock.quantity_field),
        spec_stock.quantity_field in brut,
        "sinon : corrige quantity_field dans catalog.py ET sage_field de"
        " 'quantity' dans semantic.py")

    declares = set(spec_stock.display_fields)
    manquants = sorted(set(champs_reels) - declares)
    if manquants:
        print("\n  INFO — champs renvoyes par Sage mais NON declares dans")
        print("  display_fields (ils sont donc ignores a l'affichage) :")
        print("     " + ", ".join(manquants))
        print("  Ajoute ceux qui t'interessent dans catalog.py.")

    for champ in ("site", "quantity"):
        field_def = semantic.get_entity("stock").field(champ)
        verdict("semantic stock.{0} -> {1} coherent".format(
            champ, field_def.sage_field),
            field_def.sage_field in brut or not champs_reels,
            "champ Sage attendu : " + field_def.sage_field)


# ======================================================================
# PHASE B — RECHERCHE FILTREE
# ======================================================================
titre("PHASE B — RECHERCHE FILTREE (article, puis site)")

site_test = None
if lignes:
    site_test = lignes[0].get("STOFCY") or (lignes[0].get("_raw") or {}).get("STOFCY")

try:
    par_article = soap_tool.search_objects(
        "stock", {"item_code": ARTICLE_TEST}, limit=50)
    codes = set(str(r.get("ITMREF", "")).upper() for r in par_article)
    verdict("recherche stock par article {0}".format(ARTICLE_TEST),
            bool(par_article),
            "{0} ligne(s), sites : {1}".format(
                len(par_article),
                ", ".join(str(r.get("STOFCY", "?")) for r in par_article[:8])))
    if par_article:
        verdict("le filtre article est REELLEMENT applique",
                codes == {ARTICLE_TEST.upper()},
                "codes obtenus : " + ", ".join(sorted(codes)))
        total = 0.0
        for ligne in par_article:
            try:
                total += float(ligne.get("QTYSTU") or 0)
            except (TypeError, ValueError):
                pass
        print("        quantite totale {0} = {1}".format(ARTICLE_TEST, total))
except Exception as error:
    verdict("recherche stock par article {0}".format(ARTICLE_TEST), False,
            "{0}: {1}".format(type(error).__name__, error))

if site_test:
    try:
        par_site = soap_tool.search_objects("stock", {"site": site_test}, limit=50)
        sites = set(str(r.get("STOFCY", "")).upper() for r in par_site)
        verdict("recherche stock par site {0}".format(site_test),
                bool(par_site), "{0} ligne(s)".format(len(par_site)))
        if par_site:
            verdict("le filtre site est REELLEMENT applique",
                    sites == {str(site_test).upper()},
                    "sites obtenus : " + ", ".join(sorted(sites)))
    except Exception as error:
        verdict("recherche stock par site {0}".format(site_test), False,
                "{0}: {1}".format(type(error).__name__, error))
else:
    print("  (phase site ignoree : aucun code site remonte par la phase A)")


# ======================================================================
# PHASE C — MOTEUR COMPOSE COMPLET
# ======================================================================
titre("PHASE C — QUESTIONS EN FRANCAIS VIA LE MOTEUR COMPOSE")

QUESTIONS = [
    "Quel est le stock de l'article {0} ?".format(ARTICLE_TEST),
    "Combien de lignes de stock pour {0} ?".format(ARTICLE_TEST),
    "Somme des quantites en stock de l'article {0}".format(ARTICLE_TEST),
    "montre moi le stok de {0}".format(ARTICLE_TEST.lower()),
]
if site_test:
    QUESTIONS.append("Quel est le stock du site {0} ?".format(site_test))


def une_question(numero, message):
    print("\n" + "-" * 74)
    print("[C{0}] {1}".format(numero, message))
    print("-" * 74)

    debut = time.time()
    try:
        spec = build_spec(message, intent=None, session_id=SESSION)
    except Exception as error:
        verdict(message, False, "build_spec : {0}: {1}".format(
            type(error).__name__, error))
        return

    print("  SPEC   : " + spec.describe())

    try:
        plan = build_plan(spec)
    except Exception as error:
        verdict(message, False, "planner : {0}: {1}".format(
            type(error).__name__, error))
        return

    print("  PLAN   :")
    for step in plan.steps:
        pousse = ", ".join(c.describe() for c in step.pushdown) or "-"
        residuel = ", ".join(c.describe() for c in step.residual) or "-"
        print("     s{0} {1:6s} {2:16s} {3:12s} pushdown[{4}] residual[{5}]".format(
            step.id, step.kind, step.operation, step.entity, pousse, residuel))
    for item in plan.unsupported:
        print("     NON SUPPORTE : {0} -> {1}".format(
            item.condition.describe(), item.reason))

    if plan.blocked_reason:
        verdict(message, False, "BLOQUE : " + plan.blocked_reason)
        return

    validation = validate_plan(plan)
    if not validation.ok:
        verdict(message, False, "VALIDATEUR : " + " ; ".join(validation.errors))
        return

    try:
        execution = PlanExecutor().execute(plan)
    except Exception as error:
        verdict(message, False, "execution : {0}: {1}".format(
            type(error).__name__, error))
        return

    print("  SOURCE : {0}   {1} enregistrement(s)   {2:.0f} ms".format(
        execution.source, execution.count(), (time.time() - debut) * 1000))
    for note in execution.notes:
        print("  NOTE   : " + note)

    texte = render_plan_result(execution, plan, spec, validation.warnings)
    print("  REPONSE :")
    for ligne_texte in (texte or "").splitlines():
        print("     " + ligne_texte)

    interdits = [mot for mot in ("None", "null", "{}") if mot in (texte or "")]
    verdict(message, execution.count() > 0 and not interdits,
            "valeurs interdites affichees : " + ", ".join(interdits)
            if interdits else "")


for index, question in enumerate(QUESTIONS, start=1):
    une_question(index, question)


# ======================================================================
# RESUME
# ======================================================================
titre("RESUME")

succes = sum(1 for _, ok in resultats if ok)
for libelle, ok in resultats:
    print("  {0} {1}".format("OK   " if ok else "ECHEC", libelle[:64]))

print("\n  {0}/{1} controles passent.".format(succes, len(resultats)))

if succes == len(resultats):
    print("\n  === LE DOMAINE STOCK EST OPERATIONNEL ===")
    print("  Tu peux le demontrer dans Streamlit.")
else:
    print("\n  Colle-moi cette sortie complete (surtout la liste des CHAMPS")
    print("  REELLEMENT RENVOYES de la phase A) : la correction se limitera")
    print("  a catalog.py et/ou semantic.py, pas au moteur.")
