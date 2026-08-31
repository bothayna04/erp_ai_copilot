# -*- coding: utf-8 -*-
"""
QUERY PLAN
==========

Un plan d'execution multi-etapes. Chaque etape sait :
  - ou elle s'execute (soap / sql / memory),
  - de quelles etapes elle depend,
  - quels filtres sont pousses vers la source (pushdown),
  - quels filtres seront appliques en memoire (residual).

Le plan porte aussi la liste des conditions IMPOSSIBLES a appliquer
(unsupported) : elles ne sont jamais silencieuses, elles seront affichees
a l'utilisateur par le generateur de reponse.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

STEP_SOAP = "soap"
STEP_SQL = "sql"
STEP_MEMORY = "memory"


@dataclass
class UnsupportedCondition:
    """Une condition que le systeme refuse d'appliquer, avec sa raison."""

    condition: Any               # Condition
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "condition": self.condition.describe()
            if hasattr(self.condition, "describe") else str(self.condition),
            "reason": self.reason,
        }


@dataclass
class PlanStep:
    """Une etape du plan."""

    id: str
    kind: str                                   # soap | sql | memory
    operation: str                              # read | search | list | filter | ...
    entity: str
    description: str = ""
    params: Dict[str, Any] = field(default_factory=dict)
    depends_on: List[str] = field(default_factory=list)
    pushdown: List[Any] = field(default_factory=list)   # List[Condition]
    residual: List[Any] = field(default_factory=list)   # List[Condition]
    cost: int = 0
    fan_out: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "operation": self.operation,
            "entity": self.entity,
            "description": self.description,
            "params": {
                k: v for k, v in self.params.items() if k != "conditions"
            },
            "depends_on": list(self.depends_on),
            "pushdown": [c.describe() for c in self.pushdown],
            "residual": [c.describe() for c in self.residual],
            "fan_out": self.fan_out,
            "cost": self.cost,
        }


@dataclass
class QueryPlan:
    """Le plan complet."""

    spec: Any                                   # QuerySpec
    steps: List[PlanStep] = field(default_factory=list)
    unsupported: List[UnsupportedCondition] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    degraded: bool = False
    blocked_reason: Optional[str] = None

    def add_step(self, step: PlanStep) -> PlanStep:
        self.steps.append(step)
        return step

    def next_id(self, prefix: str = "s") -> str:
        return "{0}{1}".format(prefix, len(self.steps) + 1)

    def last_step(self) -> Optional[PlanStep]:
        return self.steps[-1] if self.steps else None

    def total_cost(self) -> int:
        return sum(step.cost for step in self.steps)

    def is_executable(self) -> bool:
        return bool(self.steps) and self.blocked_reason is None

    def all_pushdown(self) -> List[Any]:
        out: List[Any] = []
        for step in self.steps:
            out.extend(step.pushdown)
        return out

    def all_residual(self) -> List[Any]:
        out: List[Any] = []
        for step in self.steps:
            out.extend(step.residual)
        return out

    def describe(self) -> str:
        lines = ["PLAN ({0} etape(s), cout {1})".format(len(self.steps), self.total_cost())]
        for step in self.steps:
            depends = (" <- " + ",".join(step.depends_on)) if step.depends_on else ""
            lines.append(
                "  [{0}] {1}.{2} {3}{4} {5}".format(
                    step.id, step.kind, step.operation, step.entity, depends,
                    "(fan_out)" if step.fan_out else "",
                )
            )
            for condition in step.pushdown:
                lines.append("        pushdown : " + condition.describe())
            for condition in step.residual:
                lines.append("        residual : " + condition.describe())
        for item in self.unsupported:
            lines.append("  UNSUPPORTED : {0} ({1})".format(
                item.condition.describe()
                if hasattr(item.condition, "describe") else item.condition,
                item.reason,
            ))
        for note in self.notes:
            lines.append("  NOTE : " + note)
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "steps": [s.to_dict() for s in self.steps],
            "unsupported": [u.to_dict() for u in self.unsupported],
            "notes": list(self.notes),
            "degraded": self.degraded,
            "blocked_reason": self.blocked_reason,
            "total_cost": self.total_cost(),
        }
