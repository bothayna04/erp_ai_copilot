"""
Gestionnaire d'état d'indexation avec écriture atomique.
Permet l'indexation incrémentale, la réindexation ciblée et la suppression.
"""

import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from .config import RAG_INDEX_STATE_FILE
from .models import Document
from .vector_store import VectorStore

logger = logging.getLogger("erp_copilot.rag.index_manager")


class IndexManager:
    def __init__(self, vector_store: VectorStore, state_file: Optional[str] = None):
        self.vector_store = vector_store
        self.state_file = Path(state_file or RAG_INDEX_STATE_FILE)
        self.state: Dict[str, str] = self._load_state()

    def _load_state(self) -> Dict[str, str]:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception as e:
                logger.warning(f"État d'indexation corrompu : {e}")
        return {}

    def _save_state(self) -> None:
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=self.state_file.parent, suffix=".tmp"
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(self.state, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, self.state_file)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def _hash(self, content: str) -> str:
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def is_up_to_date(self, doc: Document) -> bool:
        current_hash = self._hash(doc.content)
        return self.state.get(doc.source) == current_hash

    def mark_indexed(self, doc: Document) -> None:
        self.state[doc.source] = self._hash(doc.content)
        self._save_state()

    def remove_document(self, source: str) -> None:
        self.vector_store.delete_by_source(source)
        if source in self.state:
            del self.state[source]
            self._save_state()
            logger.info(f"Document retiré de l'index : {source}")

    def get_stale_sources(self, current_docs: List[Document]) -> List[str]:
        current_sources = {d.source for d in current_docs}
        return [s for s in self.state if s not in current_sources]

    def list_indexed(self) -> List[str]:
        return list(self.state.keys())