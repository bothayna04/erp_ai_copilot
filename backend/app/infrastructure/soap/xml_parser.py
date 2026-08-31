"""
Parseur XML SOAP Sage X3 -> Dictionnaire Python.

Deux modes :
1. parse_result()  : mode FACTURES (filtre metier NUM / ITMREF conserve)
2. parse_records() : mode GENERIQUE (aucun filtre) pour WSART, WSCONT,
   WSSTOCK et tous les futurs domaines. Sans lui, les enregistrements sans
   NUM (articles, contrats, stocks) etaient supprimes silencieusement et le
   Copilot affichait "Aucune donnee trouvee" malgre un status=1.
"""

import logging
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

logger = logging.getLogger("erp_copilot.xml_parser")


class SageXmlParser:
    """
    Parse les reponses XML de Sage X3 et les transforme
    en dictionnaires Python exploitables par l'ERP AI Copilot.
    """

    @staticmethod
    def _parse_float(value: Any) -> float:
        """Convertit de maniere securisee une valeur texte/numerique en float."""
        try:
            return float(str(value).replace(",", "."))
        except (ValueError, TypeError):
            return 0.0

    @classmethod
    def is_valid_line(cls, line: Dict[str, Any]) -> bool:
        """
        Verifie qu'une ligne correspond a une ligne d'article (mode read).
        """
        article = str(line.get("ITMREF") or "").strip()
        designation = str(line.get("ITMDES") or "").strip()

        quantity = cls._parse_float(line.get("QTY") or line.get("QTYSTU"))
        price = cls._parse_float(line.get("NETPRI") or line.get("GROPRI") or line.get("PRI"))

        return bool(article or designation or quantity > 0 or price > 0)

    @staticmethod
    def is_valid_invoice_record(line: Dict[str, Any]) -> bool:
        """
        Verifie qu'une ligne correspond a un enregistrement de facture (query).
        """
        invoice_number = str(line.get("NUM") or line.get("INVNUM") or "").strip()
        return bool(invoice_number)

    @staticmethod
    def _extract_fields(parent: ET.Element) -> Dict[str, Any]:
        """
        Extrait et type tous les champs <FLD> contenus dans un element XML.
        """
        fields: Dict[str, Any] = {}

        for field in parent.iter("FLD"):
            name = field.get("NAME") or field.get("ID")
            if not name:
                continue

            field_type = (field.get("TYPE") or "string").lower()
            val_str = field.text.strip() if field.text else ""

            if field_type in ("int", "integer", "short"):
                try:
                    fields[name] = int(val_str)
                except (ValueError, TypeError):
                    fields[name] = val_str

            elif field_type in ("decimal", "float", "double", "real"):
                try:
                    fields[name] = float(val_str.replace(",", "."))
                except (ValueError, TypeError):
                    fields[name] = val_str

            elif field_type == "boolean":
                fields[name] = val_str.upper() in ("1", "TRUE", "YES")

            else:
                fields[name] = val_str

        return fields

    # ------------------------------------------------------------------
    # MODE FACTURES (inchange)
    # ------------------------------------------------------------------
    @classmethod
    def parse_result(cls, xml_string: str) -> Dict[str, Any]:
        """
        Parse le XML brut retourne par Sage X3 (mode factures, avec filtres).
        """
        try:
            root = ET.fromstring(xml_string)
        except ET.ParseError as error:
            logger.error("XML Sage X3 invalide : %s", error)
            raise

        result: Dict[str, Any] = {
            "header": {},
            "lines": [],
            "raw": xml_string,
        }

        # 1. Groupes d'en-tete (GRP)
        for group in root.iter("GRP"):
            group_name = group.get("ID") or group.get("NAME") or "UNKNOWN"
            fields = cls._extract_fields(group)

            if group_name not in result["header"]:
                result["header"][group_name] = fields
            else:
                result["header"][group_name].update(fields)

        # 2. Lignes contenues dans des tables (TAB)
        for table in root.iter("TAB"):
            table_name = table.get("ID") or table.get("NAME") or "LINES"

            for line_element in table.findall("LIN"):
                line = cls._extract_fields(line_element)
                logger.debug("LIGNE BRUTE (TAB) : %s", line)

                is_invoice = cls.is_valid_invoice_record(line)
                is_article = cls.is_valid_line(line)

                if not is_invoice and not is_article:
                    logger.debug("Ligne ignoree (ni facture ni article) : %s", line)
                    continue

                line["_tab"] = table_name
                result["lines"].append(line)

        # 3. Lignes directes sous RESULT (Query Sage X3)
        if not result["lines"]:
            for line_element in root.findall("LIN"):
                line = cls._extract_fields(line_element)
                logger.debug("LIGNE BRUTE (RESULT) : %s", line)

                if not cls.is_valid_invoice_record(line):
                    logger.debug("Enregistrement ignore (NUM absent) : %s", line)
                    continue

                line["_tab"] = "RESULT"
                result["lines"].append(line)

        # 4. Fallback si aucun groupe/ligne explicite
        if not result["header"] and not result["lines"]:
            direct_fields = cls._extract_fields(root)
            if direct_fields:
                result["header"]["DIRECT"] = direct_fields

        logger.info(
            "XML parse : %s enregistrement(s), %s groupe(s)",
            len(result["lines"]),
            len(result["header"]),
        )

        return result

    # ------------------------------------------------------------------
    # MODE GENERIQUE (nouveau) - AUCUN filtre metier
    # ------------------------------------------------------------------
    @classmethod
    def parse_records(cls, xml_string: str) -> Dict[str, Any]:
        """
        Parse le XML de n'importe quel web service Sage X3, SANS filtre.

        A utiliser pour WSART (ITM), WSCONT (CONT), WSSTOCK (ST3) et tout
        futur domaine : ces enregistrements n'ont ni NUM ni QTY et etaient
        rejetes par parse_result().
        """
        try:
            root = ET.fromstring(xml_string)
        except ET.ParseError as error:
            logger.error("XML Sage X3 invalide : %s", error)
            raise

        result: Dict[str, Any] = {
            "header": {},
            "lines": [],
            "raw": xml_string,
        }

        # 1. Groupes d'en-tete (GRP) - cas d'une lecture unitaire
        for group in root.iter("GRP"):
            group_name = group.get("ID") or group.get("NAME") or "UNKNOWN"
            fields = cls._extract_fields(group)
            if group_name not in result["header"]:
                result["header"][group_name] = fields
            else:
                result["header"][group_name].update(fields)

        # 2. Lignes dans des tables (TAB) - AUCUN filtre
        for table in root.iter("TAB"):
            table_name = table.get("ID") or table.get("NAME") or "LINES"
            for line_element in table.findall("LIN"):
                line = cls._extract_fields(line_element)
                if not line:
                    continue
                line["_tab"] = table_name
                result["lines"].append(line)

        # 3. Lignes directes sous RESULT - AUCUN filtre
        if not result["lines"]:
            for line_element in root.findall("LIN"):
                line = cls._extract_fields(line_element)
                if not line:
                    continue
                line["_tab"] = "RESULT"
                result["lines"].append(line)

        # 3bis. Certaines publications imbriquent les LIN plus profondement
        if not result["lines"]:
            for line_element in root.iter("LIN"):
                line = cls._extract_fields(line_element)
                if not line:
                    continue
                line["_tab"] = "RESULT"
                result["lines"].append(line)

        # 4. Fallback
        if not result["header"] and not result["lines"]:
            direct_fields = cls._extract_fields(root)
            if direct_fields:
                result["header"]["DIRECT"] = direct_fields

        logger.info(
            "XML generique parse : %s enregistrement(s), %s groupe(s)",
            len(result["lines"]),
            len(result["header"]),
        )
        return result

    @staticmethod
    def flatten_header(parsed_result: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fusionne tous les groupes d'en-tete GRP dans un seul dictionnaire plat.
        """
        flat: Dict[str, Any] = {}
        for fields in parsed_result.get("header", {}).values():
            if isinstance(fields, dict):
                flat.update(fields)
        return flat

    @classmethod
    def to_copilot_format(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convertit les donnees Sage X3 au format standardise ERP AI Copilot.
        """
        if "header" in data or "lines" in data:
            header = cls.flatten_header(data)
            lines = data.get("lines", [])
            if not header and lines and isinstance(lines[0], dict):
                header = lines[0]
        else:
            header = data
            lines = []

        def _get_first(source: Dict[str, Any], keys: List[str], default: Any = "") -> Any:
            for k in keys:
                val = source.get(k)
                if val is not None and val != "":
                    return val
            return default

        return {
            "numero": _get_first(header, ["NUM", "INVNUM"], "INCONNU"),
            "client_code": _get_first(header, ["BPCINV", "BPR"]),
            "client": _get_first(header, ["BPINAM", "BPCNAM", "BPRNAM", "BPCINV"], "INCONNU"),
            "date": _get_first(header, ["INVDAT", "ACCDAT"]),
            "montant_ht": _get_first(header, ["INVNOT", "NOTATI"], 0.0),
            "montant_ttc": _get_first(header, ["INVATI", "AMTATI"], 0.0),
            "devise": header.get("CUR", ""),
            "site": _get_first(header, ["SALFCY", "FCY"]),
            "lignes": lines,
            "_raw_header": header,
        }
