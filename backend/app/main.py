"""
Point d'entree FastAPI pour l'ERP AI Copilot.
Version 4.0.0 - Architecture Pipeline.

Orchestration deleguee a PipelineOrchestrator.
Ce fichier ne contient AUCUNE logique metier.
"""

import os
import sys
import logging
import threading
import time
from datetime import datetime

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.services.image_service import (
    STATIC_DIR,
    count_cached,
    ensure_directories,
)

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # python-dotenv optionnel
    pass

# Rend le dossier backend/ importable (synchroniser_clients.py y est place)
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# ─── Logging configuration ───
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("erp_copilot.main")

# ─── Scheduler imports ───
SYNC_INTERVAL_HOURS = 12
_scheduler_started = False

def _run_sync_task():
    """Background synchronization task."""
    while True:
        try:
            logger.info("=== SYNCHRO AUTO DEMARREE ===")
            next_run = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            logger.info(f"Prochaine synchro prevue dans {SYNC_INTERVAL_HOURS}h")

            try:
                from synchroniser_clients import synchroniser_clients
                synchroniser_clients()
                logger.info("Synchro auto terminee avec succes")
            except ImportError as e:
                logger.warning(
                    f"Script synchroniser_clients.py introuvable: {e}. "
                    "Placez-le a la racine du dossier backend/."
                )
            except Exception as e:
                logger.error(f"Erreur pendant la synchro: {e}")

            time.sleep(SYNC_INTERVAL_HOURS * 3600)

        except Exception as e:
            logger.error(f"Erreur scheduler: {e}")
            time.sleep(60)

def _start_scheduler():
    """Start the background scheduler thread."""
    global _scheduler_started
    if not _scheduler_started:
        thread = threading.Thread(target=_run_sync_task, daemon=True)
        thread.start()
        _scheduler_started = True
        logger.info(f"Scheduler de synchro demarre (intervalle: {SYNC_INTERVAL_HOURS}h)")


def _warmup_ollama():
    """
    Precharge le modele Ollama en RAM au demarrage du backend.

    Sans cela, la toute premiere question paie le chargement du modele
    (plusieurs dizaines de secondes, parfois > 180 s sur CPU) et part en
    timeout. Ce thread est en tache de fond : il ne retarde pas le demarrage.
    """
    try:
        from app.llm_service import appeler_ollama, MODEL_NAME

        logger.info(f"Prechauffage du modele {MODEL_NAME} en cours...")
        start = time.time()
        appeler_ollama(prompt="ok", temperature=0.0, num_predict=1)
        logger.info(
            "Modele %s pret (%.1fs). La premiere question sera rapide.",
            MODEL_NAME,
            time.time() - start,
        )
    except Exception as e:
        logger.warning(f"Prechauffage Ollama impossible: {e}")


def _start_warmup():
    """Lance le prechauffage sans bloquer le demarrage de l'API."""
    threading.Thread(target=_warmup_ollama, daemon=True).start()


# ─── Lifespan (remplace @app.on_event, deprecie depuis FastAPI 0.109) ───
@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("=== ERP AI COPILOT v4.0 DEMARRE ===")
    logger.info("Architecture: Pipeline 5 etapes")
    if os.getenv("ENABLE_LLM_WARMUP", "true").lower() == "true":
        _start_warmup()
    if os.getenv("ENABLE_SYNC_SCHEDULER", "true").lower() == "true":
        _start_scheduler()
    else:
        logger.info("Scheduler de synchro desactive (ENABLE_SYNC_SCHEDULER=false)")
    yield
    logger.info("=== ERP AI COPILOT ARRETE ===")


# ─── FastAPI Application ───
app = FastAPI(
    title="ERP AI Copilot API",
    description="API hybride SQL + SOAP pour Sage X3 (Dossier SEED) - Pipeline v4.0",
    version="4.0.0",
    lifespan=lifespan
)

# ---------------------------------------------------------------
# Fichiers statiques : cache des images recuperees dans Sage X3.
# Les photos sont telechargees automatiquement depuis Sage (SData) lors de
# l'affichage d'une fiche, puis servies ici pour ne pas rappeler Sage a
# chaque rafraichissement de Streamlit.
# ---------------------------------------------------------------
ensure_directories()
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
logger.info("Cache d'images Sage : %s fichier(s)", count_cached())

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Include API routes ───
from app.api import routes
app.include_router(routes.router, prefix="/api", tags=["chat"])


# ─── Legacy endpoints (backward compatibility) ───
@app.get("/health")
async def legacy_health_check():
    """Legacy health endpoint (redirects to API router)."""
    from app.api.schemas import HealthResponse
    return HealthResponse()


@app.get("/sync/status")
async def legacy_sync_status():
    """Legacy sync status endpoint."""
    from app.api.schemas import SyncStatusResponse
    return SyncStatusResponse(
        scheduler_active=_scheduler_started,
        sync_interval_hours=SYNC_INTERVAL_HOURS,
        next_sync=f"Toutes les {SYNC_INTERVAL_HOURS}h (clients uniquement)",
        note="Factures via SOAP temps reel (pas de synchro SQL)"
    )


# ─── Main entry point ───
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=os.getenv("API_HOST", "0.0.0.0"),
        port=int(os.getenv("API_PORT", "8000")),
        reload=os.getenv("API_RELOAD", "true").lower() == "true"
    )