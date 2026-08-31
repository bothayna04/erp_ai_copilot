"""
Vector Stores extensibles. ChromaDB avec métadonnées riches et verrou d'écriture.
"""

import logging
import threading
from abc import ABC, abstractmethod
from typing import List, Optional

from .config import RAG_CHROMA_DIR, RAG_COLLECTION_NAME
from .models import Chunk

logger = logging.getLogger("erp_copilot.rag.vector_store")


class VectorStore(ABC):
    @abstractmethod
    def add(self, chunks: List[Chunk], embeddings: List[List[float]]) -> None:
        raise NotImplementedError

    @abstractmethod
    def search(self, embedding: List[float], top_k: int) -> List[dict]:
        raise NotImplementedError

    @abstractmethod
    def get_by_code(self, code: str) -> List[dict]:
        raise NotImplementedError

    @abstractmethod
    def delete_by_source(self, source: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_sources(self) -> List[str]:
        raise NotImplementedError

    @abstractmethod
    def count(self) -> int:
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> None:
        raise NotImplementedError


class ChromaVectorStore(VectorStore):
    def __init__(self, persist_dir: Optional[str] = None, collection_name: Optional[str] = None):
        import chromadb

        self.persist_dir = persist_dir or RAG_CHROMA_DIR
        self.collection_name = collection_name or RAG_COLLECTION_NAME
        self.client = chromadb.PersistentClient(path=self.persist_dir)
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._write_lock = threading.Lock()
        logger.info(f"Collection ChromaDB '{self.collection_name}' prête")

    def add(self, chunks: List[Chunk], embeddings: List[List[float]]) -> None:
        if not chunks:
            logger.warning("Aucun chunk à enregistrer dans ChromaDB")
            return

        logger.info(
            f"Préparation du stockage : {len(chunks)} chunks et {len(embeddings)} embeddings"
        )

        if len(chunks) != len(embeddings):
            raise ValueError(
                f"Nombre incohérent : {len(chunks)} chunks mais {len(embeddings)} embeddings"
            )

        ids = [c.id for c in chunks]
        texts = [c.text for c in chunks]

        # Sanitisation stricte des métadonnées (évite les valeurs None incompatibles avec ChromaDB)
        metadatas = [
            {
                "source": c.source or "",
                "filename": c.filename or "",
                "chunk_index": int(c.chunk_index),
                "title": c.title or "",
                "section": c.section or "",
                "chapter": c.chapter or "",
                "page": int(c.page or 0),
                "doc_type": c.doc_type or "",
                "version": c.version or "",
                "indexed_at": c.indexed_at or "",
                "code": c.code or "",
                "description": c.description or "",
                "keywords": c.keywords or "",
            }
            for c in chunks
        ]

        logger.info("Début de collection.add()...")

        try:
            with self._write_lock:
                self.collection.add(
                    ids=ids,
                    documents=texts,
                    embeddings=embeddings,
                    metadatas=metadatas,
                )

            logger.info(f"SUCCESS : {len(chunks)} chunks enregistrés dans ChromaDB")
            logger.info(f"Nombre total dans la collection : {self.collection.count()}")

        except Exception:
            logger.exception("ERREUR pendant le stockage des chunks dans ChromaDB")
            raise

    def search(self, embedding: List[float], top_k: int) -> List[dict]:
        results = self.collection.query(
            query_embeddings=[embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )
        documents: List[dict] = []
        if not results or not results.get("ids") or not results["ids"][0]:
            return documents

        for i in range(len(results["ids"][0])):
            documents.append({
                "text": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "distance": results["distances"][0][i],
            })
        return documents

    def get_by_code(self, code: str) -> List[dict]:
        """
        Recherche exacte par métadonnée "code", sans passer par l'embedding
        ni la recherche vectorielle. Utilisé par le retriever pour répondre
        instantanément aux questions du type "c quoi RVMVAL".
        """
        normalized_code = (code or "").strip().upper()
        if not normalized_code:
            return []

        try:
            results = self.collection.get(
                where={"code": normalized_code},
                include=["documents", "metadatas"],
            )
        except Exception as e:
            logger.error(f"Erreur recherche exacte code={normalized_code} : {e}")
            return []

        documents: List[dict] = []
        if not results or not results.get("ids"):
            return documents

        ids = results["ids"]
        docs = results.get("documents") or []
        metas = results.get("metadatas") or []

        for i in range(len(ids)):
            documents.append({
                "text": docs[i] if i < len(docs) else "",
                "metadata": metas[i] if i < len(metas) else {},
                "distance": 0.0,
            })
        return documents

    def delete_by_source(self, source: str) -> None:
        with self._write_lock:
            try:
                self.collection.delete(where={"source": source})
                logger.info(f"Documents supprimés pour source={source}")
            except Exception as e:
                logger.error(f"Erreur suppression source={source} : {e}")

    def get_sources(self) -> List[str]:
        try:
            results = self.collection.get(limit=5000, include=["metadatas"])
            if not results or not results.get("metadatas"):
                return []
            return list({m["source"] for m in results["metadatas"] if m.get("source")})
        except Exception as e:
            logger.error(f"Erreur récupération sources : {e}")
            return []

    def count(self) -> int:
        return self.collection.count()

    def reset(self) -> None:
        with self._write_lock:
            self.client.delete_collection(self.collection.name)
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            logger.warning("Vector store réinitialisé")