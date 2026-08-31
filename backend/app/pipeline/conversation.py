# -*- coding: utf-8 -*-
"""
MEMOIRE CONVERSATIONNELLE
=========================

Permet a "Et ses contrats ?" de comprendre que "ses" designe ES007.

On ne memorise QUE des faits verifies : les codes reellement utilises et
l'entite reellement interrogee lors du tour precedent. Jamais du texte libre,
jamais une donnee inventee.

Stockage en memoire du processus, avec expiration. Aucune dependance
externe : ni Redis, ni base, ni modification du frontend.
"""

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

SESSION_TTL_SECONDS = int(os.getenv("CONTEXT_TTL_SECONDS", "1800"))
MAX_TURNS = 6


@dataclass
class Turn:
    message: str
    primary_entity: str
    codes: Dict[str, str] = field(default_factory=dict)   # field -> value
    entity_of_code: Dict[str, str] = field(default_factory=dict)  # field -> entity
    result_count: int = 0
    timestamp: float = field(default_factory=time.time)


@dataclass
class Session:
    turns: List[Turn] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)

    def add(self, turn: Turn) -> None:
        self.turns.append(turn)
        if len(self.turns) > MAX_TURNS:
            self.turns = self.turns[-MAX_TURNS:]
        self.updated_at = time.time()


class ConversationMemory:
    """Memoire courte, thread-safe."""

    def __init__(self) -> None:
        self._sessions: Dict[str, Session] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def _purge(self) -> None:
        now = time.time()
        expired = [
            key for key, session in self._sessions.items()
            if now - session.updated_at > SESSION_TTL_SECONDS
        ]
        for key in expired:
            self._sessions.pop(key, None)

    def remember(
        self,
        session_id: str,
        message: str,
        primary_entity: str,
        codes: Dict[str, str],
        entity_of_code: Optional[Dict[str, str]] = None,
        result_count: int = 0,
    ) -> None:
        with self._lock:
            self._purge()
            session = self._sessions.setdefault(session_id, Session())
            session.add(Turn(
                message=message,
                primary_entity=primary_entity,
                codes=dict(codes or {}),
                entity_of_code=dict(entity_of_code or {}),
                result_count=result_count,
            ))

    def last_turn(self, session_id: str) -> Optional[Turn]:
        with self._lock:
            self._purge()
            session = self._sessions.get(session_id)
            if not session or not session.turns:
                return None
            return session.turns[-1]

    def last_turn_codes(self, session_id: str) -> Dict[str, Any]:
        """
        Codes du DERNIER tour qui en contenait, et de celui-la seulement.

        C'est la seule lecture correcte pour un rebond du type "Et ses
        factures ?" : "ses" ne peut designer que le sujet du tour precedent,
        jamais un code cite trois questions plus tot. known_codes() empile
        au contraire tous les codes de la session, ce qui ajoutait un filtre
        parasite (ex : invoice_number d'une question anterieure) et ramenait
        zero resultat.
        """
        with self._lock:
            self._purge()
            session = self._sessions.get(session_id)
            if not session:
                return {}
            for turn in reversed(session.turns):
                if not turn.codes:
                    continue
                return {
                    field_name: (value, turn.entity_of_code.get(field_name, ""))
                    for field_name, value in turn.codes.items()
                    if value
                }
            return {}

    def known_codes(self, session_id: str) -> Dict[str, Any]:
        """
        Derniere valeur connue pour chaque type de code, du plus recent au
        plus ancien : {'client_code': ('ES007', 'client'), ...}
        """
        with self._lock:
            self._purge()
            session = self._sessions.get(session_id)
            if not session:
                return {}
            known: Dict[str, Any] = {}
            for turn in session.turns:
                for field_name, value in turn.codes.items():
                    known[field_name] = (
                        value, turn.entity_of_code.get(field_name, "")
                    )
            return known

    def clear(self, session_id: Optional[str] = None) -> None:
        with self._lock:
            if session_id is None:
                self._sessions.clear()
            else:
                self._sessions.pop(session_id, None)

    def size(self) -> int:
        with self._lock:
            return len(self._sessions)


# Instance partagee par l'orchestrateur
MEMORY = ConversationMemory()
