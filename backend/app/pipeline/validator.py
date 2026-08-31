# -*- coding: utf-8 -*-
"""
VALIDATOR
=========

Dernier controle avant execution. Il verifie que le plan est coherent et,
surtout, que la REGLE ABSOLUE est respectee :

    aucune condition de la question ne doit disparaitre en silence.

Le validateur ne corrige rien. Il refuse (le plan est alors abandonne au
profit de l'ancien pipeline) ou il annote (l'utilisateur sera prevenu que la
reponse est partielle).
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.domain.plan import QueryPlan
from app.domain.query_spec import QuerySpec

logger = logging.getLogger("erp_copilot.pipeline.validator")


@dataclass
class ValidationResult:
    ok: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {"ok": self.ok, "errors": list(self.errors), "warnings": list(self.warnings)}


class ValidatorService:

    def validate(self, plan: QueryPlan) -> ValidationResult:
        errors: List[str] = []
        warnings: List[str] = []
        spec: QuerySpec = plan.spec

        if plan.blocked_reason:
            errors.append(plan.blocked_reason)
            return ValidationResult(ok=False, errors=errors, warnings=warnings)

        if not plan.steps:
            errors.append("Le plan ne contient aucune etape.")
            return ValidationResult(ok=False, errors=errors, warnings=warnings)

        # 1. Toutes les conditions sont-elles tracees ?
        placed = set()
        for condition in plan.all_pushdown() + plan.all_residual():
            placed.add(id(condition))
            origin = getattr(condition, "derived_from", None)
            if origin is not None:
                placed.add(id(origin))
        placed.update(id(u.condition) for u in plan.unsupported)
        for condition in spec.conditions:
            if id(condition) not in placed:
                errors.append(
                    "Condition non traitee : " + condition.describe()
                )

        # 2. Les dependances existent-elles et sont-elles anterieures ?
        known: List[str] = []
        for step in plan.steps:
            for dependency in step.depends_on:
                if dependency not in known:
                    errors.append(
                        "Etape {0} depend de {1} qui n'existe pas encore.".format(
                            step.id, dependency
                        )
                    )
            known.append(step.id)

        # 3. Coherence des agregations
        for aggregation in spec.aggregations:
            if aggregation.function != "count" and not aggregation.field:
                errors.append(
                    "L'agregation {0} n'a pas de champ cible.".format(aggregation.function)
                )

        # 4. Avertissements (reponse partielle mais exploitable)
        for item in plan.unsupported:
            warnings.append(
                "Condition non appliquee : {0} ({1}).".format(
                    item.condition.describe()
                    if hasattr(item.condition, "describe") else item.condition,
                    item.reason,
                )
            )
        for unresolved in spec.unresolved:
            warnings.append(
                "Element non resolu : {0} ({1}).".format(unresolved.detail, unresolved.reason)
            )
        for note in plan.notes:
            warnings.append(note)

        result = ValidationResult(ok=not errors, errors=errors, warnings=warnings)
        if not result.ok:
            logger.warning("VALIDATOR refuse le plan : %s", " | ".join(errors))
        elif warnings:
            logger.info("VALIDATOR accepte avec reserves : %s", " | ".join(warnings))
        else:
            logger.info("VALIDATOR : plan valide")
        return result


def validate_plan(plan: QueryPlan) -> ValidationResult:
    return ValidatorService().validate(plan)
