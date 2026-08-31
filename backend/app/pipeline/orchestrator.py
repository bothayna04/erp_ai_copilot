"""
Pipeline Orchestrator
=======================
Central orchestrator that wires all 5 pipeline stages together.

Input:  str (user message)
Output: ChatResponse

Responsibilities:
    - Create unique request_id for tracing
    - Execute pipeline stages in order
    - Handle errors at each stage
    - Measure total execution time
    - Return ChatResponse with request_id

Flow:
    Understanding -> Decision -> Query Builder -> Executor -> Response Generator

Constraints:
    - Must NOT contain business logic (delegates to stages)
    - Must handle pipeline failures gracefully
    - Must propagate request_id through all stages
"""

import logging
import os
import time
import uuid
from typing import Any, Dict, Optional

from app.domain.models import UserIntent, Decision, Query, QueryResult, ChatResponse
from app.domain.enums import IntentType, SourceType

from .understanding import UnderstandingService
from .decision import DecisionService
from .query_builder import QueryBuilderService
from .executor import ExecutorService
from .response_generator import ResponseGeneratorService

logger = logging.getLogger("erp_copilot.pipeline.orchestrator")

# ---------------------------------------------------------------------------
# NOUVEAU MOTEUR DE REQUETES COMPOSEES
#   QuerySpec -> Planner -> QueryPlan -> Validator -> Executor -> Refine
# ---------------------------------------------------------------------------
# Interrupteur unique : PLANNER_ENABLED=false dans .env restaure exactement
# le comportement precedent, sans aucune autre modification.
PLANNER_ENABLED = os.getenv("PLANNER_ENABLED", "true").strip().lower() in (
    "1", "true", "yes", "oui", "on",
)

try:
    from app.domain import semantic as semantic_model
    from app.pipeline.spec_builder import build_spec
    from app.pipeline.planner import build_plan
    from app.pipeline.validator import validate_plan
    from app.pipeline.plan_executor import execute_plan
    from app.pipeline.conversation import MEMORY
    from app.presentation.plan_render import render_plan_result
    PLANNER_AVAILABLE = True
except Exception as _planner_import_error:  # pragma: no cover
    PLANNER_AVAILABLE = False
    logger.warning(
        "Nouveau moteur de planification indisponible (%s) : "
        "l'ancien pipeline reste utilise.", _planner_import_error,
    )


