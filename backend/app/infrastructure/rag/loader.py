"""
Document Loader extensible via registre de fonctions.
Extraction automatique des métadonnées (titre, type, version).

Deux traitements spéciaux pour les CSV :

1. CSV code/description standard : si un fichier CSV "classique" (une ligne
   d'en-tête, une ligne = une entrée) contient une colonne "code" et une
   colonne "description" (détection insensible à la casse, y compris
   variantes "libellé"/"désignation"), chaque ligne est reformatée en fiche
   "Code Sage X3" enrichie de synonymes de formulation.

2. Export WNATABLE (dictionnaire des codes Sage X3, fichiers nommés
   "F6614_WNATABLE*.csv") : ce n'est pas un CSV tabulaire classique. Il
   contient plusieurs lignes de métadonnées techniques avant les données
   réelles, un séparateur ';' et des valeurs entre guillemets. Un loader
   dédié localise le début des données et les reformate en fiches "Code
   Sage X3" au même format que ci-dessus.

Dans les deux cas, les entrées sont séparées par "\\n\\n---\\n\\n" afin que
chunker.py transforme chaque entrée en un chunk unique.
"""

import csv
import logging
import re
from pathlib import Path
from typing import List, Dict, Callable, Optional, Tuple

from .config import RAG_DOCS_DIR
from .models import Document

logger = logging.getLogger("erp_copilot.rag.loader")


class LoaderRegistry:
    _loaders: Dict[str, Callable[[Path], str]] = {}

    @classmethod
    def register(cls, extension: str, loader_func: Callable[[Path], str]) -> None:
        cls._loaders[extension.lower()] = loader_func
        logger.info(f"Loader enregistré pour {extension}")

    @classmethod
    def get(cls, extension: str) -> Optional[Callable[[Path], str]]:
        return cls._loaders.get(extension.lower())


def _load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- CSV : détection des colonnes code / description -----------------------

_CODE_COLUMN_PATTERN = re.compile(r"code", re.IGNORECASE)
_DESC_COLUMN_PATTERN = re.compile(r"description|libell[ée]|d[ée]signation", re.IGNORECASE)


def _detect_code_description_columns(
    fieldnames: List[str],
) -> Tuple[Optional[str], Optional[str]]:
    code_col: Optional[str] = None
    desc_col: Optional[str] = None
    for name in fieldnames:
        if not name:
            continue
        if code_col is None and _CODE_COLUMN_PATTERN.search(name):
            code_col = name
        if desc_col is None and _DESC_COLUMN_PATTERN.search(name):
            desc_col = name
    return code_col, desc_col


def _format_sage_code_entry(row: Dict[str, str], code_col: str, desc_col: str) -> Optional[str]:
    # Normalisation en majuscules : garantit que "RVMVAL" et "rvmval"
    # correspondent au même enregistrement, aussi bien à l'indexation qu'à
    # la recherche (voir retriever.py / vector_store.py).
    code = (row.get(code_col) or "").strip().upper()
    description = (row.get(desc_col) or "").strip()
    if not code or not description:
        return None

    return (
        f"Code Sage X3 : {code}\n"
        f"Description : {description}\n\n"
        "Synonymes :\n"
        f"Que signifie {code} ?\n"
        f"C'est quoi {code} ?\n"
        f"Définition {code}\n"
        f"Code {code}\n"
        f"Abréviation {code}"
    )


def _format_generic_entry(row: Dict[str, str], row_number: int) -> Optional[str]:
    values = [
        f"{column.strip()}: {value.strip()}"
        for column, value in row.items()
        if column and value and value.strip()
    ]
    if not values:
        return None
    return f"Entrée {row_number}\n" + "\n".join(values)


