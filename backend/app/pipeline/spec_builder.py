# -*- coding: utf-8 -*-
"""
SPEC BUILDER
============

Fabrique le QuerySpec a partir de trois sources, sans jamais demander a
llama3:8b plus que ce qu'il sait faire :

  1. UserIntent (llama3:8b)   -> intention, entite principale, filtres simples
  2. Extracteur deterministe  -> codes, dates, operateurs, agregations, tri
  3. Memoire conversationnelle -> "Et ses contrats ?"

Le prompt Understanding n'est PAS modifie. Si le LLM se trompe ou expire,
l'extracteur suffit a produire un QuerySpec exploitable.

Regle d'affectation d'une condition a une entite (unique, generique) :
  si l'entite interrogee possede le champ  -> la condition lui est rattachee
                                              (Sage pourra la filtrer)
  sinon                                    -> la condition reste sur son
                                              entite d'origine et le planner
                                              cherchera le chemin.
"""

import logging
from typing import Any, Dict, List, Optional

from app.domain import semantic
from app.domain.query_spec import (
    Aggregation, Condition, OPERATION_AGGREGATE, OPERATION_GET, OPERATION_LIST,
    OP_BETWEEN, OP_EQ, QuerySpec, Sort, Unresolved,
)
from app.pipeline import extractor as extraction_module
from app.pipeline.conversation import MEMORY

logger = logging.getLogger("erp_copilot.pipeline.spec")

_LIST_MARKERS = ("quels", "quelles", "liste", "lister", "par ", "chaque", "repartition")
_DETAIL_MARKERS = ("qui est", "montre", "affiche", "donne moi la", "detail", "fiche")

# IntentType (LLM) -> operation QuerySpec
_INTENT_TO_OPERATION = {
    "count": OPERATION_AGGREGATE,
    "sum": OPERATION_AGGREGATE,
    "detail": OPERATION_GET,
    "list": OPERATION_LIST,
    "search": OPERATION_LIST,
}

# Champs de FilterCriteria (existant) -> champ semantique
_FILTER_FIELDS = {
    "client_code": "client_code",
    "invoice_number": "invoice_number",
    "item_code": "item_code",
    "contract_number": "contract_number",
    "category": "category",
    "site": "site",
    "city": "city",
    "status": "status",
}

# Champ semantique -> entite naturelle (quand l'entite interrogee ne l'a pas)
_NATURAL_ENTITY = {
    "client_code": "client",
    "invoice_number": "invoice",
    "item_code": "product",
    "contract_number": "contract",
    "city": "client",
    "site": "stock",
}


