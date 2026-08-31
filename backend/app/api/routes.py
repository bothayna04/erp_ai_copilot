"""
API Routes for ERP AI Copilot.
FastAPI endpoints that delegate to the PipelineOrchestrator.

Endpoints:
    POST /api/chat    -> PipelineOrchestrator.run()
    GET  /health      -> Health check
    GET  /sync/status -> Synchronization status
"""

import os
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.schemas import ChatRequest, ChatResponse, HealthResponse, SyncStatusResponse
from app.pipeline.orchestrator import PipelineOrchestrator
from app.api.dashboard import router as dashboard_router
logger = logging.getLogger("erp_copilot.api.routes")

# ─── Scheduler state (from main.py) ───
SYNC_INTERVAL_HOURS = 12
_scheduler_started = False

router = APIRouter()

# Tableau de bord executif : GET /api/dashboard.
# Les indicateurs sont recalcules par le meme moteur que le chat, sans LLM.
# Voir app/api/dashboard.py.
router.include_router(dashboard_router)

# ─── Singleton orchestrator ───
_orchestrator: Optional[PipelineOrchestrator] = None

def _get_orchestrator() -> PipelineOrchestrator:
    """Lazy initialization of the pipeline orchestrator."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = PipelineOrchestrator()
    return _orchestrator


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest) -> ChatResponse:
    """
    Main chat endpoint.
    
    Receives a natural language message and returns the copilot response
    after processing through the 5-stage pipeline.
    """
    user_message = request.message
    session_id = request.session_id or "default"
    logger.info(f"=== API CHAT: '{user_message}' ===")
    
    try:
        orchestrator = _get_orchestrator()
        response = orchestrator.run(user_message, session_id=session_id)
        return response
        
    except Exception as e:
        logger.exception(f"API chat error: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Erreur interne: {type(e).__name__}"
        )


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Health check endpoint."""
    return HealthResponse()


@router.get("/sync/status", response_model=SyncStatusResponse)
async def sync_status() -> SyncStatusResponse:
    """Synchronization scheduler status."""
    return SyncStatusResponse(
        scheduler_active=_scheduler_started,
        sync_interval_hours=SYNC_INTERVAL_HOURS,
        next_sync=f"Toutes les {SYNC_INTERVAL_HOURS}h (clients uniquement)",
        note="Factures via SOAP temps reel (pas de synchro SQL)"
    )