def _read_csv_entries(path: Path, encoding: str) -> List[str]:
    entries: List[str] = []

    with path.open("r", encoding=encoding, newline="") as file:
        reader = csv.DictReader(file)

        if not reader.fieldnames:
            logger.warning(f"CSV sans en-têtes : {path.name}")
            return entries

        code_col, desc_col = _detect_code_description_columns(reader.fieldnames)
        is_sage_code_csv = bool(code_col and desc_col)

        for row_number, row in enumerate(reader, start=1):
            if is_sage_code_csv:
                entry = _format_sage_code_entry(row, code_col, desc_col)
            else:
                entry = _format_generic_entry(row, row_number)
            if entry:
                entries.append(entry)

    if is_sage_code_csv:
        logger.info(
            f"CSV de codes Sage X3 détecté : {path.name} "
            f"(colonnes '{code_col}' / '{desc_col}', {len(entries)} entrées)"
        )
    else:
        logger.info(f"CSV générique chargé : {path.name} ({len(entries)} entrées)")

    return entries


def _load_standard_csv(path: Path) -> str:
    """
    Charge un CSV "classique" : une ligne d'en-tête, une ligne = une entrée.

    - Si une colonne "code" et une colonne "description"/"libellé" sont
      détectées, chaque ligne devient une fiche "Code Sage X3" avec des
      synonymes de formulation (voir _format_sage_code_entry).
    - Sinon, comportement générique inchangé ("Entrée N \n Colonne: valeur").
    """
    try:
        entries = _read_csv_entries(path, "utf-8-sig")
    except UnicodeDecodeError:
        logger.warning(
            f"Encodage UTF-8 impossible pour {path.name}. Tentative avec latin-1."
        )
        entries = _read_csv_entries(path, "latin-1")

    content = "\n\n---\n\n".join(entries)
    logger.info(f"CSV chargé : {path.name} ({len(entries)} lignes exploitables)")
    return content


# --- Export WNATABLE (dictionnaire des codes Sage X3) ----------------------
#
# Format réel observé (extrait) :
#
#   "WNATABLE";"Requêteur";"SEED";"28/07/2026";"15:45:18";
#   "---";"---";"---"
#   "WNATABLE";"Requêteur";
#   "";
#   "COD";"Code";"ATABLE";
#   "DES";"";"abbrv";
#   "C01";"C02";"C03";                                  <- marqueur colonnes
#   "Code table";"Intitulé de la table";"Abréviation table";  <- en-tête humain
#   "AABREV";"Abréviation";"AAB";                        <- 1ère donnée
#   "ABANK";"Banques (guichets)";"ABN";
#   ...
#
# Les colonnes de données sont toujours, dans l'ordre : Code, Intitulé,
# Abréviation. Le fichier n'a pas d'en-tête exploitable directement : il faut
# repérer la ligne marqueur "C01;C02;C03" pour localiser le début des
# données (elle est toujours suivie d'une ligne d'en-têtes lisibles à ignorer,
# puis des lignes de données).

_WNATABLE_FILENAME_PATTERN = re.compile(r"^F6614_WNATABLE.*\.csv$", re.IGNORECASE)
_COLUMN_MARKER_PATTERN = re.compile(r"^C\d{2}$", re.IGNORECASE)


def _is_wnatable_file(path: Path) -> bool:
    """
    Détecte les exports Sage X3 de la table WNATABLE (dictionnaire des
    codes), reconnaissables à leur préfixe de fichier "F6614_WNATABLE*.csv".
    """
    return bool(_WNATABLE_FILENAME_PATTERN.match(path.name))


def _read_delimited_rows(path: Path, encoding: str) -> List[List[str]]:
    """Lit un fichier ';'-délimité avec guillemets, sans interprétation d'en-tête."""
    with path.open("r", encoding=encoding, newline="") as file:
        reader = csv.reader(file, delimiter=";", quotechar='"')
        return [row for row in reader]


def _is_column_marker_row(row: List[str]) -> bool:
    """
    Repère la ligne technique de définition des colonnes (ex: "C01";"C02";"C03").
    Cette ligne marque la fin des métadonnées d'export Sage X3 et précède
    toujours une ligne d'en-têtes lisibles, elle-même suivie des données.
    """
    cells = [c.strip() for c in row if c.strip()]
    return bool(cells) and all(_COLUMN_MARKER_PATTERN.match(c) for c in cells)


