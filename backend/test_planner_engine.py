# -*- coding: utf-8 -*-
"""
TESTS DU MOTEUR DE REQUETES COMPOSEES
=====================================

Aucune dependance externe : ni Ollama, ni Sage X3, ni PostgreSQL.
Les services SOAP et SQL sont remplaces par des doublures de test.

Les donnees de doublure imitent la STRUCTURE reelle de SEED (formats de
dates Sage, noms de champs Sage). Elles ne servent qu'aux tests : le
systeme, lui, ne fabrique jamais de donnee.

Lancement :
    python tests\\test_planner_engine.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Le domaine STOCK est derriere un interrupteur (STOCK_ENABLED) le temps que
# la publication WSST expose ses colonnes nommees. Les doublures de test, elles,
# fournissent bien ITMREF / STOFCY / QTYSTU : on valide donc ici le cablage
# complet du stock, independamment de l'etat du serveur Sage.
os.environ.setdefault("STOCK_ENABLED", "true")

from app.compilers.sql_compiler import compile_step
from app.domain import semantic
from app.domain.query_spec import OP_BETWEEN, OP_EQ, OP_GT
from app.pipeline import extractor
from app.pipeline.conversation import MEMORY
from app.pipeline.plan_executor import PlanExecutor
from app.pipeline.planner import build_plan
from app.pipeline.spec_builder import build_spec
from app.pipeline.validator import validate_plan
from app.presentation.plan_render import render_plan_result

OK = 0
KO = []


def check(label, condition, detail=""):
    global OK
    if condition:
        OK += 1
        print("OK   {0}".format(label))
    else:
        KO.append(label)
        print("ECHEC {0} {1}".format(label, detail))


# ==========================================================================
# DOUBLURES
# ==========================================================================
INVOICES = {
    "SIN2101ES00700001": {
        "numero": "SIN2101ES00700001", "client_code": "ES007",
        "client": "Iberica Sistemas", "date": "15/01/2021",
        "montant_ttc": 12000.0, "devise": "EUR",
        "lignes": [
            {"ITMREF": "ASS001", "ITMDES": "Serveur informatique", "QTY": 2.0, "NETPRI": 4000.0},
            {"ITMREF": "BMS104", "ITMDES": "Iphone 10", "QTY": 2.0, "NETPRI": 2000.0},
        ],
    },
    "SIN2103ES00700002": {
        "numero": "SIN2103ES00700002", "client_code": "ES007",
        "client": "Iberica Sistemas", "date": "10/03/2021",
        "montant_ttc": 3000.0, "devise": "EUR",
        "lignes": [
            {"ITMREF": "ASS001", "ITMDES": "Serveur informatique", "QTY": 1.0, "NETPRI": 3000.0},
        ],
    },
    "SIN1901AE01100002": {
        "numero": "SIN1901AE01100002", "client_code": "AE002",
        "client": "Al Zahra Computers", "date": "28/01/2021",
        "montant_ttc": 10000.0, "devise": "AED",
        "lignes": [
            {"ITMREF": "BMS104", "ITMDES": "Iphone 10", "QTY": 5.0, "NETPRI": 2000.0},
        ],
    },
}

CONTRACTS = [
    {"_entity": "contract", "CONNUM": "CONPT0310002", "CONNAM": "Contrato de manutencao",
     "CONBPC": "PT006", "CONSTRDAT": "05/01/2021", "CONENDDAT": "04/01/2022",
     "CONAMT": 0.0, "CUR": "EUR"},
    {"_entity": "contract", "CONNUM": "CONFR0110015", "CONNAM": "Contrat cofely maintenance",
     "CONBPC": "FR001", "CONSTRDAT": "29/03/2022", "CONENDDAT": "28/03/2023",
     "CONAMT": 15000.0, "CUR": "EUR"},
    {"_entity": "contract", "CONNUM": "CONFR0110003", "CONNAM": "Contrat cofely maintenance",
     "CONBPC": "FR001", "CONSTRDAT": "26/10/2021", "CONENDDAT": "25/10/2022",
     "CONAMT": 15000.0, "CUR": "EUR"},
    {"_entity": "contract", "CONNUM": "CONFR0110002", "CONNAM": "Contract cofely garantie",
     "CONBPC": "FR001", "CONSTRDAT": "26/11/2025", "CONENDDAT": "25/11/2026",
     "CONAMT": 0.0, "CUR": "EUR"},
]

PRODUCTS = [
    {"_entity": "product", "ITMREF": "ASS001", "C2": "Serveur informatique",
     "TCLCOD": "ASSET", "ITMSTA": "1", "EANCOD": "3782940199614"},
    {"_entity": "product", "ITMREF": "BMS104", "C2": "Iphone 10",
     "TCLCOD": "BMS", "ITMSTA": "1", "EANCOD": ""},
]


# Lignes de stock telles que WSST (objet STO) les renvoie : la quantite
# est presente DES LA LISTE, contrairement au montant des factures.
STOCKS = [
    {"_entity": "stock", "ITMREF": "ASS001", "STOFCY": "NA011",
     "QTYSTU": 4.0, "STU": "UN", "STA": "A"},
    {"_entity": "stock", "ITMREF": "ASS001", "STOFCY": "NA012",
     "QTYSTU": 6.0, "STU": "UN", "STA": "A"},
    {"_entity": "stock", "ITMREF": "BMS104", "STOFCY": "NA011",
     "QTYSTU": 12.0, "STU": "UN", "STA": "A"},
]


# Fournisseurs tels que WSF (objet BPS) les renvoie REELLEMENT : releve
# describe_ws.py du 20/08, 13 colonnes nommees. Attention, le pays est
# CRY et la ville CTY (et non BPSCRY / BPSCTY).
SUPPLIERS = [
    {"_entity": "supplier", "BPSNUM": "AE011", "BPSNAM": "Computer Products",
     "BPSSHO": "AE011", "BPSTYP": "1", "CRY": "AE", "CTY": "DUBAI",
     "BSGCOD": "SIT", "BPAADDLIG": "JAFZA 1 Tower"},
    {"_entity": "supplier", "BPSNUM": "GB015", "BPSNAM": "Cycle World",
     "BPSSHO": "GB015", "BPSTYP": "1", "CRY": "GB", "CTY": "LONDON",
     "BSGCOD": "SIT", "BPAADDLIG": "12 Camden Road"},
]


# Commandes telles que WSCO (objet SOH) les renvoie en LISTE : ni le
# montant, ni le nom du client, ni la devise n'y figurent. Le statut
# present est DLVSTA (etat de livraison), pas ORDSTA.
ORDERS = [
    {"_entity": "sales_order", "SOHNUM": "TONPT02119/00001",
     "BPCORD": "PT005", "ORDDAT": "05/09/2021", "CUSORDREF": "",
     "REP": "", "DLVSTA": "3", "POSCOD": "2910427"},
    {"_entity": "sales_order", "SOHNUM": "SON2101ES0070001",
     "BPCORD": "ES007", "ORDDAT": "12/01/2021", "CUSORDREF": "PO-4471",
     "REP": "PT251", "DLVSTA": "1", "POSCOD": "28001"},
]


def _fake_source(entity):
    """Jeu de donnees + cle d'identite pour un domaine generique."""
    if entity == "contract":
        return CONTRACTS, "CONNUM"
    if entity == "stock":
        return STOCKS, "ITMREF"
    if entity == "supplier":
        return SUPPLIERS, "BPSNUM"
    if entity == "sales_order":
        return ORDERS, "SOHNUM"
    return PRODUCTS, "ITMREF"


