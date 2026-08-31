# -*- coding: utf-8 -*-
"""
TEST REEL DU MOTEUR COMPOSE — SAGE X3 + POSTGRESQL, SANS OLLAMA
===============================================================

Pourquoi ce script :
    Dans Streamlit, chaque question coute ~100 s dont ~95 s d'inference
    llama3:8b. Impossible de deboguer 17 questions comme cela.
    Ici, on appelle build_spec(intent=None) : le moteur travaille alors
    uniquement avec l'extracteur deterministe, le planner et TES vrais
    services (soap_tool -> Sage X3, db_service -> PostgreSQL).

    -> On valide donc Sage + le planner en quelques secondes par question.
    -> Ollama sera valide ensuite, dans Streamlit, en une seule passe.

Utilisation :
    python test_reel_planner.py            (les 17 questions)
    python test_reel_planner.py 7          (uniquement la question n7)
    python test_reel_planner.py 12 13 14   (une selection)

Aucune donnee n'est fabriquee : tout provient du dossier SEED.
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

from app.domain import semantic
from app.pipeline.conversation import MEMORY
from app.pipeline.plan_executor import PlanExecutor
from app.pipeline.planner import build_plan
from app.pipeline.spec_builder import build_spec
from app.pipeline.validator import validate_plan
from app.presentation.plan_render import render_plan_result

SESSION = "test-reel"

# Les questions obligatoires. L'ordre compte pour le groupe "contexte" :
# les trois dernieres s'appuient sur la memoire de conversation.
QUESTIONS = [
    ("SIMPLE", "Qui est le client ES007 ?"),
    ("SIMPLE", "Montre l'article ASS001"),
    ("SIMPLE", "Montre le contrat CONPT0310002"),
    ("SIMPLE", "Montre la facture SIN1901AE01100002"),

    ("FILTRE", "Donne les factures de ES007"),
    ("FILTRE", "Donne les contrats de PT006"),
    ("FILTRE", "Donne les contrats de FR001 qui expirent en 2026"),
    ("FILTRE", "Donne les factures de janvier 2021"),

    ("AGREGAT", "Combien de factures a ES007 ?"),
    ("AGREGAT", "Combien de contrats a PT006 ?"),
    ("AGREGAT", "Combien d'articles sont disponibles ?"),

    ("MULTI", "Quels articles ES007 a-t-il achetes ?"),
    ("MULTI", "Quels articles ES007 a-t-il achetes et en quelles quantites ?"),
    ("MULTI", "Quel est le client de la facture SIN1901AE01100002 ?"),

    ("FAUTES", "affiche la factur de es007"),
    ("FAUTES", "montre moi larticle ass001"),
    ("FAUTES", "donne les contrat de pt006"),

    ("CONTEXTE", "Qui est ES007 ?"),
    ("CONTEXTE", "Et ses contrats ?"),
    ("CONTEXTE", "Et ses factures ?"),
]


def remember(message, spec, execution):
    """Meme memorisation que l'orchestrateur, pour le groupe CONTEXTE."""
    codes, origins = {}, {}
    for condition in spec.conditions:
        if condition.operator != "eq" or not isinstance(condition.value, str):
            continue
        entity_def = semantic.get_entity(condition.entity)
        field_def = entity_def.field(condition.field) if entity_def else None
        if field_def is not None and field_def.type == "code":
            codes[condition.field] = condition.value
            origins[condition.field] = condition.entity
    if codes:
        MEMORY.remember(
            session_id=SESSION, message=message, primary_entity=spec.primary_entity,
            codes=codes, entity_of_code=origins,
            result_count=execution.count() if execution else 0,
        )


def short(text, limit=420):
    text = (text or "").strip().replace("\r", "")
    if len(text) <= limit:
        return text
    return text[:limit] + " [...]"


