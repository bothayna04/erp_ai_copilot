# backend/app/sql_generator.py
"""
Service de generation SQL avec Few-Shot Prompting avance.
Gere self-joins, filtres multi-criteres, agrégations GROUP BY.
Auto-correction ciblee sur les 3 erreurs Llama3 frequentes.
"""

import re
import json
import logging
from typing import Dict, Any, Optional, Tuple

from .llm_service import appeler_ollama, extraire_texte_reponse, LLMError
from .db_service import executer_requete_sql

logger = logging.getLogger("erp_copilot.sql")

# ─── PROMPT ELITE AVEC FEW-SHOT AVANCE ───
SYSTEM_PROMPT_SQL = """You are an elite PostgreSQL expert specializing in JSONB queries for ERP Sage X3.
Return ONLY a JSON object: {"sql": "QUERY", "needs_clarification": false}

CRITICAL RULES:
1. NEVER use markdown blocks (no ```json or ```sql).
2. ALWAYS use data->>'fieldname' (double >) to extract TEXT from JSONB. NEVER use data->'fieldname' (single >) which returns JSONB object.
3. ALWAYS cast text amounts to numeric before SUM: SUM((data->>'ATI')::numeric), NOT SUM(data->>'ATI').
4. ALWAYS cast dates: (data->>'INVDAT')::date for comparisons.
5. ALWAYS include WHERE object_name = 'BPCUSTOMER' or 'GESSIH'.
6. Use double quotes for SQL identifiers, single quotes for string values.
7. Add LIMIT (max 50) for LIST queries to protect memory.
8. For latest records: ORDER BY data->>'INVDAT' DESC NULLS LAST LIMIT 1.

TABLE: erp_staging (object_name VARCHAR, data JSONB, updated_at TIMESTAMP)

BPCUSTOMER fields: BPCNUM (code), BPCNAM (name), BPCCTY (city)
GESSIH fields: NUM (invoice ref), BPR (client code), INVDAT (date), AMTNOT (HT text), ATI (TTC text), _raw (nested JSON)

SELF-JOIN RULE (when user gives client NAME instead of code):
Use: FROM erp_staging i JOIN erp_staging c ON c.object_name='BPCUSTOMER' AND c.data->>'BPCNUM' = i.data->>'BPR' WHERE i.object_name='GESSIH' AND UPPER(c.data->>'BPCNAM') LIKE '%NAME%'

FEW-SHOT EXAMPLES:

Q: "Combien de clients ?"
{"sql": "SELECT COUNT(*) AS count FROM erp_staging WHERE object_name = 'BPCUSTOMER';", "needs_clarification": false}

Q: "CA total"
{"sql": "SELECT SUM((data->>'AMTNOT')::numeric) AS total_ht, SUM((data->>'ATI')::numeric) AS total_ttc FROM erp_staging WHERE object_name = 'GESSIH';", "needs_clarification": false}

Q: "C'est quoi la derniere facture"
{"sql": "SELECT data->>'NUM' AS num, data->>'INVDAT' AS invdat, data->>'AMTNOT' AS amtnot, data->>'ATI' AS ati, data->>'BPR' AS bpr FROM erp_staging WHERE object_name = 'GESSIH' ORDER BY data->>'INVDAT' DESC NULLS LAST LIMIT 1;", "needs_clarification": false}

Q: "Quelles sont les factures du client Al Rostamani Communications"
{"sql": "SELECT i.data->>'NUM' AS num, i.data->>'INVDAT' AS invdat, i.data->>'AMTNOT' AS amtnot, i.data->>'ATI' AS ati FROM erp_staging i JOIN erp_staging c ON c.object_name = 'BPCUSTOMER' AND c.data->>'BPCNUM' = i.data->>'BPR' WHERE i.object_name = 'GESSIH' AND UPPER(c.data->>'BPCNAM') LIKE '%ROSTAMANI%';", "needs_clarification": false}

Q: "Factures de ES007 superieures a 10000 euros"
{"sql": "SELECT data->>'NUM' AS num, data->>'INVDAT' AS invdat, data->>'AMTNOT' AS amtnot, data->>'ATI' AS ati FROM erp_staging WHERE object_name = 'GESSIH' AND data->>'BPR' = 'ES007' AND (data->>'ATI')::numeric > 10000 LIMIT 20;", "needs_clarification": false}

Q: "Total factures par client"
{"sql": "SELECT data->>'BPR' AS client, COUNT(*) AS nb_factures, SUM((data->>'AMTNOT')::numeric) AS total_ht, SUM((data->>'ATI')::numeric) AS total_ttc FROM erp_staging WHERE object_name = 'GESSIH' GROUP BY data->>'BPR' ORDER BY total_ttc DESC LIMIT 50;", "needs_clarification": false}

Q: "CA par mois en 2021"
{"sql": "SELECT TO_CHAR((data->>'INVDAT')::date, 'YYYY-MM') AS mois, SUM((data->>'AMTNOT')::numeric) AS total_ht, SUM((data->>'ATI')::numeric) AS total_ttc FROM erp_staging WHERE object_name = 'GESSIH' AND (data->>'INVDAT')::date >= '2021-01-01' AND (data->>'INVDAT')::date <= '2021-12-31' GROUP BY TO_CHAR((data->>'INVDAT')::date, 'YYYY-MM') ORDER BY mois;", "needs_clarification": false}
"""