class FakeSoap(object):
    def __init__(self):
        self.calls = []

    def get_invoice(self, number, invoice_type="client"):
        self.calls.append(("get_invoice", number))
        return INVOICES.get(str(number))

    def list_invoices(self, invoice_type="client", limit=50):
        self.calls.append(("list_invoices", limit))
        return [self._header(i) for i in INVOICES.values()][:limit]

    def search_invoices_by_client(self, code, invoice_type="client", limit=50):
        self.calls.append(("search_invoices_by_client", code))
        return [
            self._header(i) for i in INVOICES.values()
            if i["client_code"].upper() == str(code).upper()
        ][:limit]

    def _header(self, invoice):
        """La transaction de liste WSSIH ne renvoie PAS le montant."""
        return {
            "numero": invoice["numero"],
            "client_code": invoice["client_code"],
            "client": invoice["client"],
            "date": invoice["date"],
        }

    def get_object(self, entity, key_value):
        self.calls.append(("get_object", entity, key_value))
        source, key = _fake_source(entity)
        for record in source:
            if str(record[key]).upper() == str(key_value).upper():
                return record
        return None

    def list_objects(self, entity, limit=50):
        self.calls.append(("list_objects", entity, limit))
        return _fake_source(entity)[0][:limit]

    def search_objects(self, entity, filters, limit=50):
        self.calls.append(("search_objects", entity, dict(filters)))
        records = _fake_source(entity)[0]
        out = []
        # Le mapping filtre -> colonne Sage depend du DOMAINE : client_code
        # vaut CONBPC sur un contrat mais BPCORD sur une commande de vente.
        # Un mapping global ferait passer les tests pour la mauvaise raison
        # (filtre applique sur une colonne absente = zero ligne).
        mapping = {"contract_number": "CONNUM",
                   "item_code": "ITMREF", "category": "TCLCOD",
                   "site": "STOFCY",
                   "order_number": "SOHNUM",
                   "supplier_code": "BPSNUM",
                   "country": "CRY", "city": "CTY"}
        if entity == "supplier":
            mapping["category"] = "BSGCOD"
        mapping["client_code"] = (
            "BPCORD" if entity == "sales_order" else "CONBPC"
        )
        for record in records:
            keep = True
            for name, value in (filters or {}).items():
                column = mapping.get(name, name)
                if str(record.get(column, "")).upper() != str(value).upper():
                    keep = False
            if keep:
                out.append(record)
        return out[:limit]


