"""
Retriever RAG Sage X3.

Fonctions :
- Détection d'une requête "code Sage X3" et recherche exacte (sans embedding)
- Génération de l'embedding de la question (fallback)
- Recherche dans ChromaDB
- Filtrage par distance
- Cache des résultats
- Logs détaillés pour vérifier les chunks récupérés
"""

import logging
import os
import re
from abc import ABC, abstractmethod
from typing import List, Optional

from .config import (
    RAG_TOP_K,
    RAG_SIMILARITY_THRESHOLD,
    RAG_CACHE_TTL,
)
from .models import SearchResult
from .embedding import (
    EmbeddingProvider,
    OllamaEmbeddingProvider,
)
from .vector_store import (
    VectorStore,
    ChromaVectorStore,
)
from .cache import (
    CacheProvider,
    InMemoryCacheProvider,
)

logger = logging.getLogger("erp_copilot.rag.retriever")


# --- Détection de requêtes "code Sage X3" -----------------------------------
#
# But : reconnaître "c quoi RVMVAL", "c'est quoi RVMVAL", "que signifie
# SAITRS", "définition GESPIH", "abréviation XXX", ou un code isolé
# (ex: "RVMVAL"), AVANT de lancer l'embedding + la recherche vectorielle.

_QUESTION_PATTERNS = [
    re.compile(r"\bc\s*'?\s*est\s+quoi\s+([A-Za-z0-9_]{2,20})\b", re.IGNORECASE),
    re.compile(r"\bc\s+quoi\s+([A-Za-z0-9_]{2,20})\b", re.IGNORECASE),
    re.compile(r"\bque\s+signifie\s+([A-Za-z0-9_]{2,20})\b", re.IGNORECASE),
    re.compile(r"\bd[ée]finition\s+(?:de\s+)?([A-Za-z0-9_]{2,20})\b", re.IGNORECASE),
    re.compile(r"\babr[ée]viation\s+(?:de\s+)?([A-Za-z0-9_]{2,20})\b", re.IGNORECASE),
    re.compile(r"^\s*code\s+([A-Za-z0-9_]{2,20})\s*$", re.IGNORECASE),
]

# Un code Sage X3 isolé : uniquement lettres/chiffres, 4 à 15 caractères.
_BARE_CODE_PATTERN = re.compile(r"^[A-Z0-9]{4,15}$")

# Ponctuation de fin/début de phrase à ignorer : "RVMVAL ?", "RVMVAL.",
# "RVMVAL :" doivent être détectés comme le code isolé "RVMVAL".
_EDGE_PUNCTUATION = " ?.:;,!¿¡\"'"


def _extract_candidate_code(query: str) -> Optional[str]:
    stripped = query.strip().strip(_EDGE_PUNCTUATION)
    if not stripped:
        return None

    for pattern in _QUESTION_PATTERNS:
        match = pattern.search(stripped)
        if match:
            return match.group(1).upper()

    single_token = stripped if " " not in stripped else None
    if single_token and _BARE_CODE_PATTERN.match(single_token.upper()):
        return single_token.upper()

    return None


class Reranker(ABC):
    """
    Interface pour un futur reranker.
    """

    @abstractmethod
    def rerank(
        self,
        query: str,
        results: List[SearchResult],
    ) -> List[SearchResult]:
        raise NotImplementedError


class DocumentRetriever(ABC):
    """
    Interface commune des retrievers.
    """

    @abstractmethod
    def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> List[SearchResult]:
        raise NotImplementedError


