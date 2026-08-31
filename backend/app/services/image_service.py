# -*- coding: utf-8 -*-
"""
image_service.py — Recuperation AUTOMATIQUE des images depuis Sage X3.

Principe
--------
Les web services SOAP (WSART) ne transportent pas les images : le READ de
ASS001 renvoie 39 groupes d'en-tete sans un octet d'image. Sage X3 V12 expose
en revanche ses images par HTTP, via SData ou l'API REST Syracuse.

Ce service interroge donc Sage EN DIRECT au moment ou l'article est affiche :

    1. appel SData sur l'objet de la fiche (ITMMASTER pour un article) ;
    2. detection automatique du champ image, quel que soit son nom
       (IMAGE, PHOTO, PICTURE, IMGVIS... selon les versions et les dossiers) ;
    3. decodage base64 OU suivi du lien $url renvoye par Sage ;
    4. mise en cache disque pour ne pas rappeler Sage a chaque affichage ;
    5. renvoi d'une URL servie par FastAPI, affichable par Streamlit.

Aucune image n'est deposee a la main : tout vient de Sage X3.
Si l'article n'a pas de photo dans Sage, le service renvoie None et la fiche
s'affiche simplement sans image.

Le canal exact varie selon les installations : lance `python discover_image.py`
pour identifier celui de ton serveur, puis fige-le si besoin avec la variable
d'environnement SAGE_IMAGE_REPRESENTATION.
"""

import base64
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import requests
from requests.auth import HTTPBasicAuth

logger = logging.getLogger("erp_copilot.images")

# backend/app/services/image_service.py -> backend/
BACKEND_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

STATIC_DIR = os.path.join(BACKEND_DIR, "static")
CACHE_DIR = os.path.join(STATIC_DIR, "cache", "images")
STATIC_URL_PREFIX = "/static"

# ---- Connexion Sage X3 -------------------------------------------------
SAGE_BASE_URL = os.getenv("SAGE_X3_URL", "http://192.168.254.131:8124").rstrip("/")
SAGE_FOLDER = os.getenv("SAGE_FOLDER", "SEED")
SAGE_USER = os.getenv("SAGE_USER", "admin")
SAGE_PASSWORD = os.getenv("SAGE_PASSWORD", "admin")

# Delai court : l'image ne doit jamais bloquer la reponse du Copilot
IMAGE_TIMEOUT = int(os.getenv("SAGE_IMAGE_TIMEOUT", "12"))

# Duree de vie du cache disque, en heures (0 = pas de cache)
CACHE_HOURS = int(os.getenv("SAGE_IMAGE_CACHE_HOURS", "24"))

# Representation SData a utiliser en priorite (voir discover_image.py)
FORCED_REPRESENTATION = os.getenv("SAGE_IMAGE_REPRESENTATION", "").strip()

# Recuperation d'images activable / desactivable
ENABLED = os.getenv("SAGE_IMAGES_ENABLED", "true").lower() in ("1", "true", "yes")

# ---- Detection du format ----------------------------------------------
MAGIC_NUMBERS: List[Tuple[bytes, str, str]] = [
    (b"\x89PNG", "png", "image/png"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"GIF8", "gif", "image/gif"),
    (b"BM", "bmp", "image/bmp"),
    (b"RIFF", "webp", "image/webp"),
]

# Fragments de noms de champs qui designent une image dans Sage X3
IMAGE_FIELD_HINTS = (
    "image", "photo", "picture", "visuel", "imgvis", "itmpic", "thumbnail",
)

# Enregistrements negatifs : evite de reinterroger Sage pour un article
# qui n'a pas de photo (tres frequent : la plupart des articles n'en ont pas)
_NO_IMAGE_CACHE: Dict[str, float] = {}
_NO_IMAGE_TTL = 600  # secondes