class FakeDb(object):
    def __init__(self):
        self.queries = []
        self.rows = [
            {"client_code": "ES007", "name": "Iberica Sistemas", "city": "Madrid", "country": "ES"},
            {"client_code": "AE002", "name": "Al Zahra Computers", "city": "Dubai", "country": "AE"},
        ]

    def executer_requete_sql(self, query, params=None):
        self.queries.append((query, list(params or [])))
        wanted = [str(p).upper() for p in (params or [])[1:]]
        if not wanted:
            return list(self.rows), None
        return [r for r in self.rows if r["client_code"].upper() in wanted], None


def run(message, session_id="test"):
    """Question -> spec, plan, validation, execution, rendu."""
    spec = build_spec(message, intent=None, session_id=session_id)
    plan = build_plan(spec)
    validation = validate_plan(plan)
    execution = None
    text = ""
    if validation.ok and plan.is_executable():
        execution = PlanExecutor(soap_tool=FakeSoap(), db_service=FakeDb()).execute(plan)
        text = render_plan_result(execution, plan, spec, validation.warnings)
    return spec, plan, validation, execution, text


# ==========================================================================
print("\n--- 1. MODELE SEMANTIQUE -------------------------------------")

path = semantic.find_path("client", "product")
check("chemin client -> product trouve automatiquement",
      path is not None and len(path) == 3, path)
check("chemin client -> contract en une relation",
      len(semantic.find_path("client", "contract") or []) == 1)
check("chemin product -> client refuse (scan trop couteux)",
      semantic.find_path("product", "client") is None)
check("synonyme 'expirent' -> champ end_date",
      semantic.resolve_field("contract", "expirent").name == "end_date")

print("\n--- 2. EXTRACTEUR --------------------------------------------")

codes = extractor.extract_codes("Qui est le client ES007 ?")
check("ES007 reconnu comme code client",
      codes and codes[0].entity == "client" and codes[0].field == "client_code")
