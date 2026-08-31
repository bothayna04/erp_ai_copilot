"""
Stage 5: Response Generator
=============================
Generates natural language response from query results.

Input:  UserIntent + Query + QueryResult
Output: ChatResponse

Responsibilities:
    - Format SQL results using existing formatter.py
    - Format SOAP results using existing soap_tool formatters
    - Use LLM ONLY for rephrasing, NEVER for inventing data
    - Handle errors gracefully
    - Handle conversation intents

Constraints:
    - LLM must ONLY reformulate existing data
    - Must preserve all existing formatting logic
    - Must be compatible with current frontend format
"""

import logging
from typing import Dict, Any, List, Optional

from app.domain.models import UserIntent, Query, QueryResult, ChatResponse
from app.domain.enums import EntityType, IntentType, SourceType

# Existing services - reused without modification
from app.formatter import formater_reponse
from app.tools.soap_tool import (
    format_invoice_for_llm,
    format_invoices_list,
    format_objects_list,
)
from app.domain.catalog import get_spec

# Couche de presentation : cartes metier deterministes (sans LLM)
from app.presentation.cards import (
    render_customer_card,
    render_invoice_card,
    render_invoice_list,
    render_not_found,
    render_object_card,
    render_object_list,
)

logger = logging.getLogger("erp_copilot.pipeline.response_generator")


