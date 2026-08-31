"""
Configuration centralisée et externalisée du module RAG.
Aucune valeur codée en dur n'est utilisée ailleurs.
"""

import os

from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[3]
PROJECT_DIR = BACKEND_DIR.parent

RAG_DOCS_DIR = os.getenv(
    "RAG_DOCS_DIR",
    str(PROJECT_DIR / "docs")
)
RAG_CHROMA_DIR = os.getenv("RAG_CHROMA_DIR", str(BACKEND_DIR / "chroma_db"))
RAG_INDEX_STATE_FILE = os.getenv("RAG_INDEX_STATE_FILE", str(BACKEND_DIR / "rag_index_state.json"))
RAG_COLLECTION_NAME = os.getenv("RAG_COLLECTION_NAME", "sage_docs")
RAG_CHUNK_SIZE = int(os.getenv("RAG_CHUNK_SIZE", "1000"))
RAG_CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "200"))
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "5"))
RAG_SIMILARITY_THRESHOLD = float(os.getenv("RAG_SIMILARITY_THRESHOLD", "0.3"))
RAG_EMBEDDING_MODEL = os.getenv("RAG_EMBEDDING_MODEL", "nomic-embed-text")
RAG_MAX_CONTEXT_CHARS = int(os.getenv("RAG_MAX_CONTEXT_CHARS", "6000"))
RAG_EMBEDDING_WORKERS = int(os.getenv("RAG_EMBEDDING_WORKERS", "2"))
RAG_SYSTEM_PROMPT = os.getenv(
    "RAG_SYSTEM_PROMPT",
    "Tu es un assistant expert Sage X3. Tu réponds UNIQUEMENT à partir du "
    "contexte documentaire fourni. Si le contexte ne permet pas de répondre, "
    "dis-le clairement. N'invente aucune information. Réponds en français.",
)
RAG_CACHE_TTL = int(os.getenv("RAG_CACHE_TTL", "300"))