# -*- coding: utf-8 -*-
"""
MODELE SEMANTIQUE DECLARATIF DE L'ERP
=====================================

C'est LE fichier de connaissance metier du Copilot. Il ne contient AUCUNE
regle liee a une question particuliere : uniquement des entites, des champs,
des synonymes et des relations.

Ajouter un domaine (STOCK, STOJOU, fournisseurs, commandes...) = ajouter une
entree dans ENTITIES et une ou deux entrees dans RELATIONS. Aucun if/else
nouveau nulle part ailleurs.

Les trois notions cles :

- FieldDef.aliases : toutes les cles sous lesquelles la valeur peut apparaitre
  dans un enregistrement renvoye par nos services (Sage, SQL, invoice_service).
  C'est ce qui permet au filtrage residuel de fonctionner quelle que soit la
  provenance de la donnee.

- Relation.traversal : COMMENT on passe d'une entite a l'autre.
    filter  -> on interroge l'entite cible en filtrant sur un champ
    expand  -> l'entite cible est contenue dans le detail de la source
               (lignes de facture dans la facture) : il faut un READ
    project -> l'entite cible se deduit des donnees deja en memoire
    scan    -> il faudrait balayer tout le domaine source (tres couteux) :
               le planner refusera et le dira honnetement a l'utilisateur.

- find_path() : recherche automatique du chemin entre deux entites (BFS).
  C'est ce qui remplace les "if 'article' in question and 'client' in question".
"""

import unicodedata
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# Types de traversee
# --------------------------------------------------------------------------
TRAVERSAL_FILTER = "filter"
TRAVERSAL_EXPAND = "expand"
TRAVERSAL_PROJECT = "project"
TRAVERSAL_SCAN = "scan"


def normalize(text) -> str:
    """Minuscules sans accents : 'Réf. Générale' -> 'ref. generale'."""
    if text is None:
        return ""
    text = str(text)
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return stripped.lower().strip()


# --------------------------------------------------------------------------
# Structures
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class FieldDef:
    """Un champ metier, independant du nom technique Sage."""

    name: str
    sage_field: Optional[str] = None
    type: str = "string"          # string | code | date | number
    synonyms: Tuple[str, ...] = ()
    aliases: Tuple[str, ...] = ()

    def all_keys(self) -> List[str]:
        """Toutes les cles possibles dans un enregistrement renvoye."""
        keys: List[str] = [self.name]
        if self.sage_field:
            keys.append(self.sage_field)
        keys.extend(self.aliases)
        unique: List[str] = []
        for key in keys:
            if key and key not in unique:
                unique.append(key)
        return unique


@dataclass(frozen=True)
class EntityDef:
    """Une entite metier."""

    name: str
    label: str
    label_plural: str
    key_field: str
    fields: Dict[str, FieldDef]
    synonyms: Tuple[str, ...] = ()
    label_field: Optional[str] = None
    date_field: Optional[str] = None
    amount_field: Optional[str] = None
    quantity_field: Optional[str] = None

    def field(self, name: str) -> Optional[FieldDef]:
        return self.fields.get(name)


@dataclass(frozen=True)
class Relation:
    """Un lien oriente entre deux entites."""

    source: str
    target: str
    source_field: str
    target_field: str
    traversal: str
    label: str = ""
    cost: int = 1


