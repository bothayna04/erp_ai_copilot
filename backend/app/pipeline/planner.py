# -*- coding: utf-8 -*-
"""
PLANNER
=======

Transforme un QuerySpec en QueryPlan executable.

Il repond a quatre questions, uniquement a partir des declarations
(semantic.py + capabilities.py), jamais a partir du texte de la question :

  1. Quelle source et quelle operation ?
  2. Quels filtres Sage/SQL sait appliquer  -> PUSHDOWN
  3. Quels filtres devront etre appliques en memoire -> RESIDUAL
  4. Quels filtres sont impossibles -> UNSUPPORTED (jamais silencieux)

Et lorsque la condition porte sur une AUTRE entite que celle interrogee, il
cherche automatiquement le chemin dans le graphe de relations et fabrique
autant d'etapes que necessaire.

INVARIANT (verifie par _partition) : chaque condition du QuerySpec finit
obligatoirement dans l'une des trois listes. Si ce n'etait pas le cas, une
PlannerError est levee. Un filtre ne peut donc pas etre perdu en silence.
"""

import logging
from typing import Any, Dict, List, Optional, Tuple

from app.domain import semantic
from app.domain.capabilities import (
    ALL_FIELDS, MAX_ENRICH_READS, MAX_EXPAND_READS, OP_LIST, OP_READ, OP_SEARCH,
    Capability, Operation, get_capability, unavailable_reason,
)
from app.domain.plan import (
    PlanStep, QueryPlan, STEP_MEMORY, STEP_SOAP, STEP_SQL, UnsupportedCondition,
)
from app.domain.query_spec import (
    Condition, OP_EQ, OP_IN, QuerySpec,
)

logger = logging.getLogger("erp_copilot.pipeline.planner")


class PlannerError(Exception):
    """Le plan ne peut pas etre construit (bascule vers l'ancien pipeline)."""


