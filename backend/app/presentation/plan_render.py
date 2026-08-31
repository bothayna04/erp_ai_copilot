# -*- coding: utf-8 -*-
"""
RENDU DES RESULTATS DU PLANNER
==============================

Transforme le resultat d'un QueryPlan en markdown lisible, en reutilisant
les cartes de presentation (patch9) LORSQU'ELLES SONT PRESENTES.

Ce module est autonome : si app.presentation.cards n'est pas installe, il
produit un rendu tabulaire simple. Aucune dependance obligatoire.

Deux garanties de la specification :
  - jamais de None / null / {} affiche a l'utilisateur ;
  - toute condition non appliquee est ecrite noir sur blanc.
"""

import logging
from typing import Any, Dict, List, Optional

from app.domain import semantic

logger = logging.getLogger("erp_copilot.presentation.plan")

# ---- Reutilisation optionnelle de la couche de presentation --------------
try:  # pragma: no cover - depend de l'installation de patch9
    from app.presentation.cards import (
        render_invoice_card, render_invoice_list, render_customer_card,
        render_object_card, render_object_list, render_not_found,
    )
    from app.presentation.labels import (
        NON_DISPONIBLE, format_amount, format_date, format_quantity,
        human_label, is_empty,
    )
    CARDS_AVAILABLE = True
except Exception:  # pragma: no cover
    CARDS_AVAILABLE = False
    NON_DISPONIBLE = "Information non disponible"

    def human_label(name):
        return str(name).replace("_", " ").capitalize()

    def is_empty(value):
        return value in (None, "", {}, [], "None", "null")

    def format_amount(value, currency=None):
        try:
            text = "{0:,.2f}".format(float(value)).replace(",", " ").replace(".", ",")
        except (TypeError, ValueError):
            return NON_DISPONIBLE
        return "{0} {1}".format(text, currency or "").strip()

    def format_quantity(value):
        try:
            return "{0:g}".format(float(value))
        except (TypeError, ValueError):
            return NON_DISPONIBLE

    def format_date(value):
        from app.pipeline.refine import to_date
        parsed = to_date(value)
        return parsed.strftime("%d/%m/%Y") if parsed else NON_DISPONIBLE


MAX_ROWS = 15


