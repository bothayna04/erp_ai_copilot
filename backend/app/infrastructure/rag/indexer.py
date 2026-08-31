#!/usr/bin/env python3
"""
Script d'indexation de la documentation Sage X3.
Supporte : indexation complète, incrémentale, réindexation d'un seul document,
suppression ciblée, et détection des documents obsolètes.
"""

import argparse
import logging
import sys
from datetime import datetime, timezone
from typing import Optional

from .config import RAG_DOCS_DIR
from .loader import DocumentLoader
from .chunker import FixedSizeChunker
from .embedding import OllamaEmbeddingProvider
from .vector_store import ChromaVectorStore
from .index_manager import IndexManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("erp_copilot.rag.indexer")


def index_documents(
    docs_dir: Optional[str] = None,
    reset: bool = False,
    source_filter: Optional[str] = None,
    delete_source: Optional[str] = None,
) -> None:
    loader = DocumentLoader(docs_path=docs_dir or RAG_DOCS_DIR)
    chunker = FixedSizeChunker()
    embedder = OllamaEmbeddingProvider()
    store = ChromaVectorStore()
    manager = IndexManager(vector_store=store)

    if reset:
        logger.warning("Réinitialisation complète de l'index...")
        store.reset()
        manager.state.clear()
        manager._save_state()

    if delete_source:
        manager.remove_document(delete_source)
        logger.info(f"Suppression effectuée : {delete_source}")
        return

    logger.info(f"Chargement des documents depuis {loader.docs_path}...")
    documents = loader.load_all()
    if not documents:
        logger.error("Aucun document trouvé. Arrêt.")
        sys.exit(1)

    if source_filter:
        documents = [
            d for d in documents
            if d.source == source_filter or d.filename == source_filter
        ]
        if not documents:
            logger.error(f"Document non trouvé : {source_filter}")
            sys.exit(1)

    # Suppression des documents obsolètes
    stale = manager.get_stale_sources(documents)
    for s in stale:
        logger.info(f"Suppression du document obsolète : {s}")
        manager.remove_document(s)

    # Indexation incrémentale : uniquement les documents modifiés ou nouveaux
    to_index = [d for d in documents if not manager.is_up_to_date(d)]
    if not to_index:
        logger.info("Tous les documents sont à jour. Aucune indexation nécessaire.")
        return

    logger.info(f"{len(to_index)} document(s) à indexer ou réindexer...")
    for doc in to_index:
        doc.indexed_at = datetime.now(timezone.utc).isoformat()

    chunks = chunker.chunk(to_index)

    # Filtrage des chunks vides ou trop courts
    valid_chunks = [
    c for c in chunks
    if len(c.text.strip()) >= (10 if c.filename.lower().endswith(".csv") else 50)
]
    if len(valid_chunks) < len(chunks):
        logger.info(f"{len(chunks) - len(valid_chunks)} chunks vides/too-short filtrés")
    chunks = valid_chunks

    if not chunks:
        logger.warning("Aucun chunk généré.")
        return

    logger.info(f"Génération des embeddings ({len(chunks)} chunks)...")
    texts = [c.text for c in chunks]
    embeddings = embedder.embed(texts)

    logger.info("Stockage dans ChromaDB...")
    store.add(chunks, embeddings)

    for doc in to_index:
        manager.mark_indexed(doc)

    logger.info(f"Indexation terminée. {store.count()} chunks en base.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexe la documentation Sage X3 pour le RAG"
    )
    parser.add_argument(
        "--docs-dir", default=None, help="Répertoire contenant les documents"
    )
    parser.add_argument(
        "--reset", action="store_true", help="Réinitialise la base vectorielle"
    )
    parser.add_argument(
        "--source", default=None, help="Réindexe un seul document (source ou filename)"
    )
    parser.add_argument(
        "--delete", default=None, help="Supprime un document de l'index"
    )
    args = parser.parse_args()

    index_documents(
        docs_dir=args.docs_dir,
        reset=args.reset,
        source_filter=args.source,
        delete_source=args.delete,
    )


if __name__ == "__main__":
    main()