codes = extractor.extract_codes("montre moi larticle ass001")
check("ass001 (minuscules, faute) reconnu comme article",
      codes and codes[0].value == "ASS001" and codes[0].field == "item_code")
codes = extractor.extract_codes("Montre le contrat CONPT0310002")
check("CONPT0310002 reconnu comme contrat",
      codes and codes[0].field == "contract_number")
codes = extractor.extract_codes("affiche la facture SIN1901AE01100002")
check("SIN1901AE01100002 reconnu comme facture",
      codes and codes[0].field == "invoice_number")
codes = extractor.extract_codes("Quels articles ES007 a-t-il achetes ?")
check("ES007 reste un client meme quand on parle d'articles",
      codes and codes[0].entity == "client", codes)

dates = extractor.extract_dates("Donne les factures de janvier 2021")
check("'janvier 2021' -> intervalle 01/01 - 31/01",
      dates and dates[0].operator == OP_BETWEEN
      and dates[0].value == ["2021-01-01", "2021-01-31"], dates)
dates = extractor.extract_dates("contrats qui expirent en 2026")
check("'2026' -> intervalle annuel",
      dates and dates[0].value == ["2026-01-01", "2026-12-31"])
amount = extractor.extract_amount("factures superieures a 5000")
check("'superieures a 5000' -> operateur gt",
      amount is not None and amount.operator == OP_GT and amount.value == 5000.0)
check("'Et ses contrats ?' detecte comme rebond",
      extractor.is_followup("Et ses contrats ?"))
check("'Qui est le client ES007 ?' n'est pas un rebond",
      not extractor.is_followup("Qui est le client ES007 ?"))

print("\n--- 3. QUESTIONS SIMPLES -------------------------------------")

spec, plan, validation, execution, text = run("Montre l'article ASS001")
check("article : operation get + lecture unitaire",
      spec.primary_entity == "product" and spec.operation == "get"
      and plan.steps[0].operation == "read", spec.describe())
check("article : 1 resultat rendu", execution and execution.count() == 1)

spec, plan, validation, execution, text = run("Montre le contrat CONPT0310002")
check("contrat : lecture unitaire", plan.steps[0].operation == "read"
      and execution.count() == 1)

spec, plan, validation, execution, text = run("Montre la facture SIN1901AE01100002")
check("facture : lecture unitaire", plan.steps[0].operation == "read"
      and execution.count() == 1)

print("\n--- 4. FILTRES ET PUSHDOWN / RESIDUAL ------------------------")

spec, plan, validation, execution, text = run("Donne les factures de ES007")
check("factures de ES007 : filtre pousse vers Sage",
      plan.steps[0].pushdown and plan.steps[0].pushdown[0].field == "client_code")
check("factures de ES007 : 2 resultats", execution.count() == 2, execution.records)

spec, plan, validation, execution, text = run("Donne les factures de ES007 en janvier 2021")
pushed = [c.field for c in plan.all_pushdown()]
residuals = [c.field for c in plan.all_residual()]
check("janvier 2021 : client pousse, date en residuel",
      "client_code" in pushed and "invoice_date" in residuals, (pushed, residuals))
check("janvier 2021 : 1 seule facture conservee",
      execution.count() == 1, [r.get("numero") for r in execution.records])

spec, plan, validation, execution, text = run(
    "Donne les contrats de FR001 qui expirent en 2026"
)
pushed = [c.field for c in plan.all_pushdown()]
residuals = [c.field for c in plan.all_residual()]
check("contrats FR001/2026 : CONBPC pousse, date de fin en residuel",
      "client_code" in pushed and "end_date" in residuals, (pushed, residuals))
check("contrats FR001/2026 : seul CONFR0110002 est retenu",
      execution.count() == 1
      and execution.records[0]["CONNUM"] == "CONFR0110002",
      [r.get("CONNUM") for r in execution.records])

spec, plan, validation, execution, text = run("Donne les contrats de PT006")
check("contrats de PT006 : 1 contrat", execution.count() == 1)

