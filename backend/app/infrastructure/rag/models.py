"""
Modèles internes légers du module RAG.
Document, Chunk et SearchResult portent les métadonnées riches nécessaires aux citations.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, Optional


@dataclass
class Document:
    source: str
    content: str
    filename: str
    title: Optional[str] = None
    doc_type: Optional[str] = None
    version: Optional[str] = None
    indexed_at: Optional[str] = None


@dataclass
class Chunk:
    id: str
    text: str
    source: str
    filename: str
    chunk_index: int
    title: Optional[str] = None
    section: Optional[str] = None
    chapter: Optional[str] = None
    page: Optional[int] = None
    doc_type: Optional[str] = None
    version: Optional[str] = None
    indexed_at: Optional[str] = None
    # Nouveaux champs : renseignés quand le chunk provient d'une entrée
    # "Code Sage X3 : ... / Description : ..." (voir loader.py / chunker.py)
    code: Optional[str] = None
    description: Optional[str] = None
    # Mots-clés (code + description en minuscules, séparés par virgule) pour
    # une future recherche hybride / filtrage par mot-clé.
    keywords: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    text: str
    metadata: Dict[str, Any]
    score: float
    # True quand le résultat vient d'une recherche exacte par code (métadonnée
    # "code" en base) plutôt que de la recherche vectorielle.
    exact_match: bool = False