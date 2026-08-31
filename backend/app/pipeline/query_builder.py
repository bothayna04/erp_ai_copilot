"""
Stage 3: Query Builder
========================
Construit la requete (SQL ou parametres SOAP) a partir de UserIntent + Decision.

Deux chemins SOAP :
  - FACTURES  : chemin historique (get_invoice / list_invoices / search_invoices_by_client)
  - AUTRES    : chemin GENERIQUE pilote par app/domain/catalog.py
                (get_object / list_objects / search_objects)
"""

import logging
from typing import Dict, Any

from app.domain.models import UserIntent, Decision, SQLQuery, SOAPQuery, RAGQuery, Query
from app.domain.enums import IntentType, EntityType, SourceType, InvoiceType
from app.domain.catalog import get_spec

from app.sql_generator import generer_sql, auto_corriger_sql, LLMError as SQLGenLLMError
from app.db_service import executer_requete_sql

logger = logging.getLogger("erp_copilot.pipeline.query_builder")


def _resolve_soap_operation(intent: UserIntent) -> str:
    """Determine l'operation SOAP a appeler (factures uniquement)."""
    has_invoice = bool(intent.filters.invoice_number)
    has_client = bool(intent.filters.client_code)

    if intent.intent == IntentType.DETAIL and has_invoice:
        return "get_invoice"

    if intent.intent in (
        IntentType.SEARCH,
        IntentType.LIST,
        IntentType.COUNT,
        IntentType.SUM,
        IntentType.METADATA,
    ) and has_client:
        return "search_invoices_by_client"

    return "list_invoices"


def _resolve_invoice_type(intent: UserIntent) -> str:
    """Determine le type de facture pour les appels SOAP."""
    if intent.invoice_type:
        if intent.invoice_type in (InvoiceType.SUPPLIER, InvoiceType.PURCHASE):
            return "supplier"

    raw_msg = intent.original_message.lower()
    supplier_keywords = {"fournisseur", "achat", "supplier", "pinv", "wspih"}
    if any(kw in raw_msg for kw in supplier_keywords):
        return "supplier"

    return "client"