class PlannerService:
    """Construit le plan d'execution."""

    def __init__(self) -> None:
        self.logger = logger

    # ==================================================================
    # POINT D'ENTREE
    # ==================================================================
    def build(self, spec: QuerySpec) -> QueryPlan:
        plan = QueryPlan(spec=spec)

        primary = spec.primary_entity
        capability = get_capability(primary)

        if capability is None or not capability.available or not capability.operations:
            plan.blocked_reason = (
                "Le domaine \"{0}\" n'est pas interrogeable : {1}.".format(
                    self._label(primary), unavailable_reason(primary)
                )
            )
            self.logger.info("PLANNER bloque : %s", plan.blocked_reason)
            return plan

        residual: List[Condition] = []
        foreign = spec.foreign_conditions()

        if foreign:
            last_step = self._plan_with_relations(plan, spec, foreign, residual)
        else:
            last_step = self._fetch(
                plan, spec, primary, spec.conditions_for(primary), residual,
                binding=None, depends_on=[],
            )

        if last_step is None:
            if plan.blocked_reason is None:
                plan.blocked_reason = "Aucun chemin d'acces n'a pu etre construit."
            return plan

        self._finalize(plan, spec, residual, last_step)
        self._check_invariant(plan, spec)

        self.logger.info("PLANNER : %s", plan.describe().replace("\n", " | "))
        return plan

    # ==================================================================
    # 1. CHEMIN ENTRE ENTITES
    # ==================================================================
    def _plan_with_relations(
        self,
        plan: QueryPlan,
        spec: QuerySpec,
        foreign: List[Condition],
        residual: List[Condition],
    ) -> Optional[PlanStep]:
        """Les conditions portent sur une autre entite : on traverse le graphe."""
        primary = spec.primary_entity

        # Regroupement par entite d'origine, dans l'ordre d'apparition.
        groups: Dict[str, List[Condition]] = {}
        for condition in foreign:
            groups.setdefault(condition.entity, []).append(condition)

        source_entity = next(iter(groups))
        path = semantic.find_path(source_entity, primary)

        if path is None:
            scan_path = semantic.find_path(source_entity, primary, allow_scan=True)
            if scan_path:
                reason = (
                    "remonter de {0} vers {1} obligerait a lire l'integralite des "
                    "factures du dossier Sage : l'operation est trop couteuse pour "
                    "etre executee en direct".format(
                        self._label(source_entity), self._label(primary)
                    )
                )
            else:
                reason = "aucune relation connue entre {0} et {1}".format(
                    self._label(source_entity), self._label(primary)
                )
            for condition in groups[source_entity]:
                plan.unsupported.append(UnsupportedCondition(condition, reason))
            plan.degraded = True
            groups.pop(source_entity)
            return self._fetch(
                plan, spec, primary, spec.conditions_for(primary), residual,
                binding=None, depends_on=[],
            )

        # Les autres entites etrangeres ne sont pas traitees dans ce plan :
        # on le DIT au lieu de les ignorer.
        for other, conditions in list(groups.items())[1:]:
            for condition in conditions:
                plan.unsupported.append(UnsupportedCondition(
                    condition,
                    "une seule entite secondaire peut etre croisee par question "
                    "pour l'instant ({0} a ete retenue)".format(self._label(source_entity)),
                ))
            plan.degraded = True

        return self._walk(plan, spec, path, groups[source_entity], residual)

    def _walk(
        self,
        plan: QueryPlan,
        spec: QuerySpec,
        path: List[semantic.Relation],
        seed_conditions: List[Condition],
        residual: List[Condition],
    ) -> Optional[PlanStep]:
        """Fabrique une etape (ou deux) par relation traversee."""
        previous: Optional[PlanStep] = None
        previous_entity = path[0].source

        # Peut-on eviter d'aller chercher l'entite de depart ?
        # Oui si toutes ses conditions portent sur le champ de jointure.
        literal: Optional[Condition] = None
        first = path[0]
        joinable = [
            c for c in seed_conditions
            if c.field == first.source_field and c.operator in (OP_EQ, OP_IN)
        ]
        if joinable and len(joinable) == len(seed_conditions):
            literal = joinable[0]
        else:
            previous = self._fetch(
                plan, spec, first.source, seed_conditions, residual,
                binding=None, depends_on=[],
            )
            if previous is None:
                return None

        for index, relation in enumerate(path):
            is_last = index == len(path) - 1
            own = spec.conditions_for(relation.target) if is_last else []

            if relation.traversal == semantic.TRAVERSAL_FILTER:
                if literal is not None and previous is None:
                    binding = Condition(
                        entity=relation.target,
                        field=relation.target_field,
                        operator=literal.operator,
                        value=literal.value,
                        source_text=literal.source_text,
                        origin="relation",
                        derived_from=literal,
                    )
                    step = self._fetch(
                        plan, spec, relation.target, [binding] + own, residual,
                        binding=None, depends_on=[],
                    )
                else:
                    step = self._fetch(
                        plan, spec, relation.target, own, residual,
                        binding={
                            "step": previous.id,
                            "entity": previous_entity,
                            "field": relation.source_field,
                            "target_field": relation.target_field,
                        },
                        depends_on=[previous.id],
                    )
                if step is None:
                    return None
                previous, previous_entity = step, relation.target
                literal = None
                continue

            if relation.traversal == semantic.TRAVERSAL_EXPAND:
                if previous is None:
                    return None
                read_step = plan.add_step(PlanStep(
                    id=plan.next_id(),
                    kind=STEP_SOAP,
                    operation=OP_READ,
                    entity=relation.source,
                    description="Lire le detail des {0}".format(
                        self._label(relation.source, plural=True)
                    ),
                    params={
                        "handler": self._read_handler(relation.source),
                        "key_field": relation.source_field,
                        "values_from": {
                            "step": previous.id,
                            "entity": previous_entity,
                            "field": relation.source_field,
                        },
                        "max_calls": MAX_EXPAND_READS,
                    },
                    depends_on=[previous.id],
                    fan_out=True,
                    cost=10,
                ))
                extract_step = plan.add_step(PlanStep(
                    id=plan.next_id(),
                    kind=STEP_MEMORY,
                    operation="extract_children",
                    entity=relation.target,
                    description="Extraire les {0}".format(
                        self._label(relation.target, plural=True)
                    ),
                    params={
                        "parent_entity": relation.source,
                        "child_entity": relation.target,
                    },
                    depends_on=[read_step.id],
                    cost=1,
                ))
                previous, previous_entity = extract_step, relation.target
                if own:
                    residual.extend(own)
                continue

            if relation.traversal == semantic.TRAVERSAL_PROJECT:
                if previous is None:
                    return None
                step = plan.add_step(PlanStep(
                    id=plan.next_id(),
                    kind=STEP_MEMORY,
                    operation="project",
                    entity=relation.target,
                    description="Rattacher les {0}".format(
                        self._label(relation.target, plural=True)
                    ),
                    params={
                        "source_entity": relation.source,
                        "target_entity": relation.target,
                    },
                    depends_on=[previous.id],
                    cost=1,
                ))
                previous, previous_entity = step, relation.target
                if own:
                    residual.extend(own)
                continue

            raise PlannerError(
                "Traversee non supportee : {0}".format(relation.traversal)
            )

        return previous

    # ==================================================================
    # 2. UNE ETAPE DE RECUPERATION
    # ==================================================================
    def _fetch(
        self,
        plan: QueryPlan,
        spec: QuerySpec,
        entity: str,
        conditions: List[Condition],
        residual: List[Condition],
        binding: Optional[Dict[str, Any]],
        depends_on: List[str],
    ) -> Optional[PlanStep]:
        capability = get_capability(entity)
        if capability is None or not capability.available or not capability.operations:
            plan.blocked_reason = (
                "Le domaine \"{0}\" n'est pas interrogeable : {1}.".format(
                    self._label(entity), unavailable_reason(entity)
                )
            )
            return None

        operation = self._choose_operation(capability, entity, conditions, spec)
        if operation is None:
            plan.blocked_reason = "Aucune operation disponible sur {0}.".format(
                self._label(entity)
            )
            return None

        pushdown, local, unsupported = self._partition(
            capability, operation, entity, conditions
        )

        if operation.requires_filter and not pushdown and binding is None:
            plan.blocked_reason = (
                "Le domaine \"{0}\" exige un critere (par exemple un article "
                "ou un site).".format(self._label(entity))
            )
            return None

        for condition, reason in unsupported:
            plan.unsupported.append(UnsupportedCondition(condition, reason))
            plan.degraded = True

        residual.extend(local)

        list_size = operation.max_rows
        if spec.limit and not spec.is_aggregation() and not local:
            list_size = max(spec.limit, 20)

        step = plan.add_step(PlanStep(
            id=plan.next_id(),
            kind=STEP_SQL if operation.kind == "sql" else STEP_SOAP,
            operation=operation.name,
            entity=entity,
            description=self._describe_fetch(entity, operation, pushdown),
            params={
                "handler": operation.handler,
                "entity": entity,
                "list_size": list_size,
                "filters": {c.field: c.value for c in pushdown},
                "binding": binding,
                "max_calls": MAX_ENRICH_READS,
            },
            depends_on=list(depends_on),
            pushdown=list(pushdown),
            residual=list(local),
            cost=operation.cost,
            fan_out=binding is not None,
        ))

        # Enrichissement : certains champs demandes ne sont pas renvoyes par
        # la transaction de liste (montant des factures WSSIH). On ajoute une
        # lecture unitaire plafonnee plutot que d'ignorer la condition.
        enrich_fields = self._fields_needing_enrichment(operation, entity, local, spec)
        if enrich_fields and capability.enrich_with:
            enrich_op = capability.operation(capability.enrich_with)
            if enrich_op is not None:
                plan.add_step(PlanStep(
                    id=plan.next_id(),
                    kind=STEP_SOAP if enrich_op.kind == "soap" else STEP_SQL,
                    operation="enrich",
                    entity=entity,
                    description="Completer les fiches ({0})".format(
                        ", ".join(sorted(enrich_fields))
                    ),
                    params={
                        "handler": enrich_op.handler,
                        "key_field": semantic.get_entity(entity).key_field,
                        "values_from": {
                            "step": step.id,
                            "entity": entity,
                            "field": semantic.get_entity(entity).key_field,
                        },
                        "max_calls": MAX_ENRICH_READS,
                        "fields": sorted(enrich_fields),
                    },
                    depends_on=[step.id],
                    fan_out=True,
                    cost=enrich_op.cost,
                ))
                plan.notes.append(
                    "Les champs {0} ne figurent pas dans la liste renvoyee par "
                    "Sage : ils sont completes par lecture unitaire (maximum "
                    "{1} fiches).".format(", ".join(sorted(enrich_fields)), MAX_ENRICH_READS)
                )
                return plan.steps[-1]

        return step

    # ==================================================================
    # 3. CHOIX DE L'OPERATION
    # ==================================================================
    def _choose_operation(
        self,
        capability: Capability,
        entity: str,
        conditions: List[Condition],
        spec: QuerySpec,
    ) -> Optional[Operation]:
        entity_def = semantic.get_entity(entity)
        key_field = entity_def.key_field if entity_def else None

        read = capability.operation(OP_READ)
        if read is not None and key_field:
            for condition in conditions:
                if condition.field == key_field and condition.operator == OP_EQ:
                    return read

        search = capability.operation(OP_SEARCH)
        if search is not None:
            for condition in conditions:
                if search.can_push(condition.field, condition.operator):
                    return search

        listing = capability.operation(OP_LIST)
        if listing is not None:
            return listing
        return search or read

    # ==================================================================
    # 4. PARTITION DES CONDITIONS (le coeur de la garantie)
    # ==================================================================
    def _partition(
        self,
        capability: Capability,
        operation: Operation,
        entity: str,
        conditions: List[Condition],
    ) -> Tuple[List[Condition], List[Condition], List[Tuple[Condition, str]]]:
        pushdown: List[Condition] = []
        residual: List[Condition] = []
        unsupported: List[Tuple[Condition, str]] = []

        entity_def = semantic.get_entity(entity)

        for condition in conditions:
            field_def = entity_def.field(condition.field) if entity_def else None
            if field_def is None:
                unsupported.append((
                    condition,
                    "le champ \"{0}\" n'existe pas sur {1}".format(
                        condition.field, self._label(entity)
                    ),
                ))
                continue

            if operation.can_push(condition.field, condition.operator):
                pushdown.append(condition)
                continue

            if operation.returns_field(condition.field):
                residual.append(condition)
                continue

            if capability.enrich_with:
                enrich_op = capability.operation(capability.enrich_with)
                if enrich_op is not None and enrich_op.returns_field(condition.field):
                    residual.append(condition)
                    continue

            unsupported.append((
                condition,
                "la source ne renvoie pas le champ \"{0}\" pour {1}".format(
                    field_def.sage_field or condition.field, self._label(entity)
                ),
            ))

        return pushdown, residual, unsupported

    def _fields_needing_enrichment(
        self,
        operation: Operation,
        entity: str,
        residual: List[Condition],
        spec: QuerySpec,
    ) -> List[str]:
        if ALL_FIELDS in operation.returns:
            return []

        needed = {c.field for c in residual if c.entity == entity}
        for aggregation in spec.aggregations:
            if aggregation.field and (aggregation.entity or entity) == entity:
                needed.add(aggregation.field)
        for sort in spec.sort:
            if sort.entity == entity:
                needed.add(sort.field)

        return [f for f in sorted(needed) if not operation.returns_field(f)]

    # ==================================================================
    # 5. ETAPES MEMOIRE FINALES
    # ==================================================================
    def _finalize(
        self,
        plan: QueryPlan,
        spec: QuerySpec,
        residual: List[Condition],
        last_step: PlanStep,
    ) -> None:
        previous = last_step

        # Une projection peut ramener plusieurs fois le meme enregistrement
        # (un article achete sur plusieurs factures). Sans agregation, on
        # dedoublonne. C'est generique : ce n'est pas une regle de question.
        if not spec.aggregations and any(s.operation == "project" for s in plan.steps):
            entity_def = semantic.get_entity(spec.primary_entity)
            if entity_def is not None:
                previous = plan.add_step(PlanStep(
                    id=plan.next_id(),
                    kind=STEP_MEMORY,
                    operation="distinct",
                    entity=spec.primary_entity,
                    description="Dedoublonnage des {0}".format(
                        self._label(spec.primary_entity, plural=True)
                    ),
                    params={"field": entity_def.key_field},
                    depends_on=[previous.id],
                    cost=0,
                ))

        if residual:
            previous = plan.add_step(PlanStep(
                id=plan.next_id(),
                kind=STEP_MEMORY,
                operation="filter",
                entity=spec.primary_entity,
                description="Filtrage residuel : " + " et ".join(
                    c.describe() for c in residual
                ),
                params={"logic": spec.logic},
                depends_on=[previous.id],
                residual=list(residual),
                cost=1,
            ))

        if spec.aggregations:
            previous = plan.add_step(PlanStep(
                id=plan.next_id(),
                kind=STEP_MEMORY,
                operation="aggregate",
                entity=spec.primary_entity,
                description="Agregation : " + ", ".join(
                    a.key() for a in spec.aggregations
                ) + (" par " + ", ".join(spec.group_by) if spec.group_by else ""),
                params={
                    "aggregations": spec.aggregations,
                    "group_by": list(spec.group_by),
                },
                depends_on=[previous.id],
                cost=1,
            ))

        if spec.sort:
            previous = plan.add_step(PlanStep(
                id=plan.next_id(),
                kind=STEP_MEMORY,
                operation="sort",
                entity=spec.primary_entity,
                description="Tri",
                params={"sort": spec.sort},
                depends_on=[previous.id],
                cost=1,
            ))

        if spec.limit:
            plan.add_step(PlanStep(
                id=plan.next_id(),
                kind=STEP_MEMORY,
                operation="limit",
                entity=spec.primary_entity,
                description="Limite a {0}".format(spec.limit),
                params={"limit": spec.limit},
                depends_on=[previous.id],
                cost=0,
            ))

    # ==================================================================
    # 6. INVARIANT
    # ==================================================================
    def _check_invariant(self, plan: QueryPlan, spec: QuerySpec) -> None:
        """Aucune condition ne doit disparaitre entre le spec et le plan."""
        placed = set()
        for condition in plan.all_pushdown() + plan.all_residual():
            placed.add(id(condition))
            origin = getattr(condition, "derived_from", None)
            if origin is not None:
                placed.add(id(origin))
        for item in plan.unsupported:
            placed.add(id(item.condition))

        lost = [c for c in spec.conditions if id(c) not in placed]
        if lost:
            raise PlannerError(
                "Conditions perdues par le planner : "
                + ", ".join(c.describe() for c in lost)
            )

    # ==================================================================
    # Utilitaires
    # ==================================================================
    def _label(self, entity: str, plural: bool = False) -> str:
        entity_def = semantic.get_entity(entity)
        if entity_def is None:
            return str(entity)
        return entity_def.label_plural if plural else entity_def.label

    def _read_handler(self, entity: str) -> str:
        capability = get_capability(entity)
        if capability is None:
            return "soap.get_object"
        operation = capability.operation(OP_READ)
        return operation.handler if operation else "soap.get_object"

    def _describe_fetch(
        self, entity: str, operation: Operation, pushdown: List[Condition]
    ) -> str:
        if operation.name == OP_READ:
            base = "Lire {0}".format(self._label(entity))
        elif operation.name == OP_SEARCH:
            base = "Rechercher les {0}".format(self._label(entity, plural=True))
        else:
            base = "Lister les {0}".format(self._label(entity, plural=True))
        if pushdown:
            base += " (" + ", ".join(c.describe() for c in pushdown) + ")"
        return base


def build_plan(spec: QuerySpec) -> QueryPlan:
    """Raccourci fonctionnel."""
    return PlannerService().build(spec)
