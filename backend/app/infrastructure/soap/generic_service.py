# -*- coding: utf-8 -*-
"""
Service SOAP generique pilote par le catalogue.

Un seul code pour TOUS les domaines (articles, contrats, stocks, et les
futurs fournisseurs / commandes / paiements). Ajouter un domaine = ajouter
une entree dans app/domain/catalog.py, zero ligne de Python.
"""

import logging
from typing import Any, Dict, List, Optional

from app.domain.catalog import DomainSpec, get_spec, translate_value
from app.services import image_service
from app.infrastructure.soap.xml_parser import SageXmlParser

logger = logging.getLogger("erp_copilot.soap.generic")


class GenericSoapService:
    """Lecture / liste / recherche generiques sur n'importe quel WS Sage X3."""

    def __init__(self, soap_client, pool: str = "PWS"):
        self.client = soap_client
        self.pool = pool
        self.logger = logger

    # ------------------------------------------------------------------
    # Helpers internes
    # ------------------------------------------------------------------
    def _resolve(self, entity) -> DomainSpec:
        spec = get_spec(entity)
        if spec is None:
            raise ValueError(f"Domaine inconnu dans le catalogue : {entity}")
        return spec

    def _parse(self, result, prefer_header: bool = False) -> List[Dict[str, Any]]:
        """
        Parse la reponse Sage SANS filtre metier (voir parse_records).

        prefer_header : a utiliser pour un READ. La reponse d'une lecture
        unitaire contient la fiche dans les groupes d'en-tete (GRP) ET des
        dizaines de lignes de grilles (unites, tarifs, textes...). Sans cette
        option on renvoyait la premiere ligne de grille au lieu de la fiche,
        ce qui affichait n'importe quoi a la place de l'article.
        """
        xml_string = getattr(result, "resultXml", None) or ""
        if not xml_string:
            self.logger.warning("Reponse Sage sans resultXml")
            return []

        parsed = SageXmlParser.parse_records(xml_string)

        if prefer_header and parsed.get("header"):
            flat = SageXmlParser.flatten_header(parsed)
            if flat:
                self.logger.info(
                    "READ : fiche reconstituee depuis %s groupe(s) d'en-tete",
                    len(parsed["header"]),
                )
                return [flat]

        records = parsed.get("lines", [])

        # Cas d'un read : les donnees sont dans les groupes d'en-tete
        if not records and parsed.get("header"):
            flat = SageXmlParser.flatten_header(parsed)
            if flat:
                records = [flat]

        return records

    def _project(self, spec: DomainSpec, raw: Dict[str, Any]) -> Dict[str, Any]:
        """Normalise un enregistrement brut en dictionnaire Copilot."""
        out: Dict[str, Any] = {}

        for field_name in spec.display_fields:
            value = raw.get(field_name)
            if value is None or value == "":
                continue
            out[field_name] = translate_value(spec, field_name, value)

        out["_entity"] = spec.entity.value
        out["_label"] = spec.label
        out["_id"] = raw.get(spec.identity_field, "")
        if spec.label_field:
            out["_name"] = raw.get(spec.label_field, "")
        if spec.amount_field:
            out["_amount"] = raw.get(spec.amount_field, 0)
        if spec.currency_field:
            out["_currency"] = raw.get(spec.currency_field, "")
        if spec.date_field:
            out["_date"] = raw.get(spec.date_field, "")
        if spec.date_end_field:
            out["_date_end"] = raw.get(spec.date_end_field, "")
        if spec.quantity_field:
            out["_quantity"] = raw.get(spec.quantity_field, 0)
        out["_raw"] = raw
        return out

    # ------------------------------------------------------------------
    # Operations publiques
    # ------------------------------------------------------------------
    def get_one(self, entity, key_value: str) -> Optional[Dict[str, Any]]:
        """Lecture d'un enregistrement par sa cle (call_read)."""
        spec = self._resolve(entity)

        if not spec.read_key:
            # Objet de consultation : pas de read, on retombe sur une recherche
            results = self.search(spec.entity, {spec.identity_field: key_value}, limit=1)
            return results[0] if results else None

        self.logger.info(
            "GenericSoap READ %s (%s=%s)", spec.public_name, spec.read_key, key_value
        )
        result = self.client.call_read(
            pool=self.pool,
            public_name=spec.public_name,
            object_keys=[{"key": spec.read_key, "value": str(key_value)}],
        )
        records = self._parse(result, prefer_header=True)
        if not records:
            return None

        record = self._project(spec, records[0])

        # Photo de la fiche, lue en direct dans Sage X3.
        # Uniquement sur une lecture unitaire : sur une liste de 543 articles
        # cela declencherait 543 appels HTTP.
        if spec.image_object and record.get("_id"):
            image_url = image_service.get_image_url(
                spec.image_object, spec.entity.value, str(record["_id"])
            )
            if image_url:
                record["_image_url"] = image_url

        return record

    def list_all(self, entity, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Liste complete (call_query sans cle)."""
        spec = self._resolve(entity)

        if spec.requires_filter:
            raise ValueError(
                "Le web service {ws} ({obj}) n'accepte pas de liste globale. "
                "Precisez un critere parmi : {keys}.".format(
                    ws=spec.public_name,
                    obj=spec.sage_object,
                    keys=", ".join(spec.search_keys.keys()),
                )
            )

        size = limit or spec.list_size
        self.logger.info("GenericSoap LIST %s (listSize=%s)", spec.public_name, size)
        result = self.client.call_query(
            pool=self.pool,
            public_name=spec.public_name,
            object_keys=None,
            list_size=size,
        )
        return [self._project(spec, r) for r in self._parse(result)]

    def search(
        self,
        entity,
        filters: Dict[str, Any],
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Recherche filtree (call_query avec cles)."""
        spec = self._resolve(entity)
        size = limit or spec.list_size

        keys: List[Dict[str, str]] = []
        for filter_name, value in (filters or {}).items():
            if value in (None, ""):
                continue
            sage_field = spec.search_keys.get(filter_name, filter_name)
            keys.append({"key": sage_field, "value": str(value)})

        if not keys and spec.requires_filter:
            raise ValueError(
                "Le web service {ws} exige un critere parmi : {keys}.".format(
                    ws=spec.public_name, keys=", ".join(spec.search_keys.keys())
                )
            )

        self.logger.info(
            "GenericSoap SEARCH %s keys=%s listSize=%s", spec.public_name, keys, size
        )
        result = self.client.call_query(
            pool=self.pool,
            public_name=spec.public_name,
            object_keys=keys or None,
            list_size=size,
        )
        records = [self._project(spec, r) for r in self._parse(result)]

        # ------------------------------------------------------------------
        # INTERDICTION ABSOLUE : un filtre ne doit JAMAIS etre ignore en
        # silence.
        #
        # La transaction de liste d'un web service X3 n'applique pas toujours
        # les cles comme un filtre : selon la publication, elles servent de
        # simple point de depart, ou sont purement ignorees. On faisait
        # confiance a Sage ("if records: return records"), ce qui pouvait
        # renvoyer la table entiere en presentant le resultat comme filtre.
        # Desormais on VERIFIE, puis on filtre nous-memes.
        # ------------------------------------------------------------------
        if records and filters:
            absents = self._unfilterable_fields(spec, records, filters)
            if absents:
                raise ValueError(
                    "Le web service {ws} ne renvoie pas le(s) champ(s) {champs} : "
                    "le filtre demande ne peut donc pas etre applique ni verifie. "
                    "Completez la transaction de liste de {ws} dans Sage X3 "
                    "(les colonnes sortent actuellement sous des noms generiques "
                    "du type C1, C2...).".format(
                        ws=spec.public_name, champs=", ".join(absents)
                    )
                )
            return self._filter_local(spec, records, filters, size)

        if records:
            return records

        # ------------------------------------------------------------------
        # REPLI : Sage a repondu status=1 mais 0 enregistrement.
        #
        # La transaction de liste d'un web service X3 n'applique pas toujours
        # les cles comme un filtre (selon la publication, elles servent de
        # simple point de depart, ou sont ignorees). Plutot que de repondre
        # "aucun resultat" a tort, on recupere la liste et on filtre nous-memes.
        # Bonus : cela autorise la recherche partielle ("BMS" -> "BMS001").
        # ------------------------------------------------------------------
        if spec.requires_filter:
            return []

        self.logger.info(
            "SEARCH %s : 0 resultat cote Sage, repli sur un filtrage local",
            spec.public_name,
        )
        try:
            everything = self.list_all(spec.entity, limit=spec.count_list_size)
        except ValueError:
            return []

        return self._filter_local(spec, everything, filters, size)

    def _unfilterable_fields(
        self,
        spec: DomainSpec,
        records: List[Dict[str, Any]],
        filters: Dict[str, Any],
    ) -> List[str]:
        """
        Champs demandes en filtre que la source ne renvoie PAS.

        Si Sage ne renvoie pas la colonne, le filtre est invapplicable : mieux
        vaut le dire que d'afficher une liste non filtree.
        """
        manquants: List[str] = []
        for filter_name, value in (filters or {}).items():
            if value in (None, ""):
                continue
            sage_field = spec.search_keys.get(filter_name, filter_name)
            present = any(
                sage_field in (record.get("_raw") or {}) or sage_field in record
                for record in records
            )
            if not present:
                manquants.append(sage_field)
        return manquants

    def _filter_local(
        self,
        spec: DomainSpec,
        records: List[Dict[str, Any]],
        filters: Dict[str, Any],
        size: int,
    ) -> List[Dict[str, Any]]:
        """Filtrage cote Python : egalite, puis prefixe, puis inclusion."""
        wanted = []
        for filter_name, value in (filters or {}).items():
            if value in (None, ""):
                continue
            sage_field = spec.search_keys.get(filter_name, filter_name)
            wanted.append((sage_field, str(value).strip().upper()))

        if not wanted:
            return records[:size]

        def field_value(record: Dict[str, Any], field: str) -> str:
            raw = record.get("_raw", {})
            return str(raw.get(field, record.get(field, ""))).strip().upper()

        for match_name, matches in (
            ("exacte", lambda a, b: a == b),
            ("prefixe", lambda a, b: a.startswith(b)),
            ("inclusion", lambda a, b: b in a),
        ):
            found = [
                record
                for record in records
                if all(matches(field_value(record, f), v) for f, v in wanted)
            ]
            if found:
                self.logger.info(
                    "Filtrage local %s : %s resultat(s) sur %s enregistrements",
                    match_name,
                    len(found),
                    len(records),
                )
                return found[:size]

        self.logger.info(
            "Filtrage local : aucun resultat sur %s enregistrements", len(records)
        )
        return []