# ======================================================================
#  Utilitaires
# ======================================================================
def ensure_directories() -> None:
    """Cree backend/static/cache/images au demarrage."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
    except OSError as error:
        logger.warning("Creation du cache d'images impossible : %s", error)


def _safe_code(code: str) -> str:
    """Neutralise toute remontee de repertoire dans un code Sage."""
    cleaned = str(code or "").strip().replace("\\", "/").split("/")[-1]
    return "".join(character for character in cleaned if character.isalnum() or character in "-_.")


def _sniff(content: bytes) -> Optional[Tuple[str, str]]:
    """Retourne (extension, type MIME) si le contenu est bien une image."""
    for magic, extension, mime in MAGIC_NUMBERS:
        if content.startswith(magic):
            return extension, mime
    return None


def _cached_file(entity: str, code: str) -> Optional[str]:
    """Cherche une image deja telechargee et encore valide."""
    if CACHE_HOURS <= 0 or not os.path.isdir(CACHE_DIR):
        return None

    prefix = "{0}_{1}.".format(entity, _safe_code(code))
    limit = CACHE_HOURS * 3600

    try:
        for filename in os.listdir(CACHE_DIR):
            if not filename.startswith(prefix):
                continue
            path = os.path.join(CACHE_DIR, filename)
            if time.time() - os.path.getmtime(path) < limit:
                return path
    except OSError:
        return None

    return None


def _write_cache(entity: str, code: str, content: bytes, extension: str) -> str:
    """Enregistre l'image telechargee et retourne son chemin."""
    ensure_directories()
    filename = "{0}_{1}.{2}".format(entity, _safe_code(code), extension)
    path = os.path.join(CACHE_DIR, filename)
    with open(path, "wb") as handle:
        handle.write(content)
    return path


def _public_url(path: str) -> str:
    """Chemin disque du cache -> URL relative servie par FastAPI."""
    return "{0}/cache/images/{1}".format(STATIC_URL_PREFIX, os.path.basename(path))


# ======================================================================
#  Dialogue avec Sage X3
# ======================================================================
def _auth() -> HTTPBasicAuth:
    return HTTPBasicAuth(SAGE_USER, SAGE_PASSWORD)


def _sdata_urls(sage_object: str, code: str) -> List[str]:
    """URLs candidates, de la plus probable a la plus exotique."""
    base = "{0}/sdata/x3/erp/{1}/{2}('{3}')".format(
        SAGE_BASE_URL, SAGE_FOLDER, sage_object, code
    )

    if FORCED_REPRESENTATION:
        return ["{0}?representation={1}".format(base, FORCED_REPRESENTATION)]

    return [
        "{0}?representation={1}.$details".format(base, sage_object),
        "{0}?representation={1}.$edit".format(base, sage_object),
        base,
    ]


def _walk_for_images(node: Any, path: str = "") -> List[Tuple[str, Any]]:
    """Parcourt un JSON Sage et remonte tous les champs qui sentent l'image."""
    found: List[Tuple[str, Any]] = []

    if isinstance(node, dict):
        for key, value in node.items():
            current = "{0}.{1}".format(path, key) if path else key
            if any(hint in key.lower() for hint in IMAGE_FIELD_HINTS):
                found.append((current, value))
            found.extend(_walk_for_images(value, current))

    elif isinstance(node, list):
        for index, value in enumerate(node[:5]):
            found.extend(_walk_for_images(value, "{0}[{1}]".format(path, index)))

    return found


def _download(url: str) -> Optional[bytes]:
    """Telecharge une URL et ne retourne le contenu que si c'est une image."""
    if not url.startswith("http"):
        url = "{0}/{1}".format(SAGE_BASE_URL, url.lstrip("/"))
    try:
        response = requests.get(url, auth=_auth(), timeout=IMAGE_TIMEOUT)
    except Exception as error:
        logger.debug("Telechargement image impossible (%s) : %s", url, error)
        return None

    if response.status_code != 200 or not response.content:
        return None
    if _sniff(response.content) is None:
        return None
    return response.content


def _decode_base64(value: str) -> Optional[bytes]:
    """Decode une chaine base64 Sage, avec ou sans prefixe data:."""
    cleaned = value.split(",")[-1].strip()
    if len(cleaned) < 100:
        return None
    try:
        binary = base64.b64decode(cleaned, validate=False)
    except Exception:
        return None
    return binary if _sniff(binary) else None