class QueryBuilderService:
    """Construction des requetes. Aucune execution."""

    def __init__(self):
        self.logger = logging.getLogger("erp_copilot.pipeline.query_builder")

    def build(self, intent: UserIntent, decision: Decision) -> Query:
        self.logger.info(
            f"=== QUERY BUILDER: source={decision.source.value}, "
            f"intent={intent.intent.value}, entity={intent.entity.value} ==="
        )

        if decision.source == SourceType.SQL:
            return self._build_sql(intent, decision)
        elif decision.source == SourceType.SOAP:
            return self._build_soap(intent, decision)
        elif decision.source == SourceType.RAG:
            return self._build_rag(intent, decision)
        elif decision.source == SourceType.NONE:
            raise ValueError("Cannot build query for source=NONE")
        else:
            raise ValueError(f"Unsupported source: {decision.source}")

    def _build_rag(self, intent: UserIntent, decision: Decision) -> RAGQuery:
        """Construit une requete RAG enrichie."""
        self.logger.info("Building enriched RAG query...")
        return RAGQuery(
            question=intent.original_message,
            original_message=intent.original_message,
            intent=intent.intent,
            entity=intent.entity,
            confidence=intent.confidence,
            language="fr",
            filters=intent.filters,
            time_reference=intent.time_reference,
        )

    def _build_sql(self, intent: UserIntent, decision: Decision) -> SQLQuery:
        """Construit la requete SQL via sql_generator.py."""
        self.logger.info("Building SQL query...")
        legacy_intention = self._build_legacy_intention(intent)

        try:
            sql_generated, needs_clarif = generer_sql(legacy_intention)

            if needs_clarif:
                self.logger.warning("SQL generator requests clarification")
                return SQLQuery(
                    sql=self._build_fallback_sql(intent),
                    intent=intent.intent,
                    entity=intent.entity,
                )

            self.logger.info(f"SQL generated: {sql_generated[:80]}...")
            return SQLQuery(sql=sql_generated, intent=intent.intent, entity=intent.entity)

        except SQLGenLLMError as e:
            self.logger.error(f"LLM SQL generation failed: {e}")
            return SQLQuery(
                sql=self._build_fallback_sql(intent),
                intent=intent.intent,
                entity=intent.entity,
            )
        except Exception as e:
            self.logger.error(f"Unexpected error in SQL generation: {e}")
            return SQLQuery(
                sql=self._build_fallback_sql(intent),
                intent=intent.intent,
                entity=intent.entity,
            )

    def _build_soap(self, intent: UserIntent, decision: Decision) -> SOAPQuery:
        """Construit les parametres SOAP (generique ou factures)."""
        self.logger.info("Building SOAP query parameters...")

        # ---------- CHEMIN GENERIQUE (articles, contrats, stocks, ...) ----------
        spec = get_spec(intent.entity)
        if spec is not None and intent.entity != EntityType.INVOICE:
            operation, params = self._build_generic_soap(intent, spec)
            self.logger.info(f"SOAP generique: {operation}, params: {params}")
            return SOAPQuery(
                operation=operation,
                params=params,
                intent=intent.intent,
                entity=intent.entity,
            )

        # ---------- CHEMIN FACTURES (historique) ----------
        operation = _resolve_soap_operation(intent)
        invoice_type = _resolve_invoice_type(intent)
        params = self._build_soap_params(intent, operation, invoice_type)
        self.logger.info(f"SOAP operation: {operation}, params: {params}")

        return SOAPQuery(
            operation=operation,
            params=params,
            intent=intent.intent,
            entity=intent.entity,
        )

    def _build_generic_soap(self, intent: UserIntent, spec) -> tuple[str, Dict[str, Any]]:
        """
        Traduit (intent, filtres) en operation generique + parametres.
        Aucune connaissance metier ici : tout vient du catalogue.
        """
        f = intent.filters

        # Un COUNT doit balayer largement, sinon on repond "200" (le plafond)
        # au lieu du nombre reel d'enregistrements du dossier.
        if intent.intent == IntentType.COUNT:
            limit = spec.count_list_size
        else:
            limit = intent.limit or spec.list_size

        # Valeur d'identite eventuelle (ITMREF, CONNUM, ...)
        identity_value = None
        for filter_name in spec.search_keys:
            value = getattr(f, filter_name, None)
            if value and spec.search_keys[filter_name] == spec.identity_field:
                identity_value = value
                break

        # DETAIL avec une cle -> lecture unitaire
        if intent.intent == IntentType.DETAIL and identity_value:
            return "get_object", {
                "entity": spec.entity.value,
                "key_value": identity_value,
            }

        # Construction des filtres reconnus par le catalogue
        filters: Dict[str, Any] = {}
        for filter_name in spec.search_keys:
            value = getattr(f, filter_name, None)
            if value:
                filters[filter_name] = value

        if filters:
            return "search_objects", {
                "entity": spec.entity.value,
                "filters": filters,
                "limit": limit,
            }

        return "list_objects", {
            "entity": spec.entity.value,
            "limit": limit,
        }

    def _build_legacy_intention(self, intent: UserIntent) -> Dict[str, Any]:
        """Format attendu par sql_generator.py (compatibilite)."""
        filters = {}
        if intent.filters.client_code:
            filters["client_code"] = intent.filters.client_code
        if intent.filters.invoice_number:
            filters["invoice_num"] = intent.filters.invoice_number
        if intent.filters.date_from:
            filters["date"] = str(intent.filters.date_from)
        if intent.filters.amount_threshold:
            filters["amount_threshold"] = str(intent.filters.amount_threshold)

        subject_map = {
            EntityType.CLIENT: "client",
            EntityType.INVOICE: "invoice",
            EntityType.SUPPLIER: "supplier",
            EntityType.PRODUCT: "product",
        }
        subject = subject_map.get(intent.entity, "unknown")

        return {
            "intent": intent.intent.value,
            "subject": subject,
            "filters": filters,
            "needs_clarification": False,
            "raw_message": intent.original_message,
            "conversation_response": None,
            "source": "sql",
            "fast_sql": None,
        }

    def _build_fallback_sql(self, intent: UserIntent) -> str:
        """SQL de secours si le LLM echoue (clients uniquement en pratique)."""
        f = intent.filters
        conditions = []

        if intent.entity == EntityType.CLIENT:
            where_base = "WHERE object_name = 'BPCUSTOMER'"
            if f.client_code:
                conditions.append(f"data->>'BPCNUM' = '{f.client_code}'")
        elif intent.entity == EntityType.INVOICE:
            where_base = "WHERE object_name = 'GESSIH'"
            if f.client_code:
                conditions.append(f"data->>'BPR' = '{f.client_code}'")
            if f.invoice_number:
                conditions.append(f"UPPER(data->>'NUM') = '{f.invoice_number}'")
        else:
            where_base = "WHERE 1=1"

        where = where_base
        if conditions:
            where += " AND " + " AND ".join(conditions)

        if intent.intent == IntentType.COUNT:
            return f"SELECT COUNT(*) AS count FROM erp_staging {where};"
        elif intent.intent == IntentType.SUM:
            return (
                f"SELECT SUM((data->>'AMTNOT')::numeric) AS total_ht, "
                f"SUM((data->>'ATI')::numeric) AS total_ttc "
                f"FROM erp_staging {where};"
            )
        elif intent.intent == IntentType.LIST:
            if intent.entity == EntityType.CLIENT:
                return (
                    f"SELECT data->>'BPCNUM' AS bpcnum, data->>'BPCNAM' AS bpcnam, "
                    f"data->>'BPCCTY' AS bpccty FROM erp_staging {where} LIMIT 50;"
                )
            return (
                f"SELECT data->>'NUM' AS num, data->>'INVDAT' AS invdat, "
                f"data->>'AMTNOT' AS amtnot, data->>'ATI' AS ati, data->>'BPR' AS bpr "
                f"FROM erp_staging {where} LIMIT 20;"
            )
        elif intent.intent == IntentType.DETAIL:
            if intent.entity == EntityType.INVOICE:
                return (
                    f"SELECT data->>'NUM' AS num, data->>'INVDAT' AS invdat, "
                    f"data->>'AMTNOT' AS amtnot, data->>'ATI' AS ati, "
                    f"data->>'BPR' AS bpr FROM erp_staging {where};"
                )
            return (
                f"SELECT data->>'BPCNUM' AS bpcnum, data->>'BPCNAM' AS bpcnam, "
                f"data->>'BPCCTY' AS bpccty FROM erp_staging {where};"
            )

        return "SELECT COUNT(*) AS count FROM erp_staging WHERE object_name = 'BPCUSTOMER';"

    def _build_soap_params(
        self, intent: UserIntent, operation: str, invoice_type: str
    ) -> Dict[str, Any]:
        """Parametres pour les operations SOAP factures."""
        params: Dict[str, Any] = {"invoice_type": invoice_type}

        if operation == "get_invoice":
            params["number"] = intent.filters.invoice_number or "UNKNOWN"
        elif operation == "search_invoices_by_client":
            params["code"] = intent.filters.client_code or "UNKNOWN"

        if getattr(intent, "limit", None):
            params["limit"] = intent.limit

        return params