# --------------------------------------------------------------------------
# ENTITES
# --------------------------------------------------------------------------
ENTITIES: Dict[str, EntityDef] = {

    "client": EntityDef(
        name="client",
        label="client",
        label_plural="clients",
        key_field="client_code",
        synonyms=("client", "clients", "customer", "tiers", "acheteur", "societe"),
        label_field="name",
        fields={
            "client_code": FieldDef(
                name="client_code", sage_field="BPCNUM", type="code",
                synonyms=("code client", "code", "numero client", "reference client"),
                aliases=("client_code", "BPCNUM", "BPR", "BPCINV", "code", "_id"),
            ),
            "name": FieldDef(
                name="name", sage_field="BPCNAM", type="string",
                synonyms=("nom", "raison sociale", "intitule", "designation"),
                aliases=("name", "BPCNAM", "nom", "bpcnam", "_name"),
            ),
            "city": FieldDef(
                name="city", sage_field="BPCCTY", type="string",
                synonyms=("ville", "localite", "commune"),
                aliases=("city", "BPCCTY", "ville", "bpccty"),
            ),
            "country": FieldDef(
                name="country", sage_field="BPCCRY", type="code",
                synonyms=("pays",),
                aliases=("country", "BPCCRY", "pays"),
            ),
        },
    ),

    "invoice": EntityDef(
        name="invoice",
        label="facture",
        label_plural="factures",
        key_field="invoice_number",
        synonyms=("facture", "factures", "facturation", "invoice", "invoices"),
        label_field="client_name",
        date_field="invoice_date",
        amount_field="amount_ati",
        fields={
            "invoice_number": FieldDef(
                name="invoice_number", sage_field="NUM", type="code",
                synonyms=("numero de facture", "numero", "reference facture", "num"),
                aliases=("invoice_number", "NUM", "numero", "_id"),
            ),
            "client_code": FieldDef(
                name="client_code", sage_field="BPCINV", type="code",
                synonyms=("client", "code client"),
                aliases=("client_code", "BPCINV", "BPR", "BPCNUM"),
            ),
            "client_name": FieldDef(
                name="client_name", sage_field="BPINAM", type="string",
                synonyms=("nom du client", "raison sociale"),
                aliases=("client_name", "BPINAM", "client", "_name"),
            ),
            "invoice_date": FieldDef(
                name="invoice_date", sage_field="INVDAT", type="date",
                synonyms=("date", "date de facture", "date facture", "emise", "emission"),
                aliases=("invoice_date", "INVDAT", "date", "_date"),
            ),
            "amount_ati": FieldDef(
                name="amount_ati", sage_field="INVATI", type="number",
                synonyms=("montant", "montant ttc", "ttc", "total", "prix"),
                aliases=("amount_ati", "INVATI", "ATI", "montant_ttc", "_amount"),
            ),
            "amount_net": FieldDef(
                name="amount_net", sage_field="INVNOT", type="number",
                synonyms=("montant ht", "ht", "hors taxes"),
                aliases=("amount_net", "INVNOT", "AMTNOT", "montant_ht"),
            ),
            "currency": FieldDef(
                name="currency", sage_field="CUR", type="code",
                synonyms=("devise", "monnaie"),
                aliases=("currency", "CUR", "devise", "_currency"),
            ),
            "site": FieldDef(
                name="site", sage_field="SALFCY", type="code",
                synonyms=("site", "etablissement"),
                aliases=("site", "SALFCY"),
            ),
        },
    ),

    "invoice_line": EntityDef(
        name="invoice_line",
        label="ligne de facture",
        label_plural="lignes de facture",
        key_field="item_code",
        synonyms=("ligne de facture", "lignes de facture", "ligne", "lignes", "detail"),
        label_field="item_label",
        quantity_field="quantity",
        fields={
            "invoice_number": FieldDef(
                name="invoice_number", sage_field="NUM", type="code",
                synonyms=("numero de facture",),
                aliases=("invoice_number", "NUM", "numero"),
            ),
            "client_code": FieldDef(
                name="client_code", sage_field="BPCINV", type="code",
                synonyms=("client",),
                aliases=("client_code", "BPCINV", "BPR"),
            ),
            "item_code": FieldDef(
                name="item_code", sage_field="ITMREF", type="code",
                synonyms=("article", "reference article", "code article"),
                aliases=("item_code", "ITMREF", "_id"),
            ),
            "item_label": FieldDef(
                name="item_label", sage_field="ITMDES", type="string",
                synonyms=("designation", "libelle"),
                aliases=("item_label", "ITMDES", "C2", "_name"),
            ),
            "quantity": FieldDef(
                name="quantity", sage_field="QTY", type="number",
                synonyms=("quantite", "quantites", "qte", "nombre", "volume"),
                aliases=("quantity", "QTY", "_quantity"),
            ),
            "unit_price": FieldDef(
                name="unit_price", sage_field="NETPRI", type="number",
                synonyms=("prix unitaire", "prix", "pu"),
                aliases=("unit_price", "NETPRI"),
            ),
            "invoice_date": FieldDef(
                name="invoice_date", sage_field="INVDAT", type="date",
                synonyms=("date",),
                aliases=("invoice_date", "INVDAT", "date"),
            ),
        },
    ),

    "product": EntityDef(
        name="product",
        label="article",
        label_plural="articles",
        key_field="item_code",
        synonyms=("article", "articles", "produit", "produits", "item", "items", "reference"),
        label_field="designation",
        # Un article n'a pas de quantite propre dans ITMMASTER : cette quantite
        # provient des lignes de facture projetees sur l'article. C'est elle
        # qui permet "en quelles quantites" sans regle specifique.
        quantity_field="quantity",
        fields={
            "item_code": FieldDef(
                name="item_code", sage_field="ITMREF", type="code",
                synonyms=("code article", "reference", "reference article"),
                aliases=("item_code", "ITMREF", "_id"),
            ),
            "designation": FieldDef(
                name="designation", sage_field="C2", type="string",
                synonyms=("designation", "libelle", "nom", "description"),
                aliases=("designation", "C2", "ITMDES", "DES1AXX", "_name"),
            ),
            "category": FieldDef(
                name="category", sage_field="TCLCOD", type="code",
                synonyms=("categorie", "famille", "type d'article"),
                aliases=("category", "TCLCOD"),
            ),
            "status": FieldDef(
                name="status", sage_field="ITMSTA", type="code",
                synonyms=("statut", "etat"),
                aliases=("status", "ITMSTA"),
            ),
            "ean": FieldDef(
                name="ean", sage_field="EANCOD", type="code",
                synonyms=("code barre", "ean"),
                aliases=("ean", "EANCOD"),
            ),
            "quantity": FieldDef(
                name="quantity", sage_field="QTY", type="number",
                synonyms=("quantite", "quantites", "qte"),
                aliases=("quantity", "QTY", "_quantity"),
            ),
        },
    ),

    "contract": EntityDef(
        name="contract",
        label="contrat de service",
        label_plural="contrats de service",
        key_field="contract_number",
        synonyms=("contrat", "contrats", "contract", "abonnement", "maintenance"),
        label_field="contract_name",
        date_field="start_date",
        amount_field="amount",
        fields={
            "contract_number": FieldDef(
                name="contract_number", sage_field="CONNUM", type="code",
                synonyms=("numero de contrat", "numero", "reference contrat"),
                aliases=("contract_number", "CONNUM", "_id"),
            ),
            "contract_name": FieldDef(
                name="contract_name", sage_field="CONNAM", type="string",
                synonyms=("nom du contrat", "libelle", "intitule"),
                aliases=("contract_name", "CONNAM", "_name"),
            ),
            "client_code": FieldDef(
                name="client_code", sage_field="CONBPC", type="code",
                synonyms=("client", "code client"),
                aliases=("client_code", "CONBPC", "BPCNUM"),
            ),
            "start_date": FieldDef(
                name="start_date", sage_field="CONSTRDAT", type="date",
                synonyms=("date de debut", "debut", "demarrage", "signature"),
                aliases=("start_date", "CONSTRDAT", "_date"),
            ),
            "end_date": FieldDef(
                name="end_date", sage_field="CONENDDAT", type="date",
                synonyms=(
                    "date de fin", "fin", "expiration", "expirent", "expire",
                    "echeance", "terme", "se terminent", "finissent",
                ),
                aliases=("end_date", "CONENDDAT", "_date_end"),
            ),
            "amount": FieldDef(
                name="amount", sage_field="CONAMT", type="number",
                synonyms=("montant", "valeur", "prix"),
                aliases=("amount", "CONAMT", "_amount"),
            ),
            "currency": FieldDef(
                name="currency", sage_field="CUR", type="code",
                synonyms=("devise",),
                aliases=("currency", "CUR", "_currency"),
            ),
            "category": FieldDef(
                name="category", sage_field="CONCAT", type="code",
                synonyms=("categorie", "type de contrat"),
                aliases=("category", "CONCAT"),
            ),
            "next_invoice_date": FieldDef(
                name="next_invoice_date", sage_field="NEXINVDAT", type="date",
                synonyms=("prochaine facturation", "prochaine facture"),
                aliases=("next_invoice_date", "NEXINVDAT"),
            ),
        },
    ),

    # Declare des maintenant : le jour ou WSSTOCK repondra, il n'y aura
    # rien d'autre a ecrire que capabilities.py (available=True).
    "stock": EntityDef(
        name="stock",
        label="stock",
        label_plural="stocks",
        key_field="item_code",
        synonyms=("stock", "stocks", "inventaire", "disponible", "disponibilite",
                  "ligne de stock", "lignes de stock", "en stock"),
        quantity_field="quantity",
        fields={
            "item_code": FieldDef(
                name="item_code", sage_field="ITMREF", type="code",
                synonyms=("article", "code article"),
                aliases=("item_code", "ITMREF", "_id"),
            ),
            "site": FieldDef(
                name="site", sage_field="STOFCY", type="code",
                synonyms=("site", "depot", "magasin", "entrepot"),
                aliases=("site", "STOFCY"),
            ),
            "quantity": FieldDef(
                name="quantity", sage_field="QTYSTU", type="number",
                synonyms=("quantite", "qte", "stock disponible", "quantite en stock"),
                aliases=("quantity", "QTYSTU", "QTY", "_quantity"),
            ),
            # Colonnes usuelles de la table STOCK. Elles ne s'affichent que
            # si WSST les renvoie reellement (aucune valeur inventee).
            "unit": FieldDef(
                name="unit", sage_field="STU", type="code",
                synonyms=("unite", "unite de stock"),
                aliases=("unit", "STU"),
            ),
            "lot": FieldDef(
                name="lot", sage_field="LOT", type="code",
                synonyms=("lot", "numero de lot"),
                aliases=("lot", "LOT"),
            ),
            "status": FieldDef(
                name="status", sage_field="STA", type="code",
                synonyms=("statut", "qualite"),
                aliases=("status", "STA"),
            ),
            "location": FieldDef(
                name="location", sage_field="LOC", type="code",
                synonyms=("emplacement", "localisation"),
                aliases=("location", "LOC"),
            ),
        },
    ),

    # ----------------------------------------------------- FOURNISSEUR
    # Champs alignes sur ce que WSF renvoie reellement (describe_ws.py
    # du 20/08) : le pays est CRY et la ville CTY, PAS BPSCRY / BPSCTY.
    # "tiers" est DELIBEREMENT absent des synonymes : c'est deja un
    # synonyme de client, l'ajouter ici rendrait "les tiers" ambigu et
    # reproduirait le bug de routage de "lignes de stock".
    "supplier": EntityDef(
        name="supplier",
        label="fournisseur",
        label_plural="fournisseurs",
        key_field="supplier_code",
        label_field="name",
        synonyms=("fournisseur", "fournisseurs", "supplier", "suppliers",
                  "prestataire", "prestataires", "sous traitant",
                  "sous traitants"),
        fields={
            "supplier_code": FieldDef(
                name="supplier_code", sage_field="BPSNUM", type="code",
                synonyms=("code fournisseur", "numero fournisseur",
                          "reference fournisseur", "code"),
                aliases=("supplier_code", "BPSNUM", "_id"),
            ),
            "name": FieldDef(
                name="name", sage_field="BPSNAM", type="string",
                synonyms=("nom", "raison sociale", "intitule", "designation"),
                aliases=("name", "BPSNAM", "BPRNAM", "nom", "_name"),
            ),
            "short_name": FieldDef(
                name="short_name", sage_field="BPSSHO", type="string",
                synonyms=("intitule court", "nom court", "abrege"),
                aliases=("short_name", "BPSSHO", "BPRSHO"),
            ),
            "supplier_type": FieldDef(
                name="supplier_type", sage_field="BPSTYP", type="code",
                synonyms=("type de fournisseur", "type fournisseur", "type"),
                aliases=("supplier_type", "BPSTYP"),
            ),
            "country": FieldDef(
                name="country", sage_field="CRY", type="code",
                synonyms=("pays",),
                aliases=("country", "CRY", "pays"),
            ),
            "city": FieldDef(
                name="city", sage_field="CTY", type="string",
                synonyms=("ville", "localite", "commune"),
                aliases=("city", "CTY", "ville"),
            ),
            "category": FieldDef(
                name="category", sage_field="BSGCOD", type="code",
                synonyms=("categorie", "famille"),
                aliases=("category", "BSGCOD"),
            ),
            "phone": FieldDef(
                name="phone", sage_field="TEL", type="string",
                synonyms=("telephone", "tel", "numero de telephone"),
                aliases=("phone", "TEL", "XTEL1"),
            ),
            "website": FieldDef(
                name="website", sage_field="WEB", type="string",
                synonyms=("site internet", "site web", "adresse internet"),
                aliases=("website", "WEB"),
            ),
            "vat_number": FieldDef(
                name="vat_number", sage_field="EECNUM", type="code",
                synonyms=("numero de tva", "tva", "tva intracommunautaire"),
                aliases=("vat_number", "EECNUM", "VATNO"),
            ),
            "address": FieldDef(
                name="address", sage_field="BPAADDLIG", type="string",
                synonyms=("adresse", "rue"),
                aliases=("address", "BPAADDLIG"),
            ),
        },
    ),

    # ------------------------------------------------ COMMANDE DE VENTE
    # Les 7 premiers champs sont ceux de la liste WSCO. Les suivants ne
    # sortent que par lecture unitaire (montant, nom du client, devise,
    # etat commande, site) : ils sont declares ici pour que la fiche
    # detaillee et l'enrichissement sachent les nommer.
    "sales_order": EntityDef(
        name="sales_order",
        label="commande",
        label_plural="commandes",
        key_field="order_number",
        label_field="client_name",
        date_field="order_date",
        amount_field="amount_ati",
        synonyms=("commande", "commandes", "order", "orders",
                  "bon de commande", "bons de commande",
                  "commande client", "commandes clients",
                  "commande de vente", "commandes de vente"),
        fields={
            "order_number": FieldDef(
                name="order_number", sage_field="SOHNUM", type="code",
                synonyms=("numero de commande", "numero", "no commande",
                          "reference commande"),
                aliases=("order_number", "SOHNUM", "numero", "_id"),
            ),
            "client_code": FieldDef(
                name="client_code", sage_field="BPCORD", type="code",
                synonyms=("client", "code client", "client commande"),
                aliases=("client_code", "BPCORD", "BPCNUM"),
            ),
            "client_name": FieldDef(
                name="client_name", sage_field="BPCNAM", type="string",
                synonyms=("nom du client", "raison sociale"),
                aliases=("client_name", "BPCNAM", "_name"),
            ),
            "order_date": FieldDef(
                name="order_date", sage_field="ORDDAT", type="date",
                synonyms=("date", "date de commande", "date commande",
                          "passee", "commandee"),
                aliases=("order_date", "ORDDAT", "date", "_date"),
            ),
            "customer_ref": FieldDef(
                name="customer_ref", sage_field="CUSORDREF", type="string",
                synonyms=("reference client", "reference externe", "reference"),
                aliases=("customer_ref", "CUSORDREF"),
            ),
            "sales_rep": FieldDef(
                name="sales_rep", sage_field="REP", type="code",
                synonyms=("representant", "commercial", "vendeur"),
                aliases=("sales_rep", "REP", "REP1"),
            ),
            "delivery_status": FieldDef(
                name="delivery_status", sage_field="DLVSTA", type="code",
                synonyms=("etat de livraison", "statut de livraison",
                          "livraison", "livree", "livrees"),
                aliases=("delivery_status", "DLVSTA"),
            ),
            "postal_code": FieldDef(
                name="postal_code", sage_field="POSCOD", type="code",
                synonyms=("code postal", "cp"),
                aliases=("postal_code", "POSCOD"),
            ),
            # --- hors liste : disponibles apres lecture unitaire ---
            "amount_ati": FieldDef(
                name="amount_ati", sage_field="ORDINVATI", type="number",
                synonyms=("montant", "montant ttc", "total", "ttc",
                          "combien"),
                aliases=("amount_ati", "ORDINVATI", "montant", "_amount"),
            ),
            "amount_net": FieldDef(
                name="amount_net", sage_field="ORDINVNOT", type="number",
                synonyms=("montant hors taxe", "hors taxe", "ht"),
                aliases=("amount_net", "ORDINVNOT", "ORDNOT"),
            ),
            "currency": FieldDef(
                name="currency", sage_field="CUR", type="code",
                synonyms=("devise", "monnaie"),
                aliases=("currency", "CUR", "devise", "_currency"),
            ),
            "order_status": FieldDef(
                name="order_status", sage_field="ORDSTA", type="code",
                synonyms=("etat de la commande", "statut", "etat"),
                aliases=("order_status", "ORDSTA"),
            ),
            "site": FieldDef(
                name="site", sage_field="SALFCY", type="code",
                synonyms=("site", "site de vente", "etablissement"),
                aliases=("site", "SALFCY"),
            ),
            "ship_date": FieldDef(
                name="ship_date", sage_field="SHIDAT", type="date",
                synonyms=("date d expedition", "expedition", "date de livraison"),
                aliases=("ship_date", "SHIDAT", "_date_end"),
            ),
        },
    ),
}


