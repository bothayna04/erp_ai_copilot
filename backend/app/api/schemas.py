"""
API schemas for FastAPI endpoints.
These are DTOs (Data Transfer Objects) for HTTP requests/responses.
They are NOT domain models - they belong to the presentation layer.
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any


class ChatRequest(BaseModel):
    """
    API request body for the /chat endpoint.
    """
    message: str = Field(
        ...,
        min_length=1,
        description="User's natural language question"
    )

    # Identifiant de conversation. Le moteur de contexte ("Et ses factures ?")
    # cloisonne sa memoire par session : sans cet identifiant, toutes les
    # conversations du frontend partageaient la meme memoire "default".
    session_id: Optional[str] = Field(
        default="default",
        description="Conversation identifier used by the contextual memory"
    )


class ChatResponse(BaseModel):
    """
    API response for the /chat endpoint.
    Compatible with existing frontend format.
    """
    response: str = Field(
        ...,
        description="Natural language response (markdown)"
    )
    data: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Structured data for tables/charts"
    )
    sql: Optional[str] = Field(
        default=None,
        description="Executed SQL (for transparency)"
    )
    source: str = Field(
        ...,
        description="Source used: 'SQL', 'SOAP', 'Conversation', 'RAG'"
    )
    intent: Optional[str] = Field(
        default=None,
        description="Detected intent"
    )
    entity: Optional[str] = Field(
        default=None,
        description="Detected entity"
    )
    confidence: Optional[float] = Field(
        default=None,
        description="Overall confidence"
    )
    execution_time_ms: Optional[float] = Field(
        default=None,
        description="Total execution time"
    )
    needs_clarification: Optional[bool] = Field(
        default=None,
        description="True if clarification needed"
    )
    request_id: Optional[str] = Field(
        default=None,
        description="Unique request ID for tracing"
    )


class HealthResponse(BaseModel):
    """
    API response for the /health endpoint.
    """
    status: str = "ok"
    service: str = "ERP AI Copilot"
    version: str = "4.0.0"
    pipeline_enabled: bool = True


class SyncStatusResponse(BaseModel):
    """
    API response for the /sync/status endpoint.
    """
    scheduler_active: bool
    sync_interval_hours: int
    next_sync: str
    note: str