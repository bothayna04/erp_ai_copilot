"""
Stage 4: Executor
=================
Execute la requete construite par le Query Builder.
SEUL composant autorise a appeler PostgreSQL, SOAP et le vector store.

Operations SOAP supportees :
  - Factures : get_invoice / list_invoices / search_invoices_by_client
  - Generiques (catalogue) : get_object / list_objects / search_objects
"""

import logging
import time
from typing import Dict, Any, List

from app.domain.models import SQLQuery, SOAPQuery, RAGQuery, Query, QueryResult
from app.domain.enums import SourceType

from app.db_service import executer_requete_sql
from app.tools.soap_tool import (
    get_invoice,
    list_invoices,
    search_invoices_by_client,
    get_object,
    list_objects,
    search_objects,
)

from app.infrastructure.rag.executor import RAGExecutorService

logger = logging.getLogger("erp_copilot.pipeline.executor")


class ExecutorService:
    """Execution des requetes (DB, SOAP, RAG)."""

    def __init__(self, rag_service: RAGExecutorService = None):
        self.logger = logging.getLogger("erp_copilot.pipeline.executor")
        self.rag_service = rag_service

    def execute(self, query: Query) -> QueryResult:
        start_time = time.time()
        self.logger.info(f"=== EXECUTOR: source={query.source.value} ===")

        try:
            if isinstance(query, SQLQuery):
                result = self._execute_sql(query)
            elif isinstance(query, SOAPQuery):
                result = self._execute_soap(query)
            elif isinstance(query, RAGQuery):
                if not self.rag_service:
                    raise ValueError("RAG service not configured")
                result = self.rag_service.execute(query)
            else:
                raise ValueError(f"Unknown query type: {type(query)}")

            elapsed = (time.time() - start_time) * 1000
            result.execution_time_ms = elapsed
            self.logger.info(
                f"Execution completed in {elapsed:.1f}ms, success={result.success}"
            )
            return result

        except Exception as e:
            self.logger.exception(f"Executor error: {e}")
            elapsed = (time.time() - start_time) * 1000
            return self._handle_error(e, query.source, elapsed, getattr(query, "sql", None))

    def _execute_sql(self, query: SQLQuery) -> QueryResult:
        self.logger.info(f"Executing SQL: {query.sql[:80]}...")
        result_data, error = executer_requete_sql(query.sql)

        if error:
            self.logger.error(f"SQL execution error: {error}")
            return QueryResult(
                data=[],
                error=str(error),
                success=False,
                source=SourceType.SQL,
                sql_executed=query.sql,
            )

        self.logger.info(f"SQL OK: {len(result_data)} row(s)")
        return QueryResult(
            data=result_data or [],
            success=True,
            source=SourceType.SQL,
            sql_executed=query.sql,
        )

    def _execute_soap(self, query: SOAPQuery) -> QueryResult:
        operation = query.operation
        params = query.params or {}
        invoice_type = params.get("invoice_type", "client")

        self.logger.info(f"Executing SOAP: {operation}({params})")

        try:
            # ---------- FACTURES ----------
            if operation == "get_invoice":
                number = params.get("number", "")
                if not number or number == "UNKNOWN":
                    return QueryResult(
                        data=[],
                        error="Numero de facture manquant",
                        success=False,
                        source=SourceType.SOAP,
                    )
                result = get_invoice(number, invoice_type)
                data = [result] if result else []

            elif operation == "list_invoices":
                limit = params.get("limit", 50)
                data = list_invoices(invoice_type, limit=limit) or []

            elif operation == "search_invoices_by_client":
                code = params.get("code", "")
                if not code or code == "UNKNOWN":
                    return QueryResult(
                        data=[],
                        error="Code client manquant",
                        success=False,
                        source=SourceType.SOAP,
                    )
                limit = params.get("limit", 50)
                data = search_invoices_by_client(code, invoice_type, limit=limit) or []

            # ---------- DOMAINES GENERIQUES (catalogue) ----------
            elif operation == "get_object":
                entity = params.get("entity")
                key_value = params.get("key_value", "")
                if not key_value:
                    return QueryResult(
                        data=[],
                        error="Identifiant manquant pour la lecture",
                        success=False,
                        source=SourceType.SOAP,
                    )
                result = get_object(entity, key_value)
                data = [result] if result else []

            elif operation == "list_objects":
                entity = params.get("entity")
                limit = params.get("limit", 50)
                data = list_objects(entity, limit=limit) or []

            elif operation == "search_objects":
                entity = params.get("entity")
                filters = params.get("filters", {})
                limit = params.get("limit", 50)
                data = search_objects(entity, filters, limit=limit) or []

            else:
                return QueryResult(
                    data=[],
                    error=f"Operation SOAP inconnue : {operation}",
                    success=False,
                    source=SourceType.SOAP,
                )

            self.logger.info(f"SOAP OK: {len(data)} result(s)")
            return QueryResult(data=data, success=True, source=SourceType.SOAP)

        except ValueError as e:
            # Critere obligatoire manquant (ex : WSSTOCK sans article ni site)
            self.logger.warning(f"SOAP parametre manquant : {e}")
            return QueryResult(
                data=[], error=str(e), success=False, source=SourceType.SOAP
            )
        except RuntimeError as e:
            self.logger.error(f"Sage X3 business error: {e}")
            return QueryResult(
                data=[],
                error=f"Erreur Sage X3: {str(e)}",
                success=False,
                source=SourceType.SOAP,
            )
        except Exception as e:
            self.logger.exception(f"SOAP execution error: {e}")
            return QueryResult(
                data=[],
                error=f"Erreur SOAP: {type(e).__name__}: {str(e)}",
                success=False,
                source=SourceType.SOAP,
            )

    def _handle_error(
        self,
        error: Exception,
        source: SourceType,
        elapsed_ms: float,
        sql_executed: str = None,
    ) -> QueryResult:
        return QueryResult(
            data=[],
            error=f"{type(error).__name__}: {str(error)}",
            success=False,
            execution_time_ms=elapsed_ms,
            source=source,
            sql_executed=sql_executed,
        )
