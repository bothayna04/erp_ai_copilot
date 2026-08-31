"""
Stage 1: Understanding (NLU)
============================
Replaces router.py completely.
Uses Ollama LLM to parse natural language into structured UserIntent.

Input:  str (user message)
Output: UserIntent (Pydantic model)

Responsibilities:
    - Detect conversation intents (salutation, help, thanks, goodbye)
    - Extract intent, entity, filters, aggregation via LLM
    - Return structured UserIntent with confidence score
    - Never decides SQL vs SOAP

Constraints:
    - Must return ONLY structured JSON from LLM
    - Must preserve raw_llm_output for debugging
    - Must handle parsing errors gracefully
"""

import logging
import json
import re
from typing import Dict, Any, Optional

from app.domain.models import UserIntent, FilterCriteria
from app.domain.enums import (
    IntentType,
    EntityType,
    AggregationType,
    SortOrder,
    InvoiceType,
)

from app.llm_service import appeler_ollama, extraire_texte_reponse, LLMError

logger = logging.getLogger("erp_copilot.pipeline.understanding")


# ─── SYSTEM PROMPT FOR NLU ───
UNDERSTANDING_SYSTEM_PROMPT = """You are an ERP AI Copilot NLU engine for Sage X3.
Analyze the user's message and extract structured information.

Return ONLY a valid JSON object with this exact structure:
{
    "intent": "count|sum|list|detail|search|metadata|conversation|unknown",
    "entity": "client|invoice|supplier|product|stock|contract|documentation|unknown",
    "client_code": null,
    "invoice_number": null,
    "item_code": null,
    "site": null,
    "contract_number": null,
    "category": null,
    "date_from": null,
    "date_to": null,
    "amount_threshold": null,
    "amount_operator": null,
    "city": null,
    "status": null,
    "aggregation": null,
    "sort_by": null,
    "sort_order": "asc",
    "limit": null,
    "time_reference": null,
    "invoice_type": null,
    "confidence": 0.95,
    "needs_clarification": false,
    "clarification_message": null,
    "conversation_response": null,
    "is_conversation": false
}

Rules:
- intent "conversation" for: salutations, thanks, help, goodbye, small talk, empty messages
- client_code format: 2 uppercase letters + 2-4 digits (e.g., ZA008, ES007, BE001)
- entity "product" for: article, articles, produit, produits, reference article, ITMREF
- entity "stock" for: stock, stocks, quantite en stock, disponible, depot, magasin
- entity "contract" for: contrat, contrats, contrat de service, maintenance, abonnement
- item_code format: alphanumeric item reference (e.g., ALUMSHEET, BMS001)
- site format: 2 letters + 3 digits (e.g., MA011, FR011) - depot or facility code
- contract_number format: starts with CON (e.g., CONPT0310002)
- category: item category code (e.g., RAWMA, FERT)
- invoice_number format: ZAINV... or FAC-... or ATC-... or any alphanumeric reference
- amount_operator: ">", "<", ">=", "<=", "="
- confidence: 0.0 to 1.0
- If ambiguous or unclear, set needs_clarification=true and provide clarification_message in French
- For conversations, set is_conversation=true and provide conversation_response in French
- Return ONLY the JSON, no markdown, no explanations, no code blocks
- If the user asks about "fournisseur" or "achat", set invoice_type to "supplier"
- If the user asks about "client" or "vente", set invoice_type to "client"
- CRITICAL: Set entity to "documentation" when the user asks about ANY of the following, even implicitly:
    * How a Sage X3 module, screen, or function works
    * Business rules, accounting rules, stock rules, or workflow logic
    * Configuration, parameterization, setup, or customization of Sage X3
    * Procedures, user guides, step-by-step instructions, or best practices
    * Types of documents (purchase, sales, stock, accounting, invoicing)
    * Functional behavior of a feature (e.g., "how does the lettrage work", "what is the difference between WSSIH and WSPIH")
    * Business concepts, definitions, or explanations (e.g., "what is a periode comptable", "explain ecriture comptable")
    * Screen fields, menus, transactions, or navigation paths
    * Any question starting with "how to", "what is", "explain", "difference between", "why does", "how does"
    * If the question is about Sage X3 behavior, logic, or setup but does NOT ask for a specific data record (client, invoice, stock quantity), it is documentation.
- Examples of business data questions:
    * "Combien d'articles avons-nous ?" -> intent=count, entity=product
    * "Affiche les articles" -> intent=list, entity=product
    * "Donne-moi l'article ALUMSHEET" -> intent=detail, entity=product, item_code=ALUMSHEET
    * "Quels sont les articles en stock ?" -> intent=list, entity=stock
    * "Stock du site MA011" -> intent=search, entity=stock, site=MA011
    * "Affiche les contrats de service" -> intent=list, entity=contract
    * "Les contrats du client PT006" -> intent=search, entity=contract, client_code=PT006
    * "Montre le contrat CONPT0310002" -> intent=detail, entity=contract, contract_number=CONPT0310002
- Examples of documentation questions:
    * "Comment parametrer un type de document d'achat ?"
    * "A quoi sert le champ BPCINV ?"
    * "Quelle est la difference entre WSSIH et WSPIH ?"
    * "Comment fonctionne le lettrage automatique ?"
    * "Explain the accounting period closing workflow"
    * "Guide me through the supplier invoice validation process"
    * "Why does the stock movement create an ecriture comptable ?"
"""

