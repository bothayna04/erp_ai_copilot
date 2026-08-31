# -*- coding: utf-8 -*-
"""
Interroge chaque web service publie et affiche les noms de champs REELS.
Usage :  python discover_ws.py
"""
import os, sys, logging
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.basicConfig(level=logging.INFO)

from app.infrastructure.soap.sage_soap_client import SageX3SoapClient

WS_LIST = ["WSART", "WSCONT", "WSSTOCK", "WSSIH"]

client = SageX3SoapClient(
    base_url=os.getenv("SAGE_X3_URL", "http://192.168.254.131:8124"),
    username=os.getenv("SAGE_USER", "admin"),
    password=os.getenv("SAGE_PASSWORD", "admin"),
)

for ws in WS_LIST:
    print("\n" + "=" * 70)
    print(f"WEB SERVICE : {ws}")
    print("=" * 70)
    try:
        result = client.call_query(pool="PWS", public_name=ws, list_size=3)
        xml_str = getattr(result, "resultXml", None)
        if not xml_str:
            print("  resultXml VIDE")
            continue

        root = ET.fromstring(xml_str)
        lins = root.findall(".//LIN")
        print(f"  Enregistrements retournes : {len(lins)}")

        if lins:
            champs = [f.get("NAME") or f.get("ID") for f in lins[0].iter("FLD")]
            print(f"  CHAMPS ({len(champs)}) : {champs}")
            print("\n  --- 1er enregistrement ---")
            for f in lins[0].iter("FLD"):
                print(f"    {f.get('NAME') or f.get('ID'):<12} = {(f.text or '').strip()}")

        # Sauvegarde du XML brut, tres utile pour le debug
        with open(f"sample_{ws}.xml", "w", encoding="utf-8") as fh:
            fh.write(xml_str)
        print(f"\n  XML brut sauvegarde -> sample_{ws}.xml")

    except Exception as exc:
        print(f"  ECHEC : {type(exc).__name__} : {exc}")

# Test spécifique dans discover_ws.py
result = client.call_query(
    pool="PWS", 
    public_name="WSSTOCK",
    object_keys=[{"key": "ITMREF", "value": "ALUMSHEET"}],
    list_size=3,
)
print("Test WSSTOCK avec filtre :", result)