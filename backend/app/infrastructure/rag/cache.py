"""
Cache abstrait pour les résultats de recherche RAG.
Implémentation mémoire thread-safe avec LRU et TTL.
Remplaçable par Redis via injection.
"""

import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from typing import Any, Optional, Dict

logger = logging.getLogger("erp_copilot.rag.cache")


class CacheProvider(ABC):
    @abstractmethod
    def get(self, key: str) -> Optional[Any]:
        raise NotImplementedError

    @abstractmethod
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def clear(self) -> None:
        raise NotImplementedError


class InMemoryCacheProvider(CacheProvider):
    def __init__(self, max_size: int = 1000):
        self._store: OrderedDict[str, Any] = OrderedDict()
        self._expires: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._max_size = max_size

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            now = time.time()
            if key in self._expires and self._expires[key] < now:
                self._store.pop(key, None)
                self._expires.pop(key, None)
                return None
            if key in self._store:
                self._store.move_to_end(key)
            return self._store.get(key)

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        with self._lock:
            if len(self._store) >= self._max_size and key not in self._store:
                oldest = next(iter(self._store))
                self._store.pop(oldest, None)
                self._expires.pop(oldest, None)
            self._store[key] = value
            self._store.move_to_end(key)
            if ttl:
                self._expires[key] = time.time() + ttl
            elif key in self._expires:
                del self._expires[key]

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)
            self._expires.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._expires.clear()
            logger.info("Cache mémoire vidé")