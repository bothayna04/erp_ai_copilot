# backend/app/llm_service.py
"""Service de communication avec Ollama (LLM local). Timeout 180s pour CPU."""

import os
import requests
import json
import logging
import time
from typing import Optional, Dict, Any, List

logger = logging.getLogger("erp_copilot.llm")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3:8b")
TIMEOUT_SECONDS = int(os.getenv("OLLAMA_TIMEOUT", "180"))
# 180 tokens tronquaient le JSON d'Understanding -> parsing KO -> fallback intent
NUM_PREDICT_DEFAULT = int(os.getenv("OLLAMA_NUM_PREDICT", "512"))
# Garde le modele charge en RAM entre deux requetes (evite les rechargements lents)
KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "10m")


class LLMError(Exception):
    pass


def appeler_ollama(prompt: str, system_prompt: Optional[str] = None,
                   temperature: float = 0.1,
                   num_predict: Optional[int] = None,
                   json_mode: bool = False) -> Dict[str, Any]:
    """
    Appel unique a Ollama.

    num_predict : nombre max de tokens generes. Par defaut NUM_PREDICT_DEFAULT
                  (512) au lieu de 180 : 180 tronquait le JSON de l'etape
                  Understanding, ce qui faisait echouer json.loads().
    json_mode   : demande a Ollama de contraindre la sortie en JSON valide.
    """
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "keep_alive": KEEP_ALIVE,
        "options": {
            "temperature": temperature,
            "num_predict": int(num_predict or NUM_PREDICT_DEFAULT)
        }
    }
    if json_mode:
        payload["format"] = "json"
    if system_prompt:
        payload["system"] = system_prompt

    try:
        logger.info(f"Appel Ollama ({MODEL_NAME}, timeout={TIMEOUT_SECONDS}s)")
        response = requests.post(OLLAMA_URL, json=payload, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
        logger.info("Reponse Ollama recue")
        return data
    except requests.exceptions.Timeout:
        logger.error(f"Timeout Ollama apres {TIMEOUT_SECONDS}s")
        raise LLMError(f"Timeout Ollama ({TIMEOUT_SECONDS}s). Verifiez: ollama run {MODEL_NAME}")
    except requests.exceptions.ConnectionError as e:
        logger.error(f"Connexion Ollama impossible: {e}")
        raise LLMError(f"Ollama non accessible sur {OLLAMA_URL}. Verifiez qu'il est demarre.")
    except requests.exceptions.HTTPError as e:
        logger.error(f"Erreur HTTP Ollama: {e}")
        raise LLMError(f"Erreur HTTP Ollama: {e}")
    except json.JSONDecodeError as e:
        logger.error(f"JSON invalide: {e}")
        raise LLMError("Reponse Ollama invalide.")
    except Exception as e:
        logger.error(f"Erreur Ollama: {e}")
        raise LLMError(f"Erreur Ollama: {e}")


def extraire_texte_reponse(response_data: Dict[str, Any]) -> str:
    return response_data.get("response", "").strip()


def _ollama_post_with_retry(url: str, payload: dict, timeout: int, max_retries: int = 3):
    """Appel HTTP vers Ollama avec retry exponentiel sur erreurs transitoires."""
    for attempt in range(max_retries):
        try:
            response = requests.post(url, json=payload, timeout=timeout)
            response.raise_for_status()
            return response
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            if attempt == max_retries - 1:
                raise
            delay = 1.0 * (2 ** attempt)
            logger.warning(f"Retry Ollama {attempt + 1}/{max_retries} dans {delay}s : {e}")
            time.sleep(delay)


def generer_embedding(text: str, model: Optional[str] = None) -> List[float]:
    """
    Génère un embedding via Ollama (/api/embeddings).
    Réutilise la configuration du service LLM existant.
    """
    target_model = model or os.getenv("RAG_EMBEDDING_MODEL", "nomic-embed-text")
    payload = {
        "model": target_model,
        "prompt": text,
    }
    base_url = OLLAMA_URL.replace("/api/generate", "")

    try:
        logger.info(f"Appel Ollama embedding ({target_model})")
        response = _ollama_post_with_retry(
            f"{base_url}/api/embeddings", payload, 120
        )
        data = response.json()
        embedding = data.get("embedding", [])
        if not embedding:
            logger.warning(f"Embedding vide pour : {text[:50]}...")
        logger.info(f"Embedding généré ({len(embedding)} dimensions)")
        return embedding
    except requests.exceptions.Timeout:
        logger.error("Timeout Ollama embedding")
        raise LLMError("Timeout Ollama embedding (120s)")
    except requests.exceptions.ConnectionError as e:
        logger.error(f"Connexion Ollama impossible : {e}")
        raise LLMError(f"Ollama non accessible pour embeddings : {e}")
    except Exception as e:
        logger.error(f"Erreur embedding Ollama : {e}")
        raise LLMError(f"Échec génération embedding : {e}")