class SpecBuilderService:

    def build(
        self,
        message: str,
        intent: Any = None,
        session_id: str = "default",
    ) -> QuerySpec:
        hints = extraction_module.extract(message or "")

        primary = self._primary_entity(hints, intent)
        spec = QuerySpec(
            primary_entity=primary,
            raw_message=message or "",
            confidence=float(getattr(intent, "confidence", 0.0) or 0.0),
        )
        spec.related_entities = [e for e in hints.entities if e != primary]

        self._apply_codes(spec, hints)
        self._apply_llm_filters(spec, intent)
        self._apply_dates(spec, hints, message or "")
        self._apply_amount(spec, hints)
        self._apply_context(spec, hints, session_id)
        self._apply_aggregation(spec, hints, message or "")
        self._apply_sort_and_limit(spec, hints, message or "")
        self._apply_operation(spec, intent, message or "")

        logger.info("QUERY SPEC : %s", spec.describe())
        return spec

    # ==================================================================
    def _primary_entity(self, hints, intent) -> str:
        # 1. entite explicitement citee dans la question (la premiere est
        #    celle sur laquelle porte reellement la question)
        if hints.entities:
            return hints.entities[0]

        # 2. entite deduite par llama3:8b
        raw = getattr(intent, "entity", None)
        name = str(getattr(raw, "value", raw) or "").lower()
        if semantic.get_entity(name) is not None:
            return name

        # 3. entite du premier code reconnu
        if hints.codes:
            return hints.codes[0].entity

        return "unknown"

    # ==================================================================
    def _attach(self, spec: QuerySpec, field_name: str, entity_hint: str,
                operator: str, value: Any, source_text: str = "",
                origin: str = "extractor") -> None:
        """Rattache une condition a la bonne entite (regle unique)."""
        primary = semantic.get_entity(spec.primary_entity)
        if primary is not None and primary.field(field_name) is not None:
            target = spec.primary_entity
        elif semantic.get_entity(entity_hint) is not None:
            target = entity_hint
        else:
            spec.unresolved.append(Unresolved(
                kind="unknown_field",
                detail="{0} = {1}".format(field_name, value),
                reason="aucune entite connue ne porte ce champ",
            ))
            return

        spec.add_condition(Condition(
            entity=target,
            field=field_name,
            operator=operator,
            value=value,
            source_text=source_text,
            origin=origin,
        ))

    # ==================================================================
    def _apply_codes(self, spec: QuerySpec, hints) -> None:
        for code in hints.codes:
            self._attach(
                spec, code.field, code.entity, OP_EQ, code.value,
                source_text=code.source_text, origin="extractor",
            )

    def _apply_llm_filters(self, spec: QuerySpec, intent) -> None:
        """Recupere ce que llama3:8b a compris, sans jamais l'ecraser."""
        filters = getattr(intent, "filters", None)
        if filters is None:
            return

        for attribute, field_name in _FILTER_FIELDS.items():
            value = getattr(filters, attribute, None)
            if value in (None, ""):
                continue
            entity_hint = _NATURAL_ENTITY.get(field_name, spec.primary_entity)
            primary = semantic.get_entity(spec.primary_entity)
            already = (
                primary is not None
                and primary.field(field_name) is not None
                and spec.has_condition(spec.primary_entity, field_name)
            )
            if already or spec.has_condition(entity_hint, field_name):
                continue
            self._attach(spec, field_name, entity_hint, OP_EQ, value, origin="llm")

    def _apply_dates(self, spec: QuerySpec, hints, message: str) -> None:
        if not hints.dates:
            return

        entity_def = semantic.get_entity(spec.primary_entity)
        if entity_def is None:
            return

        field_name = extraction_module.detect_date_field(spec.primary_entity, message)
        if not field_name:
            field_name = entity_def.date_field

        if not field_name:
            for hit in hints.dates:
                spec.unresolved.append(Unresolved(
                    kind="unsupported_field",
                    detail="periode {0}".format(hit.source_text or hit.value),
                    reason="{0} ne porte aucune date".format(entity_def.label),
                ))
            return

        for hit in hints.dates:
            spec.add_condition(Condition(
                entity=spec.primary_entity,
                field=field_name,
                operator=hit.operator,
                value=hit.value,
                source_text=hit.source_text,
                origin="extractor",
            ))

    def _apply_amount(self, spec: QuerySpec, hints) -> None:
        if hints.amount is None:
            return
        entity_def = semantic.get_entity(spec.primary_entity)
        if entity_def is None:
            return

        field_name = entity_def.amount_field or entity_def.quantity_field
        if not field_name:
            spec.unresolved.append(Unresolved(
                kind="unsupported_field",
                detail=hints.amount.source_text,
                reason="{0} ne porte aucun montant".format(entity_def.label),
            ))
            return

        spec.add_condition(Condition(
            entity=spec.primary_entity,
            field=field_name,
            operator=hints.amount.operator,
            value=hints.amount.value,
            source_text=hints.amount.source_text,
            origin="extractor",
        ))

    # ==================================================================
    def _apply_context(self, spec: QuerySpec, hints, session_id: str) -> None:
        """"Et ses contrats ?" : on reprend les codes du tour precedent."""
        if hints.codes:
            return
        if not hints.followup:
            return

        # On ne reprend QUE les codes du dernier tour qui en contenait.
        # known_codes() empile toute la session : sur "Et ses factures ?"
        # il reinjectait un invoice_number cite plusieurs questions plus
        # tot, ce qui produisait un filtre impossible (0 resultat).
        known = MEMORY.last_turn_codes(session_id)
        if not known:
            return

        primary = semantic.get_entity(spec.primary_entity)
        candidates = self._context_candidates(spec, known, primary)
        if not candidates:
            return

        # Un rebond ne redemande jamais la fiche deja affichee : si le
        # contexte contient la cle de l'entite interrogee ET un autre code
        # exploitable, la cle est ecartee. Exemple : apres "Montre la
        # facture X", "et ses factures ?" doit filtrer sur le client, pas
        # sur X. En revanche, si la cle est le SEUL code disponible, on la
        # garde : c'est alors le seul rattachement possible.
        key_field = getattr(primary, "key_field", None) if primary is not None else None
        if key_field:
            without_key = [c for c in candidates if c[0] != key_field]
            if without_key:
                candidates = without_key

        used: Dict[str, Any] = {}
        for field_name, value, entity_hint in candidates:
            self._attach(
                spec, field_name, entity_hint, OP_EQ, value,
                source_text="contexte", origin="context",
            )
            used[field_name] = value

        if used:
            spec.context_ref = {"session": session_id, "reused": used}
            logger.info("Contexte conversationnel repris : %s", used)

    # ==================================================================
    def _context_candidates(self, spec: QuerySpec, known, primary):
        """
        Codes du contexte reellement rattachables au spec courant.

        Renvoie une liste de tuples (field_name, value, entity_hint). Un code
        n'est retenu que s'il appartient a l'entite interrogee, ou a une
        entite reliee par un chemin connu du graphe semantique.
        """
        candidates = []
        for field_name, payload in known.items():
            value, entity_hint = payload
            if not value:
                continue
            if primary is not None and primary.field(field_name) is not None:
                if spec.has_condition(spec.primary_entity, field_name):
                    continue
                candidates.append(
                    (field_name, value, entity_hint or spec.primary_entity)
                )
            elif entity_hint and semantic.find_path(entity_hint, spec.primary_entity):
                if spec.has_condition(entity_hint, field_name):
                    continue
                candidates.append((field_name, value, entity_hint))
        return candidates

    # ==================================================================
    def _apply_aggregation(self, spec: QuerySpec, hints, message: str) -> None:
        function = hints.aggregation
        intent_says_count = False
        if function is None:
            return

        entity_def = semantic.get_entity(spec.primary_entity)
        if entity_def is None:
            return

        if function == "count":
            spec.aggregations.append(Aggregation(function="count", entity=spec.primary_entity))
            spec.operation = OPERATION_AGGREGATE
            return

        text = semantic.normalize(message)
        quantity_words = ("quantite", "qte", "nombre d unite")
        field_name = None
        if entity_def.quantity_field and any(w in text for w in quantity_words):
            field_name = entity_def.quantity_field
        elif entity_def.amount_field:
            field_name = entity_def.amount_field
        elif entity_def.quantity_field:
            field_name = entity_def.quantity_field

        if not field_name:
            spec.unresolved.append(Unresolved(
                kind="unsupported_field",
                detail=function,
                reason="{0} ne porte ni montant ni quantite".format(entity_def.label),
            ))
            return

        spec.aggregations.append(Aggregation(
            function=function, entity=spec.primary_entity, field=field_name
        ))
        spec.operation = OPERATION_AGGREGATE

        # "Quels articles ... et en quelles quantites" -> un total PAR article
        if any(marker in text for marker in _LIST_MARKERS):
            key = entity_def.key_field
            if key and key not in spec.group_by:
                spec.group_by.append(key)

    def _apply_sort_and_limit(self, spec: QuerySpec, hints, message: str) -> None:
        detected = extraction_module.detect_sort(spec.primary_entity, message)
        if detected:
            field_name, direction = detected
            spec.sort.append(Sort(
                entity=spec.primary_entity, field=field_name, direction=direction
            ))
        if hints.limit:
            spec.limit = hints.limit

    def _apply_operation(self, spec: QuerySpec, intent, message: str) -> None:
        if spec.aggregations:
            spec.operation = OPERATION_AGGREGATE
            return

        entity_def = semantic.get_entity(spec.primary_entity)
        key_field = entity_def.key_field if entity_def else None

        if key_field and spec.has_condition(spec.primary_entity, key_field):
            for condition in spec.conditions:
                if (
                    condition.entity == spec.primary_entity
                    and condition.field == key_field
                    and condition.operator == OP_EQ
                ):
                    spec.operation = OPERATION_GET
                    return

        raw_intent = getattr(intent, "intent", None)
        name = str(getattr(raw_intent, "value", raw_intent) or "").lower()
        spec.operation = _INTENT_TO_OPERATION.get(name, OPERATION_LIST)
        if spec.operation == OPERATION_GET and not spec.conditions:
            spec.operation = OPERATION_LIST


def build_spec(message: str, intent: Any = None, session_id: str = "default") -> QuerySpec:
    return SpecBuilderService().build(message, intent=intent, session_id=session_id)
