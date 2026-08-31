# backend/app/db_service.py
"""Service d'acces securise a PostgreSQL avec whitelist SQL."""

import os
import re
import psycopg2
from typing import List, Dict, Optional, Tuple
import logging

logger = logging.getLogger("erp_copilot.db")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "5432"),
    "database": os.getenv("DB_NAME", "erp_copilot"),
    "user": os.getenv("DB_USER", "Bothayna04"),
    "password": os.getenv("DB_PASSWORD", "ID.boutha")
}

SQL_BLACKLIST = [
    r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b",
    r"\bDROP\b", r"\bALTER\b", r"\bCREATE\b",
    r"\bTRUNCATE\b", r"\bGRANT\b", r"\bREVOKE\b",
    r"\bEXECUTE\b", r"\bCOPY\b", r"--", r";\s*\w+"
]


def _verifier_securite(query: str) -> Optional[str]:
    query_upper = query.upper()
    for pattern in SQL_BLACKLIST:
        if re.search(pattern, query_upper, re.IGNORECASE):
            return pattern
    return None


def executer_requete_sql(query: str, params: Optional[List] = None) -> Tuple[Optional[List[Dict]], Optional[str]]:
    motif_interdit = _verifier_securite(query)
    if motif_interdit:
        logger.warning(f"Requete bloquee. Motif: {motif_interdit}")
        return None, f"Requete refusee (motif: {motif_interdit})"

    query_clean = query.strip()
    if not query_clean.upper().startswith("SELECT"):
        return None, "Seules les requetes SELECT sont autorisees."

    conn = None
    cursor = None
    try:
        logger.info(f"Execution SQL: {query_clean[:80]}...")
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor()
        if params:
            cursor.execute(query_clean, params)
        else:
            cursor.execute(query_clean)

        if cursor.description is None:
            conn.commit()
            return [], None

        colonnes = [desc[0] for desc in cursor.description]
        lignes = cursor.fetchall()
        resultats = [dict(zip(colonnes, ligne)) for ligne in lignes]
        logger.info(f"SQL OK: {len(resultats)} ligne(s)")
        return resultats, None

    except psycopg2.Error as e:
        logger.error(f"Erreur PostgreSQL: {e}")
        return None, f"Erreur PostgreSQL: {str(e)}"
    except Exception as e:
        logger.error(f"Erreur DB: {e}")
        return None, f"Erreur: {str(e)}"
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.rollback() if conn.status == psycopg2.extensions.STATUS_BEGIN else None
            conn.close()