# ─── CONVERSATION RESPONSES (reused from router.py) ───
CONVERSATION_RESPONSES = {
    "salutation": (
        "Bonjour ! Je suis l'ERP AI Copilot de S2M, connecte a votre Sage X3 (Dossier SEED). "
        "Je peux consulter vos clients, factures en temps reel, montants et bien plus. "
        "Posez-moi vos questions !"
    ),
    "remerciement": "Avec plaisir ! N'hesitez pas si vous avez d'autres questions sur Sage X3.",
    "aide": (
        "Voici ce que je peux faire pour vous :\n\n"
        "• **Clients** : 'Liste des clients', 'Qui est ES007 ?', 'Combien de clients ?'\n"
        "• **Factures temps reel (SOAP)** : 'Montre la facture ZAINV1404ZA011000008', "
        "'Factures du client ZA008', 'Liste des factures'\n"
        "• **Analyses SQL** : 'CA total', 'Combien a-t-on facture a BE001 ?'\n"
        "• **Filtres** : 'Factures de ES007', 'Clients de Madrid'\n\n"
        "Posez votre question en francais !"
    ),
    "au_revoir": "Au revoir ! A bientot pour de nouvelles requetes Sage X3.",
    "inconnu": "Je n'ai pas bien compris. Tapez 'aide' pour voir les exemples."
}