def _find_wnatable_data_start(rows: List[List[str]]) -> Optional[int]:
    """
    Renvoie l'index de la première ligne de données réelles : celle qui suit
    immédiatement le marqueur de colonnes et la ligne d'en-têtes humains.
    Renvoie None si le marqueur est introuvable (format inattendu), auquel
    cas l'appelant doit se rabattre sur le loader CSV générique.
    """
    for index, row in enumerate(rows):
        if _is_column_marker_row(row):
            return index + 2  # +1 = en-têtes humains, +2 = première donnée
    return None


def _is_wnatable_data_row(row: List[str]) -> bool:
    """
    Ignore les lignes vides et les lignes techniques (séparateurs "---",
    lignes sans code ou sans intitulé exploitables).
    """
    cells = [c.strip() for c in row]
    if not any(cells):
        return False
    if all(c in ("", "---") for c in cells):
        return False

    code = cells[0] if len(cells) > 0 else ""
    label = cells[1] if len(cells) > 1 else ""
    return bool(code) and bool(label)


def _format_wnatable_entry(row: List[str]) -> Optional[str]:
    """
    Formate une ligne de données WNATABLE (Code ; Intitulé ; Abréviation) en
    fiche enrichie de synonymes de formulation, alignée sur le même modèle
    que les CSV code/description classiques.
    """
    cells = [c.strip() for c in row]
    code = cells[0].upper() if len(cells) > 0 else ""
    label = cells[1] if len(cells) > 1 else ""
    abbreviation = cells[2] if len(cells) > 2 else ""

    if not code or not label:
        return None

    lines = [
        f"Code Sage X3 : {code}",
        "",
        "Nom officiel :",
        label,
    ]
    if abbreviation:
        lines += ["", "Abréviation :", abbreviation]

    lines += [
        "",
        "Ce code correspond à une table Sage X3.",
        "",
        "Questions auxquelles cette entrée répond :",
        "",
        f"Que signifie {code} ?",
        "",
        f"C'est quoi {code} ?",
        "",
        f"Définition de {code}",
        "",
        f"Explique {code}",
        "",
        f"A quoi sert {code} ?",
        "",
        f"Code {code}",
        "",
        f"Table {code}",
    ]
    return "\n".join(lines)


def _load_wnatable_csv(path: Path) -> str:
    """
    Charge un export Sage X3 de la table WNATABLE.

    Contrairement à un CSV standard, ce format contient plusieurs lignes de
    métadonnées techniques avant les données utiles. On localise le début
    des données via le marqueur de colonnes "C01;C02;C03", puis chaque ligne
    (Code ; Intitulé ; Abréviation) est transformée en fiche riche — même
    format que les CSV code/description classiques — afin de bénéficier du
    même pipeline en aval (un chunk par code, recherche exacte par code).

    Si le marqueur de colonnes n'est pas trouvé (fichier ne correspondant pas
    au format attendu malgré son nom), on se rabat sur le loader générique
    plutôt que de renvoyer un contenu vide.
    """
    try:
        rows = _read_delimited_rows(path, "utf-8-sig")
    except UnicodeDecodeError:
        logger.warning(
            f"Encodage UTF-8 impossible pour {path.name}. Tentative avec latin-1."
        )
        rows = _read_delimited_rows(path, "latin-1")

    data_start = _find_wnatable_data_start(rows)
    if data_start is None:
        logger.warning(
            f"Format WNATABLE non reconnu pour {path.name} : marqueur de "
            "colonnes 'C01;C02;C03' introuvable. Repli sur le loader CSV générique."
        )
        return _load_standard_csv(path)

    entries = [
        entry
        for row in rows[data_start:]
        if _is_wnatable_data_row(row)
        for entry in [_format_wnatable_entry(row)]
        if entry
    ]

    content = "\n\n---\n\n".join(entries)
    logger.info(f"CSV WNATABLE chargé : {path.name} ({len(entries)} codes détectés)")
    return content


