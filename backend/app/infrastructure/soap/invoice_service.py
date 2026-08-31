"""
Service métier pour la gestion des factures via SOAP Sage X3.
"""

import logging
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from .sage_soap_client import SageX3SoapClient
from .xml_parser import SageXmlParser

logger = logging.getLogger("erp_copilot.invoice_service")


class InvoiceSoapService:
    INVOICE_TYPES = {
        "client": "WSSIH",
        "supplier": "WSPIH",
        "fournisseur": "WSPIH",
        "vente": "WSSIH",
        "achat": "WSPIH",
    }

    def __init__(self, soap_client: SageX3SoapClient, pool: str = "PWS"):
        self.soap = soap_client
        self.pool = pool

    def _resolve_public_name(self, invoice_type: str) -> str:
        resolved = self.INVOICE_TYPES.get(invoice_type.lower())
        if not resolved:
            logger.warning(
                f"Type '{invoice_type}' inconnu, fallback sur WSSIH"
            )
            return "WSSIH"
        return resolved

    def _format_and_log(self, data: Dict[str, Any]) -> Dict[str, Any]:
        formatted = SageXmlParser.to_copilot_format(data)
        logger.info("=== PARSED INVOICE ===")
        logger.info(f"numero={formatted.get('numero', 'N/A')}")
        logger.info(
            f"client={formatted.get('client', 'N/A')} ({formatted.get('client_code', '')})"
        )
        logger.info(
            f"montant={formatted.get('montant_ttc', '0.00')} {formatted.get('devise', '')}"
        )

        # Affichage des lignes pour contrôle du filtrage dans les logs
        lines = formatted.get("lignes", [])
        logger.info(f"===== LIGNES CONSERVÉES ({len(lines)}) =====")
        for i, line in enumerate(lines):
            ref = line.get("ITMREF") or line.get("ITMDES") or "N/A"
            qty = line.get("QTY") or line.get("QTYSTU") or 0
            price = (
                line.get("NETPRI")
                or line.get("GROPRI")
                or line.get("PRI")
                or 0.0
            )
            logger.info(f"  [{i}] Réf: {ref} | Qté: {qty} | Prix: {price}")
        logger.info("===================")

        return formatted

    def _parse_result(self, result: Any, is_list: bool = False) -> Any:
        """Factorise la transformation du résultat SOAP en dictionnaire

        exploitable par le LLM.
        """
        root = self.soap.parse_result_xml(result)
        if root is None:
            return [] if is_list else None

        xml_str = ET.tostring(root, encoding="unicode")
        parsed = SageXmlParser.parse_result(xml_str)

        logger.debug(f"Résultat parsé brut: {parsed}")

        if is_list:
            lines = parsed.get("lines", [])
            if lines:
                return [self._format_and_log(line) for line in lines]

            if parsed.get("header"):
                return [self._format_and_log(parsed)]

            return []
        else:
            return self._format_and_log(parsed)

    def get_invoice(
        self, num_invoice: str, invoice_type: str = "client"
    ) -> Optional[Dict[str, Any]]:
        public_name = self._resolve_public_name(invoice_type)
        object_keys = [{"key": "NUM", "value": num_invoice}]

        result = self.soap.call_read(
            pool=self.pool, public_name=public_name, object_keys=object_keys
        )
        return self._parse_result(result, is_list=False)

    def get_all_invoices(
        self, invoice_type: str = "client", list_size: int = 200
    ) -> List[Dict[str, Any]]:
        public_name = self._resolve_public_name(invoice_type)

        result = self.soap.call_query(
            pool=self.pool, public_name=public_name, list_size=list_size
        )
        return self._parse_result(result, is_list=True)

    def search_invoices_by_client(
        self,
        client_code: str,
        invoice_type: str = "client",
        list_size: int = 200,
    ) -> List[Dict[str, Any]]:
        public_name = self._resolve_public_name(invoice_type)
        key_name = "BPSINV" if public_name.upper() == "WSPIH" else "BPCINV"
        object_keys = [{"key": key_name, "value": client_code}]
        result = self.soap.call_query(
            pool=self.pool,
            public_name=public_name,
            object_keys=object_keys,
            list_size=list_size,
        )
        return self._parse_result(result, is_list=True)