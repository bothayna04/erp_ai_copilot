# ERP AI Copilot — Frontend

Interface Streamlit de l'assistant Sage X3.
Charte : dégradé bleu-violet `#2563EB → #7C3AED`, appliqué par touches
(header, sidebar, bulles utilisateur, bouton d'envoi) sur un fond de
conversation clair.
Le backend, le pipeline, le RAG, les web services SOAP et le générateur SQL
ne sont **pas** touchés : l'application consomme uniquement
`POST /api/chat` et `GET /health`.

## Installation

```bash
pip install streamlit requests
```

## Lancement

```bash
# 1. le backend, comme d'habitude
cd backend
uvicorn app.main:app --reload --port 8000

# 2. le frontend
cd frontend
streamlit run streamlit_app.py
```

Pour pointer vers un autre serveur :

```bash
set BACKEND_URL=http://192.168.1.20:8000   # Windows
export BACKEND_URL=http://192.168.1.20:8000 # Linux / macOS
```

## Arborescence

```
frontend/
├── streamlit_app.py        point d'entrée, orchestration
├── config.py               palette, endpoints, textes
├── .streamlit/config.toml  thème natif Streamlit
├── assets/                 logo.png · logo_mark.png · favicon.png
├── components/
│   ├── header.py           logo, titres, états backend / IA / Sage X3
│   ├── sidebar.py          informations système, actions rapides, historique
│   ├── chat.py             accueil, suggestions, cycle question → réponse
│   ├── message.py          bulle, avatar, animation de frappe
│   ├── cards.py            pastilles, badges de source, rail du pipeline
│   └── footer.py           pied de page
├── services/api.py         seul module qui appelle le backend
├── styles/style.py         design system complet (CSS)
└── utils/session.py        conversations, historique, saisie en attente
```

## Personnalisation

| Besoin | Fichier |
|---|---|
| Couleurs, ombres, typographie | `styles/style.py` — bloc `:root` |
| Logo et favicon | `assets/` — conservez les mêmes noms |
| Actions rapides et cartes d'accueil | `config.py` — `QUICK_ACTIONS`, `SUGGESTION_CARDS` |
| Compteurs de la sidebar | `config.py` — `STATS_FALLBACK`, `STATS_CARDS` |
| Informations système | `config.py` — `SYSTEM_INFO` |
| Étapes affichées pendant le traitement | `config.py` — `PIPELINE_STEPS` |
| Couleur des badges de source | `config.py` — `SOURCE_BADGES` + classes `.badge-*` |

## Détails d'implémentation

**Actions rapides.** `st.chat_input` ne peut pas être pré-rempli par programme.
Un clic sur une action rapide écrit la question dans `st.session_state.pending_prompt`,
qui est consommée au rerun suivant et envoyée comme une saisie normale.

**Rail du pipeline.** L'appel HTTP part dans un thread ; les quatre étapes
(Compréhension, Décision, Recherche, Génération) défilent tant que la réponse
n'est pas revenue. C'est un indicateur de progression, pas une instrumentation
du backend.

**Alignement des bulles.** Chaque message porte un marqueur invisible
(`.mk-user` / `.mk-assistant`) que le CSS cible via `:has()` pour inverser
la ligne et appliquer le dégradé de marque aux questions.

**Badge de source.** La valeur renvoyée par le backend est comparée aux clés
de `SOURCE_BADGES` (`sql`, `rag`, `soap`, `pipeline`). Toute autre valeur est
affichée telle quelle avec un badge neutre. Le temps de réponse mesuré côté
client s'affiche en gris à côté du badge.

**Statistiques système.** « Temps moyen » est calculé sur les échanges de la
session en cours. « Documents indexés », « Chunks » et « Web services » sont
lus dans la réponse de `/health` ou `/sync/status` si ces clés existent
(alias reconnus : `documents`, `documents_indexed`, `chunks`, `nb_chunks`,
`web_services`, `services`…). Sinon, les valeurs déclaratives de
`config.STATS_FALLBACK` s'affichent — à ajuster à ton corpus réel, ou à
alimenter en ajoutant ces clés côté backend le jour où tu le souhaites.
Aucune route n'a été créée pour cela.

**Micro et pièce jointe.** Les deux icônes de la barre de saisie sont
décoratives et grisées (dessinées en CSS via `mask-image`), conformément à
l'état « prévu pour plus tard ». Le bouton Envoyer, lui, est bien celui de
`st.chat_input`, repeint dans le dégradé de marque.