def _extract_image(payload: Any) -> Optional[bytes]:
    """Extrait les octets de l'image depuis la reponse JSON de Sage."""
    for field_path, value in _walk_for_images(payload):

        # Forme 1 : {"$value": "<base64>"}
        if isinstance(value, dict):
            if isinstance(value.get("$value"), str):
                binary = _decode_base64(value["$value"])
                if binary:
                    logger.info("Image Sage trouvee dans %s ($value base64)", field_path)
                    return binary

            # Forme 2 : {"$url": "..."} -> second appel HTTP
            for link_key in ("$url", "$uri", "url", "href"):
                link = value.get(link_key)
                if isinstance(link, str) and link:
                    binary = _download(link)
                    if binary:
                        logger.info("Image Sage trouvee via %s (%s)", field_path, link_key)
                        return binary

        elif isinstance(value, str) and value:
            # Forme 3 : base64 brut dans le champ
            binary = _decode_base64(value)
            if binary:
                logger.info("Image Sage trouvee dans %s (base64 brut)", field_path)
                return binary

            # Forme 4 : le champ contient une URL
            if "/" in value and len(value) > 5:
                binary = _download(value)
                if binary:
                    logger.info("Image Sage trouvee via %s (lien)", field_path)
                    return binary

    return None


def fetch_from_sage(sage_object: str, code: str) -> Optional[Tuple[bytes, str]]:
    """
    Interroge Sage X3 et retourne (octets, extension) ou None.

    sage_object : objet porteur de l'image (ITMMASTER pour un article)
    code        : cle de la fiche (ITMREF)
    """
    for url in _sdata_urls(sage_object, code):
        try:
            response = requests.get(
                url,
                auth=_auth(),
                timeout=IMAGE_TIMEOUT,
                headers={"Accept": "application/json"},
            )
        except Exception as error:
            logger.debug("SData injoignable (%s) : %s", url, error)
            continue

        if response.status_code != 200:
            logger.debug("SData HTTP %s sur %s", response.status_code, url)
            continue

        # Sage peut renvoyer directement le binaire
        sniffed = _sniff(response.content)
        if sniffed:
            return response.content, sniffed[0]

        try:
            payload = response.json()
        except Exception:
            continue

        binary = _extract_image(payload)
        if binary:
            sniffed = _sniff(binary)
            return binary, sniffed[0] if sniffed else "png"

    return None


# ======================================================================
#  Point d'entree utilise par le pipeline
# ======================================================================
def get_image_url(sage_object: Optional[str], entity: str, code: str) -> Optional[str]:
    """
    URL de la photo d'un enregistrement, recuperee depuis Sage X3.

    Retourne None si le domaine ne porte pas d'image, si Sage n'en a pas,
    ou si le serveur ne repond pas. L'affichage de la fiche n'est jamais
    bloque par un probleme d'image.
    """
    if not ENABLED or not sage_object or not code:
        return None

    code = _safe_code(code)

    # 1. Cache disque
    cached = _cached_file(entity, code)
    if cached:
        logger.info("Image %s %s servie depuis le cache", entity, code)
        return _public_url(cached)

    # 2. Cache negatif : Sage a deja dit "pas d'image" recemment
    marker = "{0}:{1}".format(entity, code)
    seen_at = _NO_IMAGE_CACHE.get(marker)
    if seen_at and time.time() - seen_at < _NO_IMAGE_TTL:
        return None

    # 3. Appel Sage X3
    started = time.time()
    try:
        result = fetch_from_sage(sage_object, code)
    except Exception as error:  # jamais d'exception remontee au pipeline
        logger.warning("Recuperation image %s echouee : %s", code, error)
        return None

    elapsed = (time.time() - started) * 1000

    if not result:
        logger.info("Aucune image dans Sage pour %s %s (%.0fms)", entity, code, elapsed)
        _NO_IMAGE_CACHE[marker] = time.time()
        return None

    content, extension = result
    path = _write_cache(entity, code, content, extension)
    logger.info(
        "Image %s %s recuperee depuis Sage (%s octets, %.0fms)",
        entity, code, len(content), elapsed,
    )
    return _public_url(path)


def count_cached() -> int:
    """Nombre d'images en cache (diagnostic au demarrage)."""
    if not os.path.isdir(CACHE_DIR):
        return 0
    return len(os.listdir(CACHE_DIR))
