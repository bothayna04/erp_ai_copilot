"""
SOAP Tool - Interface haut niveau pour le pipeline.

- Factures  : WSSIH / WSPIH via InvoiceSoapService (inchange)
- Autres domaines : GenericSoapService pilote par app/domain/catalog.py
"""

import os
import logging
from typing import Dict, Any, List, Optional

from app.infrastructure.soap.sage_soap_client import SageX3SoapClient
from app.infrastructure.soap.invoice_service import InvoiceSoapService
from app.infrastructure.soap.generic_service import GenericSoapService
from app.domain.catalog import get_spec

logger = logging.getLogger("erp_copilot.soap_tool")

# --- Singletons lazy-loading ---
_soap_client: Optional[SageX3SoapClient] = None
_invoice_service: Optional[InvoiceSoapService] = None
_generic_service: Optional[GenericSoapService] = None


def _get_client() -> SageX3SoapClient:
    """Cree (une seule fois) le client SOAP partage."""
    global _soap_client
    if _soap_client is None:
        base_url = os.getenv("SAGE_X3_URL", "http://192.168.254.131:8124")
        username = os.getenv("SAGE_USER", "admin")
        password = os.getenv("SAGE_PASSWORD", "admin")
        logger.info("Initialisation du client SOAP Sage X3...")
        _soap_client = SageX3SoapClient(
            base_url=base_url,
            username=username,
            password=password,
        )
    return _soap_client


def _get_invoice_service() -> InvoiceSoapService:
    """Initialise le service factures de maniere lazy."""
    global _invoice_service
    if _invoice_service is None:
        _invoice_service = InvoiceSoapService(soap_client=_get_client(), pool="PWS")
    return _invoice_service


def _get_generic_service() -> GenericSoapService:
    """Initialise le service generique (articles, contrats, stocks...)."""
    global _generic_service
    if _generic_service is None:
        _generic_service = GenericSoapService(soap_client=_get_client(), pool="PWS")
    return _generic_service


# ===========================================================
# FACTURES (inchange)
# ===========================================================

def get_invoice(number: str, invoice_type: str = "client") -> Optional[Dict[str, Any]]:
    """Recupere une facture par son numero via SOAP."""
    try:
        return _get_invoice_service().get_invoice(number, invoice_type=invoice_type)
    except Exception:
        logger.exception(f"SOAP Tool - get_invoice({number}) echoue.")
        raise


def list_invoices(invoice_type: str = "client", limit: int = 50) -> List[Dict[str, Any]]:
    """Liste les factures via SOAP."""
    try:
        return _get_invoice_service().get_all_invoices(
            invoice_type=invoice_type, list_size=limit
        )
    except Exception:
        logger.exception("SOAP Tool - list_invoices() echoue.")
        raise


def search_invoices_by_client(
    code: str, invoice_type: str = "client", limit: int = 50
) -> List[Dict[str, Any]]:
    """Recherche les factures d'un client / fournisseur."""
    try:
        return _get_invoice_service().search_invoices_by_client(
            client_code=code, invoice_type=invoice_type, list_size=limit
        )
    except Exception:
        logger.exception(f"SOAP Tool - search_invoices_by_client({code}) echoue.")
        raise


def get_customer_invoices(code: str) -> List[Dict[str, Any]]:
    """Alias pour les factures clients."""
    return search_invoices_by_client(code, invoice_type="client")


def get_supplier_invoices(code: str) -> List[Dict[str, Any]]:
    """Alias pour les factures fournisseurs."""
    return search_invoices_by_client(code, invoice_type="supplier")


# ===========================================================
# DOMAINES GENERIQUES (articles, contrats, stocks, ...)
# ===========================================================

def get_object(entity: str, key_value: str) -> Optional[Dict[str, Any]]:
    """Lecture d'un enregistrement par sa cle, quel que soit le domaine."""
    return _get_generic_service().get_one(entity, key_value)


def list_objects(entity: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Liste les enregistrements d'un domaine."""
    return _get_generic_service().list_all(entity, limit=limit)


def search_objects(
    entity: str, filters: Dict[str, Any], limit: int = 50
) -> List[Dict[str, Any]]:
    """Recherche filtree dans un domaine."""
    return _get_generic_service().search(entity, filters or {}, limit=limit)


# ===========================================================
# FORMATAGE
# ===========================================================

def format_invoice_for_llm(invoice: Dict[str, Any]) -> str:
    """Formate une facture en texte lisible pour le LLM."""
    if not invoice:
        return "Facture non trouvee."

    lines = [
        f"Facture n {invoice.get('numero', 'N/A')}",
        f"Client : {invoice.get('client', 'N/A')} ({invoice.get('client_code', '')})",
        f"Date : {invoice.get('date', 'N/A')}",
        f"Montant HT : {invoice.get('montant_ht', '0.00')} {invoice.get('devise', '')}",
        f"Montant TTC : {invoice.get('montant_ttc', '0.00')} {invoice.get('devise', '')}",
        f"Site : {invoice.get('site', 'N/A')}",
    ]

    detail_lines = invoice.get("lignes", [])
    if detail_lines:
        lines.append(f"\nLignes de facture ({len(detail_lines)}) :")
        for i, line in enumerate(detail_lines[:10], 1):
            ref = line.get("ITMREF", "N/A")
            desc = line.get("ITMDES", "N/A")
            qty = line.get("QTY", 0)
            price = line.get("NETPRI", 0)
            lines.append(f"  {i}. {ref} - {desc} | Qte: {qty} | PU: {price}")
        if len(detail_lines) > 10:
            lines.append(f"  ... et {len(detail_lines) - 10} autres lignes")

    return "\n".join(lines)


def format_invoices_list(invoices: List[Dict[str, Any]]) -> str:
    """Formate une liste de factures en texte pour le LLM."""
    if not invoices:
        return "Aucune facture trouvee."

    lines = [f"{len(invoices)} facture(s) trouvee(s)\n"]
    for i, inv in enumerate(invoices[:20], 1):
        client = inv.get("client", inv.get("client_code", "N/A"))
        lines.append(
            f"{i}. {inv.get('numero', 'N/A')} | {client} | "
            f"{inv.get('montant_ttc', '0.00')} {inv.get('devise', '')} | "
            f"{inv.get('date', 'N/A')}"
        )
    if len(invoices) > 20:
        lines.append(f"\n... et {len(invoices) - 20} autres factures.")
    return "\n".join(lines)


def format_objects_list(entity: str, records: List[Dict[str, Any]]) -> str:
    """Formate une liste generique (articles, contrats, stocks...)."""
    spec = get_spec(entity)
    label = spec.label_plural if spec else entity

    if not records:
        return f"Aucun resultat pour les {label}."

    lines = [f"{len(records)} {label} trouve(s)\n"]
    for i, rec in enumerate(records[:20], 1):
        parts = [str(rec.get("_id", ""))]
        if rec.get("_name"):
            parts.append(str(rec["_name"]))
        if rec.get("_quantity") not in (None, ""):
            parts.append(f"Qte: {rec['_quantity']}")
        if rec.get("_amount") not in (None, ""):
            parts.append(f"{rec['_amount']} {rec.get('_currency', '')}".strip())
        if rec.get("_date"):
            parts.append(str(rec["_date"]))
        lines.append(f"{i}. " + " | ".join(p for p in parts if p))

    if len(records) > 20:
        lines.append(f"\n... et {len(records) - 20} autres.")
    return "\n".join(lines)
