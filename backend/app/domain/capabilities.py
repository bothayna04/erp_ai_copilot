# -*- coding: utf-8 -*-
"""
CAPACITES DES SOURCES
=====================

Declare, pour chaque entite : ou se trouve la donnee, quelles operations sont
disponibles, quels champs peuvent etre FILTRES PAR LA SOURCE (pushdown),
quels champs la source RENVOIE reellement, et le cout de l'operation.

C'est ce fichier qui encode les limites reelles constatees sur le dossier
SEED (verifiees par discover_ws.py / test_contrats.py) :

  - la transaction de liste WSSIH ne renvoie que NUM / BPCINV / INVDAT :
    pas de montant. Un filtre sur le montant ne peut donc PAS etre
    satisfait par une simple liste -> le planner devra enrichir par des
    lectures unitaires, ou dire honnetement que la donnee est indisponible.

  - WSSTOCK (objet ST3) renvoie status=0 : entite declaree mais indisponible.

Ajouter STOCK le jour ou Sage repondra = passer available a True. Rien d'autre.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

SOURCE_SOAP = "soap"
SOURCE_SQL = "sql"
SOURCE_MEMORY = "memory"

OP_READ = "read"       # lecture unitaire par cle
OP_SEARCH = "search"   # liste filtree
OP_LIST = "list"       # liste complete

ALL_FIELDS = "*"

# Nombre maximum de lectures unitaires que le planner s'autorise pour
# enrichir une liste (fan-out). Configurable sans toucher au code.
MAX_ENRICH_READS = int(os.getenv("PLAN_MAX_READS", "12"))
# Nombre maximum d'appels d'expansion (lignes de facture).
MAX_EXPAND_READS = int(os.getenv("PLAN_MAX_EXPAND", "12"))


@dataclass(frozen=True)
class Operation:
    """Une operation concrete offerte par une source."""

    name: str
    kind: str                              # soap | sql
    handler: str                           # nom logique de l'appel a executer
    filterable: Tuple[str, ...] = ()       # champs poussables vers la source
    returns: Tuple[str, ...] = (ALL_FIELDS,)
    cost: int = 5
    max_rows: int = 200
    requires_filter: bool = False
    supports_operators: Tuple[str, ...] = ("eq",)

    def can_push(self, field_name: str, operator: str) -> bool:
        return field_name in self.filterable and operator in self.supports_operators

    def returns_field(self, field_name: str) -> bool:
        return ALL_FIELDS in self.returns or field_name in self.returns


@dataclass(frozen=True)
class Capability:
    """Ce que le systeme sait faire sur une entite."""

    entity: str
    source: str
    operations: Dict[str, Operation]
    enrich_with: Optional[str] = None      # operation donnant la fiche complete
    available: bool = True
    unavailable_reason: str = ""

    def operation(self, name: str) -> Optional[Operation]:
        return self.operations.get(name)

    def has(self, name: str) -> bool:
        return name in self.operations


CAPABILITIES: Dict[str, Capability] = {

    # ---------------------------------------------------------------- CLIENT
    # Source PostgreSQL (table de staging erp_staging, 160 clients).
    # Le SQL est compile de maniere deterministe : tous les champs sont
    # filtrables et tous les operateurs sont supportes.
    "client": Capability(
        entity="client",
        source=SOURCE_SQL,
        enrich_with=None,
        operations={
            OP_READ: Operation(
                name=OP_READ, kind=SOURCE_SQL, handler="sql.select",
                filterable=("client_code",),
                returns=(ALL_FIELDS,), cost=1, max_rows=1,
                supports_operators=("eq",),
            ),
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SQL, handler="sql.select",
                filterable=("client_code", "name", "city", "country"),
                returns=(ALL_FIELDS,), cost=2, max_rows=500,
                supports_operators=(
                    "eq", "ne", "contains", "in", "gt", "gte", "lt", "lte", "between",
                ),
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SQL, handler="sql.select",
                filterable=(), returns=(ALL_FIELDS,), cost=2, max_rows=500,
            ),
        },
    ),

    # --------------------------------------------------------------- INVOICE
    "invoice": Capability(
        entity="invoice",
        source=SOURCE_SOAP,
        enrich_with=OP_READ,
        operations={
            OP_READ: Operation(
                name=OP_READ, kind=SOURCE_SOAP, handler="soap.get_invoice",
                filterable=("invoice_number",),
                returns=(ALL_FIELDS,), cost=8, max_rows=1,
            ),
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SOAP,
                handler="soap.search_invoices_by_client",
                filterable=("client_code",),
                # LIMITE REELLE de la transaction de liste WSSIH :
                returns=("invoice_number", "client_code", "invoice_date", "client_name"),
                cost=10, max_rows=200,
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SOAP, handler="soap.list_invoices",
                filterable=(),
                returns=("invoice_number", "client_code", "invoice_date", "client_name"),
                cost=15, max_rows=200,
            ),
        },
    ),

    # ---------------------------------------------------------- INVOICE_LINE
    # Pas de web service dedie : les lignes vivent dans le detail d'une
    # facture. Le planner y accede via la relation 'expand'.
    "invoice_line": Capability(
        entity="invoice_line",
        source=SOURCE_MEMORY,
        operations={},
    ),

    # --------------------------------------------------------------- PRODUCT
    "product": Capability(
        entity="product",
        source=SOURCE_SOAP,
        enrich_with=OP_READ,
        operations={
            OP_READ: Operation(
                name=OP_READ, kind=SOURCE_SOAP, handler="soap.get_object",
                filterable=("item_code",),
                returns=(ALL_FIELDS,), cost=8, max_rows=1,
            ),
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SOAP, handler="soap.search_objects",
                filterable=("item_code", "category"),
                returns=("item_code", "designation", "category", "status", "ean"),
                cost=10, max_rows=200,
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SOAP, handler="soap.list_objects",
                filterable=(),
                returns=("item_code", "designation", "category", "status", "ean"),
                cost=12, max_rows=2000,
            ),
        },
    ),

    # -------------------------------------------------------------- CONTRACT
    "contract": Capability(
        entity="contract",
        source=SOURCE_SOAP,
        enrich_with=OP_READ,
        operations={
            OP_READ: Operation(
                name=OP_READ, kind=SOURCE_SOAP, handler="soap.get_object",
                filterable=("contract_number",),
                returns=(ALL_FIELDS,), cost=8, max_rows=1,
            ),
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SOAP, handler="soap.search_objects",
                filterable=("client_code", "contract_number"),
                # La transaction de liste WSCONT renvoie 15 champs : tout ce
                # dont on a besoin, y compris la date de fin et le montant.
                returns=(
                    "contract_number", "contract_name", "client_code",
                    "start_date", "end_date", "amount", "currency",
                    "category", "next_invoice_date",
                ),
                cost=8, max_rows=200,
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SOAP, handler="soap.list_objects",
                filterable=(),
                returns=(
                    "contract_number", "contract_name", "client_code",
                    "start_date", "end_date", "amount", "currency",
                    "category", "next_invoice_date",
                ),
                cost=8, max_rows=2000,
            ),
        },
    ),

    # ----------------------------------------------------------------- STOCK
    # ACTIVE : la publication WSST (objet STO) remplace WSSTOCK / ST3, qui
    # renvoyait status=0. Aucune autre modification du moteur n'a ete
    # necessaire : le planner utilise deja les relations product <-> stock
    # declarees dans semantic.py.
    #
    # Les champs renvoyes sont ceux de la table STOCK, donc la quantite est
    # disponible DES LA LISTE : contrairement aux factures, aucun
    # enrichissement par lecture unitaire n'est necessaire.
    "stock": Capability(
        entity="stock",
        source=SOURCE_SOAP,
        # Publication reelle : WSSTO (objet STO). Le nom WSST teste le
        # 18/08 designait une autre publication du meme objet, et WSSTOCK /
        # ST3 renvoyait status=0. A verifier par describe_ws.py WSSTO :
        # tant que la transaction de liste ne publie pas ITMREF ni une
        # colonne de quantite nommee, le domaine reste indisponible.
        # Sans le code article, une ligne de stock n'est ni identifiable ni
        # filtrable : on refuse donc de repondre plutot que d'afficher un
        # tableau de tirets. Repasser a True des que test_stock.py montre
        # ITMREF et QTYSTU dans la phase A. C'est la SEULE ligne a changer.
        available=os.getenv("STOCK_ENABLED", "false").lower() in ("1", "true", "oui"),
        unavailable_reason=(
            "la publication WSSTO (objet STO) ne renvoie pas encore les colonnes "
            "ITMREF / STOFCY / QTYSTU : les champs sortent sous des noms "
            "generiques (C1, C2...), donc les lignes de stock ne sont ni "
            "identifiables ni filtrables"
        ),
        operations={
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SOAP, handler="soap.search_objects",
                filterable=("item_code", "site"),
                returns=("item_code", "site", "quantity", "lot", "status", "location", "unit"),
                cost=10, max_rows=500,
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SOAP, handler="soap.list_objects",
                filterable=(),
                returns=("item_code", "site", "quantity", "lot", "status", "location", "unit"),
                cost=12, max_rows=500,
            ),
        },
    ),

    # ------------------------------------------------------------- SUPPLIER
    # ACTIVE sans interrupteur : describe_ws.py WSF a prouve le 20/08 que
    # la transaction de liste renvoie 13 colonnes NOMMEES, dont BPSNUM,
    # BPSNAM, CRY et CTY. Contrairement a WSST, rien n'est generique ici,
    # donc les fournisseurs sont identifiables ET filtrables.
    #
    # returns ne declare QUE des champs presents dans la liste : c'est ce
    # qui autorise le planner a repondre sans lecture unitaire. La devise
    # (CUR) est volontairement absente : elle n'est pas dans la liste, elle
    # arrive par enrich_with sur une fiche unitaire.
    "supplier": Capability(
        entity="supplier",
        source=SOURCE_SOAP,
        enrich_with=OP_READ,
        operations={
            OP_READ: Operation(
                name=OP_READ, kind=SOURCE_SOAP, handler="soap.get_object",
                filterable=("supplier_code",),
                returns=(ALL_FIELDS,), cost=8, max_rows=1,
            ),
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SOAP, handler="soap.search_objects",
                filterable=("supplier_code", "country", "city", "category"),
                returns=("supplier_code", "name", "short_name", "supplier_type",
                         "country", "city", "phone", "website", "vat_number",
                         "category", "address"),
                cost=10, max_rows=500,
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SOAP, handler="soap.list_objects",
                filterable=(),
                returns=("supplier_code", "name", "short_name", "supplier_type",
                         "country", "city", "phone", "website", "vat_number",
                         "category", "address"),
                cost=12, max_rows=2000,
            ),
        },
    ),

    # ---------------------------------------------------------- SALES_ORDER
    # ACTIVE : describe_ws.py WSCO a prouve le 20/08 que la liste renvoie
    # SOHNUM, BPCORD, ORDDAT, CUSORDREF, REP, DLVSTA, POSCOD.
    #
    # Le MONTANT n'est PAS dans returns, et c'est volontaire : ORDINVATI
    # est declare par la publication mais absent de la transaction de
    # liste. Le planner devra donc enrichir par lecture unitaire, comme
    # pour les factures. Consequence a assumer : une question du type
    # "total des commandes de ES007" declenche un fan-out de lectures
    # plafonne par PLAN_MAX_READS, et la reponse annoncera la limite au
    # lieu de calculer un total partiel en silence.
    #
    # Le nom du client (BPCNAM) est dans le meme cas : une liste de
    # commandes affichera le CODE client, pas sa raison sociale.
    "sales_order": Capability(
        entity="sales_order",
        source=SOURCE_SOAP,
        enrich_with=OP_READ,
        operations={
            OP_READ: Operation(
                name=OP_READ, kind=SOURCE_SOAP, handler="soap.get_object",
                filterable=("order_number",),
                returns=(ALL_FIELDS,), cost=8, max_rows=1,
            ),
            OP_SEARCH: Operation(
                name=OP_SEARCH, kind=SOURCE_SOAP, handler="soap.search_objects",
                filterable=("order_number", "client_code"),
                returns=("order_number", "client_code", "order_date",
                         "customer_ref", "sales_rep", "delivery_status",
                         "postal_code"),
                cost=10, max_rows=500,
            ),
            OP_LIST: Operation(
                name=OP_LIST, kind=SOURCE_SOAP, handler="soap.list_objects",
                filterable=(),
                returns=("order_number", "client_code", "order_date",
                         "customer_ref", "sales_rep", "delivery_status",
                         "postal_code"),
                cost=12, max_rows=2000,
            ),
        },
    ),
}


def get_capability(entity: str) -> Optional[Capability]:
    return CAPABILITIES.get(entity)


def is_available(entity: str) -> bool:
    capability = CAPABILITIES.get(entity)
    return bool(capability and capability.available and capability.operations)


def unavailable_reason(entity: str) -> str:
    capability = CAPABILITIES.get(entity)
    if capability is None:
        return "ce domaine n'est pas encore raccorde au Copilot"
    if not capability.operations:
        return "ce domaine n'est accessible qu'a travers une autre entite"
    return capability.unavailable_reason or "source indisponible"