# --------------------------------------------------------------------------
# RELATIONS (graphe oriente)
# --------------------------------------------------------------------------
RELATIONS: List[Relation] = [
    Relation("client", "invoice", "client_code", "client_code",
             TRAVERSAL_FILTER, "factures du client", cost=2),
    Relation("invoice", "client", "client_code", "client_code",
             TRAVERSAL_FILTER, "client de la facture", cost=1),

    Relation("invoice", "invoice_line", "invoice_number", "invoice_number",
             TRAVERSAL_EXPAND, "lignes de la facture", cost=3),
    Relation("invoice_line", "invoice", "invoice_number", "invoice_number",
             TRAVERSAL_FILTER, "facture de la ligne", cost=1),

    Relation("invoice_line", "product", "item_code", "item_code",
             TRAVERSAL_PROJECT, "article de la ligne", cost=1),
    # Retrouver les lignes a partir d'un article imposerait de lire TOUTES
    # les factures de Sage : refuse par le planner, explique a l'utilisateur.
    Relation("product", "invoice_line", "item_code", "item_code",
             TRAVERSAL_SCAN, "ventes de l'article", cost=99),

    Relation("client", "contract", "client_code", "client_code",
             TRAVERSAL_FILTER, "contrats du client", cost=2),
    Relation("contract", "client", "client_code", "client_code",
             TRAVERSAL_FILTER, "client du contrat", cost=1),

    Relation("product", "stock", "item_code", "item_code",
             TRAVERSAL_FILTER, "stock de l'article", cost=2),
    Relation("stock", "product", "item_code", "item_code",
             TRAVERSAL_FILTER, "article du stock", cost=1),

    # La liste WSCO renvoie BPCORD : le rebond client -> commandes est
    # donc filtrable cote Sage, exactement comme client -> factures.
    Relation("client", "sales_order", "client_code", "client_code",
             TRAVERSAL_FILTER, "commandes du client", cost=2),
    Relation("sales_order", "client", "client_code", "client_code",
             TRAVERSAL_FILTER, "client de la commande", cost=1),

    # AUCUNE relation pour "supplier" : un fournisseur se relie aux
    # factures d'achat (objet PIH) ou aux commandes d'achat (POH), et
    # aucun des deux n'est publie. Declarer un chemin vers un objet
    # inexistant produirait un plan valide qui echoue a l'execution.
]