class UnderstandingService:
    """
    Service for natural language understanding.
    
    Replaces the regex-based router.py with LLM-powered semantic analysis.
    """
    
    def __init__(self):
        self.logger = logging.getLogger("erp_copilot.pipeline.understanding")
    
    def analyze(self, message: str) -> UserIntent:
        """
        Analyze a user message and return structured intent.
        
        Args:
            message: Raw user message in natural language
            
        Returns:
            UserIntent: Structured representation of the user's request
        """
        self.logger.info(f"=== UNDERSTANDING: '{message}' ===")
        
        # Step 1: Clean the message
        cleaned = self._clean_message(message)
        self.logger.debug(f"Cleaned message: '{cleaned}'")
        
        # Step 2: Fast path - detect conversation intents without LLM
        conversation_intent = self._detect_conversation(cleaned)
        if conversation_intent:
            self.logger.info(f"Conversation detected: {conversation_intent.intent.value}")
            return conversation_intent
        
        # Step 3: Call LLM for semantic analysis
        try:
            llm_data = self._call_llm(cleaned)
            self.logger.debug(f"LLM raw output: {llm_data}")
        except LLMError as e:
            self.logger.error(f"LLM error: {e}")
            return self._build_fallback_intent(cleaned, f"Erreur LLM: {e}")
        except Exception as e:
            self.logger.error(f"Unexpected error calling LLM: {e}")
            return self._build_fallback_intent(cleaned, f"Erreur inattendue: {e}")
        
        # Step 4: Parse LLM output into UserIntent
        try:
            intent = self._parse_llm_output(llm_data, message)
            self.logger.info(
                f"Intent: {intent.intent.value}, Entity: {intent.entity.value}, "
                f"Confidence: {intent.confidence}"
            )
            return intent
        except Exception as e:
            self.logger.error(f"Error parsing LLM output: {e}")
            return self._build_fallback_intent(cleaned, f"Erreur de parsing: {e}")
    
    def _clean_message(self, message: str) -> str:
        """Clean message from parasitic characters."""
        # Remove non-alphanumeric except spaces, accented chars, and hyphens
        cleaned = re.sub(r'[^\w\sÀ-ÿ-]', ' ', message)
        # Collapse multiple spaces
        cleaned = ' '.join(cleaned.split())
        return cleaned.strip()
    
    # Signaux indiquant une VRAIE demande metier : si l'un d'eux est present,
    # le fast-path conversationnel est desactive et le LLM analyse le message.
    _BUSINESS_KEYWORDS = {
        "facture", "factures", "client", "clients", "fournisseur", "fournisseurs",
        "article", "articles", "stock", "stocks", "contrat", "contrats",
        "commande", "commandes", "montant", "montants", "total", "combien",
        "affiche", "affichez", "montre", "montrez", "liste", "lister",
        "donne", "donnez", "cherche", "recherche", "signifie", "explique",
        "table", "champ", "code", "sage", "x3",
    }

    def _has_business_signal(self, message: str) -> bool:
        """True si le message contient un signal metier (mot-cle, chiffre, code Sage)."""
        msg_lower = message.lower()
        if any(kw in msg_lower for kw in self._BUSINESS_KEYWORDS):
            return True
        # Code Sage type ES007 / ZA008 / ZAINV1404ZA011000008
        if re.search(r'\b[A-Z]{2,}[0-9]{3,}\b', message.upper()):
            return True
        # Presence d'un nombre : "les 10 dernieres factures"
        if re.search(r'\d', message):
            return True
        return False

    def _detect_conversation(self, message: str) -> Optional[UserIntent]:
        """Fast path: detect conversation intents without LLM.

        Correction : le fast-path est desormais ignore des qu'un signal metier
        est present. "Montre les factures de ES007 merci" ou "Bonjour, combien
        de clients ?" partent maintenant vers le LLM au lieu d'etre classes
        comme de la conversation.
        """
        msg_lower = message.lower()
        words = set(msg_lower.split())

        if self._has_business_signal(message):
            return None
        
        # Salutations
        salutations = {"bonjour", "salut", "bonsoir", "coucou", "hello", "hi", "hey"}
        if words & salutations or msg_lower in salutations:
            return UserIntent(
                intent=IntentType.CONVERSATION,
                entity=EntityType.UNKNOWN,
                original_message=message,
                cleaned_message=message,
                conversation_response=CONVERSATION_RESPONSES["salutation"],
                confidence=1.0
            )
        
        # Remerciements
        remerciements = {"merci", "thanks", "thank", "super", "genial", "excellent", "parfait", "cool"}
        if words & remerciements:
            return UserIntent(
                intent=IntentType.CONVERSATION,
                entity=EntityType.UNKNOWN,
                original_message=message,
                cleaned_message=message,
                conversation_response=CONVERSATION_RESPONSES["remerciement"],
                confidence=1.0
            )
        
        # Aide
        aide = {"aide", "help", "exemple", "exemples", "que peux-tu", "que peut", "que fais-tu"}
        if any(m in msg_lower for m in aide) or message.strip() == "?":
            return UserIntent(
                intent=IntentType.CONVERSATION,
                entity=EntityType.UNKNOWN,
                original_message=message,
                cleaned_message=message,
                conversation_response=CONVERSATION_RESPONSES["aide"],
                confidence=1.0
            )
        
        # Au revoir
        aurevoir = {"au revoir", "bye", "ciao", "a plus", "a bientot", "quitte", "exit"}
        if any(m in msg_lower for m in aurevoir):
            return UserIntent(
                intent=IntentType.CONVERSATION,
                entity=EntityType.UNKNOWN,
                original_message=message,
                cleaned_message=message,
                conversation_response=CONVERSATION_RESPONSES["au_revoir"],
                confidence=1.0
            )
        
        # Too short
        if len(message.strip()) < 3:
            return UserIntent(
                intent=IntentType.CONVERSATION,
                entity=EntityType.UNKNOWN,
                original_message=message,
                cleaned_message=message,
                conversation_response=CONVERSATION_RESPONSES["aide"],
                confidence=1.0
            )
        
        return None
    
    def _call_llm(self, message: str) -> Dict[str, Any]:
        """Call Ollama LLM for semantic analysis."""
        prompt = f'Analyze this message: "{message}"\n\nReturn ONLY JSON:'
        
        response = appeler_ollama(
            prompt=prompt,
            system_prompt=UNDERSTANDING_SYSTEM_PROMPT,
            temperature=0.1,
            num_predict=768,
            json_mode=True
        )
        
        text = extraire_texte_reponse(response)
        
        # Clean markdown code blocks if present
        text = text.replace("```json", "").replace("```", "").strip()
        
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Try to extract JSON from text
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
            else:
                raise LLMError(f"Invalid JSON from LLM: {text[:200]}")
        
        return data
    
    def _parse_llm_output(self, llm_data: Dict[str, Any], original_message: str) -> UserIntent:
        """Parse LLM JSON output into UserIntent model."""
        # Store raw output for debugging
        raw_output = llm_data.copy()
        
        # Check if conversation
        if llm_data.get("is_conversation", False) or llm_data.get("intent") == "conversation":
            return UserIntent(
                intent=IntentType.CONVERSATION,
                entity=EntityType.UNKNOWN,
                original_message=original_message,
                cleaned_message=self._clean_message(original_message),
                conversation_response=llm_data.get("conversation_response") or CONVERSATION_RESPONSES["inconnu"],
                confidence=float(llm_data.get("confidence", 1.0)),
                raw_llm_output=raw_output
            )
        
        # Check if needs clarification
        if llm_data.get("needs_clarification", False):
            return UserIntent(
                intent=IntentType.UNKNOWN,
                entity=EntityType.UNKNOWN,
                original_message=original_message,
                cleaned_message=self._clean_message(original_message),
                needs_clarification=True,
                clarification_message=llm_data.get("clarification_message", "Pourriez-vous preciser votre demande ?"),
                confidence=float(llm_data.get("confidence", 0.5)),
                raw_llm_output=raw_output
            )
        
        # Build FilterCriteria
        filters = self._build_filter_criteria(llm_data)
        
        # Parse enums safely
        intent_str = llm_data.get("intent", "unknown")
        entity_str = llm_data.get("entity", "unknown")
        aggregation_str = llm_data.get("aggregation")
        invoice_type_str = llm_data.get("invoice_type")
        sort_order_str = llm_data.get("sort_order", "asc")
        
        # Map intent
        try:
            intent_type = IntentType(intent_str.lower())
        except ValueError:
            intent_type = IntentType.UNKNOWN
        
        # Map entity
        try:
            entity_type = EntityType(entity_str.lower())
        except ValueError:
            entity_type = EntityType.UNKNOWN
        
        # Map aggregation
        aggregation = None
        if aggregation_str:
            try:
                aggregation = AggregationType(aggregation_str.lower())
            except ValueError:
                pass
        
        # Map invoice type
        invoice_type = None
        if invoice_type_str:
            try:
                invoice_type = InvoiceType(invoice_type_str.lower())
            except ValueError:
                pass
        
        # Map sort order
        try:
            sort_order = SortOrder(sort_order_str.lower())
        except ValueError:
            sort_order = SortOrder.ASC
        
        # Parse limit
        limit = llm_data.get("limit")
        if limit is not None:
            try:
                limit = int(limit)
            except (ValueError, TypeError):
                limit = None
        
        # Filet de securite : recupere un code oublie par le LLM
        filters = self._rescue_identity(filters, entity_type, original_message)

        return UserIntent(
            intent=intent_type,
            entity=entity_type,
            original_message=original_message,
            cleaned_message=self._clean_message(original_message),
            filters=filters,
            aggregation=aggregation,
            sort_by=llm_data.get("sort_by"),
            sort_order=sort_order,
            limit=limit,
            time_reference=llm_data.get("time_reference"),
            invoice_type=invoice_type,
            confidence=float(llm_data.get("confidence", 0.8)),
            raw_llm_output=raw_output
        )
    
    def _build_filter_criteria(self, llm_data: Dict[str, Any]) -> FilterCriteria:
        """Build FilterCriteria from LLM extracted fields."""
        return FilterCriteria(
            client_code=llm_data.get("client_code"),
            invoice_number=llm_data.get("invoice_number"),
            item_code=llm_data.get("item_code"),
            site=llm_data.get("site"),
            contract_number=llm_data.get("contract_number"),
            category=llm_data.get("category"),
            date_from=llm_data.get("date_from"),
            date_to=llm_data.get("date_to"),
            amount_threshold=llm_data.get("amount_threshold"),
            amount_operator=llm_data.get("amount_operator"),
            city=llm_data.get("city"),
            status=llm_data.get("status"),
            raw_filters={k: v for k, v in llm_data.items() 
                        if k not in {"intent", "entity", "confidence", "needs_clarification",
                                   "clarification_message", "conversation_response",
                                   "is_conversation", "aggregation", "sort_by", "sort_order",
                                   "limit", "time_reference", "invoice_type",
                                   "client_code", "invoice_number", "date_from", "date_to",
                                   "amount_threshold", "amount_operator", "city", "status",
                                   "item_code", "site", "contract_number", "category"}}
        )
    
    # Mots en majuscules qui ne sont JAMAIS un code Sage
    _NOT_A_CODE = {
        "SAGE", "X3", "ERP", "SQL", "XML", "API", "TVA", "HT", "TTC",
        "OK", "ID", "PDF", "CA", "PME", "SA", "SARL",
    }

    # Mots francais courants : proteges meme ecrits tout en majuscules
    _FRENCH_WORDS = {
        "afficher", "affiche", "affichez", "montrer", "montre", "montrez",
        "donner", "donne", "donnez", "lister", "liste", "listez",
        "chercher", "cherche", "trouver", "trouve", "combien", "quels",
        "quelles", "quel", "quelle", "tous", "toutes", "tout", "les", "des",
        "est", "sont", "avec", "pour", "dans", "stock", "stocks",
        "article", "articles", "contrat", "contrats", "facture", "factures",
        "client", "clients", "fournisseur", "fournisseurs", "service",
        "services", "nous", "avons", "moi", "bonjour", "merci",
    }

    def _rescue_identity(
        self,
        filters: FilterCriteria,
        entity: EntityType,
        message: str,
    ) -> FilterCriteria:
        """
        Filet de securite deterministe.

        Le LLM oublie regulierement de remplir item_code / contract_number
        alors que le code est ecrit noir sur blanc dans la question
        ("Donne-moi l'article ALUMSHEET"). Sans cette valeur, le Query Builder
        retombe sur list_objects et renvoie 200 lignes au lieu d'une fiche.

        On extrait donc le premier jeton ressemblant a un code Sage.
        """
        target = {
            EntityType.PRODUCT: "item_code",
            EntityType.CONTRACT: "contract_number",
            EntityType.INVOICE: "invoice_number",
            EntityType.STOCK: "item_code",
        }.get(entity)

        if not target or getattr(filters, target, None):
            return filters

        # IMPORTANT : on cherche dans le message ORIGINAL, sans le passer en
        # majuscules. "Afficher les articles" ne doit PAS produire le code
        # "AFFICHER" : un code Sage est ecrit en majuscules par l'utilisateur.
        candidates = re.findall(r"\b[A-Z][A-Z0-9_.-]{2,}\b", message)
        for candidate in candidates:
            if candidate in self._NOT_A_CODE:
                continue
            # Ignore les mots francais ecrits en majuscules par l'utilisateur
            if candidate.lower() in self._BUSINESS_KEYWORDS:
                continue
            if candidate.lower() in self._FRENCH_WORDS:
                continue
            # Un vrai code contient un chiffre (ASS001) ou est un mot long
            # tout en majuscules (ALUMSHEET). "LES", "PAR" sont ecartes.
            has_digit = any(character.isdigit() for character in candidate)
            if not has_digit and len(candidate) < 5:
                continue
            data = filters.model_dump()
            data[target] = candidate
            self.logger.info(
                "Filet de securite : %s = %s (absent de la reponse LLM)",
                target,
                candidate,
            )
            return FilterCriteria(**data)

        return filters

    def _build_fallback_intent(self, message: str, error_msg: str) -> UserIntent:
        """Build a fallback intent when LLM fails."""
        self.logger.warning(f"Fallback intent due to: {error_msg}")
        
        # Try to extract basic info with simple regex
        client_match = re.search(r'\b([A-Z]{2}\d{2,4})\b', message.upper())
        invoice_match = re.search(r'\b(ZAINV[A-Z0-9]+|FAC-[A-Z0-9-]+|ATC-[A-Z0-9-]+)\b', message.upper())
        
        filters = FilterCriteria()
        if client_match:
            filters.client_code = client_match.group(1)
        if invoice_match:
            filters.invoice_number = invoice_match.group(1)
        
        return UserIntent(
            intent=IntentType.UNKNOWN,
            entity=EntityType.UNKNOWN,
            original_message=message,
            cleaned_message=message,
            filters=filters,
            needs_clarification=True,
            clarification_message=(
                "Je n'ai pas bien compris votre demande. "
                "Pouvez-vous reformuler ? Tapez 'aide' pour voir les exemples."
            ),
            confidence=0.3,
            raw_llm_output={"error": error_msg}
        )