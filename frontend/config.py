"""
config.py — Configuration centrale du frontend ERP AI Copilot.

Aucune logique métier ici : constantes d'affichage, URLs du backend
et jetons de design (palette bleu-violet).
"""

import os
from pathlib import Path

# ─────────────────────────────────────────────────────────────
#  Chemins
# ─────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"

LOGO_PATH = ASSETS_DIR / "logo.png"
LOGO_MARK_PATH = ASSETS_DIR / "logo_mark.png"
FAVICON_PATH = ASSETS_DIR / "favicon.png"

# ─────────────────────────────────────────────────────────────
#  Backend (contrat inchangé)
# ─────────────────────────────────────────────────────────────
BACKEND_HOST = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")

CHAT_ENDPOINT = f"{BACKEND_HOST}/api/chat"
HEALTH_ENDPOINT = f"{BACKEND_HOST}/health"
SYNC_STATUS_ENDPOINT = f"{BACKEND_HOST}/sync/status"
DASHBOARD_ENDPOINT = f"{BACKEND_HOST}/api/dashboard"

# Le dashboard interroge Sage X3 : plusieurs listes SOAP a la suite.
# Il est mis en cache cote backend, mais le premier calcul peut durer.
DASHBOARD_TIMEOUT = 120

REQUEST_TIMEOUT = 180  # secondes — un LLM local peut être lent

# ─────────────────────────────────────────────────────────────
#  Identité produit
# ─────────────────────────────────────────────────────────────
APP_NAME = "ERP AI Copilot"
APP_SUBTITLE = "Assistant Intelligent Sage X3"
APP_VERSION = "v1.0"
COMPANY = "S2M"

# ─────────────────────────────────────────────────────────────
#  Palette bleu-violet
# ─────────────────────────────────────────────────────────────
COLORS = {
    "indigo_900": "#1E2A78",   # plus profond et moins violacé -> ancre le dégradé côté bleu nuit
    "blue":       "#2F5AF5",   # bleu plus saturé et vif, meilleure accroche visuelle que #2563EB
    "violet":     "#8B3DF0",   # violet plus lumineux, transition plus fluide avec le bleu
    "violet_900": "#3E1670",   # violet profond, plus riche pour les fonds sombres (sidebar, hero mark)
    "bg":         "#F6F7FD",   # légèrement plus froid, meilleur contraste avec les bulles blanches
    "surface":    "#FFFFFF",   # inchangé — référence neutre
    "border":     "#E1E4F3",   # légèrement plus visible que E4E7F2 sans être dur
    "text":       "#0D1230",   # texte plus profond, meilleur contraste AA sur fond clair
    "muted":      "#5B6389",   # légèrement plus bleuté pour rester dans la famille chromatique
}
# ─────────────────────────────────────────────────────────────
#  Informations système (sidebar)
# ─────────────────────────────────────────────────────────────
SYSTEM_INFO = [
    ("Modèle de langage", "llama3:8b"),
    ("Embeddings", "nomic-embed-text"),
    ("Base vectorielle", "ChromaDB"),
    ("ERP connecté", "Sage X3 v12"),
    ("Version", APP_VERSION),
]

# ─────────────────────────────────────────────────────────────
#  Statistiques système (sidebar)
#
#  CORRECTION IMPORTANTE : cette section affichait auparavant des valeurs
#  écrites en dur (128 documents, 3420 chunks, 4 web services) présentées
#  comme des mesures. C'était la même faute que le « Montant TTC 0,00 »
#  du backend : une donnée inventée dans l'interface.
#
#  Les compteurs viennent désormais de GET /api/dashboard, qui les
#  recalcule sur le dossier SEED. Quand une valeur n'est pas disponible,
#  la carte affiche « — » (voir components/cards.py::stats_grid).
# ─────────────────────────────────────────────────────────────
STATS_CARDS = [
    ("clients", "👥", "Clients"),
    ("invoices", "🧾", "Factures"),
    ("products", "📦", "Articles"),
    ("avg_latency", "⏱", "Temps moyen"),
]