class PlanRenderer:
    """Construit la reponse markdown finale."""

    def render(self, execution, plan, spec, warnings: Optional[List[str]] = None) -> str:
        records = execution.records or []
        entity = execution.entity or spec.primary_entity
        blocks: List[str] = []

        if spec.aggregations:
            blocks.append(self._render_aggregation(records, entity, spec))
        elif not records:
            blocks.append(self._render_empty(spec))
        elif len(records) == 1:
            blocks.append(self._render_single(records[0], entity))
        else:
            blocks.append(self._render_list(records, entity, spec))

        footer = self._render_reserves(plan, spec, warnings, execution)
        if footer:
            blocks.append(footer)

        return "\n\n".join(block for block in blocks if block)

    # ------------------------------------------------------------------
    def _entity_label(self, entity: str, plural: bool = False) -> str:
        entity_def = semantic.get_entity(entity)
        if entity_def is None:
            return entity
        return entity_def.label_plural if plural else entity_def.label

    def _value(self, record: Dict[str, Any], entity: str, field_name: str) -> str:
        from app.pipeline.refine import field_value

        entity_def = semantic.get_entity(entity)
        field_def = entity_def.field(field_name) if entity_def else None
        raw = field_value(record, entity, field_name)
        if is_empty(raw):
            return NON_DISPONIBLE
        if field_def is None:
            return str(raw)
        if field_def.type == "date":
            return format_date(raw)
        if field_def.type == "number":
            if entity_def and field_name == entity_def.amount_field:
                currency = field_value(record, entity, "currency")
                return format_amount(raw, currency if not is_empty(currency) else None)
            return format_quantity(raw)
        return str(raw)

    # ------------------------------------------------------------------
    def _project_for_cards(
        self, records: List[Dict[str, Any]], entity: str
    ) -> List[Dict[str, Any]]:
        """
        Met les enregistrements au format attendu par la couche de cartes.

        Les cartes (patch9) lisent les cles techniques _id / _name / _amount /
        _date / _date_end / _quantity, produites par generic_service._project()
        sur le chemin SOAP. Les lignes issues du compilateur SQL, elles, portent
        les noms metier (client_code, name, ...) : sans cette projection, les
        cartes affichent des tirets.

        La correspondance est deduite du MODELE SEMANTIQUE (key_field,
        label_field, date_field, amount_field, quantity_field) : aucune regle
        par entite, donc valable aussi pour stock ou toute entite ajoutee plus
        tard.
        """
        entity_def = semantic.get_entity(entity)
        if entity_def is None:
            return [r for r in records if isinstance(r, dict)]

        from app.pipeline.refine import field_value

        mapping = {
            "_id": entity_def.key_field,
            "_name": entity_def.label_field,
            "_date": entity_def.date_field,
            "_amount": entity_def.amount_field,
            "_quantity": entity_def.quantity_field,
        }
        if entity_def.field("end_date"):
            mapping["_date_end"] = "end_date"
        if entity_def.field("currency"):
            mapping["_currency"] = "currency"

        projected: List[Dict[str, Any]] = []
        for record in records:
            if not isinstance(record, dict):
                continue
            enriched = dict(record)
            if not enriched.get("_entity"):
                enriched["_entity"] = entity
            for target, source in mapping.items():
                if not source or not is_empty(enriched.get(target)):
                    continue
                value = field_value(record, entity, source)
                if not is_empty(value):
                    enriched[target] = value
            projected.append(enriched)
        return projected

    # ------------------------------------------------------------------
    def _render_single(self, record: Dict[str, Any], entity: str) -> str:
        record = (self._project_for_cards([record], entity) or [record])[0]
        if CARDS_AVAILABLE:
            try:
                if entity == "invoice" and record.get("lignes"):
                    return render_invoice_card(record)
                if entity == "client":
                    return render_customer_card(record)
                return render_object_card(record)
            except Exception as error:  # pragma: no cover
                logger.warning("Carte indisponible (%s), rendu simple", error)

        entity_def = semantic.get_entity(entity)
        lines = ["**{0}**".format(self._entity_label(entity).capitalize())]
        if entity_def:
            for field_name in entity_def.fields:
                value = self._value(record, entity, field_name)
                if value != NON_DISPONIBLE:
                    lines.append("- {0} : {1}".format(
                        human_label(field_name), value
                    ))
        return "\n".join(lines)

    def _with_total(self, text: str, total: int, shown: int, entity: str) -> str:
        """
        Rappelle le total reel quand la liste est tronquee.

        Les cartes ne connaissent que les lignes qu'on leur passe : sans cela,
        500 enregistrements s'affichaient sous le titre "15 ...", ce qui donne
        un compte faux.
        """
        if total <= shown:
            return text
        return "{0}\n\n*{1} {2} au total, {3} affich\u00e9(e)s ci-dessus.*".format(
            text, total, self._entity_label(entity, plural=True), shown)

    def _render_list(self, records: List[Dict[str, Any]], entity: str, spec) -> str:
        total = len(records)
        shown = self._project_for_cards(records[:MAX_ROWS], entity)

        if CARDS_AVAILABLE:
            try:
                if entity == "invoice":
                    return self._with_total(render_invoice_list(shown), total, len(shown), entity)
                return self._with_total(
                    render_object_list(entity, shown), total, len(shown), entity)
            except Exception as error:  # pragma: no cover
                logger.warning("Liste de cartes indisponible (%s)", error)

        entity_def = semantic.get_entity(entity)
        columns = self._columns(entity_def)
        header = "| " + " | ".join(human_label(c) for c in columns) + " |"
        separator = "|" + "|".join(["---"] * len(columns)) + "|"
        lines = [
            "**{0} {1}**".format(total, self._entity_label(entity, plural=total > 1)),
            "",
            header,
            separator,
        ]
        for record in shown:
            lines.append("| " + " | ".join(
                self._value(record, entity, column) for column in columns
            ) + " |")
        if total > MAX_ROWS:
            lines.append("")
            lines.append("_{0} premiers resultats sur {1}._".format(MAX_ROWS, total))
        return "\n".join(lines)

    def _columns(self, entity_def) -> List[str]:
        if entity_def is None:
            return []
        wanted = [entity_def.key_field]
        for candidate in (
            entity_def.label_field, entity_def.date_field,
            entity_def.amount_field, entity_def.quantity_field,
        ):
            if candidate and candidate not in wanted:
                wanted.append(candidate)
        for name in entity_def.fields:
            if len(wanted) >= 5:
                break
            if name not in wanted:
                wanted.append(name)
        return [name for name in wanted if entity_def.field(name)]

    def _render_aggregation(self, records, entity, spec) -> str:
        if not records:
            return self._render_empty(spec)

        label = self._entity_label(entity, plural=True)
        criteria = self._criteria_sentence(spec)

        # Agregation simple (pas de group_by)
        if len(records) == 1 and not records[0].get("_group"):
            row = records[0]
            parts = []
            for aggregation in spec.aggregations:
                value = row.get(aggregation.key())
                if aggregation.function == "count":
                    parts.append("**{0}** {1}".format(value or 0, label))
                elif value is None:
                    parts.append("{0} {1} : {2}".format(
                        aggregation.function, human_label(aggregation.field or ""),
                        NON_DISPONIBLE,
                    ))
                else:
                    parts.append("{0} de {1} : **{2}**".format(
                        aggregation.function, human_label(aggregation.field or ""),
                        format_quantity(value)
                        if aggregation.field != "amount_ati" else format_amount(value),
                    ))
            return ("Resultat : " + " - ".join(parts) + criteria + ".")

        # Agregation groupee
        entity_def = semantic.get_entity(entity)
        key_field = spec.group_by[0] if spec.group_by else (
            entity_def.key_field if entity_def else "_id"
        )
        aggregation_keys = [a.key() for a in spec.aggregations]

        headers = [human_label(key_field)]
        if entity_def and entity_def.label_field:
            headers.append(human_label(entity_def.label_field))
        headers.extend(human_label(k) for k in aggregation_keys)

        lines = [
            "**{0} {1}**{2} :".format(len(records), label, criteria),
            "",
            "| " + " | ".join(headers) + " |",
            "|" + "|".join(["---"] * len(headers)) + "|",
        ]
        for row in records[:MAX_ROWS]:
            cells = [self._value(row, entity, key_field)]
            if entity_def and entity_def.label_field:
                cells.append(self._value(row, entity, entity_def.label_field))
            for key in aggregation_keys:
                value = row.get(key)
                cells.append(NON_DISPONIBLE if value is None else format_quantity(value))
            lines.append("| " + " | ".join(cells) + " |")
        if len(records) > MAX_ROWS:
            lines.append("")
            lines.append("_{0} premieres lignes sur {1}._".format(MAX_ROWS, len(records)))
        return "\n".join(lines)

    def _render_empty(self, spec) -> str:
        label = self._entity_label(spec.primary_entity, plural=True)
        return "Aucun resultat : Sage X3 ne renvoie aucun(e) {0}{1}.".format(
            label, self._criteria_sentence(spec)
        )

    def _criteria_sentence(self, spec) -> str:
        if not spec.conditions:
            return ""
        readable = []
        for condition in spec.conditions:
            entity_def = semantic.get_entity(condition.entity)
            field_def = entity_def.field(condition.field) if entity_def else None
            name = human_label(field_def.name if field_def else condition.field)
            if condition.operator == "between" and isinstance(condition.value, (list, tuple)):
                readable.append("{0} entre {1} et {2}".format(
                    name, format_date(condition.value[0]) if field_def and
                    field_def.type == "date" else condition.value[0],
                    format_date(condition.value[1]) if field_def and
                    field_def.type == "date" else condition.value[1],
                ))
            else:
                readable.append("{0} = {1}".format(name, condition.value))
        return " pour " + ", ".join(readable)

    # ------------------------------------------------------------------
    def _render_reserves(self, plan, spec, warnings, execution) -> str:
        """Transparence : ce que le systeme n'a PAS pu faire."""
        lines: List[str] = []

        for item in plan.unsupported:
            lines.append("- Le critere \"{0}\" n'a pas pu etre applique : {1}.".format(
                item.condition.describe()
                if hasattr(item.condition, "describe") else item.condition,
                item.reason,
            ))

        for unresolved in spec.unresolved:
            lines.append("- \"{0}\" n'a pas ete pris en compte : {1}.".format(
                unresolved.detail, unresolved.reason
            ))

        for note in getattr(execution, "notes", []) or []:
            lines.append("- " + note)

        if not lines:
            return ""
        return "> **Precisions sur cette reponse**\n" + "\n".join(lines)


_RENDERER = PlanRenderer()


def render_plan_result(execution, plan, spec, warnings=None) -> str:
    return _RENDERER.render(execution, plan, spec, warnings=warnings)
