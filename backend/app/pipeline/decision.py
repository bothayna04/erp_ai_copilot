"""
Stage 2: Decision
===================
Routage 100% deterministe. Aucun appel LLM.

Input:  UserIntent
Output: Decision

Regle de fond : une entite ne va vers SQL que si elle est REELLEMENT
synchronisee dans erp_staging (aujourd'hui : uniquement BPCUSTOMER).
Tout le reste passe par SOAP temps reel (catalogue Sage X3).
"""

import logging
from typing import Dict, Tuple

from app.domain.models import UserIntent, Decision
from app.domain.enums import IntentType, EntityType, SourceType

logger = logging.getLogger("erp_copilot.pipeline.decision")


# --- REGLES DE ROUTAGE : (intent, entity) -> SourceType ---
SOURCE_RULES: Dict[Tuple[str, str], SourceType] = {
    # ---------- FACTURES : SOAP temps reel (WSSIH / WSPIH) ----------
    ("detail", "invoice"): SourceType.SOAP,
    ("search", "invoice"): SourceType.SOAP,
    ("list", "invoice"): SourceType.SOAP,
    ("count", "invoice"): SourceType.SOAP,
    ("sum", "invoice"): SourceType.SOAP,
    ("metadata", "invoice"): SourceType.SOAP,

    # ---------- CLIENTS : SQL (seule entite synchronisee) ----------
    ("count", "client"): SourceType.SQL,
    ("sum", "client"): SourceType.SQL,
    ("list", "client"): SourceType.SQL,
    ("detail", "client"): SourceType.SQL,
    ("search", "client"): SourceType.SQL,
    ("metadata", "client"): SourceType.SQL,

    # ---------- ARTICLES : SOAP (WSART / ITM) ----------
    # Sans ces regles, "Combien d'articles avons-nous ?" partait vers SQL et
    # interrogeait object_name='GESSIH' (table vide) -> reponse fausse.
    ("count", "product"): SourceType.SOAP,
    ("list", "product"): SourceType.SOAP,
    ("detail", "product"): SourceType.SOAP,
    ("search", "product"): SourceType.SOAP,
    ("metadata", "product"): SourceType.SOAP,

    # ---------- STOCKS : SOAP (WSSTOCK / ST3) ----------
    ("count", "stock"): SourceType.SOAP,
    ("list", "stock"): SourceType.SOAP,
    ("detail", "stock"): SourceType.SOAP,
    ("search", "stock"): SourceType.SOAP,
    ("sum", "stock"): SourceType.SOAP,
    ("metadata", "stock"): SourceType.SOAP,

    # ---------- CONTRATS : SOAP (WSCONT / CONT) ----------
    ("count", "contract"): SourceType.SOAP,
    ("list", "contract"): SourceType.SOAP,
    ("detail", "contract"): SourceType.SOAP,
    ("search", "contract"): SourceType.SOAP,
    ("sum", "contract"): SourceType.SOAP,
    ("metadata", "contract"): SourceType.SOAP,

    # ---------- DOCUMENTATION : RAG ----------
    ("search", "documentation"): SourceType.RAG,
    ("detail", "documentation"): SourceType.RAG,
    ("metadata", "documentation"): SourceType.RAG,
    ("list", "documentation"): SourceType.RAG,
}

# Entites qui retombent sur SQL : UNIQUEMENT celles presentes dans erp_staging
SQL_DEFAULT_ENTITIES = {
    EntityType.CLIENT,
}

# Entites qui retombent sur SOAP (temps reel Sage X3)
SOAP_DEFAULT_ENTITIES = {
    EntityType.INVOICE,
    EntityType.PRODUCT,
    EntityType.STOCK,
    EntityType.CONTRACT,
    EntityType.SUPPLIER,
    EntityType.PURCHASE_ORDER,
    EntityType.SALES_ORDER,
    EntityType.STOCK_MOVEMENT,
    EntityType.PAYMENT,
}