class PipelineOrchestrator:
    """
    Orchestrates the complete 5-stage pipeline.
    
    This is the ONLY entry point from the API layer.
    All business logic is delegated to specialized services.
    """
    
    def __init__(self):
        self.logger = logging.getLogger("erp_copilot.pipeline.orchestrator")
        self.understanding = UnderstandingService()
        self.decision = DecisionService()
        self.query_builder = QueryBuilderService()

        # Injection explicite de la chaîne RAG.
        # Correction : l'initialisation etait "eager" et non protegee ; si
        # ChromaDB ou Ollama etaient indisponibles, TOUTE l'API renvoyait 500,
        # y compris pour les questions SQL et SOAP. On degrade maintenant
        # proprement : le pipeline demarre, seul le RAG est desactive.
        rag_executor = None
        try:
            from app.infrastructure.rag import (
                OllamaEmbeddingProvider,
                ChromaVectorStore,
                SageDocumentRetriever,
                RAGGenerator,
                RAGExecutorService,
            )
            embedding_provider = OllamaEmbeddingProvider()
            vector_store = ChromaVectorStore()
            retriever = SageDocumentRetriever(
                embedding_provider=embedding_provider,
                vector_store=vector_store,
            )
            generator = RAGGenerator(retriever=retriever)
            rag_executor = RAGExecutorService(generator=generator)
            self.logger.info("Chaine RAG initialisee")
        except Exception as exc:  # noqa: BLE001
            self.logger.warning(
                "RAG indisponible (%s). Le pipeline demarre en mode degrade : "
                "SQL et SOAP restent operationnels.", exc
            )

        self.executor = ExecutorService(rag_service=rag_executor)
        self.response_generator = ResponseGeneratorService()
    
    def run(self, message: str, session_id: str = "default") -> ChatResponse:
        """
        Execute the complete pipeline for a user message.
        
        Args:
            message: Raw user message in natural language
            
        Returns:
            ChatResponse: Final response with request_id for tracing
            
        Flow:
            1. Generate request_id
            2. Understanding -> UserIntent
            3. If conversation -> return immediately
            4. Decision -> SourceType
            5. Query Builder -> Query
            6. Executor -> QueryResult
            7. Response Generator -> ChatResponse
            8. Attach request_id and return
        """
        request_id = self._create_request_id()
        start_time = time.time()
        
        self.logger.info(f"=== PIPELINE START [{request_id}]: '{message}' ===")
        
        try:
            # === STAGE 1: UNDERSTANDING ===
            self.logger.info(f"[{request_id}] Stage 1: Understanding...")
            intent = self.understanding.analyze(message)
            
            # Fast path: conversation intent
            if intent.intent == IntentType.CONVERSATION:
                self.logger.info(f"[{request_id}] Conversation detected, skipping pipeline")
                response = self.response_generator.generate(
                    intent=intent,
                    query=None,  # type: ignore
                    result=QueryResult(source=SourceType.NONE),
                    request_id=request_id
                )
                return self._attach_timing(response, start_time)
            
            # === NOUVEAU MOTEUR : QuerySpec -> Plan -> Execution ===
            # Place AVANT le fast-path de clarification : c'est ce qui permet
            # a "Et ses contrats ?" d'etre resolu par le contexte au lieu de
            # declencher une demande de precision.
            # En cas d'echec, _run_planner renvoie None et l'ancien pipeline
            # prend le relais sans que l'utilisateur ne voie rien.
            if PLANNER_ENABLED and PLANNER_AVAILABLE:
                planned = self._run_planner(message, intent, request_id, session_id)
                if planned is not None:
                    return self._attach_timing(planned, start_time)

            # Fast path: needs clarification
            if intent.needs_clarification:
                self.logger.info(f"[{request_id}] Clarification needed, skipping pipeline")
                response = self.response_generator.generate(
                    intent=intent,
                    query=None,  # type: ignore
                    result=QueryResult(source=SourceType.NONE),
                    request_id=request_id
                )
                return self._attach_timing(response, start_time)
            
            # === STAGE 2: DECISION ===
            self.logger.info(f"[{request_id}] Stage 2: Decision...")
            decision = self.decision.decide(intent)
            
            # If no source needed (should not happen after conversation check)
            if decision.source == SourceType.NONE:
                self.logger.warning(f"[{request_id}] No source needed after understanding")
                return ChatResponse(
                    response="Je n'ai pas compris votre demande.",
                    data=[],
                    sql=None,
                    source="Erreur",
                    request_id=request_id
                )
            
            # === STAGE 3: QUERY BUILDER ===
            self.logger.info(f"[{request_id}] Stage 3: Query Builder...")
            query = self.query_builder.build(intent, decision)
            
            # === STAGE 4: EXECUTOR ===
            self.logger.info(f"[{request_id}] Stage 4: Executor...")
            result = self.executor.execute(query)
            
            # === STAGE 5: RESPONSE GENERATOR ===
            self.logger.info(f"[{request_id}] Stage 5: Response Generator...")
            response = self.response_generator.generate(
                intent=intent,
                query=query,
                result=result,
                request_id=request_id
            )
            
            return self._attach_timing(response, start_time)
            
        except Exception as e:
            self.logger.exception(f"[{request_id}] Pipeline error: {e}")
            return self._handle_pipeline_error(e, request_id, start_time)
    
    # ------------------------------------------------------------------
    # NOUVEAU MOTEUR
    # ------------------------------------------------------------------
    def _run_planner(
        self,
        message: str,
        intent: UserIntent,
        request_id: str,
        session_id: str = "default",
    ) -> Optional[ChatResponse]:
        """
        Execute la question via le moteur de requetes composees.

        Retourne :
            ChatResponse -> le nouveau moteur a repondu ;
            None         -> repli silencieux sur l'ancien pipeline.
        """
        try:
            spec = build_spec(message, intent=intent, session_id=session_id)

            # Documentation / hors perimetre : on laisse le RAG travailler.
            if semantic_model.get_entity(spec.primary_entity) is None:
                self.logger.info(
                    "[%s] Entite hors perimetre du planner (%s) -> ancien pipeline",
                    request_id, spec.primary_entity,
                )
                return None

            plan = build_plan(spec)

            # Source reellement indisponible (WSSTOCK par exemple) : on le dit
            # honnetement au lieu d'inventer une reponse.
            if plan.blocked_reason:
                return ChatResponse(
                    response=(
                        "Je ne peux pas repondre a cette question avec les "
                        "donnees actuellement accessibles.\n\n"
                        + plan.blocked_reason
                    ),
                    data=[],
                    sql=None,
                    source="Planner",
                    intent=str(spec.operation),
                    entity=str(spec.primary_entity),
                    request_id=request_id,
                )

            validation = validate_plan(plan)
            if not validation.ok:
                self.logger.warning(
                    "[%s] Plan refuse par le validateur (%s) -> ancien pipeline",
                    request_id, " ; ".join(validation.errors),
                )
                return None

            execution = execute_plan(plan)
            text = render_plan_result(execution, plan, spec, validation.warnings)

            self._remember_context(session_id, message, spec, execution)

            return ChatResponse(
                response=text,
                data=[r for r in (execution.records or [])[:50] if isinstance(r, dict)],
                sql=None,
                source=execution.source,
                intent=str(spec.operation),
                entity=str(spec.primary_entity),
                confidence=spec.confidence or None,
                request_id=request_id,
            )

        except Exception as error:
            self.logger.warning(
                "[%s] Nouveau moteur en echec (%s: %s) -> repli sur l'ancien pipeline",
                request_id, type(error).__name__, error,
            )
            return None

    def _remember_context(self, session_id, message, spec, execution) -> None:
        """Memorise les codes reellement utilises, pour les questions suivantes."""
        try:
            codes: Dict[str, str] = {}
            origins: Dict[str, str] = {}
            for condition in spec.conditions:
                if condition.operator != "eq" or not isinstance(condition.value, str):
                    continue
                entity_def = semantic_model.get_entity(condition.entity)
                field_def = entity_def.field(condition.field) if entity_def else None
                if field_def is not None and field_def.type == "code":
                    codes[condition.field] = condition.value
                    origins[condition.field] = condition.entity
            if codes:
                MEMORY.remember(
                    session_id=session_id,
                    message=message,
                    primary_entity=spec.primary_entity,
                    codes=codes,
                    entity_of_code=origins,
                    result_count=execution.count(),
                )
        except Exception as error:  # pragma: no cover
            self.logger.debug("Memorisation du contexte impossible : %s", error)

    def _create_request_id(self) -> str:
        """Generate unique request ID for tracing."""
        return f"req-{uuid.uuid4().hex[:12]}"
    
    def _attach_timing(self, response: ChatResponse, start_time: float) -> ChatResponse:
        """Attach total execution time to response."""
        elapsed = (time.time() - start_time) * 1000
        response.execution_time_ms = round(elapsed, 2)
        self.logger.info(f"=== PIPELINE END [{response.request_id}]: {elapsed:.1f}ms ===")
        return response
    
    def _handle_pipeline_error(
        self,
        error: Exception,
        request_id: str,
        start_time: float
    ) -> ChatResponse:
        """Create error response when pipeline stage fails."""
        elapsed = (time.time() - start_time) * 1000
        
        self.logger.error(f"[{request_id}] Pipeline failed: {type(error).__name__}: {error}")
        
        return ChatResponse(
            response=(
                f"⚠️ **Erreur interne du Copilot**\n"
                f"Une erreur inattendue s'est produite : `{type(error).__name__}`\n"
                f"Veuillez reessayer ou contacter le support."
            ),
            data=[],
            sql=None,
            source="Erreur systeme",
            execution_time_ms=round(elapsed, 2),
            request_id=request_id
        )