class ResponseGeneratorService:
    """
    Service for generating natural language responses.
    
    Reuses existing formatting logic from formatter.py and soap_tool.py.
    LLM is used ONLY for rephrasing, never for data invention.
    """
    
    def __init__(self):
        self.logger = logging.getLogger("erp_copilot.pipeline.response_generator")
    
    def generate(
        self,
        intent: UserIntent,
        query: Query,
        result: QueryResult,
        request_id: Optional[str] = None
    ) -> ChatResponse:
        """
        Generate a natural language response from query results.
        
        Args:
            intent: Original user intent
            query: The query that was executed
            result: Execution results
            request_id: Unique request ID for tracing
            
        Returns:
            ChatResponse: Final response compatible with frontend
        """
        self.logger.info(
            f"=== RESPONSE GENERATOR: intent={intent.intent.value}, "
            f"source={result.source.value}, success={result.success} ==="
        )
        
        # Case 1: Conversation intent
        if intent.intent == IntentType.CONVERSATION:
            return self._generate_conversation_response(intent, request_id)
        
        # Case 2: Needs clarification
        if intent.needs_clarification:
            return ChatResponse(
                response=intent.clarification_message or "Pourriez-vous preciser votre demande ?",
                data=[],
                sql=None,
                source="Clarification",
                intent=intent.intent.value,
                entity=intent.entity.value,
                request_id=request_id
            )
        
        # Case 3: Execution error
        if not result.success:
            return self._generate_error_response(intent, result, request_id)
        
        # Case 4: Empty results
        if not result.data:
            return self._generate_empty_response(intent, result, request_id)
        
        # Case 5: Successful execution - format based on source
        if result.source == SourceType.SQL:
            return self._generate_sql_response(intent, query, result, request_id)
        elif result.source == SourceType.SOAP:
            return self._generate_soap_response(intent, query, result, request_id)
        elif result.source == SourceType.RAG:
            return self._generate_rag_response(intent, result, request_id)
        else:
            return ChatResponse(
                response="Source de donnees non supportee.",
                data=[],
                sql=None,
                source="Erreur",
                intent=intent.intent.value,
                entity=intent.entity.value,
                request_id=request_id
            )
    
    def _generate_conversation_response(self, intent: UserIntent, request_id: Optional[str]) -> ChatResponse:
        """Return conversation response directly."""
        return ChatResponse(
            response=intent.conversation_response or "Bonjour !",
            data=[],
            sql=None,
            source="Conversation",
            intent=IntentType.CONVERSATION.value,
            entity=intent.entity.value,
            confidence=1.0,
            request_id=request_id
        )
    
    def _generate_sql_response(
        self,
        intent: UserIntent,
        query: Query,
        result: QueryResult,
        request_id: Optional[str]
    ) -> ChatResponse:
        """Generate response for SQL results using formatter.py."""
        self.logger.info("Generating SQL response with formatter...")
        
        # Build legacy intention for formatter compatibility
        legacy_intention = {
            "intent": intent.intent.value,
            "subject": intent.entity.value,
            "filters": {},
            "needs_clarification": False,
            "raw_message": intent.original_message,
            "conversation_response": None,
            "source": "sql",
            "fast_sql": None
        }
        
        sql_text = getattr(query, 'sql', result.sql_executed) or ""

        # Fiche client : le formateur historique affichait "name : X".
        # On passe par CustomerCard, en gardant formatter.py pour les
        # comptages, sommes et listes.
        if (
            intent.entity == EntityType.CLIENT
            and intent.intent in (IntentType.DETAIL, IntentType.SEARCH)
            and len(result.data) == 1
        ):
            try:
                return ChatResponse(
                    response=render_customer_card(result.data[0]),
                    data=result.data,
                    sql=sql_text,
                    source="ERP AI Copilot - SQL",
                    intent=intent.intent.value,
                    entity=intent.entity.value,
                    request_id=request_id
                )
            except Exception as e:
                self.logger.error(f"CustomerCard error: {e}")

        try:
            formatted = formater_reponse(
                resultats=result.data,
                intention=legacy_intention,
                sql=sql_text,
                user_message=intent.original_message
            )
            
            return ChatResponse(
                response=formatted.get("response", "Aucune donnee trouvee."),
                data=formatted.get("data", []),
                sql=sql_text,
                source="ERP AI Copilot - SQL",
                intent=intent.intent.value,
                entity=intent.entity.value,
                request_id=request_id
            )
            
        except Exception as e:
            self.logger.error(f"Formatter error: {e}")
            # Fallback: simple text formatting
            return self._generate_generic_response(intent, result, sql_text, request_id)
    
    def _generate_soap_response(
        self,
        intent: UserIntent,
        query: Query,
        result: QueryResult,
        request_id: Optional[str]
    ) -> ChatResponse:
        """Generate response for SOAP results using soap_tool formatters."""
        self.logger.info("Generating SOAP response...")
        
        try:
            if not result.data:
                return ChatResponse(
                    response="Aucun resultat trouve.",
                    data=[],
                    sql=None,
                    source="ERP AI Copilot - SOAP",
                    intent=intent.intent.value,
                    entity=intent.entity.value,
                    request_id=request_id
                )

            # ----------------------------------------------------------
            # Domaines generiques (articles, contrats, stocks...)
            #
            # Les enregistrements produits par GenericSoapService portent
            # la marque "_entity". Sans ce test, un article etait mis en
            # forme par le formateur de FACTURES : montants, devises et
            # lignes de facturation inexistants.
            # ----------------------------------------------------------
            first = result.data[0]
            if isinstance(first, dict) and first.get("_entity"):
                entity_name = first["_entity"]
                if intent.intent == IntentType.COUNT:
                    spec = get_spec(entity_name)
                    label = spec.label_plural if spec else entity_name
                    formatted_text = (
                        f"{len(result.data)} {label} dans Sage X3 (dossier SEED)."
                    )
                elif len(result.data) == 1:
                    formatted_text = render_object_card(first)
                else:
                    formatted_text = render_object_list(entity_name, result.data)

                return ChatResponse(
                    response=formatted_text,
                    data=result.data,
                    sql=f"SOAP: {query.operation}",
                    source="ERP AI Copilot - SOAP (Sage X3 temps reel)",
                    intent=intent.intent.value,
                    entity=intent.entity.value,
                    request_id=request_id
                )

            # Single invoice detail
            if intent.intent == IntentType.DETAIL and len(result.data) == 1:
                invoice = result.data[0]
                formatted_text = render_invoice_card(invoice)
                return ChatResponse(
                    response=formatted_text,
                    data=result.data,
                    sql=f"SOAP: {query.operation}",
                    source="ERP AI Copilot - SOAP (Sage X3 temps reel)",
                    intent=intent.intent.value,
                    entity=intent.entity.value,
                    request_id=request_id
                )
            
            # List of invoices
            formatted_text = render_invoice_list(result.data)
            return ChatResponse(
                response=formatted_text,
                data=result.data,
                sql=f"SOAP: {query.operation}",
                source="ERP AI Copilot - SOAP (Sage X3 temps reel)",
                intent=intent.intent.value,
                entity=intent.entity.value,
                request_id=request_id
            )
            
        except Exception as e:
            self.logger.error(f"SOAP formatting error: {e}")
            return ChatResponse(
                response=f"Erreur de formatage SOAP: {str(e)}",
                data=result.data,
                sql=f"SOAP: {query.operation}",
                source="Erreur SOAP",
                intent=intent.intent.value,
                entity=intent.entity.value,
                request_id=request_id
            )
            
    def _format_single_object(self, record: Dict[str, Any]) -> str:
        """Fiche detaillee d'un enregistrement generique (article, contrat...)."""
        spec = get_spec(record.get("_entity", ""))
        label = spec.label if spec else record.get("_label", "enregistrement")

        title = str(record.get("_id", ""))
        if record.get("_name"):
            title = f"{title} - {record['_name']}"

        lines = [f"**{label.capitalize()} {title}**", ""]

        # Image de l'enregistrement, rendue en Markdown par Streamlit
        if record.get("_image_url"):
            lines.append(f"![{title}]({record['_image_url']})")
            lines.append("")

        skip = {"_days_left", "_rank", "_sort_date",
                "_entity", "_label", "_id", "_name", "_amount", "_currency",
                "_date", "_date_end", "_quantity", "_raw", "_tab"}
        for key, value in record.items():
            if key in skip or value in (None, ""):
                continue
            lines.append(f"- {key} : {value}")

        if record.get("_amount") not in (None, ""):
            lines.append(
                f"- Montant : {record['_amount']} {record.get('_currency', '')}".rstrip()
            )
        if record.get("_quantity") not in (None, ""):
            lines.append(f"- Quantite : {record['_quantity']}")

        return "\n".join(lines)

    def _generate_rag_response(
        self,
        intent: UserIntent,
        result: QueryResult,
        request_id: Optional[str],
    ) -> ChatResponse:
        """Génère la réponse RAG avec citations enrichies."""
        self.logger.info("Generating enriched RAG response...")

        if not result.data:
            return ChatResponse(
                response=(
                    "Je n'ai trouvé aucune information pertinente dans la "
                    "documentation Sage X3 pour répondre à cette question."
                ),
                data=[],
                sql=None,
                source="ERP AI Copilot - RAG",
                intent=intent.intent.value,
                entity=intent.entity.value,
                request_id=request_id,
            )

        rag_data = result.data[0]
        answer = rag_data.get("answer", "")
        sources = rag_data.get("sources", [])

        lines = [answer, ""]
        if sources:
            lines.append("**Sources documentaires :**")
            for src in sources:
                parts = []
                if src.get("title"):
                    parts.append(f"*{src['title']}*")
                if src.get("section"):
                    parts.append(f"Section : {src['section']}")
                if src.get("chapter"):
                    parts.append(f"Chapitre : {src['chapter']}")
                if src.get("page"):
                    parts.append(f"Page {src['page']}")
                if src.get("doc_type"):
                    parts.append(f"Type : {src['doc_type']}")
                if src.get("version"):
                    parts.append(f"Version : {src['version']}")
                if not parts and src.get("filename"):
                    parts.append(f"`{src['filename']}`")
                lines.append(f"• {' | '.join(parts)}" if parts else "• Source inconnue")

        return ChatResponse(
            response="\n".join(lines),
            data=result.data,
            sql=None,
            source="ERP AI Copilot - RAG (Documentation Sage X3)",
            intent=intent.intent.value,
            entity=intent.entity.value,
            request_id=request_id,
        )

    def _generate_error_response(
        self,
        intent: UserIntent,
        result: QueryResult,
        request_id: Optional[str]
    ) -> ChatResponse:
        """Generate user-friendly error response."""
        error_msg = result.error or "Erreur inconnue"
        
        # Format based on source
        if result.source == SourceType.SOAP:
            if "Sage X3" in error_msg or "Statut" in error_msg:
                response_text = (
                    f"❌ **Erreur retournee par Sage X3**\n"
                    f"Le systeme Sage a refuse la requete : *{error_msg}*"
                )
            else:
                response_text = (
                    f"⚠️ **Erreur interne du Copilot**\n"
                    f"Une erreur technique s'est produite lors de la communication SOAP : `{error_msg}`"
                )
            source_label = "Erreur SOAP"
        else:
            response_text = f"Erreur technique: {error_msg}"
            source_label = "Erreur SQL"
        
        return ChatResponse(
            response=response_text,
            data=[],
            sql=result.sql_executed,
            source=source_label,
            intent=intent.intent.value,
            entity=intent.entity.value,
            request_id=request_id
        )
    
    def _generate_empty_response(
        self,
        intent: UserIntent,
        result: QueryResult,
        request_id: Optional[str]
    ) -> ChatResponse:
        """Generate response when no data is found."""
        if result.source == SourceType.SOAP:
            spec = get_spec(intent.entity)
            label = spec.label if spec else "enregistrement"
            label_plural = spec.label_plural if spec else "enregistrements"

            entity_name = intent.entity.value
            if intent.filters.item_code:
                response_text = render_not_found(entity_name, intent.filters.item_code)
            elif intent.filters.contract_number:
                response_text = render_not_found(entity_name, intent.filters.contract_number)
            elif intent.filters.invoice_number:
                response_text = render_not_found(entity_name, intent.filters.invoice_number)
            elif intent.filters.client_code:
                response_text = (
                    f"Aucun resultat ({label_plural}) pour le client "
                    f"**{intent.filters.client_code}**."
                )
            elif intent.filters.invoice_number:
                response_text = f"Facture **{intent.filters.invoice_number}** non trouvee dans Sage X3."
            else:
                response_text = f"Aucun resultat ({label_plural}) dans Sage X3."
            source_label = "SOAP - Aucun resultat"
        else:
            response_text = "Aucune donnee trouvee pour votre requete."
            source_label = "SQL - Aucun resultat"
        
        return ChatResponse(
            response=response_text,
            data=[],
            sql=result.sql_executed,
            source=source_label,
            intent=intent.intent.value,
            entity=intent.entity.value,
            request_id=request_id
        )
    
    def _generate_generic_response(
        self,
        intent: UserIntent,
        result: QueryResult,
        sql: str,
        request_id: Optional[str]
    ) -> ChatResponse:
        """Fallback generic response when formatters fail."""
        lines = ["Resultats trouves :", ""]
        for i, row in enumerate(result.data[:10], 1):
            items = [f"{k}: {v}" for k, v in row.items() if v is not None]
            lines.append(f"{i}. " + " | ".join(items))
        
        if len(result.data) > 10:
            lines.append(f"\n... et {len(result.data) - 10} autres resultats.")
        
        return ChatResponse(
            response="\n".join(lines),
            data=result.data,
            sql=sql,
            source="ERP AI Copilot - Generique",
            intent=intent.intent.value,
            entity=intent.entity.value,
            request_id=request_id
        )