# Entites qui retombent sur RAG (documentation Sage X3)
RAG_DEFAULT_ENTITIES = {
    EntityType.DOCUMENTATION,
}


class DecisionService:
    """Service de routage deterministe (aucun LLM, aucun alea)."""

    def __init__(self):
        self.logger = logging.getLogger("erp_copilot.pipeline.decision")
        self.rules = SOURCE_RULES.copy()

    def decide(self, intent: UserIntent) -> Decision:
        self.logger.info(
            f"=== DECISION: intent={intent.intent.value}, entity={intent.entity.value} ==="
        )

        # Case 1: Conversation -> NONE
        if intent.intent == IntentType.CONVERSATION:
            self.logger.info("Decision: NONE (conversation)")
            return Decision(
                intent=intent.intent,
                entity=intent.entity,
                source=SourceType.NONE,
                reasoning="Conversation intent requires no data source",
                confidence=1.0,
            )

        # Case 2: Clarification -> NONE
        if intent.needs_clarification:
            self.logger.info("Decision: NONE (needs clarification)")
            return Decision(
                intent=intent.intent,
                entity=intent.entity,
                source=SourceType.NONE,
                reasoning="Clarification needed before routing",
                confidence=0.5,
            )

        # Case 3: Regle exacte
        key = (intent.intent.value, intent.entity.value)
        if key in self.rules:
            source = self.rules[key]
            self.logger.info(f"Decision: {source.value} (exact rule: {key})")
            return Decision(
                intent=intent.intent,
                entity=intent.entity,
                source=source,
                reasoning=self._build_reasoning(intent, source, "exact rule match"),
                confidence=0.95,
            )

        # Case 4: Fallback par entite
        if intent.entity in RAG_DEFAULT_ENTITIES:
            source = SourceType.RAG
            reasoning = f"{intent.entity.value} defaults to RAG (documentation Sage X3)"
        elif intent.entity in SOAP_DEFAULT_ENTITIES:
            source = SourceType.SOAP
            reasoning = f"{intent.entity.value} defaults to SOAP (Sage X3 temps reel)"
        elif intent.entity in SQL_DEFAULT_ENTITIES:
            source = SourceType.SQL
            reasoning = f"{intent.entity.value} defaults to SQL (donnees synchronisees)"
        else:
            source = SourceType.RAG
            reasoning = (
                f"Entite inconnue ({intent.entity.value}) : fallback RAG "
                f"(documentation) plutot qu'une requete SQL sur une table vide"
            )

        self.logger.info(f"Decision: {source.value} (fallback: {reasoning})")
        return Decision(
            intent=intent.intent,
            entity=intent.entity,
            source=source,
            reasoning=reasoning,
            confidence=0.7,
        )

    def _has_complex_filters(self, intent: UserIntent) -> bool:
        """Filtres necessitant du SQL avance (conserve pour compatibilite)."""
        f = intent.filters
        return any([
            f.date_from is not None,
            f.date_to is not None,
            f.amount_threshold is not None,
            f.city is not None,
            f.status is not None,
            bool(f.raw_filters),
        ])

    def _build_reasoning(self, intent: UserIntent, source: SourceType, rule_type: str) -> str:
        source_desc = {
            SourceType.SQL: "SQL (PostgreSQL - analytics et agregations)",
            SourceType.SOAP: "SOAP (Sage X3 temps reel)",
            SourceType.RAG: "RAG (recherche documentaire)",
            SourceType.NONE: "Aucune source necessaire",
        }
        return (
            f"{intent.intent.value.upper()} + {intent.entity.value} "
            f"-> {source_desc.get(source, source.value)} ({rule_type})"
        )

    def add_rule(self, intent: IntentType, entity: EntityType, source: SourceType) -> None:
        """Ajoute une regle de routage a chaud (tests / extensions)."""
        key = (intent.value, entity.value)
        self.rules[key] = source
        self.logger.info(f"Added routing rule: {key} -> {source.value}")
