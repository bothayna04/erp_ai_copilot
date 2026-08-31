"""
RAG Generator. Génère une réponse en s'appuyant UNIQUEMENT sur le contexte récupéré.
Exploite le RAGQuery enrichi et contrôle la taille du contexte avant envoi au LLM.

Cas particulier "code Sage X3" : si le retriever a trouvé une correspondance
EXACTE (métadonnée "code"), la réponse est construite directement à partir de
la métadonnée, sans appel au LLM. Ceci élimine à la fois le risque
d'hallucination et le principal poste de latence (~1-2 min) pour ce type de
question.
"""

import logging
import os
from typing import Dict, Any, List, Optional

from app.llm_service import appeler_ollama, extraire_texte_reponse
from app.domain.models import RAGQuery
from .config import RAG_SYSTEM_PROMPT, RAG_MAX_CONTEXT_CHARS
from .retriever import DocumentRetriever, SageDocumentRetriever
from .models import SearchResult

logger = logging.getLogger("erp_copilot.rag.generator")


class RAGGenerator:
    def __init__(self, retriever: Optional[DocumentRetriever] = None):
        self.retriever = retriever or SageDocumentRetriever()

    def generate(self, query: RAGQuery) -> Dict[str, Any]:
        question = query.question or query.original_message or ""
        if not question:
            return {
                "answer": "Aucune question fournie.",
                "sources": [],
                "context": "",
            }

        results = self.retriever.retrieve(question)

        if not results:
            return {
                "answer": (
                    "Je n'ai trouvé aucune information pertinente dans la "
                    "documentation Sage X3 pour répondre à cette question."
                ),
                "sources": [],
                "context": "",
            }

        exact_matches = [r for r in results if r.exact_match]
        if exact_matches:
            logger.info(
                "Correspondance exacte de code détectée : réponse générée "
                "sans appel au LLM."
            )
            return self._build_exact_answer(exact_matches)

        context_parts: List[str] = []
        sources: List[Dict[str, Any]] = []
        for i, result in enumerate(results, 1):
            meta = result.metadata
            header = f"[Document {i}"
            if meta.get("title"):
                header += f" - {meta['title']}"
            header += "]"
            context_parts.append(f"{header}\n{result.text}")

            src: Dict[str, Any] = {
                "filename": meta.get("filename", "Inconnu"),
                "source": meta.get("source", "Inconnu"),
            }
            if meta.get("title"):
                src["title"] = meta["title"]
            if meta.get("section"):
                src["section"] = meta["section"]
            if meta.get("chapter"):
                src["chapter"] = meta["chapter"]
            if meta.get("page"):
                src["page"] = meta["page"]
            if meta.get("doc_type"):
                src["doc_type"] = meta["doc_type"]
            if meta.get("version"):
                src["version"] = meta["version"]
            sources.append(src)

        context = "\n\n---\n\n".join(context_parts)
        if len(context) > RAG_MAX_CONTEXT_CHARS:
            logger.warning(
                f"Contexte tronqué : {len(context)} chars > {RAG_MAX_CONTEXT_CHARS}"
            )
            context = context[:RAG_MAX_CONTEXT_CHARS]

        prompt = (
                "Tu es un assistant documentaire spécialisé Sage X3.\n\n"

    "RÈGLES OBLIGATOIRES :\n"
    "1. Utilise uniquement les informations explicitement "
    "présentes dans le contexte.\n"
    "2. N'utilise aucune connaissance externe.\n"
    "3. N'invente jamais la signification d'un code Sage X3 "
    "qui ne serait pas explicitement présent dans le contexte.\n"
    "4. Ne fais aucune déduction métier non prouvée.\n"
    "5. Si un code apparaît uniquement dans un dictionnaire "
    "ou une liste, indique seulement la signification "
    "explicitement associée à ce code.\n"
    "6. Si le contexte ne permet pas de répondre avec "
    "certitude, dis clairement que la documentation "
    "récupérée est insuffisante.\n"
    "7. Ne présente jamais une hypothèse comme un fait.\n"
    "8. Cite le document utilisé à la fin de la réponse.\n\n"

    f"CONTEXTE DOCUMENTAIRE :\n"
    f"{context}\n\n"

    f"QUESTION :\n"
    f"{question}\n\n"

    "RÉPONSE :"
        )

        try:
            response = appeler_ollama(
                prompt=prompt,
                system_prompt=RAG_SYSTEM_PROMPT,
                temperature=0.2,
            )
            answer = extraire_texte_reponse(response)
            return {
                "answer": answer,
                "sources": sources,
                "context": context,
            }
        except Exception as e:
            logger.error(f"Erreur génération RAG : {e}")
            return {
                "answer": f"Erreur lors de la génération de la réponse : {e}",
                "sources": sources,
                "context": context,
            }

    def _build_exact_answer(self, results: List[SearchResult]) -> Dict[str, Any]:
        """
        Construit la réponse directement depuis les métadonnées "code" /
        "description", sans passer par le LLM. Format imposé :

            XXXXX signifie :

            Description...

            Source :
            nom_du_document
        """
        lines: List[str] = []
        sources: List[Dict[str, Any]] = []

        for result in results:
            meta = result.metadata
            code = meta.get("code") or "?"
            description = (
                meta.get("description")
                or "Information non trouvée dans la documentation."
            )
            lines.append(f"{code} signifie :\n\n{description}")

            src: Dict[str, Any] = {
                "filename": meta.get("filename", "Inconnu"),
                "source": meta.get("source", "Inconnu"),
                "match_type": "exact",
                "confidence": "100%",
            }
            if meta.get("title"):
                src["title"] = meta["title"]
            if meta.get("version"):
                src["version"] = meta["version"]
            sources.append(src)

        answer = "\n\n---\n\n".join(lines)

        filenames = sorted({s["filename"] for s in sources if s.get("filename")})
        if filenames:
            answer += "\n\nSource :\n" + ", ".join(filenames)

        return {
            "answer": answer,
            "sources": sources,
            "context": "\n\n---\n\n".join(r.text for r in results),
        }