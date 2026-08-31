"""
Chunkers extensibles. FixedSizeChunker propage les métadonnées du document vers chaque chunk.

Règle CSV : un document issu d'un fichier .csv n'est JAMAIS découpé par
taille — chaque entrée CSV (délimitée par le séparateur "\\n\\n---\\n\\n" posé
par loader.py) devient un chunk indépendant. Les autres formats (PDF, DOCX,
TXT, MD) continuent d'être découpés par taille fixe avec chevauchement.
"""

import logging
import re
from abc import ABC, abstractmethod
from typing import List, Optional, Tuple

from .config import RAG_CHUNK_SIZE, RAG_CHUNK_OVERLAP
from .models import Document, Chunk

logger = logging.getLogger("erp_copilot.rag.chunker")

_ENTRY_SEPARATOR = "\n\n---\n\n"

_CODE_LINE = re.compile(r"^Code Sage X3\s*:\s*(.+)$", re.MULTILINE)
_DESCRIPTION_LINE = re.compile(r"^Description\s*:\s*(.+)$", re.MULTILINE)
# Format WNATABLE : la valeur est sur la ligne SUIVANT le libellé, pas sur la
# même ligne (voir loader.py::_format_wnatable_entry).
_NOM_OFFICIEL_LINE = re.compile(r"^Nom officiel\s*:\s*\r?\n(.+)$", re.MULTILINE)


def _extract_code_description(text: str) -> Tuple[Optional[str], Optional[str]]:
    code_match = _CODE_LINE.search(text)
    # Le loader écrit déjà le code en majuscules, mais on normalise ici aussi
    # au cas où un chunk viendrait d'ailleurs (édition manuelle, autre source).
    code = code_match.group(1).strip().upper() if code_match else None

    desc_match = _DESCRIPTION_LINE.search(text)
    if desc_match:
        description = desc_match.group(1).strip()
    else:
        nom_match = _NOM_OFFICIEL_LINE.search(text)
        description = nom_match.group(1).strip() if nom_match else None

    return code, description


def _build_keywords(code: Optional[str], description: Optional[str]) -> Optional[str]:
    if not code and not description:
        return None
    parts = [p.lower() for p in (code, description) if p]
    return ", ".join(parts) if parts else None


class Chunker(ABC):
    @abstractmethod
    def chunk(self, documents: List[Document]) -> List[Chunk]:
        raise NotImplementedError


class FixedSizeChunker(Chunker):
    def __init__(self, chunk_size: Optional[int] = None, chunk_overlap: Optional[int] = None):
        self.chunk_size = chunk_size or RAG_CHUNK_SIZE
        self.chunk_overlap = chunk_overlap or RAG_CHUNK_OVERLAP

    def chunk(self, documents: List[Document]) -> List[Chunk]:
        chunks: List[Chunk] = []
        for doc in documents:
            if self._is_csv(doc):
                texts = self._split_csv_entries(doc.content)
            else:
                texts = self._split(doc.content)

            for i, text in enumerate(texts):
                code, description = _extract_code_description(text)
                chunks.append(Chunk(
                    id=f"{doc.source}_chunk_{i}",
                    text=text,
                    source=doc.source,
                    filename=doc.filename,
                    chunk_index=i,
                    title=doc.title,
                    doc_type=doc.doc_type,
                    version=doc.version,
                    code=code,
                    description=description,
                    keywords=_build_keywords(code, description),
                ))
        logger.info(f"{len(chunks)} chunks générés depuis {len(documents)} documents")
        return chunks

    @staticmethod
    def _is_csv(doc: Document) -> bool:
        return doc.source.lower().endswith(".csv") or doc.filename.lower().endswith(".csv")

    @staticmethod
    def _split_csv_entries(text: str) -> List[str]:
        entries = [entry.strip() for entry in text.split(_ENTRY_SEPARATOR) if entry.strip()]
        # Filet de sécurité : si le séparateur n'est pas présent (CSV à une
        # seule ligne par ex.), on garde le document entier comme un seul chunk
        # plutôt que de le découper par taille.
        return entries or ([text] if text.strip() else [])

    def _split(self, text: str) -> List[str]:
        if len(text) <= self.chunk_size:
            return [text]
        parts: List[str] = []
        start = 0
        while start < len(text):
            end = start + self.chunk_size
            parts.append(text[start:end])
            start += self.chunk_size - self.chunk_overlap
        return parts