"""
Domain models for the ERP AI Copilot pipeline.
Pydantic models that transport data between the 4 pipeline stages.

Flow:
    UserIntent (Understanding)
        ↓
    Decision (Decision)
        ↓
    Query = SQLQuery | SOAPQuery | RAGQuery (Query Builder)
        ↓
    QueryResult (Executor)
        ↓
    ChatResponse (Response Generator)
"""

from typing import Optional, Dict, Any, List, Union
from datetime import date
from pydantic import BaseModel, Field, field_validator

from .enums import (
    IntentType,
    EntityType,
    SourceType,
    AggregationType,
    SortOrder,
    InvoiceType,
)


# =============================================================================
# STAGE 1: UNDERSTANDING OUTPUT
# =============================================================================

class FilterCriteria(BaseModel):
    """
    Structured filter criteria extracted from natural language.
    All fields are optional - the LLM fills what it can detect.
    """
    client_code: Optional[str] = Field(
        default=None,
        description="Sage X3 client code (e.g., ZA008, ES007)"
    )
    invoice_number: Optional[str] = Field(
        default=None,
        description="Invoice reference (e.g., ZAINV1404ZA011000008)"
    )
    date_from: Optional[date] = Field(
        default=None,
        description="Start date filter"
    )
    date_to: Optional[date] = Field(
        default=None,
        description="End date filter"
    )
    amount_threshold: Optional[float] = Field(
        default=None,
        description="Numeric threshold for amount filters"
    )
    amount_operator: Optional[str] = Field(
        default=None,
        description="Operator for amount: '>', '<', '>=', '<=', '='"
    )
    city: Optional[str] = Field(
        default=None,
        description="City filter for client searches"
    )
    status: Optional[str] = Field(
        default=None,
        description="Document status filter"
    )
    item_code: Optional[str] = Field(
        default=None,
        description="Code article Sage X3 (ITMREF), ex: ALUMSHEET"
    )
    site: Optional[str] = Field(
        default=None,
        description="Code site / depot Sage X3 (STOFCY), ex: MA011"
    )
    contract_number: Optional[str] = Field(
        default=None,
        description="Numero de contrat de service (CONNUM)"
    )
    category: Optional[str] = Field(
        default=None,
        description="Categorie article (TCLCOD), ex: RAWMA"
    )
    raw_filters: Dict[str, Any] = Field(
        default_factory=dict,
        description="Catch-all for filters not yet modeled"
    )

    @field_validator('client_code')
    @classmethod
    def uppercase_client_code(cls, v: Optional[str]) -> Optional[str]:
        """Normalize client codes to uppercase."""
        if v:
            return v.upper()
        return v

    @field_validator('invoice_number')
    @classmethod
    def uppercase_invoice_number(cls, v: Optional[str]) -> Optional[str]:
        """Normalize invoice numbers to uppercase."""
        if v:
            return v.upper()
        return v

    @field_validator('item_code', 'site', 'contract_number', 'category')
    @classmethod
    def uppercase_sage_codes(cls, v: Optional[str]) -> Optional[str]:
        """Les codes Sage X3 sont toujours en majuscules."""
        if v:
            return v.upper()
        return v


class UserIntent(BaseModel):
    """
    Output of the Understanding stage.
    Represents the complete semantic analysis of the user's message.
    """
    intent: IntentType = Field(
        ...,
        description="Classified user intent"
    )
    entity: EntityType = Field(
        ...,
        description="Target business entity"
    )
    original_message: str = Field(
        ...,
        description="Raw user message as received"
    )
    cleaned_message: Optional[str] = Field(
        default=None,
        description="Pre-processed message (normalized, cleaned)"
    )
    filters: FilterCriteria = Field(
        default_factory=FilterCriteria,
        description="Extracted filter criteria"
    )
    aggregation: Optional[AggregationType] = Field(
        default=None,
        description="Aggregation function if applicable"
    )
    sort_by: Optional[str] = Field(
        default=None,
        description="Field to sort by"
    )
    sort_order: SortOrder = Field(
        default=SortOrder.ASC,
        description="Sort direction"
    )
    limit: Optional[int] = Field(
        default=None,
        description="Max results requested by user"
    )
    time_reference: Optional[str] = Field(
        default=None,
        description="Temporal expression: 'ce mois', '2021', 'dernier trimestre'"
    )
    invoice_type: Optional[InvoiceType] = Field(
        default=None,
        description="Invoice subtype: client/supplier/sale/purchase"
    )
    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="LLM confidence score for this interpretation"
    )
    needs_clarification: bool = Field(
        default=False,
        description="True if the request is ambiguous"
    )
    clarification_message: Optional[str] = Field(
        default=None,
        description="Message to ask the user for clarification"
    )
    conversation_response: Optional[str] = Field(
        default=None,
        description="Direct response for conversation intents (salutation, help, etc.)"
    )
    raw_llm_output: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Raw JSON output from the LLM for debugging"
    )

    @field_validator('limit')
    @classmethod
    def clamp_limit(cls, v: Optional[int]) -> Optional[int]:
        """Ensure limit stays within reasonable bounds."""
        if v is not None:
            return max(1, min(v, 1000))
        return v


# =============================================================================
# STAGE 2: DECISION OUTPUT
# =============================================================================

class Decision(BaseModel):
    """
    Output of the Decision stage.
    Purely deterministic - no LLM involved.
    
    Answers ONLY: which source to use?
    Does NOT decide which SOAP operation or SQL table.
    """
    intent: IntentType = Field(
        ...,
        description="Intent from UserIntent (passed through)"
    )
    entity: EntityType = Field(
        ...,
        description="Entity from UserIntent (passed through)"
    )
    source: SourceType = Field(
        ...,
        description="Selected data source: SQL, SOAP, RAG, NONE"
    )
    reasoning: str = Field(
        ...,
        description="Human-readable explanation of the decision"
    )
    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Confidence in the routing decision"
    )