print("\n--- 5. AGREGATIONS -------------------------------------------")

spec, plan, validation, execution, text = run("Combien de factures a ES007 ?")
check("count factures : agregation dans le spec",
      spec.aggregations and spec.aggregations[0].function == "count")
check("count factures : resultat = 2",
      execution.records[0]["count"] == 2, execution.records)

spec, plan, validation, execution, text = run("Combien de contrats a PT006 ?")
check("count contrats PT006 = 1", execution.records[0]["count"] == 1)

spec, plan, validation, execution, text = run("Combien d'articles sont disponibles ?")
check("count articles : liste puis comptage",
      execution.records[0]["count"] == len(PRODUCTS))

print("\n--- 6. QUESTIONS COMPOSEES MULTI-ETAPES ----------------------")

spec, plan, validation, execution, text = run("Quels articles ES007 a-t-il achetes ?")
check("articles achetes : plan multi-etapes",
      len(plan.steps) >= 4, plan.describe())
check("articles achetes : 2 articles distincts",
      execution.count() == 2, execution.records)

spec, plan, validation, execution, text = run(
    "Quels articles ES007 a-t-il achetes et en quelles quantites ?"
)
kinds = [(s.kind, s.operation) for s in plan.steps]
check("quantites : SOAP search -> SOAP read -> extract -> project -> aggregate",
      ("soap", "search") in kinds and ("soap", "read") in kinds
      and ("memory", "extract_children") in kinds
      and ("memory", "project") in kinds
      and ("memory", "aggregate") in kinds, kinds)
totals = {r["item_code"]: r["sum_quantity"] for r in execution.records}
check("quantites : ASS001 = 3 et BMS104 = 2",
      totals.get("ASS001") == 3.0 and totals.get("BMS104") == 2.0, totals)

spec, plan, validation, execution, text = run(
    "Quel est le client de la facture SIN1901AE01100002 ?"
)
check("client d'une facture : SOAP puis SQL",
      [s.kind for s in plan.steps][:2] == ["soap", "sql"], plan.describe())
check("client d'une facture : AE002 retrouve",
      execution.count() == 1 and execution.records[0]["client_code"] == "AE002",
      execution.records)

print("\n--- 7. AUCUN FILTRE IGNORE EN SILENCE ------------------------")

spec, plan, validation, execution, text = run(
    "Quels clients ont achete l'article ASS001 ?"
)
check("remontee article -> clients : declaree non supportee",
      len(plan.unsupported) >= 1, plan.describe())
check("remontee article -> clients : raison expliquee a l'utilisateur",
      "couteuse" in (text or "") or "couteuse" in " ".join(
          u.reason for u in plan.unsupported), text[:200])

spec, plan, validation, execution, text = run("Quel est le stock de l'article ASS001 ?")
check("stock actif (WSST/STO) : plan SOAP construit, rien de bloque",
      plan.blocked_reason is None
      and any(s.kind == "soap" and s.entity == "stock" for s in plan.steps),
      plan.describe())
check("stock ASS001 : les 2 lignes de stock sont remontees",
      execution.count() == 2,
      [(r.get("STOFCY"), r.get("QTYSTU")) for r in execution.records])
check("stock : la quantite est disponible des la liste (aucun enrichissement)",
      all(r.get("QTYSTU") is not None for r in execution.records)
      and not any(s.operation == "enrich" for s in plan.steps),
      [(r.get("ITMREF"), r.get("QTYSTU")) for r in execution.records])

spec, plan, validation, execution, text = run(
    "Donne les factures de ES007 superieures a 5000"
)
check("montant absent de la liste WSSIH : etape d'enrichissement ajoutee",
      any(s.operation == "enrich" for s in plan.steps), plan.describe())
check("montant : filtre applique apres enrichissement (1 facture)",
      execution.count() == 1
      and execution.records[0]["numero"] == "SIN2101ES00700001",
      [(r.get("numero"), r.get("montant_ttc")) for r in execution.records])

