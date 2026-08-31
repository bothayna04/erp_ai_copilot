"""
styles/style.py — Design system ERP AI Copilot.

Un seul point d'entrée : inject_styles().
Charte : dégradé bleu-violet (#2563EB → #7C3AED) appliqué par touches,
fond de conversation clair, typographie ≥ 14px pour le corps de texte.
"""

import base64
from pathlib import Path

import streamlit as st


# ─────────────────────────────────────────────────────────────
#  Utilitaire : image locale -> data URI (pour le HTML custom)
# ─────────────────────────────────────────────────────────────
def image_to_data_uri(path: Path) -> str:
    """Encode une image locale en data URI. Retourne '' si absente."""
    try:
        data = Path(path).read_bytes()
        return "data:image/png;base64," + base64.b64encode(data).decode()
    except Exception:
        return ""


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@500;600;700;800&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500&display=swap');

/* ============================================================
   1. Jetons de design
   ============================================================ */
:root{
  --indigo-900:#1E3A8A;
  --blue:#2563EB;
  --blue-600:#1D4ED8;
  --violet:#7C3AED;
  --violet-900:#4C1D95;

  --bg:#F7F8FC;
  --surface:#FFFFFF;
  --surface-2:#FAFAFE;
  --border:#E4E7F2;
  --border-strong:#D3D8EA;

  --text:#101534;
  --text-2:#39406A;
  --muted:#5A6280;

  --grad-brand:linear-gradient(120deg,#2563EB 0%,#7C3AED 100%);
  --grad-deep:linear-gradient(165deg,#1E3A8A 0%,#3B2A9E 55%,#4C1D95 100%);
  --grad-tint:linear-gradient(120deg,rgba(37,99,235,.07) 0%,rgba(124,58,237,.09) 100%);

  --r-sm:10px; --r-md:14px; --r-lg:18px; --r-xl:24px;
  --sh-xs:0 1px 2px rgba(16,21,52,.05);
  --sh-sm:0 2px 8px rgba(16,21,52,.06);
  --sh-md:0 8px 24px rgba(16,21,52,.09);
  --sh-brand:0 8px 22px rgba(76,29,149,.22);

  --font-display:'Manrope',system-ui,sans-serif;
  --font-body:'Inter',system-ui,sans-serif;
  --font-mono:'JetBrains Mono',ui-monospace,monospace;
}

/* ============================================================
   2. Coque Streamlit
   ============================================================ */
.stApp{ background:var(--bg); font-family:var(--font-body); color:var(--text); }
header[data-testid="stHeader"]{ background:transparent; height:0; }
#MainMenu, footer, [data-testid="stDecoration"]{ display:none; }
[data-testid="stToolbar"]{ right:12px; top:6px; }

.block-container{ padding-top:1.4rem; padding-bottom:7.5rem; max-width:1080px; }

h1,h2,h3,h4{ font-family:var(--font-display); letter-spacing:-.02em; color:var(--text); }
code{ font-family:var(--font-mono); font-size:.88em;
      background:#EEF2FF; color:var(--violet-900);
      padding:2px 6px; border-radius:6px; }

::-webkit-scrollbar{ width:9px; height:9px; }
::-webkit-scrollbar-thumb{ background:#CBD2E8; border-radius:9px; }
::-webkit-scrollbar-thumb:hover{ background:#B3BCDA; }
::-webkit-scrollbar-track{ background:transparent; }

/* ============================================================
   3. Header
   ============================================================ */
.app-header{
  display:flex; align-items:center; gap:18px;
  background:var(--surface); border:1px solid var(--border);
  border-radius:var(--r-xl); padding:16px 24px;
  box-shadow:var(--sh-sm); margin-bottom:22px;
  position:relative; overflow:hidden; animation:rise .5s ease both;
}
.app-header::after{
  content:""; position:absolute; left:0; right:0; bottom:0; height:3px;
  background:var(--grad-brand);
}
.app-header__logo img{ height:46px; width:auto; display:block; border-radius:12px; }
.app-header__logo-fallback{
  height:46px; width:110px; border-radius:12px; background:var(--grad-deep);
  display:flex; align-items:center; justify-content:center;
  color:#fff; font-family:var(--font-display); font-weight:800; letter-spacing:.04em;
}
.app-header__divider{ width:1px; height:42px; background:var(--border); }
.app-header__titles{ display:flex; flex-direction:column; gap:2px; min-width:0; }
.app-header__title{
  font-family:var(--font-display); font-weight:800; font-size:1.34rem;
  line-height:1.15; letter-spacing:-.025em;
}
.app-header__subtitle{ font-size:.88rem; color:var(--muted); font-weight:500; }
.app-header__status{ margin-left:auto; display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end; }

.pill{
  display:inline-flex; align-items:center; gap:7px;
  padding:7px 13px; border-radius:999px;
  background:var(--surface-2); border:1px solid var(--border);
  font-size:.8rem; font-weight:600; color:var(--text-2); white-space:nowrap;
}
.pill__dot{ width:7px; height:7px; border-radius:50%; flex:none; }
.pill--ok{ background:#F0FDF5; border-color:#C7EDD8; color:#065F38; }
.pill--ok .pill__dot{ background:#12B76A; box-shadow:0 0 0 3px rgba(18,183,106,.16); animation:pulse 2.4s infinite; }
.pill--warn{ background:#FFFAEB; border-color:#FBE3B4; color:#854708; }
.pill--warn .pill__dot{ background:#F79009; }
.pill--off{ background:#F6F7FB; color:var(--muted); }
.pill--off .pill__dot{ background:#C3C9DC; }

/* ============================================================
   4. Sidebar
   ============================================================ */
section[data-testid="stSidebar"]{
  background:var(--grad-deep);
  border-right:1px solid rgba(255,255,255,.07);
  width:330px !important;
}
section[data-testid="stSidebar"] > div{ padding-top:1.1rem; }
section[data-testid="stSidebar"] *{ color:#EAEDFA; }
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"]{ gap:.5rem; }

.sb-brand{ display:flex; align-items:center; gap:12px; padding:2px 4px 16px; }
.sb-brand img{ height:38px; border-radius:10px; }
.sb-brand__name{ font-family:var(--font-display); font-weight:700; font-size:1rem; line-height:1.1; }
.sb-brand__tag{ font-size:.76rem; color:#A9B2DC; }

.sb-label{
  font-size:.7rem; font-weight:700; letter-spacing:.13em; text-transform:uppercase;
  color:#A3ACD8; margin:20px 4px 10px;
}
.sb-card{
  background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.10);
  border-radius:var(--r-md); padding:6px 14px;
}
.sb-row{
  display:flex; align-items:center; justify-content:space-between; gap:10px;
  padding:9px 0; border-bottom:1px solid rgba(255,255,255,.08);
}
.sb-row:last-child{ border-bottom:none; }
.sb-row__k{ font-size:.82rem; color:#B0B8DE; }
.sb-row__v{ font-size:.82rem; font-weight:600; color:#FFFFFF; font-family:var(--font-mono); }
.sb-row__v--ok{ color:#6EE7B0; font-family:var(--font-body); }
.sb-row__v--off{ color:#FCA5A5; font-family:var(--font-body); }

/* Mini-cartes de statistiques 2x2 */
.stats{ display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.stat{
  background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.10);
  border-radius:var(--r-md); padding:11px 12px; transition:background .18s ease;
}
.stat:hover{ background:rgba(124,58,237,.24); border-color:rgba(167,139,250,.45); }
.stat__top{ display:flex; align-items:center; gap:7px; margin-bottom:4px; }
.stat__icon{ font-size:.95rem; line-height:1; }
.stat__value{ font-family:var(--font-display); font-weight:800; font-size:1.12rem; color:#FFFFFF; letter-spacing:-.02em; }
.stat__label{ font-size:.72rem; color:#A9B2DC; line-height:1.25; }

/* Boutons de la sidebar */
section[data-testid="stSidebar"] .stButton > button{
  width:100%; text-align:left; justify-content:flex-start;
  background:rgba(255,255,255,.06); color:#EAEDFA;
  border:1px solid rgba(255,255,255,.11); border-radius:var(--r-sm);
  padding:.5rem .8rem; font-size:.84rem; font-weight:500;
  transition:all .18s ease; box-shadow:none;
}
section[data-testid="stSidebar"] .stButton > button:hover{
  background:rgba(124,58,237,.30); border-color:rgba(167,139,250,.50);
  transform:translateX(2px); color:#FFFFFF;
}
section[data-testid="stSidebar"] .stButton > button:focus-visible{ box-shadow:0 0 0 3px rgba(167,139,250,.45); }
section[data-testid="stSidebar"] .stButton > button p{ font-size:.84rem; }

section[data-testid="stSidebar"] .stButton > button[kind="primary"]{
  background:var(--grad-brand); border:none; color:#fff; font-weight:600;
  justify-content:center; text-align:center; box-shadow:var(--sh-brand);
}
section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover{
  filter:brightness(1.08); transform:translateY(-1px);
}
section[data-testid="stSidebar"] hr{ border-color:rgba(255,255,255,.10); margin:.6rem 0; }

/* ============================================================
   5. Accueil et cartes de suggestions
   ============================================================ */
.hero{ text-align:center; padding:36px 12px 14px; animation:rise .55s ease both; }
.hero__mark{
  width:64px; height:64px; margin:0 auto 18px; border-radius:20px;
  background:var(--grad-brand); box-shadow:var(--sh-brand);
  display:flex; align-items:center; justify-content:center; overflow:hidden;
}
.hero__mark img{ width:100%; height:100%; object-fit:cover; }
.hero__title{
  font-family:var(--font-display); font-weight:800; font-size:2rem;
  letter-spacing:-.03em; margin-bottom:10px;
}
.hero__title em{
  font-style:normal; background:var(--grad-brand);
  -webkit-background-clip:text; background-clip:text; -webkit-text-fill-color:transparent;
}
.hero__lead{ color:var(--muted); font-size:.97rem; max-width:540px; margin:0 auto; line-height:1.65; }

.sug-label{
  font-size:.72rem; font-weight:700; letter-spacing:.13em; text-transform:uppercase;
  color:var(--muted); margin:30px 0 12px;
}

/* Cartes cliquables = st.button du corps de page */
div[data-testid="stMainBlockContainer"] .stButton > button{
  width:100%; text-align:left; justify-content:flex-start; align-items:flex-start;
  background:var(--surface); color:var(--text);
  border:1px solid var(--border); border-radius:var(--r-md);
  padding:1rem 1.1rem; font-size:.94rem; font-weight:600;
  box-shadow:var(--sh-xs); transition:all .18s ease; min-height:96px;
  white-space:normal; line-height:1.45;
}
div[data-testid="stMainBlockContainer"] .stButton > button:hover{
  background-image:var(--grad-tint); border-color:rgba(124,58,237,.42);
  box-shadow:var(--sh-md); transform:translateY(-2px); color:var(--violet-900);
}
div[data-testid="stMainBlockContainer"] .stButton > button:focus-visible{
  box-shadow:0 0 0 3px rgba(124,58,237,.28);
}

/* ============================================================
   6. Bulles de conversation
   ============================================================ */
div[data-testid="stChatMessage"]{
  background:transparent; padding:0; gap:12px; margin-bottom:26px;
  animation:rise .35s ease both;
}
div[data-testid="stChatMessage"] [data-testid^="stChatMessageAvatar"],
div[data-testid="stChatMessage"] > img{
  border-radius:12px; box-shadow:var(--sh-xs);
}
div[data-testid="stChatMessage"] div:has(> .mk-user:only-child),
div[data-testid="stChatMessage"] div:has(> .mk-assistant:only-child){
  display:none;
}
/* Bulle = conteneur de contenu */
div[data-testid="stChatMessage"] > div:last-child{
  background:var(--surface); border:1px solid var(--border);
  border-radius:var(--r-lg) var(--r-lg) var(--r-lg) 4px;
  padding:14px 18px; box-shadow:var(--sh-sm); max-width:74%;
}
div[data-testid="stChatMessage"] > div:last-child p{
  font-size:.94rem; line-height:1.68; margin-bottom:.45rem;
}
div[data-testid="stChatMessage"] > div:last-child p:last-child{ margin-bottom:0; }
div[data-testid="stChatMessage"] li{ font-size:.94rem; line-height:1.6; }

/* Question : à droite, largeur adaptée, dégradé de marque */
div[data-testid="stChatMessage"]:has(.mk-user){ flex-direction:row-reverse; }
div[data-testid="stChatMessage"]:has(.mk-user) > div:last-child{
  background:var(--grad-brand); border:none; color:#fff;
  border-radius:var(--r-lg) var(--r-lg) 4px var(--r-lg);
  box-shadow:var(--sh-brand); width:fit-content; max-width:72%; margin-left:auto;
}
div[data-testid="stChatMessage"]:has(.mk-user) > div:last-child *{ color:#fff !important; }
div[data-testid="stChatMessage"]:has(.mk-user) > div:last-child code{
  background:rgba(255,255,255,.20); color:#fff;
}
.mk-user,.mk-assistant{ display:none; }

/* Tableaux dans les réponses */
div[data-testid="stChatMessage"] table{
  width:100%; border-collapse:collapse; font-size:.88rem; margin:.5rem 0;
  border:1px solid var(--border); border-radius:var(--r-sm); overflow:hidden;
}
div[data-testid="stChatMessage"] th{
  background:var(--surface-2); text-align:left; font-weight:600;
  padding:9px 12px; border-bottom:1px solid var(--border); color:var(--text-2);
}
div[data-testid="stChatMessage"] td{ padding:8px 12px; border-bottom:1px solid var(--border); }
div[data-testid="stChatMessage"] tr:last-child td{ border-bottom:none; }

/* ============================================================
   7. Badges de source + temps de réponse
   ============================================================ */
.src{
  display:flex; align-items:center; gap:9px; margin-top:13px;
  padding-top:12px; border-top:1px dashed var(--border);
  font-size:.8rem; color:var(--muted); font-weight:500;
}
.src__badge{
  display:inline-flex; align-items:center; gap:6px;
  padding:4px 11px; border-radius:999px;
  font-size:.76rem; font-weight:700; letter-spacing:.02em;
}
.src__badge svg{ width:13px; height:13px; flex:none; }
.badge-sql{ background:#ECFDF3; color:#05603A; border:1px solid #C3EBD5; }
.badge-rag{ background:#EFF4FF; color:#1D4ED8; border:1px solid #C9D9FC; }
.badge-soap{ background:#F5F0FF; color:#5B21B6; border:1px solid #DDCFFA; }
.badge-pipeline{ background:#FFF6ED; color:#9A4A06; border:1px solid #FBDCBE; }
.badge-default{ background:#F4F5FA; color:var(--muted); border:1px solid var(--border); }
.src__time{ font-size:.78rem; color:#767E99; font-family:var(--font-mono); }

/* ============================================================
   8. Rail du pipeline
   ============================================================ */
.rail{ display:flex; flex-direction:column; gap:2px; padding:2px 0; }
.rail__head{
  display:flex; align-items:center; gap:10px; font-size:.9rem;
  font-weight:600; color:var(--text-2); margin-bottom:10px;
}
.rail__spinner{
  width:16px; height:16px; border-radius:50%;
  border:2px solid #DEE3F5; border-top-color:var(--violet);
  animation:spin .7s linear infinite; flex:none;
}
.rail__step{ display:flex; align-items:flex-start; gap:12px; padding:5px 0; }
.rail__marker{ display:flex; flex-direction:column; align-items:center; width:16px; flex:none; }
.rail__bullet{
  width:11px; height:11px; border-radius:50%; background:#E1E5F5;
  border:2px solid var(--surface); box-shadow:0 0 0 1px #E1E5F5;
}
.rail__line{ width:2px; flex:1; min-height:16px; background:#E7EAF7; margin:2px 0; }
.rail__step--done .rail__bullet{ background:var(--violet); box-shadow:0 0 0 1px var(--violet); }
.rail__step--done .rail__line{ background:var(--grad-brand); }
.rail__step--active .rail__bullet{
  background:var(--blue); box-shadow:0 0 0 1px var(--blue), 0 0 0 5px rgba(37,99,235,.16);
  animation:pulse 1.4s infinite;
}
.rail__body{ padding-bottom:6px; }
.rail__name{ font-size:.88rem; font-weight:600; color:#6F7791; line-height:1.25; }
.rail__desc{ font-size:.78rem; color:#838BA5; }
.rail__step--done .rail__name{ color:var(--text-2); }
.rail__step--active .rail__name{ color:var(--violet-900); }
.rail__step--active .rail__desc{ color:var(--muted); }

/* ============================================================
   9. Barre de saisie
   ============================================================ */
[data-testid="stBottomBlockContainer"]{
  background:linear-gradient(180deg,rgba(247,248,252,0) 0%,var(--bg) 34%);
  padding-bottom:1.1rem; max-width:1080px;
}
div[data-testid="stChatInput"]{
  position:relative; padding-left:78px;
  background:var(--surface);
  border:1px solid var(--border-strong); border-radius:var(--r-lg);
  box-shadow:var(--sh-md);
  transition:box-shadow .18s ease, border-color .18s ease;
}
/* Pièce jointe et micro : prévus, inactifs */
div[data-testid="stChatInput"]::before,
div[data-testid="stChatInput"]::after{
  content:""; position:absolute; top:50%; transform:translateY(-50%);
  width:19px; height:19px; background-color:#A8AFC6; pointer-events:none;
  -webkit-mask-repeat:no-repeat; mask-repeat:no-repeat;
  -webkit-mask-position:center; mask-position:center;
  -webkit-mask-size:contain; mask-size:contain;
}
div[data-testid="stChatInput"]::before{
  left:20px;
  -webkit-mask-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48'/%3E%3C/svg%3E");
  mask-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48'/%3E%3C/svg%3E");
}
div[data-testid="stChatInput"]::after{
  left:50px;
  -webkit-mask-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z'/%3E%3Cpath d='M19 10v2a7 7 0 0 1-14 0v-2'/%3E%3Cpath d='M12 19v3'/%3E%3C/svg%3E");
  mask-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z'/%3E%3Cpath d='M19 10v2a7 7 0 0 1-14 0v-2'/%3E%3Cpath d='M12 19v3'/%3E%3C/svg%3E");
}
/* Focus : bordure dégradée */
div[data-testid="stChatInput"]:focus-within{
  border-color:transparent;
  background-image:linear-gradient(#fff,#fff), var(--grad-brand);
  background-origin:border-box; background-clip:padding-box, border-box;
  border-width:2px; padding-left:77px;
  box-shadow:0 0 0 4px rgba(124,58,237,.13), var(--sh-md);
}
div[data-testid="stChatInput"] textarea{ font-size:.95rem; color:var(--text); }
div[data-testid="stChatInput"] textarea::placeholder{ color:#767E99; }
div[data-testid="stChatInput"] button{
  background:var(--grad-brand) !important; color:#fff !important;
  border:none; border-radius:12px; box-shadow:var(--sh-brand);
  transition:filter .18s ease, transform .18s ease;
}
div[data-testid="stChatInput"] button:hover{ filter:brightness(1.08); transform:translateY(-1px); }
div[data-testid="stChatInput"] button:disabled{
  background:#E4E7F2 !important; box-shadow:none; color:#A8AFC6 !important;
}
div[data-testid="stChatInput"] button svg{ fill:currentColor; }

/* Aide sous la barre de saisie */
[data-testid="stBottomBlockContainer"]::after{
  content:"Realisez vos tâches plus vite avec l'IA générée par Bothayna :)";
  display:block; text-align:center; margin-top:9px;
  font-size:.76rem; color:#767E99;
}

/* ============================================================
   10. Pied de page
   ============================================================ */
.foot{
  margin-top:34px; padding:18px 4px 6px; border-top:1px solid var(--border);
  display:flex; align-items:center; gap:14px; flex-wrap:wrap;
  font-size:.8rem; color:var(--muted);
}
.foot__brand{ font-family:var(--font-display); font-weight:700; color:var(--text-2); }
.foot__stack{ display:flex; align-items:center; gap:7px; margin-left:auto; flex-wrap:wrap; }
.foot__chip{
  padding:3px 10px; border-radius:999px; background:var(--surface);
  border:1px solid var(--border); font-size:.75rem; font-weight:600; color:var(--text-2);
}
.foot__sep{ color:var(--border-strong); }

/* ============================================================
   11. Alerte
   ============================================================ */
.alert{
  display:flex; gap:12px; align-items:flex-start;
  background:#FEF3F2; border:1px solid #FDD8D3; border-left:4px solid #D92D20;
  border-radius:var(--r-md); padding:14px 16px; margin:6px 0;
}
.alert__title{ font-weight:700; font-size:.9rem; color:#7A271A; margin-bottom:3px; }
.alert__text{ font-size:.87rem; color:#B42318; line-height:1.6; }
.alert__text code{ background:#FEE4E2; color:#7A271A; }

/* ============================================================
   12. Animations
   ============================================================ */
@keyframes rise{ from{opacity:0; transform:translateY(8px);} to{opacity:1; transform:none;} }
@keyframes spin{ to{ transform:rotate(360deg);} }
@keyframes pulse{ 0%,100%{opacity:1;} 50%{opacity:.55;} }
@keyframes caret{ 0%,100%{opacity:1;} 50%{opacity:0;} }
.caret{
  display:inline-block; width:7px; height:15px; margin-left:2px;
  background:var(--violet); border-radius:2px; vertical-align:-2px;
  animation:caret .9s step-end infinite;
}
@media (prefers-reduced-motion: reduce){ *{ animation:none !important; transition:none !important; } }

/* ============================================================
   12 bis. Tableau de bord exécutif
   ============================================================ */
.dash-head{ margin:2px 0 14px; }
.dash-head__title{
  font-family:'Manrope',sans-serif; font-weight:800; font-size:1.45rem;
  color:var(--text); letter-spacing:-.02em;
}
.dash-head__meta{ font-size:.78rem; color:var(--muted); margin-top:3px; }

/* --- Cartes d'indicateurs --- */
.dash-kpis{
  display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-bottom:16px;
}
.dash-kpi{
  position:relative; overflow:hidden; padding:14px 16px 13px;
  background:var(--surface); border:1px solid var(--border); border-radius:14px;
  box-shadow:0 1px 2px rgba(16,24,64,.04); animation:rise .32s ease both;
}
.dash-kpi::before{
  content:''; position:absolute; inset:0 0 auto 0; height:3px;
  background:linear-gradient(90deg,var(--blue),var(--violet));
}
.dash-kpi--off::before, .dash-kpi--gap::before{
  background:linear-gradient(90deg,#CBD1E6,#E1E4F3);
}
.dash-kpi__top{ display:flex; align-items:center; justify-content:space-between; gap:8px; }
.dash-kpi__icon{ font-size:1.05rem; }
.dash-kpi__value{
  font-family:'Manrope',sans-serif; font-weight:800; font-size:1.85rem;
  color:var(--text); line-height:1.15; margin-top:8px; letter-spacing:-.02em;
}
.dash-kpi__value--off{ color:#AEB5CE; }
.dash-kpi__label{ font-size:.82rem; font-weight:600; color:var(--muted); margin-top:2px; }
.dash-kpi__meta{ font-size:.7rem; color:#9AA1BE; margin-top:6px; font-family:'JetBrains Mono',monospace; }
.dash-kpi__reason{
  font-size:.68rem; line-height:1.45; color:#8B92AE; margin-top:7px;
  display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden;
}

/* --- Etiquettes --- */
.dash-chip{
  font-size:.64rem; font-weight:700; text-transform:uppercase; letter-spacing:.04em;
  padding:3px 7px; border-radius:999px; white-space:nowrap;
}
.dash-chip--src{ background:#EEF2FF; color:#3949AB; border:1px solid #DDE3FB; }
.dash-chip--ok{ background:#ECFDF3; color:#15803D; border:1px solid #CCF0DA; }
.dash-chip--warn{ background:#FFFAEB; color:#B45309; border:1px solid #FCEBC0; }
.dash-chip--off{ background:#F4F5FA; color:#6B7280; border:1px solid #E3E6F0; }

/* --- Panneaux --- */
.dash-grid{
  display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin-bottom:16px;
}
.dash-panel{
  background:var(--surface); border:1px solid var(--border); border-radius:16px;
  padding:16px 18px 14px; box-shadow:0 1px 2px rgba(16,24,64,.04);
  animation:rise .34s ease both; min-width:0;
}
.dash-panel--wide{ grid-column:1 / -1; }
.dash-panel__head{ margin-bottom:14px; }
.dash-panel__title{
  font-family:'Manrope',sans-serif; font-weight:700; font-size:1rem; color:var(--text);
}
.dash-panel__sub{ font-size:.75rem; color:var(--muted); margin-top:2px; }
.dash-panel__foot{
  margin-top:12px; padding-top:9px; border-top:1px dashed var(--border);
  font-size:.7rem; color:#9AA1BE; font-family:'JetBrains Mono',monospace;
}

/* --- Histogramme --- */
.dash-bars{
  display:flex; align-items:flex-end; gap:8px; height:190px; padding-top:16px;
}
.dash-bar{
  flex:1; min-width:0; display:flex; flex-direction:column;
  align-items:center; justify-content:flex-end; height:100%; gap:5px;
}
.dash-bar__col{
  width:100%; max-width:44px; border-radius:7px 7px 3px 3px;
  background:linear-gradient(180deg,var(--violet),var(--blue));
  transition:height .4s ease;
}
.dash-bar__val{
  font-size:.72rem; font-weight:700; color:var(--text);
  font-family:'JetBrains Mono',monospace;
}
.dash-bar__lab{
  font-size:.64rem; color:var(--muted); text-align:center; line-height:1.2;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:100%;
}

/* --- Classement --- */
.dash-ranks{ display:flex; flex-direction:column; gap:9px; }
.dash-rank{ display:flex; align-items:center; gap:10px; }
.dash-rank__lab{
  flex:0 0 34%; font-size:.78rem; color:var(--text); font-weight:600;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
}
.dash-rank__track{
  flex:1; height:9px; background:#F1F3FA; border-radius:999px; overflow:hidden;
}
.dash-rank__fill{ display:block; height:100%; border-radius:999px; transition:width .4s ease; }
.dash-rank__val{
  flex:0 0 54px; text-align:right; font-size:.75rem; font-weight:700;
  color:var(--text); font-family:'JetBrains Mono',monospace;
}

/* --- Anneau --- */
.dash-donut{ display:flex; align-items:center; gap:18px; flex-wrap:wrap; }
.dash-donut__ring{
  width:132px; height:132px; border-radius:50%; flex:0 0 132px;
  display:flex; align-items:center; justify-content:center;
}
.dash-donut__hole{
  width:88px; height:88px; border-radius:50%; background:var(--surface);
  display:flex; flex-direction:column; align-items:center; justify-content:center;
}
.dash-donut__hole span{
  font-family:'Manrope',sans-serif; font-weight:800; font-size:1.3rem; color:var(--text);
}
.dash-donut__hole small{ font-size:.64rem; color:var(--muted); }
.dash-legend{ flex:1; min-width:150px; display:flex; flex-direction:column; gap:7px; }
.dash-legend__row{ display:flex; align-items:center; gap:8px; font-size:.78rem; }
.dash-legend__dot{ width:9px; height:9px; border-radius:3px; flex:0 0 9px; }
.dash-legend__lab{ color:var(--text); font-weight:600; }
.dash-legend__val{
  margin-left:auto; color:var(--muted); font-family:'JetBrains Mono',monospace;
  font-size:.72rem;
}

/* --- Absence de donnée assumée --- */
.dash-empty{
  padding:22px 16px; text-align:center; border:1px dashed var(--border);
  border-radius:12px; background:#FBFCFE;
}
.dash-empty__mark{ font-size:1.3rem; color:#C3C9DE; }
.dash-empty__text{ font-size:.84rem; font-weight:700; color:var(--muted); margin-top:5px; }
.dash-empty__why{
  font-size:.72rem; color:#8B92AE; margin-top:6px; line-height:1.5;
  max-width:460px; margin-left:auto; margin-right:auto;
}

/* --- Domaines --- */
.dash-doms{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:9px; }
.dash-dom{
  display:flex; align-items:center; gap:10px; flex-wrap:wrap;
  padding:10px 12px; border:1px solid var(--border); border-radius:11px; background:#FCFDFF;
}
.dash-dom__name{ font-size:.83rem; font-weight:700; color:var(--text); }
.dash-dom__src{
  font-size:.68rem; color:var(--muted); font-family:'JetBrains Mono',monospace;
}
.dash-dom__state{ margin-left:auto; }
.dash-dom__why{ flex:1 0 100%; font-size:.68rem; color:#8B92AE; line-height:1.45; }

/* --- Rappel de provenance --- */
.dash-note{
  margin:4px 0 8px; padding:11px 14px; border-radius:11px;
  background:linear-gradient(135deg,rgba(47,90,245,.06),rgba(139,61,240,.06));
  border:1px solid var(--border); font-size:.75rem; color:var(--muted); line-height:1.6;
}
.dash-note code{
  font-family:'JetBrains Mono',monospace; font-size:.7rem;
  background:#fff; padding:1px 5px; border-radius:4px; border:1px solid var(--border);
}

@media (max-width:1200px){
  .dash-kpis{ grid-template-columns:repeat(2,1fr); }
}
@media (max-width:900px){
  .dash-grid{ grid-template-columns:1fr; }
  .dash-doms{ grid-template-columns:1fr; }
  .dash-kpis{ grid-template-columns:1fr 1fr; }
}

/* ============================================================
   13. Responsive (dégradation tablette)
   ============================================================ */
@media (max-width:1024px){
  section[data-testid="stSidebar"]{ width:290px !important; }
  .stats{ grid-template-columns:1fr 1fr; }
}
@media (max-width:860px){
  .app-header{ flex-wrap:wrap; gap:12px; padding:14px 16px; }
  .app-header__status{ margin-left:0; width:100%; justify-content:flex-start; }
  .app-header__divider{ display:none; }
  div[data-testid="stChatMessage"] > div:last-child{ max-width:92%; }
  div[data-testid="stChatMessage"]:has(.mk-user) > div:last-child{ max-width:90%; }
  .hero__title{ font-size:1.6rem; }
  .foot{ flex-direction:column; align-items:flex-start; }
  .foot__stack{ margin-left:0; }
  div[data-testid="stChatInput"]{ padding-left:20px; }
  div[data-testid="stChatInput"]::before,
  div[data-testid="stChatInput"]::after{ display:none; }
}
</style>
"""


def inject_styles() -> None:
    """Injecte la charte graphique. À appeler une fois, au démarrage."""
    st.markdown(CSS, unsafe_allow_html=True)