# =============================================================================
# STAGE 3: QUERY BUILDER OUTPUT
# =============================================================================

class SQLQuery(BaseModel):
    """
    SQL query ready for execution.
    Generated by Query Builder when Decision.source == SQL.
    """
    sql: str = Field(
        ...,
        description="Complete SQL SELECT statement"
    )
    params: Optional[tuple] = Field(
        default=None,
        description="Parameterized query values (for psycopg2)"
    )
    source: SourceType = Field(
        default=SourceType.SQL,
        description="Always SourceType.SQL"
    )
    intent: Optional[IntentType] = Field(
        default=None,
        description="Original intent (for context)"
    )
    entity: Optional[EntityType] = Field(
        default=None,
        description="Original entity (for context)"
    )

    @field_validator('sql')
    @classmethod
    def validate_select_only(cls, v: str) -> str:
        """Security: ensure only SELECT statements."""
        cleaned = v.strip().upper()
        if not cleaned.startswith('SELECT'):
            raise ValueError("Only SELECT queries are allowed")
        return v


class SOAPQuery(BaseModel):
    """
    SOAP call parameters ready for execution.
    Generated by Query Builder when Decision.source == SOAP.
    
    No XML generation here - just the operation name and parameters.
    """
    operation: str = Field(
        ...,
        description="SOAP operation: get_invoice, list_invoices, search_invoices_by_client"
    )
    params: Dict[str, Any] = Field(
        default_factory=dict,
        description="Named parameters for the SOAP operation"
    )
    source: SourceType = Field(
        default=SourceType.SOAP,
        description="Always SourceType.SOAP"
    )
    intent: Optional[IntentType] = Field(
        default=None,
        description="Original intent (for context)"
    )
    entity: Optional[EntityType] = Field(
        default=None,
        description="Original entity (for context)"
    )


class RAGQuery(BaseModel):
    """
    Paramètres de requête RAG enrichis.
    Transporte toutes les métadonnées du pipeline utiles au Retriever et au Generator.
    """
    question: str = Field(
        ...,
        description="Question reformulée ou originale pour la recherche"
    )
    original_message: Optional[str] = Field(
        default=None,
        description="Message brut de l'utilisateur"
    )
    intent: Optional[IntentType] = Field(
        default=None,
        description="Intent détecté par l'UnderstandingService"
    )
    entity: Optional[EntityType] = Field(
        default=None,
        description="Entity détectée par l'UnderstandingService"
    )
    confidence: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Niveau de confiance du pipeline"
    )
    language: Optional[str] = Field(
        default="fr",
        description="Langue détectée de la requête"
    )
    filters: Optional[FilterCriteria] = Field(
        default=None,
        description="Filtres extraits par l'UnderstandingService"
    )
    time_reference: Optional[str] = Field(
        default=None,
        description="Référence temporelle éventuelle"
    )
    source: SourceType = Field(
        default=SourceType.RAG,
        description="Toujours SourceType.RAG"
    )


# Union type for Query Builder output
Query = Union[SQLQuery, SOAPQuery, RAGQuery]


# =============================================================================
# STAGE 4: EXECUTOR OUTPUT
# =============================================================================

class QueryResult(BaseModel):
    """
    Raw result from executing a Query.
    Produced by Executor (db_service or soap_tool).
    """
    data: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Result rows (SQL) or parsed invoices (SOAP)"
    )
    raw_response: Optional[Any] = Field(
        default=None,
        description="Raw response for debugging"
    )
    execution_time_ms: Optional[float] = Field(
        default=None,
        description="Query execution duration"
    )
    error: Optional[str] = Field(
        default=None,
        description="Error message if execution failed"
    )
    success: bool = Field(
        default=True,
        description="True if execution succeeded"
    )
    source: SourceType = Field(
        default=SourceType.SQL,
        description="Source that produced this result"
    )
    sql_executed: Optional[str] = Field(
        default=None,
        description="The actual SQL that was executed (for transparency)"
    )


# =============================================================================
# STAGE 5: RESPONSE GENERATOR OUTPUT
# =============================================================================

class ChatResponse(BaseModel):
    """
    Final response returned to the user.
    Dual-output: natural text + structured data for the frontend.
    
    Compatible with existing frontend format:
    response, data, sql, source are required.
    Other fields are optional to avoid breaking the frontend during migration.
    """
    response: str = Field(
        ...,
        description="Natural language response (markdown)"
    )
    data: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Structured data for tables/charts in frontend"
    )
    sql: Optional[str] = Field(
        default=None,
        description="Executed SQL (for transparency/debug)"
    )
    source: str = Field(
        ...,
        description="Source used: 'SQL', 'SOAP', 'Conversation', 'RAG'"
    )
    intent: Optional[str] = Field(
        default=None,
        description="Detected intent (for analytics)"
    )
    entity: Optional[str] = Field(
        default=None,
        description="Detected entity (for analytics)"
    )
    confidence: Optional[float] = Field(
        default=None,
        description="Overall pipeline confidence"
    )
    execution_time_ms: Optional[float] = Field(
        default=None,
        description="Total pipeline execution time"
    )
    needs_clarification: Optional[bool] = Field(
        default=None,
        description="True if user needs to clarify"
    )
    request_id: Optional[str] = Field(
        default=None,
        description="Unique request ID for tracing/logging"
    )