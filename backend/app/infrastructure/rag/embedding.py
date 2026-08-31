"""
Providers d'embedding extensibles.
L'implémentation Ollama réutilise strictement le service LLM existant (generer_embedding).
Parallélisation via ThreadPoolExecutor pour l'indexation.
"""

import logging
import os
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional

from app.llm_service import generer_embedding
from .config import RAG_EMBEDDING_MODEL, RAG_EMBEDDING_WORKERS

logger = logging.getLogger("erp_copilot.rag.embedding")


class EmbeddingProvider(ABC):
    @abstractmethod
    def embed(self, texts: List[str]) -> List[List[float]]:
        raise NotImplementedError


class OllamaEmbeddingProvider(EmbeddingProvider):
    def __init__(self, model: Optional[str] = None, max_workers: Optional[int] = None):
        self.model = model or RAG_EMBEDDING_MODEL
        self.max_workers = max_workers or RAG_EMBEDDING_WORKERS

    def embed(self, texts: List[str]) -> List[List[float]]:
        logger.info(f"Génération de {len(texts)} embeddings via {self.model}")
        if len(texts) == 1:
            return [generer_embedding(texts[0], model=self.model)]

        results: List[Optional[List[float]]] = [None] * len(texts)
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(generer_embedding, t, self.model): i
                for i, t in enumerate(texts)
            }
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    results[idx] = future.result()
                except Exception as e:
                    logger.error(f"Erreur embedding index {idx} : {e}")
                    raise
        return results  # type: ignore