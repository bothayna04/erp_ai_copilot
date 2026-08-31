# -*- coding: utf-8 -*-
"""
COMPILATEUR SQL DETERMINISTE
============================

QuerySpec / PlanStep  ->  SQL PARAMETRE

Plus aucun appel a llama3:8b pour ecrire du SQL sur les requetes
structurees : le SQL est deduit du modele semantique. Consequences
immediates :
  - un appel LLM en moins sur le chemin "client" (environ 40 a 60 s gagnees),
  - plus d'hallucination de nom de colonne,
  - plus d'injection possible (les valeurs passent en parametres %s).

sql_generator.py N'EST PAS supprime : il reste le fallback de l'ancien
pipeline pour tout ce que ce compilateur ne couvre pas encore.

Table cible : erp_staging (object_name VARCHAR, data JSONB, updated_at).
"""

import logging
from typing import Any, Dict, List, Optional, Tuple

from app.domain import semantic
from app.domain.query_spec import (
    OP_BETWEEN, OP_CONTAINS, OP_EQ, OP_GT, OP_GTE, OP_IN, OP_LT, OP_LTE, OP_NE,
)

logger = logging.getLogger("erp_copilot.compilers.sql")

TABLE = "erp_staging"

# Entite metier -> valeur de la colonne object_name dans la table de staging
OBJECT_NAMES: Dict[str, str] = {
    "client": "BPCUSTOMER",
    "invoice": "GESSIH",
}

_SQL_OPERATORS = {
    OP_EQ: "=",
    OP_NE: "<>",
    OP_GT: ">",
    OP_GTE: ">=",
    OP_LT: "<",
    OP_LTE: "<=",
}

MAX_ROWS = 500


class SqlCompilerError(Exception):
    pass


class SqlCompiler:
    """Traduit une entite + des conditions en SELECT parametre."""

    def object_name(self, entity: str) -> str:
        name = OBJECT_NAMES.get(entity)
        if not name:
            raise SqlCompilerError(
                "Aucune table de staging pour l'entite {0}".format(entity)
            )
        return name

    # ------------------------------------------------------------------
    def compile_select(
        self,
        entity: str,
        conditions: Optional[List[Any]] = None,
        limit: Optional[int] = None,
        count_only: bool = False,
    ) -> Tuple[str, List[Any]]:
        entity_def = semantic.get_entity(entity)
        if entity_def is None:
            raise SqlCompilerError("Entite inconnue : {0}".format(entity))

        object_name = self.object_name(entity)
        params: List[Any] = [object_name]

        if count_only:
            projection = "COUNT(*) AS count"
        else:
            columns = []
            for field_def in entity_def.fields.values():
                if not field_def.sage_field:
                    continue
                columns.append(
                    "data->>'{0}' AS \"{1}\"".format(field_def.sage_field, field_def.name)
                )
            projection = ", ".join(columns) or "data"

        where = ["object_name = %s"]

        for condition in conditions or []:
            clause, values = self._compile_condition(entity_def, condition)
            if clause is None:
                raise SqlCompilerError(
                    "Condition non compilable : " + condition.describe()
                )
            where.append(clause)
            params.extend(values)

        sql = "SELECT {0} FROM {1} WHERE {2}".format(
            projection, TABLE, " AND ".join(where)
        )

        if not count_only:
            sql += " LIMIT {0}".format(int(min(limit or MAX_ROWS, MAX_ROWS)))

        logger.info("SQL compile : %s | params=%s", sql, params)
        return sql, params

    # ------------------------------------------------------------------
    def _compile_condition(self, entity_def, condition) -> Tuple[Optional[str], List[Any]]:
        field_def = entity_def.field(condition.field)
        if field_def is None or not field_def.sage_field:
            return None, []

        column = "data->>'{0}'".format(field_def.sage_field)
        operator = condition.operator
        value = condition.value

        if field_def.type == "number":
            column = "({0})::numeric".format(column)
        elif field_def.type == "date":
            column = "({0})::date".format(column)

        if operator in _SQL_OPERATORS:
            if field_def.type in ("string", "code") and operator == OP_EQ:
                return "UPPER({0}) = UPPER(%s)".format(column), [str(value)]
            return "{0} {1} %s".format(column, _SQL_OPERATORS[operator]), [value]

        if operator == OP_CONTAINS:
            return "UPPER({0}) LIKE UPPER(%s)".format(column), ["%{0}%".format(value)]

        if operator == OP_BETWEEN:
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                return None, []
            return "{0} BETWEEN %s AND %s".format(column), [value[0], value[1]]

        if operator == OP_IN:
            values = list(value) if isinstance(value, (list, tuple, set)) else [value]
            if not values:
                return None, []
            placeholders = ", ".join(["%s"] * len(values))
            return "UPPER({0}) IN ({1})".format(
                column, ", ".join(["UPPER(%s)"] * len(values))
            ) if field_def.type in ("string", "code") else "{0} IN ({1})".format(
                column, placeholders
            ), [str(v) for v in values]

        return None, []


_COMPILER = SqlCompiler()


def compile_step(
    entity: str,
    conditions: Optional[List[Any]] = None,
    limit: Optional[int] = None,
    count_only: bool = False,
) -> Tuple[str, List[Any]]:
    return _COMPILER.compile_select(
        entity, conditions=conditions, limit=limit, count_only=count_only
    )


def supports(entity: str) -> bool:
    return entity in OBJECT_NAMES