# ─────────────────────────────────────────────────────────────
#  Navigation principale
# ─────────────────────────────────────────────────────────────
PAGE_CHAT = "chat"
PAGE_DASHBOARD = "dashboard"

NAV_ITEMS = [
    (PAGE_CHAT, "💬", "Copilote"),
    (PAGE_DASHBOARD, "📊", "Tableau de bord"),
]

# ─────────────────────────────────────────────────────────────
#  Icônes du tableau de bord (clés renvoyées par /api/dashboard)
# ─────────────────────────────────────────────────────────────
DASHBOARD_ICONS = {
    "users": "👥",
    "invoice": "🧾",
    "box": "📦",
    "contract": "📄",
    "truck": "🚚",
    "cart": "🛒",
    "money": "💰",
}

# ─────────────────────────────────────────────────────────────
#  Actions rapides (sidebar, format compact)
# ─────────────────────────────────────────────────────────────
#  Chaque action ci-dessous est une question dont la réponse réelle a été
#  vérifiée sur le dossier SEED (test_reel_planner.py, 19/20).
QUICK_ACTIONS = [
    ("Donne les factures de ES007", "Donne les factures de ES007"),
    ("Combien de factures a ES007 ?", "Combien de factures a ES007 ?"),
    ("Donne les contrats de PT006", "Donne les contrats de PT006"),
    ("Qui est le fournisseur GB015 ?", "Qui est le fournisseur GB015 ?"),
    ("Donne les commandes du client PT005", "Donne les commandes du client PT005"),
    ("Montre l'article ASS001", "Montre l'article ASS001"),
]

# ─────────────────────────────────────────────────────────────
#  Cartes de suggestions (écran d'accueil)
#  (icône, titre, sous-ligne, question envoyée)
# ─────────────────────────────────────────────────────────────
SUGGESTION_CARDS = [
    ("🧾", "Consulter une facture", "Lecture SOAP, lignes et montants",
     "Montre la facture SIN1901AE01100002"),
    ("👥", "Identifier un client", "Référentiel tiers, source SQL",
     "Qui est le client ES007 ?"),
    ("🔗", "Croiser deux domaines", "Factures puis articles achetés",
     "Quels articles ES007 a-t-il achetés ?"),
    ("🚚", "Interroger les fournisseurs", "Publication WSF, objet BPS",
     "Donne les fournisseurs en Grande-Bretagne"),
    ("📄", "Filtrer par échéance", "Contrats et dates de fin",
     "Donne les contrats de FR001 qui expirent en 2026"),
]

# ─────────────────────────────────────────────────────────────
#  Étapes du pipeline (affichage pendant le traitement)
# ─────────────────────────────────────────────────────────────
PIPELINE_STEPS = [
    ("Compréhension", "Analyse de l'intention et des entités"),
    ("Décision", "Choix de la source de vérité"),
    ("Recherche", "Interrogation SQL / RAG / SOAP"),
    ("Génération", "Rédaction de la réponse"),
]

# ─────────────────────────────────────────────────────────────
#  Badges de source
# ─────────────────────────────────────────────────────────────
SOURCE_BADGES = {
    "sql": {"label": "SQL", "class": "badge-sql", "icon": "database"},
    "rag": {"label": "RAG", "class": "badge-rag", "icon": "document"},
    "soap": {"label": "SOAP", "class": "badge-soap", "icon": "plug"},
    "pipeline": {"label": "Pipeline", "class": "badge-pipeline", "icon": "flow"},
}
DEFAULT_BADGE = {"label": "Copilot", "class": "badge-default", "icon": "flow"}

# ─────────────────────────────────────────────────────────────
#  Pied de page
# ─────────────────────────────────────────────────────────────
POWERED_BY = ["FastAPI", "Ollama", "ChromaDB", "Sage X3"]