# ─── PROMPT AUTO-CORRECTION CIBLEE ───
AUTO_CORRECT_PROMPT = """The following SQL query failed on PostgreSQL.

COMMON ERRORS TO FIX:
1. SUM on text: Change SUM(data->>'ATI') to SUM((data->>'ATI')::numeric)
2. JSONB operator: Change data->'FIELD' to data->>'FIELD' (add >)
3. Date comparison: Change data->>'INVDAT' > '2021-01-01' to (data->>'INVDAT')::date > '2021-01-01'::date

Failed Query: {sql}
Error Message: {erreur}

Return ONLY JSON: {"sql": "CORRECTED_QUERY", "needs_clarification": false}
Fix the specific error, keep the original intent, use data->>'fieldname', start with SELECT."""


def generer_sql(intention: Dict[str, Any]) -> Tuple[str, bool]:
    intent = intention.get("intent", "unknown")
    if intent == "conversation":
        return "", False

    msg = intention["raw_message"]
    subject = intention["subject"]
    filters = intention["filters"]

    user_prompt = f'Q: "{msg}"\nIntent: {intent} | Subject: {subject} | Filters: {json.dumps(filters)}\nGenerate SQL:'

    try:
        logger.info(f"Generation SQL: {intent}/{subject}")
        response = appeler_ollama(prompt=user_prompt, system_prompt=SYSTEM_PROMPT_SQL, temperature=0.1)
        texte = extraire_texte_reponse(response)
        sql, needs_clarification = _extraire_sql_json(texte)

        if sql:
            sql = _nettoyer_sql(sql)
            logger.info(f"SQL: {sql[:80]}...")
            return sql, needs_clarification
        else:
            logger.warning("Ollama n'a pas retourne de SQL valide")
            return _fallback_manuel(intention), False
    except LLMError as e:
        logger.error(f"Erreur LLM SQL: {e}")
        return _fallback_manuel(intention), False
    except Exception as e:
        logger.error(f"Erreur generation SQL: {e}")
        return _fallback_manuel(intention), False


def _extraire_sql_json(texte: str) -> Tuple[Optional[str], bool]:
    texte_propre = texte.replace("```json", "").replace("```", "").strip()
    try:
        data = json.loads(texte_propre)
        return data.get("sql", "").strip(), data.get("needs_clarification", False)
    except json.JSONDecodeError:
        match = re.search(r'["\']sql["\']\s*:\s*["\'](.+?)["\']', texte_propre, re.IGNORECASE)
        if match:
            return match.group(1), False
        return None, False


def _nettoyer_sql(sql: str) -> str:
    sql = " ".join(sql.split())
    if not sql.endswith(";"):
        sql += ";"
    if not sql.upper().startswith("SELECT"):
        logger.warning(f"Non-SELECT: {sql[:50]}")
        return "SELECT 1 AS error;"
    return sql


def _fallback_manuel(intention: Dict[str, Any]) -> str:
    intent = intention["intent"]
    subject = intention["subject"]
    filters = intention["filters"]
    client_code = filters.get("client_code")
    invoice_num = filters.get("invoice_num")

    where_base = "WHERE object_name = 'BPCUSTOMER'" if subject == "client" else "WHERE object_name = 'GESSIH'" if subject == "invoice" else "WHERE 1=1"
    conditions = []
    if client_code:
        field = "BPCNUM" if subject == "client" else "BPR"
        conditions.append(f"data->>'{field}' = '{client_code}'")
    if invoice_num:
        conditions.append(f"UPPER(data->>'NUM') = '{invoice_num}'")

    where = where_base
    if conditions:
        where += " AND " + " AND ".join(conditions)

    if intent == "count":
        return f"SELECT COUNT(*) AS count FROM erp_staging {where};"
    elif intent == "sum":
        return f"SELECT SUM((data->>'AMTNOT')::numeric) AS total_ht, SUM((data->>'ATI')::numeric) AS total_ttc FROM erp_staging {where};"
    elif intent == "detail":
        if subject == "invoice":
            return f"SELECT data->>'NUM' AS num, data->>'INVDAT' AS invdat, data->>'AMTNOT' AS amtnot, data->>'ATI' AS ati, data->>'BPR' AS bpr, data->>'_raw' AS _raw FROM erp_staging {where};"
        return f"SELECT data->>'BPCNUM' AS bpcnum, data->>'BPCNAM' AS bpcnam, data->>'BPCCTY' AS bpccty FROM erp_staging {where};"
    elif intent == "list":
        if subject == "client":
            return f"SELECT data->>'BPCNUM' AS bpcnum, data->>'BPCNAM' AS bpcnam, data->>'BPCCTY' AS bpccty FROM erp_staging {where} LIMIT 50;"
        return f"SELECT data->>'NUM' AS num, data->>'INVDAT' AS invdat, data->>'AMTNOT' AS amtnot, data->>'ATI' AS ati, data->>'BPR' AS bpr FROM erp_staging {where} LIMIT 20;"
    return "SELECT COUNT(*) AS count FROM erp_staging;"


def auto_corriger_sql(sql: str, erreur_sql: str, intention: Dict[str, Any]) -> str:
    logger.info(f"Auto-correction. Erreur: {erreur_sql[:80]}")
    prompt = AUTO_CORRECT_PROMPT.format(sql=sql, erreur=erreur_sql)

    try:
        response = appeler_ollama(prompt=prompt, temperature=0.0)
        texte = extraire_texte_reponse(response)
        sql_corrige, _ = _extraire_sql_json(texte)
        if sql_corrige:
            sql_corrige = _nettoyer_sql(sql_corrige)
            resultat, erreur = executer_requete_sql(sql_corrige)
            if not erreur:
                logger.info("Auto-correction reussie")
                return sql_corrige
    except Exception as e:
        logger.error(f"Auto-correction echouee: {e}")

    return _fallback_manuel(intention)
