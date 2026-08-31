# backend/app/formatter.py
"""
Service de formatage Dual-Output.
Retourne {response: texte_markdown, data: liste_brute} pour Streamlit.
"""

import json
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger("erp_copilot.formatter")


def formater_reponse(resultats: List[Dict], intention: Dict[str, Any],
                     sql: str, user_message: str) -> Dict[str, Any]:
    """
    Formate les resultats en structure hybride pour Streamlit.
    Retourne: {"response": str, "data": List[Dict]}
    """
    if not resultats:
        return {"response": "Aucune donnee trouvee pour votre requete.", "data": []}

    intent = intention.get("intent", "unknown")

    if intent == "count" and len(resultats) == 1:
        return _format_count(resultats[0], intention)
    if intent == "sum" and len(resultats) == 1:
        return _format_sum(resultats[0], intention)
    if intent == "detail" and len(resultats) == 1:
        return _format_detail(resultats[0], intention)
    if intent == "list" or len(resultats) > 1:
        return _format_list(resultats, intention)
    if len(resultats) == 1:
        return _format_detail(resultats[0], intention)
    return _format_generique(resultats)


def _format_count(row: Dict, intention: Dict) -> Dict[str, Any]:
    col = list(row.keys())[0]
    val = row[col]
    subject = intention.get("subject", "enregistrements")
    label = "clients actifs" if subject == "client" else "factures de vente" if subject == "invoice" else "enregistrements"
    module = "(Module BPCUSTOMER)" if subject == "client" else "(Module GESSIH)" if subject == "invoice" else ""
    texte = f"Bonjour !\n\nSelon Sage X3 (Dossier SEED), la base contient **{val}** {label} {module}."
    return {"response": texte, "data": [row]}


def _format_sum(row: Dict, intention: Dict) -> Dict[str, Any]:
    lines = ["Bonjour !", "", "Donnees financieres Sage X3 (Dossier SEED) :", ""]
    for col, val in row.items():
        if val is None:
            continue
        cl = col.lower()
        if "ht" in cl or "amtnot" in cl:
            lines.append(f"• **Total HT :** {_fmt_montant(val)} EUR")
        elif "ttc" in cl or "ati" in cl:
            lines.append(f"• **Total TTC :** {_fmt_montant(val)} EUR")
        else:
            lines.append(f"• **{col} :** {val}")
    return {"response": "\n".join(lines), "data": [row]}


def _format_detail(row: Dict, intention: Dict) -> Dict[str, Any]:
    lines = ["Bonjour !", "", "Details extraits de Sage X3 (Dossier SEED) :", ""]
    is_invoice = any("num" in k.lower() or "amt" in k.lower() for k in row.keys())

    if is_invoice:
        num = _get(row, ["num", "NUM"])
        date_inv = _get(row, ["invdat", "INVDAT"])
        client = _get(row, ["bpr", "BPR"])
        ht = _get(row, ["amtnot", "AMTNOT"])
        ttc = _get(row, ["ati", "ATI"])

        raw = row.get("_raw", row.get("_RAW", {}))
        if isinstance(raw, str):
            try: raw = json.loads(raw)
            except: raw = {}
        if isinstance(raw, dict):
            siv = raw.get("SIV")
            if isinstance(siv, dict):
                ht = siv.get("NOTATI", siv.get("AMTNOT", ht))
                ttc = siv.get("AMTATI", siv.get("ATI", ttc))
            else:
                ht = raw.get("NOTATI_0", raw.get("NOTATI", raw.get("AMTNOT", ht)))
                ttc = raw.get("AMTATI_0", raw.get("AMTATI", raw.get("ATI", ttc)))

        if num: lines.append(f"• **Reference :** {num}")
        if date_inv: lines.append(f"• **Date :** {date_inv}")
        if client: lines.append(f"• **Client :** {client}")
        if ht is not None: lines.append(f"• **Montant HT :** {_fmt_montant(ht)} EUR")
        if ttc is not None: lines.append(f"• **Montant TTC :** {_fmt_montant(ttc)} EUR")
    else:
        for col, val in row.items():
            if val is None or col.lower() in ["_raw", "data", "updated_at", "object_name"]:
                continue
            cl = col.lower()
            if "bpcnum" in cl: lines.append(f"• **Code Client :** {val}")
            elif "bpcnam" in cl: lines.append(f"• **Nom :** {val}")
            elif "bpccty" in cl: lines.append(f"• **Ville :** {val}")
            else: lines.append(f"• **{col} :** {val}")

    return {"response": "\n".join(lines), "data": [row]}


