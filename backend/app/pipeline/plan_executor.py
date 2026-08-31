# -*- coding: utf-8 -*-
"""
EXECUTEUR DE PLAN
=================

Execute les etapes d'un QueryPlan dans l'ordre, en passant les resultats
d'une etape a l'autre (contexte step_id -> enregistrements).

Trois familles d'etapes :
  - soap   : appels aux services existants (soap_tool), inchanges ;
  - sql    : requete PARAMETREE produite par le compilateur deterministe ;
  - memory : filtrage residuel, expansion, projection, agregation, tri.

Aucun service existant n'est modifie : l'executeur les APPELLE.
Les imports lourds (psycopg2, zeep) sont faits a l'interieur des methodes
pour que le moteur reste testable hors ligne.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.domain import semantic
from app.domain.plan import QueryPlan, STEP_MEMORY, STEP_SOAP, STEP_SQL
from app.pipeline import refine

logger = logging.getLogger("erp_copilot.pipeline.plan_executor")


class PlanExecutionError(Exception):
    """Echec d'execution : l'orchestrateur basculera sur l'ancien pipeline."""


@dataclass
class ExecutionResult:
    records: List[Dict[str, Any]] = field(default_factory=list)
    entity: str = "unknown"
    source: str = "SOAP"
    notes: List[str] = field(default_factory=list)
    degraded: bool = False
    trace: List[Dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0

    def count(self) -> int:
        return len(self.records)


class PlanExecutor:

    def __init__(self, soap_tool: Any = None, db_service: Any = None) -> None:
        self._soap = soap_tool
        self._db = db_service

    # ------------------------------------------------------------------
    def soap(self):
        if self._soap is None:
            from app.tools import soap_tool
            self._soap = soap_tool
        return self._soap

    def db(self):
        if self._db is None:
            from app import db_service
            self._db = db_service
        return self._db

    # ==================================================================
    def execute(self, plan: QueryPlan) -> ExecutionResult:
        started = time.time()
        result = ExecutionResult(entity=plan.spec.primary_entity)
        context: Dict[str, List[Dict[str, Any]]] = {}
        sources = set()

        if not plan.is_executable():
            raise PlanExecutionError(plan.blocked_reason or "plan vide")

        last_step = None
        for step in plan.steps:
            step_started = time.time()

            if step.kind == STEP_MEMORY:
                records = self._run_memory(step, context, plan, result)
            elif step.kind == STEP_SQL:
                records = self._run_sql(step, context, result)
                sources.add("SQL")
            elif step.kind == STEP_SOAP:
                records = self._run_soap(step, context, result)
                sources.add("SOAP")
            else:
                raise PlanExecutionError("Type d'etape inconnu : " + str(step.kind))

            context[step.id] = records
            last_step = step
            elapsed = (time.time() - step_started) * 1000
            result.trace.append({
                "step": step.id,
                "kind": step.kind,
                "operation": step.operation,
                "entity": step.entity,
                "rows": len(records),
                "ms": round(elapsed, 1),
            })
            logger.info(
                "PLAN STEP %s (%s.%s %s) -> %s ligne(s) en %.0f ms",
                step.id, step.kind, step.operation, step.entity, len(records), elapsed,
            )

        if last_step is not None:
            result.records = context.get(last_step.id, [])
            result.entity = last_step.entity

        result.source = "+".join(sorted(sources)) or "MEMORY"
        result.elapsed_ms = round((time.time() - started) * 1000, 1)
        return result

    # ==================================================================
    # ETAPES SOAP
    # ==================================================================
    def _run_soap(self, step, context, result) -> List[Dict[str, Any]]:
        params = step.params or {}
        handler = params.get("handler", "")
        entity = step.entity
        limit = int(params.get("list_size") or 200)
        filters = dict(params.get("filters") or {})

        # --- enrichissement / expansion : une lecture par enregistrement
        values_from = params.get("values_from")
        if values_from:
            return self._fan_out_read(step, context, result, values_from)

        # --- valeurs venant de l'etape precedente (jointure)
        binding = params.get("binding")
        if binding:
            values = self._values_of(context, binding)
            if not values:
                return []
            max_calls = int(params.get("max_calls") or 12)
            if len(values) > max_calls:
                result.degraded = True
                result.notes.append(
                    "{0} valeurs a croiser : seules les {1} premieres ont ete "
                    "interrogees.".format(len(values), max_calls)
                )
                values = values[:max_calls]
            records: List[Dict[str, Any]] = []
            for value in values:
                call_filters = dict(filters)
                call_filters[binding["target_field"]] = value
                records.extend(self._call_soap(handler, entity, call_filters, limit))
            return records

        return self._call_soap(handler, entity, filters, limit, step=step)

    def _call_soap(self, handler, entity, filters, limit, step=None) -> List[Dict[str, Any]]:
        tool = self.soap()
        entity_def = semantic.get_entity(entity)
        key_field = entity_def.key_field if entity_def else None
        key_value = filters.get(key_field) if key_field else None

        try:
            if handler == "soap.get_invoice":
                if not key_value:
                    return []
                record = tool.get_invoice(str(key_value))
                return [self._tag(record, entity)] if record else []

            if handler == "soap.search_invoices_by_client":
                code = filters.get("client_code")
                if not code:
                    return self._call_soap("soap.list_invoices", entity, {}, limit)
                records = tool.search_invoices_by_client(str(code), limit=limit) or []
                return [self._tag(r, entity) for r in records]

            if handler == "soap.list_invoices":
                records = tool.list_invoices(limit=limit) or []
                return [self._tag(r, entity) for r in records]

            if handler == "soap.get_object":
                if not key_value:
                    return []
                record = tool.get_object(entity, str(key_value))
                return [self._tag(record, entity)] if record else []

            if handler == "soap.search_objects":
                if not filters:
                    records = tool.list_objects(entity, limit=limit) or []
                else:
                    records = tool.search_objects(entity, filters, limit=limit) or []
                return [self._tag(r, entity) for r in records]

            if handler == "soap.list_objects":
                records = tool.list_objects(entity, limit=limit) or []
                return [self._tag(r, entity) for r in records]

        except Exception as error:
            raise PlanExecutionError(
                "Appel Sage X3 en echec ({0}) : {1}".format(handler, error)
            )

        raise PlanExecutionError("Handler SOAP inconnu : " + str(handler))

    def _fan_out_read(self, step, context, result, values_from) -> List[Dict[str, Any]]:
        """Lecture unitaire par enregistrement (detail des factures, montants...)."""
        params = step.params or {}
        handler = params.get("handler", "soap.get_object")
        entity = step.entity
        source_records = context.get(values_from["step"], [])
        max_calls = int(params.get("max_calls") or 12)

        keys: List[Any] = []
        for record in source_records:
            value = refine.field_value(record, values_from["entity"], values_from["field"])
            if value not in (None, "") and value not in keys:
                keys.append(value)

        truncated = False
        if len(keys) > max_calls:
            truncated = True
            keys = keys[:max_calls]

        details: Dict[str, Dict[str, Any]] = {}
        for key in keys:
            filters = {}
            entity_def = semantic.get_entity(entity)
            if entity_def:
                filters[entity_def.key_field] = key
            found = self._call_soap(handler, entity, filters, 1)
            if found:
                details[semantic.normalize(key)] = found[0]

        if truncated:
            result.degraded = True
            result.notes.append(
                "Seules les {0} premieres fiches ont ete lues en detail "
                "(limite PLAN_MAX_READS) : les criteres portant sur les champs "
                "absents de la liste Sage ne sont donc appliques que sur "
                "ce sous-ensemble.".format(max_calls)
            )

        if step.operation == "enrich":
            merged = []
            for record in source_records:
                key = refine.field_value(record, values_from["entity"], values_from["field"])
                detail = details.get(semantic.normalize(key))
                if not detail:
                    merged.append(record)
                    continue
                combined = dict(record)
                for name, value in detail.items():
                    if value not in (None, ""):
                        combined[name] = value
                merged.append(combined)
            return merged

        return list(details.values())

    # ==================================================================
    # ETAPES SQL
    # ==================================================================
    def _run_sql(self, step, context, result) -> List[Dict[str, Any]]:
        from app.compilers.sql_compiler import SqlCompilerError, compile_step
        from app.domain.query_spec import Condition, OP_IN

        params = step.params or {}
        entity = step.entity
        conditions = list(step.pushdown)

        binding = params.get("binding")
        if binding:
            values = self._values_of(context, binding)
            if not values:
                return []
            conditions.append(Condition(
                entity=entity,
                field=binding["target_field"],
                operator=OP_IN,
                value=values,
                origin="relation",
            ))

        try:
            sql, sql_params = compile_step(
                entity, conditions=conditions, limit=params.get("list_size")
            )
        except SqlCompilerError as error:
            raise PlanExecutionError(str(error))

        database = self.db()
        try:
            rows, sql_error = database.executer_requete_sql(sql, sql_params)
        except TypeError:
            raise PlanExecutionError(
                "db_service.executer_requete_sql n'accepte pas encore de "
                "parametres : appliquez la version fournie avec ce lot."
            )
        except Exception as error:
            raise PlanExecutionError("Erreur SQL : {0}".format(error))

        if sql_error:
            raise PlanExecutionError("Erreur SQL : {0}".format(sql_error))

        return [self._tag(dict(row), entity) for row in (rows or [])]

    # ==================================================================
    # ETAPES MEMOIRE
    # ==================================================================
    def _run_memory(self, step, context, plan, result) -> List[Dict[str, Any]]:
        params = step.params or {}
        source = context.get(step.depends_on[0], []) if step.depends_on else []
        operation = step.operation

        if operation == "filter":
            return refine.filter_records(source, step.residual, params.get("logic", "AND"))

        if operation == "extract_children":
            return refine.extract_children(
                source,
                child_entity=params.get("child_entity", step.entity),
                parent_entity=params.get("parent_entity", "invoice"),
            )

        if operation == "project":
            return refine.project_entity(
                source,
                source_entity=params.get("source_entity", step.entity),
                target_entity=params.get("target_entity", step.entity),
            )

        if operation == "distinct":
            return refine.distinct(source, step.entity, params.get("field", ""))

        if operation == "aggregate":
            return refine.aggregate(
                source, step.entity,
                aggregations=params.get("aggregations", []),
                group_by=params.get("group_by", []),
            )

        if operation == "sort":
            return refine.sort_records(source, step.entity, params.get("sort", []))

        if operation == "limit":
            return refine.limit_records(source, params.get("limit"))

        raise PlanExecutionError("Operation memoire inconnue : " + str(operation))

    # ==================================================================
    # Utilitaires
    # ==================================================================
    def _values_of(self, context, binding) -> List[Any]:
        records = context.get(binding["step"], [])
        values: List[Any] = []
        for record in records:
            value = refine.field_value(record, binding["entity"], binding["field"])
            if value not in (None, "") and value not in values:
                values.append(value)
        return values

    def _tag(self, record: Optional[Dict[str, Any]], entity: str) -> Dict[str, Any]:
        if not isinstance(record, dict):
            return {}
        if not record.get("_entity"):
            record["_entity"] = entity
        return record


def execute_plan(plan: QueryPlan, soap_tool: Any = None, db_service: Any = None) -> ExecutionResult:
    return PlanExecutor(soap_tool=soap_tool, db_service=db_service).execute(plan)
