"""
RAG Executor Service. Adaptateur entre le pipeline et le module RAG.
Produit un QueryResult standard pour respecter l'interface de l'Executor principal.
"""

import logging
from typing import Optional

from app.domain.models import RAGQuery, QueryResult
from app.domain.enums import SourceType
from .generator import RAGGenerator

logger = logging.getLogger("erp_copilot.rag.executor")


class RAGExecutorService:
    def __init__(self, generator: Optional[RAGGenerator] = None):
        self.generator = generator or RAGGenerator()

    def execute(self, query: RAGQuery) -> QueryResult:
        logger.info(f"Exécution RAG : {query.question[:60]}...")
        try:
            result = self.generator.generate(query)
            return QueryResult(
                data=[{
                    "answer": result["answer"],
                    "sources": result["sources"],
                    "context": result["context"],
                }],
                success=True,
                source=SourceType.RAG,
            )
        except Exception as e:
            logger.error(f"Erreur RAG : {e}")
            return QueryResult(
                data=[],
                error=f"Erreur RAG : {str(e)}",
                success=False,
                source=SourceType.RAG,
            )