def _format_list(resultats: List[Dict], intention: Dict) -> Dict[str, Any]:
    if not resultats:
        return {"response": "Aucun element trouve.", "data": []}

    is_client = any("bpcnum" in k.lower() for k in resultats[0].keys())
    is_invoice = any("num" in k.lower() for k in resultats[0].keys())
    lines = ["Bonjour !", ""]

    if is_client:
        lines.append("Liste des clients Sage X3 (Dossier SEED) :")
        lines.append("")
        lines.append("| Code | Nom | Ville |")
        lines.append("|------|-----|-------|")
        for r in resultats[:50]:
            code = _get(r, ["bpcnum", "BPCNUM"]) or ""
            nom = _get(r, ["bpcnam", "BPCNAM"]) or ""
            ville = _get(r, ["bpccty", "BPCCTY"]) or ""
            lines.append(f"| {code} | {nom} | {ville} |")
        if len(resultats) > 50:
            lines.append(f"\n*(Et {len(resultats)-50} autres clients...)*")

    elif is_invoice:
        lines.append("Factures trouvees dans Sage X3 (Dossier SEED) :")
        lines.append("")
        lines.append("| N° Facture | Date | Client | Montant HT |")
        lines.append("|------------|------|--------|------------|")
        for r in resultats[:20]:
            num = _get(r, ["num", "NUM"]) or ""
            date_inv = _get(r, ["invdat", "INVDAT"]) or ""
            client = _get(r, ["bpr", "BPR"]) or ""
            ht = _get(r, ["amtnot", "AMTNOT"])
            ht_str = _fmt_montant(ht) if ht else ""
            lines.append(f"| {num} | {date_inv} | {client} | {ht_str} |")
        if len(resultats) > 20:
            lines.append(f"\n*(Et {len(resultats)-20} autres factures...)*")
    else:
        lines.append("Resultats trouves :")
        for i, r in enumerate(resultats[:15], 1):
            items = [f"{k}: {v}" for k, v in r.items()
                     if v is not None and k.lower() not in ["_raw", "data", "updated_at", "object_name"]]
            lines.append(f"{i}. " + " | ".join(items))

    return {"response": "\n".join(lines), "data": resultats}


def _format_generique(resultats: List[Dict]) -> Dict[str, Any]:
    lines = ["Bonjour !", "", "Resultats Sage X3 :", ""]
    for i, r in enumerate(resultats[:10], 1):
        item_lines = []
        for k, v in r.items():
            if v is None or isinstance(v, (dict, list)) or k.lower() in ["_raw", "data", "updated_at", "object_name"]:
                continue
            item_lines.append(f"  • **{k} :** {v}")
        if item_lines:
            lines.append(f"**Enregistrement {i}**")
            lines.extend(item_lines)
            lines.append("")
    return {"response": "\n".join(lines), "data": resultats}


def _get(row: Dict, keys: List[str]) -> Optional[Any]:
    row_l = {k.lower(): v for k, v in row.items()}
    for k in keys:
        if k.lower() in row_l:
            v = row_l[k.lower()]
            if v is not None and str(v) not in ["", "None", "null"]:
                return v
    return None


def _fmt_montant(v: Any) -> str:
    if v is None:
        return "0,00"
    s = str(v).strip()
    if s in ["", "None", "null", "0", "0.0", "0.00"]:
        return "0,00"
    s = s.replace(" ", "").replace("\u00a0", "")
    if "," in s and "." in s:
        lc, lp = s.rfind(","), s.rfind(".")
        s = s.replace(".", "").replace(",", ".") if lc > lp else s.replace(",", "")
    elif "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        f = float(s)
        return f"{f:,.2f}".replace(",", " ").replace(".", ",")
    except ValueError:
        return s