# --------------------------------------------------------------------------
# API du modele
# --------------------------------------------------------------------------
def get_entity(name) -> Optional[EntityDef]:
    if name is None:
        return None
    if isinstance(name, EntityDef):
        return name
    return ENTITIES.get(str(getattr(name, "value", name)))


def entity_names() -> List[str]:
    return list(ENTITIES.keys())


def resolve_field(entity_name: str, token: str) -> Optional[FieldDef]:
    """Retrouve un champ par son nom, son nom Sage ou un synonyme."""
    entity = get_entity(entity_name)
    if entity is None or not token:
        return None

    wanted = normalize(token)

    for field_def in entity.fields.values():
        if normalize(field_def.name) == wanted:
            return field_def
        if field_def.sage_field and normalize(field_def.sage_field) == wanted:
            return field_def
        for alias in field_def.aliases:
            if normalize(alias) == wanted:
                return field_def

    for field_def in entity.fields.values():
        for synonym in field_def.synonyms:
            if normalize(synonym) == wanted:
                return field_def

    # Correspondance partielle en dernier recours ("date de fin du contrat")
    best: Optional[FieldDef] = None
    best_len = 0
    for field_def in entity.fields.values():
        for synonym in field_def.synonyms:
            norm = normalize(synonym)
            if norm and norm in wanted and len(norm) > best_len:
                best, best_len = field_def, len(norm)
    return best


