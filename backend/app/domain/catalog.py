# -*- coding: utf-8 -*-
"""
Catalogue des domaines metier Sage X3.

SEUL fichier a modifier pour ajouter un nouveau domaine (fournisseurs,
commandes, paiements...). Aucun code Python a ecrire ailleurs.

Noms de champs VERIFIES le 09/08 via discover_ws.py sur le dossier SEED.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.domain.enums import EntityType, SourceType


@dataclass(frozen=True)
class DomainSpec:
    """Description declarative d'un domaine metier expose par Sage X3."""

    entity: EntityType
    label: str
    label_plural: str
    source: SourceType
    public_name: str                       # nom publie du web service
    sage_object: str                       # objet Sage (documentation)
    read_key: Optional[str]                # cle pour call_read (None = query only)
    search_keys: Dict[str, str]            # filtre Copilot -> champ Sage
    display_fields: List[str]              # champs reellement renvoyes
    identity_field: str
    label_field: Optional[str] = None
    amount_field: Optional[str] = None
    currency_field: Optional[str] = None
    date_field: Optional[str] = None
    date_end_field: Optional[str] = None
    quantity_field: Optional[str] = None
    requires_filter: bool = False          # True = query sans cle interdite
    # Objet Sage interroge en SData pour recuperer la photo de la fiche.
    # None = ce domaine n'a pas d'image (factures, contrats...).
    image_object: Optional[str] = None
    value_labels: Dict[str, Dict[str, str]] = field(default_factory=dict)
    list_size: int = 200
    count_list_size: int = 2000