def run_one(number, groupe, message):
    print("\n" + "=" * 74)
    print("[{0:02d}] {1:8s} {2}".format(number, groupe, message))
    print("=" * 74)

    started = time.time()
    try:
        spec = build_spec(message, intent=None, session_id=SESSION)
    except Exception as error:
        print("  ECHEC build_spec : {0}: {1}".format(type(error).__name__, error))
        return "ECHEC SPEC", 0.0, 0

    print("  SPEC   : " + spec.describe())

    try:
        plan = build_plan(spec)
    except Exception as error:
        print("  ECHEC planner : {0}: {1}".format(type(error).__name__, error))
        return "ECHEC PLAN", (time.time() - started) * 1000, 0

    print("  PLAN   :")
    for step in plan.steps:
        pushed = ", ".join(c.describe() for c in step.pushdown) or "-"
        resid = ", ".join(c.describe() for c in step.residual) or "-"
        print("     s{0} {1:6s} {2:16s} {3:12s} pushdown[{4}] residual[{5}]".format(
            step.id, step.kind, step.operation, step.entity, pushed, resid))
    for item in plan.unsupported:
        print("     NON SUPPORTE : {0} -> {1}".format(
            item.condition.describe(), item.reason))

    if plan.blocked_reason:
        print("  BLOQUE : " + plan.blocked_reason)
        return "BLOQUE (honnete)", (time.time() - started) * 1000, 0

    validation = validate_plan(plan)
    if not validation.ok:
        print("  VALIDATEUR REFUSE : " + " ; ".join(validation.errors))
        return "REFUSE", (time.time() - started) * 1000, 0
    for warning in validation.warnings:
        print("  AVERTISSEMENT : " + warning)

    try:
        execution = PlanExecutor().execute(plan)   # vrais services Sage / SQL
    except Exception as error:
        print("  ECHEC execution : {0}: {1}".format(type(error).__name__, error))
        return "ECHEC EXEC", (time.time() - started) * 1000, 0

    elapsed = (time.time() - started) * 1000
    print("  SOURCE : {0} | {1} enregistrement(s) | {2:.0f} ms".format(
        execution.source, execution.count(), elapsed))
    for note in execution.notes:
        print("  NOTE   : " + note)

    try:
        rendu = render_plan_result(execution, plan, spec, validation.warnings)
        print("  REPONSE:")
        for line in short(rendu).split("\n"):
            print("     " + line)
    except Exception as error:
        print("  ECHEC rendu : {0}: {1}".format(type(error).__name__, error))
        return "ECHEC RENDU", elapsed, execution.count()

    remember(message, spec, execution)
    statut = "OK" if execution.count() > 0 else "0 RESULTAT"
    return statut, elapsed, execution.count()


def main():
    selection = [int(a) for a in sys.argv[1:] if a.isdigit()]
    MEMORY.clear(SESSION)

    print("TEST REEL DU MOTEUR COMPOSE (Sage X3 + PostgreSQL, sans Ollama)")
    print("Dossier : SEED | " + time.strftime("%Y-%m-%d %H:%M:%S"))

    resume = []
    for index, (groupe, message) in enumerate(QUESTIONS, start=1):
        if selection and index not in selection:
            continue
        statut, elapsed, count = run_one(index, groupe, message)
        resume.append((index, groupe, message, statut, elapsed, count))

    print("\n\n" + "=" * 74)
    print("RESUME")
    print("=" * 74)
    print("{0:>3s}  {1:8s} {2:16s} {3:>6s} {4:>9s}  {5}".format(
        "N", "GROUPE", "STATUT", "LIGNES", "TEMPS", "QUESTION"))
    for index, groupe, message, statut, elapsed, count in resume:
        print("{0:>3d}  {1:8s} {2:16s} {3:>6d} {4:>7.0f}ms  {5}".format(
            index, groupe, statut, count, elapsed, message[:44]))

    ok = sum(1 for r in resume if r[3] == "OK")
    print("\n{0}/{1} question(s) ont ramene des donnees reelles.".format(ok, len(resume)))
    print("Les statuts '0 RESULTAT' et 'BLOQUE (honnete)' ne sont pas des bugs :")
    print("ils signifient que SEED ne contient pas la donnee, ou que la source")
    print("n'est pas disponible (WSSTOCK). Envoie-moi ce resume tel quel.")


if __name__ == "__main__":
    main()