def entity_from_token(token: str) -> Optional[str]:
    """'les factures' -> 'invoice'."""
    wanted = normalize(token)
    if not wanted:
        return None
    for name, entity in ENTITIES.items():
        if wanted == normalize(name) or wanted == normalize(entity.label):
            return name
        for synonym in entity.synonyms:
            if wanted == normalize(synonym):
                return name
    return None


def entities_mentioned(text: str) -> List[str]:
    """Toutes les entites citees dans une phrase, dans l'ordre d'apparition."""
    haystack = normalize(text)
    # (position, -longueur du libelle reconnu, entite) : a position egale, le
    # libelle LE PLUS LONG gagne. "lignes de stock" doit donc l'emporter sur
    # le simple "lignes" de la ligne de facture, sans regle par phrase.
    found: List[Tuple[int, int, str]] = []
    for name, entity in ENTITIES.items():
        best: Optional[Tuple[int, int]] = None
        for token in (name, entity.label, entity.label_plural) + entity.synonyms:
            norm = normalize(token)
            if not norm:
                continue
            index = haystack.find(norm)
            if index >= 0:
                candidate = (index, -len(norm))
                if best is None or candidate < best:
                    best = candidate
        if best is not None:
            found.append((best[0], best[1], name))
    found.sort()
    return [name for _, _, name in found]