CATALOG: Dict[EntityType, DomainSpec] = {

    # ===================== FACTURES - WSSIH / SIH =====================
    EntityType.INVOICE: DomainSpec(
        entity=EntityType.INVOICE,
        label="facture",
        label_plural="factures",
        source=SourceType.SOAP,
        public_name="WSSIH",
        sage_object="SIH",
        read_key="NUM",
        search_keys={"client_code": "BPCINV", "invoice_number": "NUM"},
        display_fields=[
            "NUM", "BPCINV", "INVDAT",
            "BPINAM", "INVATI", "INVNOT", "CUR", "SALFCY",
        ],
        identity_field="NUM",
        label_field="BPINAM",
        amount_field="INVATI",
        currency_field="CUR",
        date_field="INVDAT",
    ),

    # ===================== ARTICLES - WSART / ITM =====================
    EntityType.PRODUCT: DomainSpec(
        entity=EntityType.PRODUCT,
        label="article",
        label_plural="articles",
        source=SourceType.SOAP,
        public_name="WSART",
        sage_object="ITM",
        read_key="ITMREF",
        search_keys={"item_code": "ITMREF", "category": "TCLCOD"},
        # C2 = designation (nom de colonne genere par l'assistant Sage)
        display_fields=["ITMREF", "C2", "TCLCOD", "ITMSTA", "EANCOD", "SEAKEY"],
        identity_field="ITMREF",
        label_field="C2",
        # La photo de l'article est lue en direct dans Sage X3 (SData
        # sur ITMMASTER) au moment de l'affichage de la fiche.
        image_object="ITMMASTER",
        value_labels={
            "ITMSTA": {
                "1": "Actif",
                "2": "Non renouvele",
                "3": "Non utilisable",
                "4": "En developpement",
                "5": "Prototype",
            },
        },
    ),

    # ===================== CONTRATS - WSCONT / CONT ===================
    EntityType.CONTRACT: DomainSpec(
        entity=EntityType.CONTRACT,
        label="contrat de service",
        label_plural="contrats de service",
        source=SourceType.SOAP,
        public_name="WSCONT",
        sage_object="CONT",
        read_key="CONNUM",
        # CONBPC = code client du contrat (et NON BPCNUM)
        search_keys={"client_code": "CONBPC", "contract_number": "CONNUM"},
        display_fields=[
            "CONNUM", "CONNAM", "CONBPC", "CONCAT",
            "CONSTRDAT", "CONENDDAT", "CONAMT", "CUR",
            "SALREP", "NEXINVDAT",
        ],
        identity_field="CONNUM",
        label_field="CONNAM",
        amount_field="CONAMT",
        currency_field="CUR",
        date_field="CONSTRDAT",
        date_end_field="CONENDDAT",
    ),

    # ===================== STOCKS - WSSTO / STO =======================
    # Nom de publication corrige le 20/08 : WSSTO (et non WSSTOCK, ni
    # WSST). L'ancienne publication WSSTOCK / ST3 renvoyait status=0
    # (erreur silencieuse Sage) et etait donc inexploitable.
    # Le domaine reste desactive (STOCK_ENABLED=false) jusqu'a ce que
    # describe_ws.py WSSTO montre ITMREF et une colonne de quantite
    # nommee dans sa section [2] : voir capabilities.py.
    #
    # requires_filter=False : la table des stocks accepte une liste
    # globale. Si la transaction de liste n'applique pas les cles comme un
    # filtre, GenericSoapService.search() retombe automatiquement sur un
    # filtrage local (meme mecanisme que pour les articles WSART).
    #
    # display_fields est un SUR-ENSEMBLE des colonnes usuelles de la table
    # STOCK : _project() ignore silencieusement tout champ que Sage ne
    # renvoie pas, donc aucune colonne fantome ne peut apparaitre.
    # test_stock.py imprime la liste REELLE des champs : ajuste ensuite
    # identity_field / quantity_field si Sage nomme la quantite autrement.
    EntityType.STOCK: DomainSpec(
        entity=EntityType.STOCK,
        label="ligne de stock",
        label_plural="lignes de stock",
        source=SourceType.SOAP,
        public_name="WSSTO",
        sage_object="STO",
        read_key=None,
        search_keys={"item_code": "ITMREF", "site": "STOFCY"},
        display_fields=[
            "ITMREF", "STOFCY", "QTYSTU", "STU", "QTYPCU", "PCU",
            "LOT", "SLO", "STA", "LOC", "SERNUM", "OWNER", "PALNUM",
        ],
        identity_field="ITMREF",
        quantity_field="QTYSTU",
        requires_filter=False,
        value_labels={
            "STA": {
                "A": "Accepte",
                "Q": "Sous controle",
                "R": "Rejete",
            },
        },
    ),

    # ================== FOURNISSEURS - WSF / BPS ======================
    # VERIFIE le 20/08 par describe_ws.py WSF, section [2].
    # La transaction de liste renvoie 13 colonnes NOMMEES (aucun C1/C2) :
    #   BPSNUM, BPSNAM, BPSSHO, BPSTYP, CRY, EECNUM, TEL, CTY, WEB,
    #   FAX, BSGCOD, BPAADDLIG, VATNO
    # Premiere ligne temoin : AE011 / Computer Products / DUBAI / AE.
    #
    # ATTENTION aux noms de champs : le pays est CRY et la ville est CTY
    # (et NON BPSCRY / BPSCTY comme sur la table BPCUSTOMER des clients).
    # CUR (devise) est declare dans le groupe BPRS_1 mais N'EST PAS dans
    # la liste : il n'apparaitra donc que sur la fiche unitaire (read).
    EntityType.SUPPLIER: DomainSpec(
        entity=EntityType.SUPPLIER,
        label="fournisseur",
        label_plural="fournisseurs",
        source=SourceType.SOAP,
        public_name="WSF",
        sage_object="BPS",
        read_key="BPSNUM",
        search_keys={
            "supplier_code": "BPSNUM",
            "country": "CRY",
            "city": "CTY",
            "category": "BSGCOD",
        },
        display_fields=[
            "BPSNUM", "BPSNAM", "BPSSHO", "BPSTYP", "CRY", "CTY",
            "TEL", "WEB", "FAX", "EECNUM", "BSGCOD", "BPAADDLIG",
        ],
        identity_field="BPSNUM",
        label_field="BPSNAM",
        # BPSTYP est un menu local (valeur temoin observee : 1). Tant que
        # sa table de traduction n'est pas relevee dans Sage, on affiche le
        # code brut plutot qu'un libelle invente.
    ),

    # ================== COMMANDES DE VENTE - WSCO / SOH ===============
    # VERIFIE le 20/08 par describe_ws.py WSCO, section [2].
    # La transaction de liste renvoie 7 colonnes NOMMEES :
    #   SOHNUM, BPCORD, ORDDAT, CUSORDREF, REP, DLVSTA, POSCOD
    # Premiere ligne temoin : TONPT02119/00001 / PT005 / 05/09/2021.
    #
    # LIMITE REELLE, identique a celle de WSSIH : le montant (ORDINVATI
    # "TTC" et ORDINVNOT "Hors taxe", groupe SOH4_5), le nom du client
    # (BPCNAM), la devise (CUR), l'etat commande (ORDSTA) et le site de
    # vente (SALFCY) sont DECLARES mais HORS LISTE. Ils ne sont donc
    # accessibles que par lecture unitaire (read), d'ou l'enrichissement
    # declare dans capabilities.py.
    #
    # Le statut present en liste est DLVSTA (etat de LIVRAISON), pas
    # l'etat de la commande.
    EntityType.SALES_ORDER: DomainSpec(
        entity=EntityType.SALES_ORDER,
        label="commande",
        label_plural="commandes",
        source=SourceType.SOAP,
        public_name="WSCO",
        sage_object="SOH",
        read_key="SOHNUM",
        search_keys={"order_number": "SOHNUM", "client_code": "BPCORD"},
        # Les 7 premiers champs viennent de la liste. Les suivants ne
        # sortent que sur la fiche unitaire : _project() les ignore en
        # silence quand Sage ne les renvoie pas, donc aucune colonne vide
        # ne peut apparaitre dans une liste.
        display_fields=[
            "SOHNUM", "BPCORD", "ORDDAT", "CUSORDREF", "REP",
            "DLVSTA", "POSCOD",
            "BPCNAM", "ORDINVATI", "ORDINVNOT", "CUR", "SALFCY",
            "ORDSTA", "SHIDAT",
        ],
        identity_field="SOHNUM",
        label_field="BPCNAM",
        amount_field="ORDINVATI",
        currency_field="CUR",
        date_field="ORDDAT",
        # DLVSTA et ORDSTA sont des menus locaux Sage. Valeur temoin
        # relevee : DLVSTA = 3. La table de correspondance n'a pas encore
        # ete verifiee dans Sage, donc aucune traduction n'est declaree :
        # mieux vaut afficher 3 que d'inventer "Livree".
    ),
}


def get_spec(entity) -> Optional[DomainSpec]:
    """Retourne la specification d'un domaine (EntityType ou str)."""
    if isinstance(entity, str):
        try:
            entity = EntityType(entity)
        except ValueError:
            return None
    return CATALOG.get(entity)


def supported_entities() -> List[str]:
    return [e.value for e in CATALOG]


def translate_value(spec: DomainSpec, field_name: str, value) -> str:
    """Traduit un code Sage (ITMSTA=5) en libelle lisible ('Prototype')."""
    mapping = spec.value_labels.get(field_name)
    if not mapping:
        return value
    return mapping.get(str(value), value)
