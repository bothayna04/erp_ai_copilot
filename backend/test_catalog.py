# -*- coding: utf-8 -*-
"""
Tests deterministes (sans Sage, sans Ollama, sans PostgreSQL) du routage
multi-domaines : catalogue, parser generique, query builder, executor.

Lancement :
    python tests/test_catalog_soap.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.domain.enums import EntityType, IntentType, SourceType
from app.domain.models import UserIntent, FilterCriteria
from app.domain.catalog import get_spec
from app.pipeline.decision import DecisionService
from app.pipeline.query_builder import QueryBuilderService
from app.infrastructure.soap.xml_parser import SageXmlParser
from app.infrastructure.soap.generic_service import GenericSoapService


SAMPLE_WSART = """<?xml version="1.0"?>
<RESULT>
  <LIN>
    <FLD NAME="ITMREF" TYPE="Char">ALUMSHEET</FLD>
    <FLD NAME="C2" TYPE="Char">Arkusz aluminiowy</FLD>
    <FLD NAME="TCLCOD" TYPE="Char">RAWMA</FLD>
    <FLD NAME="ITMSTA" TYPE="Integer">5</FLD>
    <FLD NAME="EANCOD" TYPE="Char"></FLD>
    <FLD NAME="SEAKEY" TYPE="Char">ECC</FLD>
  </LIN>
  <LIN>
    <FLD NAME="ITMREF" TYPE="Char">BMS001</FLD>
    <FLD NAME="C2" TYPE="Char">Roulement</FLD>
    <FLD NAME="TCLCOD" TYPE="Char">FERT</FLD>
    <FLD NAME="ITMSTA" TYPE="Integer">1</FLD>
  </LIN>
</RESULT>"""


class FakeResult:
    def __init__(self, xml):
        self.resultXml = xml


class FakeClient:
    """Client SOAP simule : renvoie le XML WSART sans reseau."""
    def __init__(self):
        self.calls = []

    def call_query(self, pool, public_name, object_keys=None, list_size=300):
        self.calls.append(("query", public_name, object_keys, list_size))
        return FakeResult(SAMPLE_WSART)

    def call_read(self, pool, public_name, object_keys):
        self.calls.append(("read", public_name, object_keys))
        return FakeResult(SAMPLE_WSART)


def intent(i, e, **filters):
    return UserIntent(
        intent=i,
        entity=e,
        original_message="test",
        filters=FilterCriteria(**filters),
    )


def test_parse_records_ne_filtre_pas():
    old = SageXmlParser.parse_result(SAMPLE_WSART)
    new = SageXmlParser.parse_records(SAMPLE_WSART)
    assert len(old["lines"]) == 0, "parse_result devrait rejeter les articles (pas de NUM)"
    assert len(new["lines"]) == 2, new["lines"]
    print("OK parse_records : 2 enregistrements (parse_result en rejetait 2/2)")


def test_routage():
    d = DecisionService()
    cases = [
        (IntentType.COUNT, EntityType.PRODUCT, SourceType.SOAP),
        (IntentType.LIST, EntityType.PRODUCT, SourceType.SOAP),
        (IntentType.LIST, EntityType.CONTRACT, SourceType.SOAP),
        (IntentType.SEARCH, EntityType.STOCK, SourceType.SOAP),
        (IntentType.COUNT, EntityType.INVOICE, SourceType.SOAP),
        (IntentType.COUNT, EntityType.CLIENT, SourceType.SQL),
        (IntentType.SEARCH, EntityType.DOCUMENTATION, SourceType.RAG),
    ]
    for i, e, expected in cases:
        got = d.decide(intent(i, e)).source
        assert got == expected, f"{i.value}/{e.value} -> {got} (attendu {expected})"
    print("OK routage Decision : 7 cas")


def test_query_builder():
    qb = QueryBuilderService()
    d = DecisionService()

    q = qb.build(intent(IntentType.LIST, EntityType.PRODUCT),
                 d.decide(intent(IntentType.LIST, EntityType.PRODUCT)))
    assert q.operation == "list_objects", q.operation
    assert q.params["entity"] == "product"

    i2 = intent(IntentType.DETAIL, EntityType.PRODUCT, item_code="alumsheet")
    q2 = qb.build(i2, d.decide(i2))
    assert q2.operation == "get_object", q2.operation
    assert q2.params["key_value"] == "ALUMSHEET", q2.params

    i3 = intent(IntentType.SEARCH, EntityType.CONTRACT, client_code="pt006")
    q3 = qb.build(i3, d.decide(i3))
    assert q3.operation == "search_objects", q3.operation
    assert q3.params["filters"] == {"client_code": "PT006"}, q3.params
    print("OK query builder : list / get / search generiques")


def test_generic_service():
    svc = GenericSoapService(FakeClient())
    rows = svc.list_all(EntityType.PRODUCT, limit=10)
    assert len(rows) == 2, rows
    assert rows[0]["_id"] == "ALUMSHEET"
    assert rows[0]["_name"] == "Arkusz aluminiowy"
    assert rows[0]["ITMSTA"] == "Prototype", rows[0]["ITMSTA"]
    print("OK GenericSoapService : projection + libelles")


def test_stock_exige_un_filtre():
    svc = GenericSoapService(FakeClient())
    try:
        svc.list_all(EntityType.STOCK)
    except ValueError as e:
        assert "WSSTOCK" in str(e)
        print("OK stock : message de clarification au lieu d'un crash")
        return
    raise AssertionError("list_all(STOCK) aurait du demander un critere")


def test_contrat_mappe_sur_conbpc():
    spec = get_spec(EntityType.CONTRACT)
    assert spec.search_keys["client_code"] == "CONBPC"
    assert spec.read_key == "CONNUM"
    print("OK catalogue contrats : CONBPC / CONNUM")


if __name__ == "__main__":
    test_parse_records_ne_filtre_pas()
    test_routage()
    test_query_builder()
    test_generic_service()
    test_stock_exige_un_filtre()
    test_contrat_mappe_sur_conbpc()
    print("\n=== TOUS LES TESTS PASSENT ===")
