# -*- coding: utf-8 -*-
"""
Verifie que les 10 fichiers du patch multi-domaines sont bien en place.
A lancer depuis le dossier backend :  python check_patch.py
"""
import io
import os
import sys

# (chemin relatif, texte qui DOIT etre present, description)
CHECKS = [
    ("app/domain/catalog.py",
     "CATALOG", "Catalogue des domaines (nouveau fichier)"),
    ("app/domain/catalog.py",
     'public_name="WSCONT"', "Catalogue : domaine contrats"),
    ("app/infrastructure/soap/generic_service.py",
     "class GenericSoapService", "Service SOAP generique (nouveau fichier)"),
    ("app/infrastructure/soap/xml_parser.py",
     "def parse_records", "Parser generique parse_records()"),
    ("app/domain/enums.py",
     'CONTRACT = "contract"', "Enum EntityType.CONTRACT"),
    ("app/domain/models.py",
     "item_code", "FilterCriteria.item_code / site / contract_number"),
    ("app/pipeline/decision.py",
     '("count", "product"): SourceType.SOAP', "Routage articles vers SOAP"),
    ("app/pipeline/decision.py",
     'SQL_DEFAULT_ENTITIES = {\n    EntityType.CLIENT,\n}', "SQL limite aux clients"),
    ("app/pipeline/query_builder.py",
     "_build_generic_soap", "Query Builder generique"),
    ("app/pipeline/executor.py",
     'operation == "list_objects"', "Executor : operations generiques"),
    ("app/tools/soap_tool.py",
     "def search_objects", "soap_tool : fonctions generiques"),
    ("app/pipeline/understanding.py",
     "contract_number", "Prompt LLM enrichi"),
]


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    ok = 0
    ko = []

    print("\nVERIFICATION DU PATCH MULTI-DOMAINES")
    print("=" * 60)

    for rel, marker, description in CHECKS:
        path = os.path.join(base, rel.replace("/", os.sep))

        if not os.path.exists(path):
            ko.append((rel, description, "FICHIER ABSENT"))
            print(f"[ABSENT ] {rel:52} {description}")
            continue

        content = io.open(path, encoding="utf-8", errors="replace").read()
        if marker in content:
            ok += 1
            print(f"[  OK   ] {rel:52} {description}")
        else:
            ko.append((rel, description, "ANCIENNE VERSION"))
            print(f"[VIEUX  ] {rel:52} {description}")

    print("=" * 60)
    print(f"{ok}/{len(CHECKS)} verifications reussies\n")

    if ko:
        print("FICHIERS A REMPLACER :")
        seen = set()
        for rel, description, reason in ko:
            if rel in seen:
                continue
            seen.add(rel)
            print(f"  - {rel}  ({reason})")
        print("\nRecopie ces fichiers depuis patch_multi_domaines.zip,")
        print("puis relance : python check_patch.py")
        sys.exit(1)

    print("Tout est en place. Lance maintenant : python tests\\test_catalog_soap.py")
    sys.exit(0)


if __name__ == "__main__":
    main()