# invariant global : aucune condition perdue, quelle que soit la question
QUESTIONS = [
    "Qui est le client ES007 ?", "Montre l'article ASS001",
    "Montre le contrat CONPT0310002", "Montre la facture SIN1901AE01100002",
    "Donne les factures de ES007", "Donne les contrats de PT006",
    "Donne les contrats de FR001 qui expirent en 2026",
    "Donne les factures de janvier 2021", "Combien de factures a ES007 ?",
    "Combien de contrats a PT006 ?", "Combien d'articles sont disponibles ?",
    "Quels articles ES007 a-t-il achetes ?",
    "Quels articles ES007 a-t-il achetes et en quelles quantites ?",
    "Quel est le client de la facture SIN1901AE01100002 ?",
    "affiche la factur de es007", "montre moi larticle ass001",
    "donne les contrat de pt006",
]
perdues = []
for question in QUESTIONS:
    s, p, v, _, _ = run(question)
    if v.errors:
        perdues.append((question, v.errors))
check("les 17 questions passent le validateur sans condition perdue",
      not perdues, perdues)

print("\n--- 8. FAUTES DE FRAPPE --------------------------------------")

spec, plan, validation, execution, text = run("donne les contrat de pt006")
check("'contrat de pt006' malgre la faute",
      spec.primary_entity == "contract" and execution.count() == 1, spec.describe())

spec, plan, validation, execution, text = run("montre moi larticle ass001")
check("'larticle ass001' malgre la faute",
      spec.primary_entity == "product" and execution.count() == 1, spec.describe())

spec, plan, validation, execution, text = run("affiche la factur de es007")
check("'factur de es007' : le code client est au moins reconnu",
      any(c.value == "ES007" for c in spec.conditions), spec.describe())

print("\n--- 9. CONTEXTE CONVERSATIONNEL ------------------------------")

MEMORY.clear("conv")
MEMORY.remember(
    session_id="conv", message="Qui est ES007 ?", primary_entity="client",
    codes={"client_code": "ES007"}, entity_of_code={"client_code": "client"},
    result_count=1,
)
spec, plan, validation, execution, text = run("Et ses contrats ?", session_id="conv")
check("'Et ses contrats ?' : ES007 repris du contexte",
      spec.context_ref is not None
      and any(c.value == "ES007" for c in spec.conditions), spec.describe())

spec, plan, validation, execution, text = run("Et ses factures ?", session_id="conv")
check("'Et ses factures ?' : ES007 repris du contexte",
      spec.primary_entity == "invoice"
      and any(c.value == "ES007" for c in spec.conditions), spec.describe())
check("'Et ses factures ?' : 2 factures", execution.count() == 2)
MEMORY.clear("conv")

print("\n--- 10. COMPILATEUR SQL DETERMINISTE -------------------------")

from app.domain.query_spec import Condition

sql, params = compile_step("client", [Condition("client", "client_code", OP_EQ, "ES007")])
check("SQL parametre (aucune valeur interpolee)",
      "%s" in sql and "ES007" not in sql and params[0] == "BPCUSTOMER"
      and "ES007" in params, (sql, params))
check("SQL : bonne colonne JSONB", "data->>'BPCNUM'" in sql, sql)
sql, params = compile_step("client", [], count_only=True)
check("SQL : COUNT(*) supporte", "COUNT(*)" in sql)

print("\n--- 11. RENDU ------------------------------------------------")

spec, plan, validation, execution, text = run("Donne les contrats de FR001 qui expirent en 2026")
check("rendu : pas de None/null/{} affiche",
      "None" not in text and "null" not in text and "{}" not in text, text[:300])
check("rendu : non vide", len(text) > 20)

print("\n" + "=" * 62)
if KO:
    print("{0} TEST(S) EN ECHEC :".format(len(KO)))
    for label in KO:
        print("   - " + label)
    sys.exit(1)
print("=== {0} TESTS PASSENT : LE MOTEUR COMPOSE EST OPERATIONNEL ===".format(OK))
print("=" * 62)
