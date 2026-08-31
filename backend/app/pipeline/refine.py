# -*- coding: utf-8 -*-
"""
REFINE : operations EN MEMOIRE
==============================

Tout ce que Sage X3 ne sait pas faire par web service :
  - filtrage residuel (le fameux "contrats qui expirent en 2026"),
  - jointure / projection entre entites,
  - agregation count / sum / avg / min / max avec group_by,
  - tri et limite.

Ces fonctions ne connaissent ni Sage ni SQL : elles travaillent sur des
listes de dictionnaires et interrogent le modele semantique pour retrouver
la bonne valeur, quelle que soit la cle utilisee par la source (ITMREF,
item_code, _id, numero...).
"""

import logging
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional

from app.domain import semantic
from app.domain.query_spec import (
    OP_BETWEEN, OP_CONTAINS, OP_EQ, OP_GT, OP_GTE, OP_IN, OP_LT, OP_LTE, OP_NE,
)

logger = logging.getLogger("erp_copilot.pipeline.refine")

_EMPTY_DATES = {"", "0", "00000000", "0000-00-00", "00/00/0000", "none", "null"}
_DATE_FORMATS = ("%Y%m%d", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d")


# --------------------------------------------------------------------------
# Acces aux valeurs
# --------------------------------------------------------------------------
def field_value(record: Dict[str, Any], entity_name: str, field_name: str) -> Any:
    """
    Retrouve la valeur d'un champ metier dans un enregistrement, quelle que
    soit la convention de nommage de la source.
    """
    if not isinstance(record, dict):
        return None

    entity = semantic.get_entity(entity_name)
    field_def = entity.field(field_name) if entity else None
    keys = field_def.all_keys() if field_def else [field_name]

    raw = record.get("_raw") if isinstance(record.get("_raw"), dict) else {}

    for key in keys:
        if key in record and record[key] not in (None, ""):
            return record[key]
    for key in keys:
        if key in raw and raw[key] not in (None, ""):
            return raw[key]
    return None


def to_date(value: Any) -> Optional[date]:
    """Convertit les formats Sage (YYYYMMDD, DD/MM/YYYY, ISO) en date."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    text = str(value).strip()
    if text.lower() in _EMPTY_DATES:
        return None
    if "T" in text:
        text = text.split("T")[0]

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def to_number(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(" ", "").replace("\u202f", "")
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def _field_type(entity_name: str, field_name: str) -> str:
    entity = semantic.get_entity(entity_name)
    field_def = entity.field(field_name) if entity else None
    return field_def.type if field_def else "string"


# --------------------------------------------------------------------------
# Filtrage residuel
# --------------------------------------------------------------------------
def matches(record: Dict[str, Any], condition) -> bool:
    """Un enregistrement satisfait-il une condition ?"""
    raw_value = field_value(record, condition.entity, condition.field)
    kind = _field_type(condition.entity, condition.field)
    operator = condition.operator
    expected = condition.value

    if kind == "date":
        left = to_date(raw_value)
        if operator == OP_BETWEEN:
            start, end = to_date(expected[0]), to_date(expected[1])
            if left is None or start is None or end is None:
                return False
            return start <= left <= end
        right = to_date(expected)
        if left is None or right is None:
            return False
        return _compare(left, right, operator)

    if kind == "number":
        left = to_number(raw_value)
        if operator == OP_BETWEEN:
            low, high = to_number(expected[0]), to_number(expected[1])
            if left is None or low is None or high is None:
                return False
            return low <= left <= high
        right = to_number(expected)
        if left is None or right is None:
            return False
        return _compare(left, right, operator)

    # texte / code
    left_text = semantic.normalize(raw_value)
    if operator == OP_IN:
        values = expected if isinstance(expected, (list, tuple, set)) else [expected]
        return left_text in {semantic.normalize(v) for v in values}
    right_text = semantic.normalize(expected)
    if operator == OP_EQ:
        return left_text == right_text
    if operator == OP_NE:
        return left_text != right_text
    if operator == OP_CONTAINS:
        return bool(right_text) and right_text in left_text
    return _compare(left_text, right_text, operator)


def _compare(left: Any, right: Any, operator: str) -> bool:
    try:
        if operator == OP_EQ:
            return left == right
        if operator == OP_NE:
            return left != right
        if operator == OP_GT:
            return left > right
        if operator == OP_GTE:
            return left >= right
        if operator == OP_LT:
            return left < right
        if operator == OP_LTE:
            return left <= right
    except TypeError:
        return False
    return False


def filter_records(
    records: List[Dict[str, Any]],
    conditions: List[Any],
    logic: str = "AND",
) -> List[Dict[str, Any]]:
    if not conditions:
        return list(records)

    if str(logic).upper() == "OR":
        test: Callable[[Dict[str, Any]], bool] = (
            lambda rec: any(matches(rec, c) for c in conditions)
        )
    else:
        test = lambda rec: all(matches(rec, c) for c in conditions)  # noqa: E731

    kept = [record for record in records if test(record)]
    logger.info(
        "Filtrage residuel : %s/%s enregistrement(s) conserve(s) (%s)",
        len(kept), len(records),
        " et ".join(c.describe() for c in conditions),
    )
    return kept


# --------------------------------------------------------------------------
# Projection / jointure
# --------------------------------------------------------------------------
def extract_children(
    parents: List[Dict[str, Any]],
    child_entity: str,
    container_keys=("lignes", "lines", "_lines", "details"),
    inherit=("invoice_number", "client_code", "invoice_date"),
    parent_entity: str = "invoice",
) -> List[Dict[str, Any]]:
    """
    Deplie les enfants contenus dans le detail d'un parent
    (les lignes d'une facture, par exemple) et fait descendre quelques
    champs du parent pour que les filtres residuels restent applicables.
    """
    children: List[Dict[str, Any]] = []
    for parent in parents or []:
        if not isinstance(parent, dict):
            continue
        rows = None
        for key in container_keys:
            candidate = parent.get(key)
            if isinstance(candidate, list) and candidate:
                rows = candidate
                break
        if not rows:
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            child = dict(row)
            child["_entity"] = child_entity
            for inherited in inherit:
                if field_value(child, child_entity, inherited) in (None, ""):
                    value = field_value(parent, parent_entity, inherited)
                    if value not in (None, ""):
                        child[inherited] = value
            children.append(child)

    logger.info(
        "Expansion : %s %s extraite(s) de %s parent(s)",
        len(children), child_entity, len(parents or []),
    )
    return children


def project_entity(
    records: List[Dict[str, Any]],
    source_entity: str,
    target_entity: str,
) -> List[Dict[str, Any]]:
    """
    Transforme des enregistrements d'une entite vers une autre en
    s'appuyant uniquement sur les champs de meme nom metier
    (invoice_line -> product : item_code, designation, quantity...).
    """
    target = semantic.get_entity(target_entity)
    if target is None:
        return list(records)

    projected: List[Dict[str, Any]] = []
    for record in records or []:
        out: Dict[str, Any] = {}
        for field_name in target.fields:
            value = field_value(record, source_entity, field_name)
            if value in (None, ""):
                # meme nom metier sur l'entite d'origine
                value = field_value(record, target_entity, field_name)
            if value not in (None, ""):
                out[field_name] = value
        # correspondances de libelle usuelles
        if "designation" not in out:
            label = field_value(record, source_entity, "item_label")
            if label:
                out["designation"] = label
        out["_entity"] = target_entity
        out["_id"] = out.get(target.key_field, "")
        if target.label_field:
            out["_name"] = out.get(target.label_field, "")
        out["_raw"] = record.get("_raw", record)
        projected.append(out)
    return projected


def join_records(
    left: List[Dict[str, Any]],
    right: List[Dict[str, Any]],
    left_entity: str,
    right_entity: str,
    left_field: str,
    right_field: str,
    prefix: str = "",
) -> List[Dict[str, Any]]:
    """Jointure simple en memoire (enrichissement)."""
    index: Dict[str, Dict[str, Any]] = {}
    for record in right or []:
        key = semantic.normalize(field_value(record, right_entity, right_field))
        if key:
            index.setdefault(key, record)

    merged: List[Dict[str, Any]] = []
    for record in left or []:
        out = dict(record)
        key = semantic.normalize(field_value(record, left_entity, left_field))
        match = index.get(key)
        if match:
            for name, value in match.items():
                if name.startswith("_"):
                    continue
                target_key = prefix + name
                if out.get(target_key) in (None, ""):
                    out[target_key] = value
        merged.append(out)
    return merged


def distinct(
    records: List[Dict[str, Any]],
    entity_name: str,
    field_name: str,
) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for record in records or []:
        key = semantic.normalize(field_value(record, entity_name, field_name))
        if key in seen:
            continue
        seen.add(key)
        out.append(record)
    return out


# --------------------------------------------------------------------------
# Agregation
# --------------------------------------------------------------------------
def aggregate(
    records: List[Dict[str, Any]],
    entity_name: str,
    aggregations: List[Any],
    group_by: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    count / sum / avg / min / max, avec ou sans group_by.

    Sans group_by : une seule ligne de resultat.
    Avec group_by : une ligne par valeur de groupe, triee par la premiere
    agregation decroissante (le plus parlant pour une demonstration).
    """
    group_by = [g for g in (group_by or []) if g]

    if not group_by:
        row = _compute(records, entity_name, aggregations)
        row["_entity"] = entity_name
        row["_aggregate"] = True
        return [row]

    buckets: Dict[Any, List[Dict[str, Any]]] = {}
    labels: Dict[Any, Dict[str, Any]] = {}
    for record in records or []:
        key = tuple(
            semantic.normalize(field_value(record, entity_name, name))
            for name in group_by
        )
        buckets.setdefault(key, []).append(record)
        if key not in labels:
            labels[key] = {
                name: field_value(record, entity_name, name) for name in group_by
            }
            entity = semantic.get_entity(entity_name)
            if entity and entity.label_field:
                label = field_value(record, entity_name, entity.label_field)
                if label:
                    labels[key][entity.label_field] = label

    rows: List[Dict[str, Any]] = []
    for key, group in buckets.items():
        row = dict(labels[key])
        row.update(_compute(group, entity_name, aggregations))
        row["_entity"] = entity_name
        row["_aggregate"] = True
        row["_group"] = True
        row["_id"] = row.get(group_by[0], "")
        rows.append(row)

    if aggregations:
        first = aggregations[0].key()
        rows.sort(key=lambda r: (to_number(r.get(first)) or 0), reverse=True)
    return rows


def _compute(
    records: List[Dict[str, Any]],
    entity_name: str,
    aggregations: List[Any],
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for agg in aggregations or []:
        function = agg.function
        if function == "count":
            out[agg.key()] = len(records)
            continue

        values = []
        for record in records:
            number = to_number(field_value(record, agg.entity or entity_name, agg.field))
            if number is not None:
                values.append(number)

        if not values:
            out[agg.key()] = None
        elif function == "sum":
            out[agg.key()] = round(sum(values), 4)
        elif function == "avg":
            out[agg.key()] = round(sum(values) / len(values), 4)
        elif function == "min":
            out[agg.key()] = min(values)
        elif function == "max":
            out[agg.key()] = max(values)
        else:
            out[agg.key()] = None
    if not aggregations:
        out["count"] = len(records)
    return out


# --------------------------------------------------------------------------
# Tri et limite
# --------------------------------------------------------------------------
def sort_records(
    records: List[Dict[str, Any]],
    entity_name: str,
    sorts: List[Any],
) -> List[Dict[str, Any]]:
    out = list(records or [])
    for sort in reversed(sorts or []):
        kind = _field_type(sort.entity or entity_name, sort.field)
        reverse = str(sort.direction).lower() == "desc"

        def key_of(record, sort=sort, kind=kind):
            value = field_value(record, sort.entity or entity_name, sort.field)
            if kind == "date":
                parsed = to_date(value)
                return (parsed is None, parsed or date.min)
            if kind == "number":
                parsed = to_number(value)
                return (parsed is None, parsed if parsed is not None else 0.0)
            return (value in (None, ""), semantic.normalize(value))

        out.sort(key=key_of, reverse=reverse)
    return out


def limit_records(records: List[Dict[str, Any]], limit: Optional[int]) -> List[Dict[str, Any]]:
    if not limit or limit <= 0:
        return list(records or [])
    return list(records or [])[:limit]