def _load_csv(path: Path) -> str:
    """
    Point d'entrée unique pour tous les fichiers .csv (utilisé par
    LoaderRegistry). Distribue vers le loader WNATABLE quand le nom de
    fichier correspond, sinon vers le loader CSV standard.
    """
    if _is_wnatable_file(path):
        return _load_wnatable_csv(path)
    return _load_standard_csv(path)



def _load_pdf(path: Path) -> str:
    import PyPDF2

    with open(path, "rb") as f:
        reader = PyPDF2.PdfReader(f)
        return "\n".join(page.extract_text() or "" for page in reader.pages)


def _load_docx(path: Path) -> str:
    import docx

    document = docx.Document(path)
    return "\n".join(para.text for para in document.paragraphs)


# Enregistrement des chargeurs de fichiers dans le registre
LoaderRegistry.register(".txt", _load_text)
LoaderRegistry.register(".md", _load_text)
LoaderRegistry.register(".pdf", _load_pdf)
LoaderRegistry.register(".docx", _load_docx)
LoaderRegistry.register(".csv", _load_csv)


class DocumentLoader:
    def __init__(self, docs_path: Optional[str] = None):
        self.docs_path = Path(docs_path or RAG_DOCS_DIR)

    def load_all(self) -> List[Document]:
        documents: List[Document] = []
        if not self.docs_path.exists():
            logger.warning(f"Répertoire docs introuvable : {self.docs_path}")
            return documents

        for file_path in self.docs_path.rglob("*"):
            loader = LoaderRegistry.get(file_path.suffix)
            if loader is None:
                continue
            try:
                content = loader(file_path)
                if content and content.strip():
                    meta = self._extract_metadata(file_path, content)
                    documents.append(
                        Document(
                            source=str(file_path.relative_to(self.docs_path)),
                            content=content.strip(),
                            filename=file_path.name,
                            title=meta.get("title"),
                            doc_type=meta.get("doc_type"),
                            version=meta.get("version"),
                        )
                    )
                    logger.info(f"Document chargé : {file_path.name}")
            except Exception as e:
                logger.error(f"Échec chargement {file_path} : {e}")

        return documents

    def _extract_metadata(self, path: Path, content: str) -> Dict[str, Optional[str]]:
        meta: Dict[str, Optional[str]] = {
            "title": None,
            "doc_type": None,
            "version": None,
        }
        suffix = path.suffix.lower()

        if suffix in (".txt", ".md"):
            lines = content.splitlines()
            for line in lines[:10]:
                line_stripped = line.strip()
                if line_stripped.startswith("# "):
                    meta["title"] = line_stripped[2:].strip()
                    break
                elif line_stripped and not meta["title"] and len(line_stripped) < 100:
                    meta["title"] = line_stripped
                    break

        if suffix == ".pdf":
            try:
                import PyPDF2

                with open(path, "rb") as f:
                    reader = PyPDF2.PdfReader(f)
                    info = reader.metadata
                    if info and info.title:
                        meta["title"] = info.title
            except Exception:
                pass

        if suffix == ".csv" and content.startswith("Code Sage X3 :"):
            meta["doc_type"] = "code_reference"

        name_lower = path.name.lower()
        if meta["doc_type"] is None:
            if "guide" in name_lower:
                meta["doc_type"] = "guide"
            elif "manuel" in name_lower:
                meta["doc_type"] = "manuel"
            elif "procedure" in name_lower or "procédure" in name_lower:
                meta["doc_type"] = "procedure"
            elif "configuration" in name_lower or "parametrage" in name_lower:
                meta["doc_type"] = "configuration"

        version_match = re.search(r"v?(\d+\.\d+(?:\.\d+)?)", path.name)
        if version_match:
            meta["version"] = version_match.group(1)

        return meta