def relations_from(entity_name: str) -> List[Relation]:
    return [r for r in RELATIONS if r.source == entity_name]


def get_relation(source: str, target: str) -> Optional[Relation]:
    for relation in RELATIONS:
        if relation.source == source and relation.target == target:
            return relation
    return None


def find_path(source: str, target: str, allow_scan: bool = False) -> Optional[List[Relation]]:
    """
    Plus court chemin entre deux entites (BFS).

    Les traversees 'scan' sont exclues par defaut : elles existent dans le
    graphe pour pouvoir EXPLIQUER pourquoi la question est trop couteuse,
    pas pour etre executees.
    """
    if source == target:
        return []
    if get_entity(source) is None or get_entity(target) is None:
        return None

    queue = deque([(source, [])])
    seen = {source}
    while queue:
        current, path = queue.popleft()
        for relation in relations_from(current):
            if relation.traversal == TRAVERSAL_SCAN and not allow_scan:
                continue
            if relation.target in seen:
                continue
            new_path = path + [relation]
            if relation.target == target:
                return new_path
            seen.add(relation.target)
            queue.append((relation.target, new_path))
    return None


def describe_graph() -> str:
    """Utilitaire de mise au point / soutenance."""
    lines = ["Entites : " + ", ".join(sorted(ENTITIES))]
    for relation in RELATIONS:
        lines.append(
            "  {0} --{1}--> {2}  ({3})".format(
                relation.source, relation.traversal, relation.target, relation.label
            )
        )
    return "\n".join(lines)
