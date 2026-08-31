# -*- coding: utf-8 -*-
"""
QUERY SPEC
==========

Representation structuree et COMPLETE de la question de l'utilisateur.

Contrairement a UserIntent (une intention, une entite, un filtre plat), le
QuerySpec peut transporter :
  - plusieurs conditions,
  - sur plusieurs entites,
  - avec des operateurs (eq, ne, gt, gte, lt, lte, between, contains, in),
  - une logique AND / OR,
  - des agregations (count, sum, avg, min, max) et un group_by,
  - un tri, une limite,
  - une reference au contexte conversationnel,
  - la liste des elements NON resolus (jamais ignores silencieusement).

Aucune dependance a pydantic ni a Sage : ce sont de simples dataclasses,
testables sans base de donnees ni Ollama.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Operateurs supportes
OP_EQ = "eq"
OP_NE = "ne"
OP_GT = "gt"
OP_GTE = "gte"
OP_LT = "lt"
OP_LTE = "lte"
OP_BETWEEN = "between"
OP_CONTAINS = "contains"
OP_IN = "in"

ALL_OPERATORS = (
    OP_EQ, OP_NE, OP_GT, OP_GTE, OP_LT, OP_LTE, OP_BETWEEN, OP_CONTAINS, OP_IN,
)

# Operations demandees
OPERATION_GET = "get"          # une fiche precise
OPERATION_LIST = "list"        # une liste
OPERATION_AGGREGATE = "aggregate"
OPERATION_EXPLAIN = "explain"  # documentation / RAG

SYMBOL_TO_OPERATOR = {
    "=": OP_EQ, "==": OP_EQ,
    "!=": OP_NE, "<>": OP_NE,
    ">": OP_GT, ">=": OP_GTE,
    "<": OP_LT, "<=": OP_LTE,
}


@dataclass
class Condition:
    """Une contrainte elementaire."""

    entity: str
    field: str
    operator: str = OP_EQ
    value: Any = None
    source_text: str = ""      # extrait de la question, pour l'explication
    origin: str = "llm"        # llm | extractor | context | relation
    # Condition d'origine lorsque celle-ci a ete traduite par le planner en
    # suivant une relation (client.client_code -> invoice.client_code).
    # Sert a garantir qu'aucun filtre ne disparait entre le spec et le plan.
    derived_from: Any = None

    def describe(self) -> str:
        readable = {
            OP_EQ: "=", OP_NE: "!=", OP_GT: ">", OP_GTE: ">=",
            OP_LT: "<", OP_LTE: "<=", OP_BETWEEN: "entre",
            OP_CONTAINS: "contient", OP_IN: "parmi",
        }.get(self.operator, self.operator)
        if self.operator == OP_BETWEEN and isinstance(self.value, (list, tuple)):
            return "{0}.{1} {2} {3} et {4}".format(
                self.entity, self.field, readable, self.value[0], self.value[1]
            )
        return "{0}.{1} {2} {3}".format(self.entity, self.field, readable, self.value)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entity": self.entity,
            "field": self.field,
            "operator": self.operator,
            "value": self.value,
            "origin": self.origin,
        }


@dataclass
class Aggregation:
    """count / sum / avg / min / max sur un champ."""

    function: str
    entity: Optional[str] = None
    field: Optional[str] = None
    alias: Optional[str] = None

    def key(self) -> str:
        if self.alias:
            return self.alias
        if self.field:
            return "{0}_{1}".format(self.function, self.field)
        return self.function

    def to_dict(self) -> Dict[str, Any]:
        return {
            "function": self.function,
            "entity": self.entity,
            "field": self.field,
            "alias": self.key(),
        }


@dataclass
class Sort:
    entity: str
    field: str
    direction: str = "asc"

    def to_dict(self) -> Dict[str, Any]:
        return {"entity": self.entity, "field": self.field, "direction": self.direction}


@dataclass
class Unresolved:
    """Un morceau de la question que le systeme n'a pas su traiter.

    C'est le garde-fou de la regle 'aucun filtre ignore silencieusement' :
    tout ce qui atterrit ici sera dit a l'utilisateur.
    """

    kind: str            # unsupported_field | unsupported_entity | unknown_token
    detail: str
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "detail": self.detail, "reason": self.reason}


@dataclass
class QuerySpec:
    """Ce que l'utilisateur a demande, sous forme executable."""

    operation: str = OPERATION_LIST
    primary_entity: str = "unknown"
    related_entities: List[str] = field(default_factory=list)
    conditions: List[Condition] = field(default_factory=list)
    logic: str = "AND"
    aggregations: List[Aggregation] = field(default_factory=list)
    group_by: List[str] = field(default_factory=list)
    sort: List[Sort] = field(default_factory=list)
    limit: Optional[int] = None
    include: List[str] = field(default_factory=list)
    context_ref: Optional[Dict[str, Any]] = None
    unresolved: List[Unresolved] = field(default_factory=list)

    raw_message: str = ""
    confidence: float = 0.0

    # ------------------------------------------------------------------
    def conditions_for(self, entity: str) -> List[Condition]:
        return [c for c in self.conditions if c.entity == entity]

    def foreign_conditions(self) -> List[Condition]:
        return [c for c in self.conditions if c.entity != self.primary_entity]

    def add_condition(self, condition: Condition) -> None:
        for existing in self.conditions:
            if (
                existing.entity == condition.entity
                and existing.field == condition.field
                and existing.operator == condition.operator
            ):
                existing.value = condition.value
                return
        self.conditions.append(condition)

    def has_condition(self, entity: str, field_name: str) -> bool:
        return any(c.entity == entity and c.field == field_name for c in self.conditions)

    def is_aggregation(self) -> bool:
        return bool(self.aggregations) or self.operation == OPERATION_AGGREGATE

    def entities(self) -> List[str]:
        names = [self.primary_entity]
        for name in self.related_entities:
            if name not in names:
                names.append(name)
        for condition in self.conditions:
            if condition.entity not in names:
                names.append(condition.entity)
        return names

    def describe(self) -> str:
        parts = ["{0} {1}".format(self.operation, self.primary_entity)]
        if self.conditions:
            parts.append("ou " + " {0} ".format(self.logic).join(
                c.describe() for c in self.conditions
            ))
        if self.aggregations:
            parts.append("agg=" + ",".join(a.key() for a in self.aggregations))
        if self.group_by:
            parts.append("group_by=" + ",".join(self.group_by))
        if self.sort:
            parts.append("sort=" + ",".join(
                "{0}.{1} {2}".format(s.entity, s.field, s.direction) for s in self.sort
            ))
        if self.limit:
            parts.append("limit={0}".format(self.limit))
        return " | ".join(parts)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "operation": self.operation,
            "primary_entity": self.primary_entity,
            "related_entities": list(self.related_entities),
            "conditions": [c.to_dict() for c in self.conditions],
            "logic": self.logic,
            "aggregations": [a.to_dict() for a in self.aggregations],
            "group_by": list(self.group_by),
            "sort": [s.to_dict() for s in self.sort],
            "limit": self.limit,
            "include": list(self.include),
            "context_ref": self.context_ref,
            "unresolved": [u.to_dict() for u in self.unresolved],
            "confidence": self.confidence,
        }