class SageDocumentRetriever(DocumentRetriever):
    """
    Retriever principal de la documentation Sage X3.
    """

    def __init__(
        self,
        embedding_provider: Optional[EmbeddingProvider] = None,
        vector_store: Optional[VectorStore] = None,
        cache_provider: Optional[CacheProvider] = None,
        reranker: Optional[Reranker] = None,
    ):
        self.embedding_provider = (
            embedding_provider
            or OllamaEmbeddingProvider()
        )

        self.vector_store = (
            vector_store
            or ChromaVectorStore()
        )

        self.cache = (
            cache_provider
            or InMemoryCacheProvider()
        )

        self.reranker = reranker

        self.similarity_threshold = float(
            os.getenv(
                "RAG_SIMILARITY_THRESHOLD",
                str(RAG_SIMILARITY_THRESHOLD),
            )
        )

        # Seuil plus permissif appliqué uniquement aux chunks "fiche code"
        # (métadonnée "code" non vide). Ces chunks sont courts, denses et
        # gorgés de synonymes (voir loader.py) : un score légèrement plus
        # élevé y est beaucoup moins risqué que sur un chunk de prose libre,
        # donc ils méritent une marge plus large avant rejet. Ceci ne sert
        # que de filet de sécurité : le cas nominal ("c quoi RVMVAL") est
        # traité en amont par la recherche exacte (_retrieve_by_exact_code),
        # qui ne dépend d'aucun seuil de distance.
        self.code_similarity_threshold = float(
            os.getenv(
                "RAG_CODE_SIMILARITY_THRESHOLD",
                str(self.similarity_threshold + 0.15),
            )
        )

    def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> List[SearchResult]:

        query = (query or "").strip()

        if not query:
            logger.warning(
                "Recherche RAG ignorée : question vide."
            )
            return []

        k = top_k or RAG_TOP_K

        cache_key = (
            f"rag:{hash(query.lower())}:{k}"
        )

        cached = self.cache.get(cache_key)

        if cached is not None:
            logger.info(
                "Cache hit pour la requête RAG."
            )
            return cached

        # --- Étape 0 : détection + recherche exacte par code -----------
        candidate_code = _extract_candidate_code(query)

        if candidate_code:
            logger.info(
                "Code Sage X3 détecté dans la requête : %s",
                candidate_code,
            )
            exact_results = self._retrieve_by_exact_code(candidate_code)
            if exact_results:
                self.cache.set(cache_key, exact_results, ttl=RAG_CACHE_TTL)
                return exact_results

            logger.info(
                "Aucune correspondance exacte pour le code %s. "
                "Bascule sur la recherche vectorielle.",
                candidate_code,
            )

        logger.info(
            "Recherche RAG : %s...",
            query[:100],
        )

        embeddings = (
            self.embedding_provider.embed([query])
        )

        if (
            not embeddings
            or not embeddings[0]
        ):
            logger.error(
                "Impossible de générer "
                "l'embedding de la question."
            )
            return []

        raw_results = self.vector_store.search(
            embeddings[0],
            k,
        )

        logger.info(
            "%d résultat(s) brut(s) récupéré(s) "
            "depuis ChromaDB.",
            len(raw_results),
        )

        results: List[SearchResult] = []

        for index, result in enumerate(
            raw_results,
            start=1,
        ):
            distance = float(
                result.get("distance", 999.0)
            )

            metadata = (
                result.get("metadata")
                or {}
            )

            text = (
                result.get("text")
                or ""
            )

            logger.info(
                "RAG brut #%d | distance=%.4f "
                "| fichier=%s | extrait=%s",
                index,
                distance,
                metadata.get(
                    "filename",
                    "Inconnu",
                ),
                text[:250]
                .replace("\n", " "),
            )

            if (
                distance
                > self.similarity_threshold
            ):
                effective_threshold = (
                    self.code_similarity_threshold
                    if metadata.get("code")
                    else self.similarity_threshold
                )

                if distance <= effective_threshold:
                    logger.info(
                        "RAG conservé #%d malgré le seuil standard : "
                        "distance %.4f <= seuil élargi %.4f "
                        "(chunk fiche code=%s).",
                        index,
                        distance,
                        effective_threshold,
                        metadata.get("code"),
                    )
                else:
                    logger.info(
                        "RAG rejeté #%d : "
                        "distance %.4f > seuil %.4f",
                        index,
                        distance,
                        effective_threshold,
                    )
                    continue

            results.append(
                SearchResult(
                    text=text,
                    metadata=metadata,
                    score=distance,
                )
            )

        if not results:
            logger.warning(
                "Aucun chunk pertinent après "
                "filtrage."
            )
            return []

        if self.reranker:
            results = self.reranker.rerank(
                query,
                results,
            )

        self.cache.set(
            cache_key,
            results,
            ttl=RAG_CACHE_TTL,
        )

        logger.info(
            "%d chunk(s) conservé(s) "
            "après filtrage.",
            len(results),
        )

        return results

    def _retrieve_by_exact_code(self, code: str) -> List[SearchResult]:
        """
        Recherche directe par métadonnée "code" dans ChromaDB, sans appel à
        l'embedding provider. C'est ici que la majeure partie de la latence
        est évitée pour les questions de type "c quoi RVMVAL".
        """
        raw_results = self.vector_store.get_by_code(code)

        results: List[SearchResult] = [
            SearchResult(
                text=result.get("text") or "",
                metadata=result.get("metadata") or {},
                score=0.0,
                exact_match=True,
            )
            for result in raw_results
        ]

        if results:
            logger.info(
                "%d chunk(s) trouvé(s) par correspondance exacte pour le code %s.",
                len(results),
                code,
            )

        return results