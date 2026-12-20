# /// script
# requires-python = ">=3.10,<3.15"
# dependencies = ["markitdown[docx,pptx,xlsx,pdf]>=0.1.7,<0.2", "lxml<6.2", "pypdfium2>=4,<6", "pillow>=10,<14"]
# ///
"""Convertit un document (PDF, DOCX, PPTX, XLSX, image) en Markdown, en local.

Les images sont extraites dans <sortie>/attachments/ et liées en relatif.
Un dossier donne tous ses documents convertibles. Deux documents de même nom
(rapport.pdf, rapport.docx) donnent rapport-pdf.md et rapport-docx.md : rien
n'est écrasé.
Affiche un rapport JSON sur la sortie standard.

Usage :
    uv run scripts/convert.py FICHIER|DOSSIER [...] [--out DOSSIER] [--engine auto|markitdown|docling]
        [--triage TRI.json [--domains a,b]] [--no-clean] [--no-image-vision] [--skip-existing] [--jobs N]
        [--language fr]
        [--quiet]

Moteurs :
    markitdown  rapide, bon sur Office et les PDF simples (défaut en auto)
    docling     PDF scannés (OCR) ou riches en tableaux ; lancé via `uvx`
                s'il n'est pas installé (premier lancement long : ~2 Go)

L'OCR de Docling passe par Tesseract installé en local, jamais par son
choix automatique : RapidOCR, qu'il prend par défaut, télécharge ses modèles
depuis ModelScope (modelscope.cn). Sans Tesseract, Docling tourne sans OCR et
les pages scannées vont à la vision.

Une vidéo ou un enregistrement audio passe par video.py (flux réseau filtrés,
transcription Whisper locale, images clés pour la vision), jamais par Docling
ni MarkItDown, qui téléchargeraient des modèles ou enverraient le son à un
service en ligne.

Les flux réseau du script, de Docling et de video.py sont limités aux hôtes
identifiés (model_store.guard_network : model-sources.json,
MYSKILLS_ALLOWED_HOSTS, proxy, machine locale) ; un autre flux, par exemple
vers ModelScope, est refusé et listé dans `warnings`.

Avec --triage, classify.py applique le tri rendu par un sous-agent de niveau
simple (classify.py --candidates) : type et domaine sont ajoutés au rapport,
et un PDF riche en tableaux ou en colonnes part sur Docling en mode auto.

Un PDF converti par MarkItDown est nettoyé (lignes d'un même paragraphe
réunies, césures recollées, en-têtes et pieds de page répétés retirés à
partir de 3 pages) ; ce que le script ne peut pas trancher (titres probables,
mots peut-être coupés) va dans `hints`, avec le numéro de ligne. --no-clean
désactive ce nettoyage.

Avant de choisir le moteur, le script fait l'inventaire du PDF (pypdfium2) :
pages scannées, images notables (hors petites images et logo répété sur
3 pages ou plus) et pages dessinées en vectoriel (schéma, calendrier, plan :
beaucoup de tracés, aucune image). MarkItDown ne lit que le texte d'un PDF :
le script extrait lui-même les images dans <sortie>/attachments/ et les
place sous le texte qui les précède dans la page. Une page dessinée est
rendue en PNG dans attachments/, placée de même avec un marqueur
<!-- vision --> et listée dans `vision_pages`. La validation compare ensuite
le Markdown au PDF : une image du PDF non référencée est une erreur.

Chaque image extraite d'un document (PDF, Word, PowerPoint...) reçoit un
marqueur <!-- vision --> et va dans `vision_pages` : l'agent en transcrit le
texte et décrit ce qu'elle montre, pour que son contenu soit cherchable.
Une petite image (icône) ou une image déjà vue est ignorée.
--no-image-vision garde les images liées sans les confier à la vision.

Les pages à transcrire par vision (scannées, sans OCR) sont rendues en PNG
dans <sortie>/.myskills-tmp/<nom>-pages/ et listées dans `vision_pages` :
seules ces images sont à ouvrir.

Avec --skip-existing, un document dont le Markdown existe déjà et est plus
récent que lui n'est pas reconverti : les corrections faites dessus restent.

Les documents d'un lot se convertissent en parallèle (--jobs, par défaut
jusqu'à 4) ; Docling, qui occupe déjà tous les cœurs, garde un document à la
fois. Le rapport suit l'ordre des documents.

L'avancement s'affiche sur la sortie d'erreur, le rapport JSON restant seul
sur la sortie standard : une ligne au début et à la fin de chaque document
(moteur, pages, durée), puis toutes les 30 secondes une ligne par document
encore en cours, avec son étape et le temps écoulé. Un traitement long se
distingue ainsi d'un traitement bloqué. --quiet n'affiche rien.

Chaque Markdown produit est vérifié comme par validate.py : le résultat est
dans `validation` du rapport, inutile de lancer validate.py juste après.
"""

import argparse
import base64
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from validate import MIN_IMAGE_PX, check, count, pages_text, pdf_inventory

LIB = Path(__file__).resolve().parent / "lib"
sys.path.insert(0, str(LIB))
from script_report import print_report  # noqa: E402
from skill_paths import require_module  # noqa: E402

model_store = require_module("check-prerequisites", "lib/model_store.py")

OFFICE = {".docx", ".pptx", ".xlsx", ".xls", ".doc", ".ppt"}
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
# Vidéo et audio : confiés à video.py (flux filtrés, modèles locaux épinglés).
MEDIA = {".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm", ".wmv",
         ".m4a", ".mp3", ".wav", ".ogg", ".flac", ".aac", ".wma"}
VIDEO_SCRIPT = Path(__file__).with_name("video.py")
# Langues OCR de Tesseract essayées, dans l'ordre (fichiers .traineddata).
OCR_LANGS = ("fra", "eng")
# Documents pris dans un dossier passé en argument.
CONVERTIBLE = OFFICE | IMAGES | MEDIA | {".pdf", ".html", ".htm", ".csv", ".epub"}
# En dessous de ce nombre de caractères, une page PDF est considérée scannée.
MIN_CHARS_PER_PAGE = 30
# Côté le plus long d'une page rendue pour la vision : au-delà, le modèle la
# réduit de toute façon, et chaque pixel en plus coûte des tokens.
VISION_MAX_PX = 1568
MAX_HINTS = 40
CLASSIFY = Path(__file__).with_name("classify.py")
# Secondes entre deux lignes « en cours » d'un document long.
HEARTBEAT = 30
DATA_URI = re.compile(r"!\[([^\]]*)\]\(data:image/([a-zA-Z0-9.+-]+);base64,([^)]+)\)")


# pdfium n'est pas sûr entre threads : un document PDF lu à la fois (inventaire, images, rendu).
PDFIUM = threading.Lock()


def text_lines(text: str) -> list[str]:
    return [line.strip() for line in text.replace("\r", "\n").split("\n") if line.strip()]


def image_anchor(page, top: float) -> tuple[str, bool]:
    """Ligne de texte après laquelle placer une image : la dernière au-dessus d'elle,
    sinon la première de la page, avant laquelle la placer (False)."""
    textpage = page.get_textpage()
    width, height = page.get_size()
    above = text_lines(textpage.get_text_bounded(0, top, width, height))
    if above:
        return above[-1], True
    below = text_lines(textpage.get_text_range())
    return (below[0], False) if below else ("", True)


def place_blocks(markdown: str, blocks: list[tuple[str, bool, str]]) -> str:
    """Insère chaque bloc (Markdown d'une image) après ou avant la ligne qui contient son
    ancre, cherchée dans l'ordre des pages ; une ancre introuvable garde la position du bloc
    précédent (le premier : la fin du document)."""
    cursor, found = None, False
    pieces: list[tuple[int, str]] = []
    for anchor, after, block in blocks:
        start = cursor or 0
        position = -1
        for snippet in (anchor[:40], anchor[-40:]):
            if len(snippet) >= 8:
                position = markdown.find(snippet, start)
                if position >= 0:
                    break
        if position >= 0:
            if after:
                end = markdown.find("\n", position)
                cursor = len(markdown) if end < 0 else end
            else:
                cursor = markdown.rfind("\n", 0, position) + 1
            found = True
        elif cursor is None:
            cursor = len(markdown)
        pieces.append((cursor, f"\n\n{block}\n\n" if after or not found else f"{block}\n\n"))
    out, last = [], 0
    for position, text in pieces:
        out += [markdown[last:position], text]
        last = position
    out.append(markdown[last:])
    return re.sub(r"\n{3,}", "\n\n", "".join(out))


def pdf_images(inventory: dict, attachments: Path, stem: str, start: int,
               extract: bool) -> tuple[list[tuple[str, bool, str]], list[str]]:
    """Blocs Markdown des images du PDF (extraites si `extract`) et des pages dessinées
    (rendues en PNG), avec leur ancre ; chemins des pages rendues, pour la vision."""
    document = inventory["document"]
    entries = [(image["page"], -image["top"], "image", image) for image in inventory["images"]] if extract else []
    entries += [(number, 0.0, "page", None) for number in inventory["drawn_pages"]]
    blocks, rendered, number = [], [], start
    if entries:
        attachments.mkdir(parents=True, exist_ok=True)
    for page_number, _, kind, image in sorted(entries, key=lambda e: (e[0], e[2] == "page", e[1])):
        page = document[page_number - 1]
        if kind == "image":
            number += 1
            base = attachments / f"{stem}-{number}"
            try:
                image["object"].extract(base, fb_format="png")
                name = next(attachments.glob(f"{base.name}.*")).name
            except Exception:  # noqa: BLE001 - format que pdfium ne sait pas extraire : rendu
                name = f"{base.name}.png"
                image["object"].get_bitmap(render=True).to_pil().save(attachments / name)
            anchor, after = image_anchor(page, image["top"])
            blocks.append((anchor, after, f"![Image page {page_number}](attachments/{name})"))
        else:
            name = f"{stem}-page-{page_number}.png"
            scale = min(2.0, VISION_MAX_PX / max(page.get_size()))
            page.render(scale=scale).to_pil().save(attachments / name)
            rendered.append(str(attachments / name))
            lines = text_lines(page.get_textpage().get_text_range())
            blocks.append((lines[-1] if lines else "", True,
                           f"![Page {page_number} (dessin)](attachments/{name})\n\n"
                           f"<!-- vision : page {page_number} dessinée en vectoriel (schéma, calendrier, "
                           "plan...) : transcrire ou décrire ici son contenu -->"))
    return blocks, rendered


def extract_data_uris(markdown: str, attachments: Path, stem: str) -> tuple[str, int]:
    """Remplace les images base64 par des fichiers dans attachments/."""
    count = 0

    def save(match: re.Match) -> str:
        nonlocal count
        count += 1
        alt, ext, data = match.groups()
        ext = {"jpeg": "jpg", "svg+xml": "svg"}.get(ext.lower(), ext.lower())
        name = f"{stem}-{count}.{ext}"
        attachments.mkdir(parents=True, exist_ok=True)
        (attachments / name).write_bytes(base64.b64decode(data))
        return f"![{alt or name}](attachments/{name})"

    return DATA_URI.sub(save, markdown), count


def promote_empty_headers(markdown: str) -> str:
    """Remplace un en-tête de tableau vide (fréquent avec Word) par la
    première ligne de données."""
    lines = markdown.split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        is_empty_header = (line.strip().startswith("|")
                           and not line.replace("|", "").strip()
                           and i + 2 < len(lines)
                           and set(lines[i + 1].replace("|", "").strip()) <= {"-", ":", " "}
                           and lines[i + 2].strip().startswith("|"))
        if is_empty_header:
            out += [lines[i + 2], lines[i + 1]]
            i += 3
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


def is_text(line: str) -> bool:
    """Ligne de texte courant : ni vide, ni titre, ni tableau, ni liste, ni image."""
    s = line.strip()
    return bool(s) and not re.match(r"^(#|\||[-*+•] |\d+[.)] |!\[|<!--|```|>)", s)


def heading_like(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 80 or re.search(r"[.,;:!?)]$", s):
        return False
    if re.match(r"^\d+(\.\d+)*[.)]?\s+[A-ZÀ-Ý]", s):  # titre numéroté : 1. Introduction, 2.3 Flux
        return len(s) <= 60
    return is_text(s) and (s[0].isupper() or s[0].isdigit())


def clean_pdf_text(markdown: str, pages: int | None) -> tuple[str, list[str]]:
    """Nettoyage sûr d'un PDF converti par MarkItDown, et indices pour le reste."""
    lines = markdown.split("\n")
    # En-têtes et pieds de page : même ligne courte (chiffres ignorés) sur la plupart des pages.
    removed = set()
    if pages and pages >= 3:
        counts: dict[str, int] = {}
        for line in lines:
            if is_text(line) and len(line.strip()) <= 80:
                key = re.sub(r"\d+", "#", line.strip())
                counts[key] = counts.get(key, 0) + 1
        removed = {key for key, n in counts.items() if n >= max(3, pages * 0.6)}
    kept = [l for l in lines if not (is_text(l) and re.sub(r"\d+", "#", l.strip()) in removed)]

    widths = sorted(len(l.strip()) for l in kept if is_text(l))
    wide = widths[int(len(widths) * 0.9)] * 0.6 if widths else 0
    vocabulary = set(re.findall(r"\w+", " ".join(kept).lower()))
    out, hints = [], []
    for line in kept:
        previous = out[-1] if out else ""
        joinable = (is_text(previous) and is_text(line) and len(previous.strip()) >= wide
                    and not re.search(r"[.!?:]$", previous.strip()))
        if not joinable:
            # Une ligne vide entre un paragraphe et un tableau, pour que le tableau se rende.
            if previous.strip() and line.strip() and is_text(previous) != is_text(line) \
                    and (line.lstrip().startswith("|") or previous.lstrip().startswith("|")):
                out.append("")
            out.append(line.rstrip())
            continue
        head, tail = previous.rstrip(), line.strip()
        if re.search(r"\w-$", head) and tail[:1].islower():
            out[-1] = head[:-1] + tail  # césure
        elif re.search(r"\w$", head) and tail[:1].islower():
            left, right = re.search(r"(\w+)$", head).group(1), re.match(r"(\w+)", tail).group(1)
            if (left + right).lower() in vocabulary and left.lower() not in vocabulary:
                out[-1] = head + tail
            else:
                out[-1] = head + " " + tail
                hints.append(f"Ligne {len(out)} : mot peut-être coupé « {left} {right} »")
        else:
            out[-1] = head + " " + tail
    for number, line in enumerate(out, 1):
        if heading_like(line) and len(hints) < MAX_HINTS:
            hints.append(f"Ligne {number} : titre probable « {line.strip()} »")
    if removed:
        hints.insert(0, f"En-têtes ou pieds de page retirés : {', '.join(sorted(removed))}")
    return "\n".join(out), hints[:MAX_HINTS]


def render_pages(pdf: Path, numbers: list[int], folder: Path) -> list[str]:
    """Rend les pages demandées en PNG, côté le plus long limité à VISION_MAX_PX."""
    import pypdfium2 as pdfium

    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    with PDFIUM:
        document = pdfium.PdfDocument(str(pdf))
        for number in numbers:
            page = document[number - 1]
            scale = min(2.0, VISION_MAX_PX / max(page.get_size()))
            target = folder / f"page-{number}.png"
            page.render(scale=scale).to_pil().save(target)
            paths.append(str(target))
        document.close()
    return paths


IMAGE_LINE = re.compile(r"^!\[[^\]]*\]\((attachments/[^)\s]+)\)\s*$")
IMAGE_VISION = ("<!-- vision : image ci-dessus : transcrire son texte utile et décrire en une ou deux "
                "phrases ce qu'elle montre (schéma, capture, tableau, photo) -->")


def mark_images(markdown: str, out: Path) -> tuple[str, list[str]]:
    """Ajoute un marqueur <!-- vision --> sous chaque image extraite d'un document, pour que
    l'agent en lise le contenu ; ignore une image déjà marquée, petite (icône, puce) ou déjà
    vue (même fichier, même contenu). Renvoie le Markdown et les images à lire."""
    import hashlib

    from PIL import Image

    lines, out_lines, paths, seen = markdown.split("\n"), [], [], set()
    for i, line in enumerate(lines):
        out_lines.append(line)
        match = IMAGE_LINE.match(line.strip())
        if not match:
            continue
        following = next((l.strip() for l in lines[i + 1:] if l.strip()), "")
        image = out / match.group(1)
        if following.startswith("<!-- vision") or not image.is_file():
            continue
        try:
            with Image.open(image) as picture:
                small = min(picture.size) < MIN_IMAGE_PX
        except OSError:
            continue
        key = hashlib.sha1(image.read_bytes()).hexdigest()
        if small or key in seen:
            continue
        seen.add(key)
        out_lines += ["", IMAGE_VISION]
        paths.append(str(image))
    return "\n".join(out_lines), paths


def run_markitdown(path: Path) -> str:
    from markitdown import MarkItDown

    text = MarkItDown().convert(str(path), keep_data_uris=True).text_content
    return promote_empty_headers(text)


# Docling lancé derrière model_store.guard_network() : seuls les flux identifiés passent,
# les autres sont refusés et listés sur la sortie d'erreur (ligne MYSKILLS_BLOCKED).
DOCLING_GUARDED = (
    "import atexit, sys; sys.path.insert(0, sys.argv.pop(1)); import model_store; "
    "blocked = model_store.guard_network(); "
    "atexit.register(lambda: blocked and print('MYSKILLS_BLOCKED ' + ' '.join(blocked), file=sys.stderr)); "
    "from docling.cli.main import app; sys.argv[0] = 'docling'; app()")
BLOCKED_LINE = re.compile(r"^MYSKILLS_BLOCKED (.+)$", re.M)


# Version de Docling épinglée : ses modèles (DOCLING_MODELS) sont épinglés pour elle.
DOCLING_VERSION = "2.144.0"
# RapidOCR, dépendance de Docling, n'est jamais installé (AGENTS.md : il télécharge ses modèles depuis
# ModelScope ; Docling est réglé sur Tesseract) ; OpenCV, que Docling importe sans le déclarer (il venait
# avec RapidOCR), est ajouté en version sans interface.
DOCLING_OVERRIDES = Path(__file__).with_name("docling-overrides.txt")
# Dossier attendu par Docling (--artifacts-path) -> modèle de model-sources.json.
DOCLING_MODELS = {"docling-project--docling-layout-heron": "docling-layout-heron",
                  "docling-project--docling-models": "docling-tableformer"}


def docling_artifacts() -> Path:
    """Modèles de Docling depuis le cache vérifié : rien ne se télécharge pendant
    le run (model_store.ModelError s'il en manque un)."""
    return model_store.linked_tree("docling", DOCLING_MODELS)


def docling_command() -> tuple[list[str] | None, bool]:
    """Commande Docling, et si ses flux réseau sont filtrés (uvx) ou non (docling installé seul)."""
    if shutil.which("uvx"):
        guard = str(Path(model_store.__file__).parent)  # lib/ de check-prerequisites, où vit model_store
        return ["uvx", "--from", f"docling=={DOCLING_VERSION}", "--overrides", str(DOCLING_OVERRIDES),
                "--with", "opencv-python-headless", "python", "-c", DOCLING_GUARDED, guard], True
    if shutil.which("docling"):
        return ["docling"], False
    return None, False


def tesseract_langs() -> list[str]:
    """Langues de OCR_LANGS installées pour Tesseract ; vide sans Tesseract."""
    if not shutil.which("tesseract"):
        return []
    try:
        listed = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                                text=True, encoding="utf-8", timeout=30).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return []
    return [lang for lang in OCR_LANGS if lang in listed]


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def failure_line(text: str) -> str:
    """Message utile d'une erreur : sans couleurs ; dans un cadre (Typer, Rich),
    le contenu du dernier cadre, sinon la dernière ligne."""
    lines = [ANSI.sub("", line).rstrip() for line in text.splitlines()]
    tops = [i for i, line in enumerate(lines) if line.lstrip().startswith("╭")]
    if tops:
        inner = []
        for line in lines[tops[-1] + 1:]:
            if line.lstrip().startswith("╰"):
                break
            inner.append(line.strip(" │"))
        message = " ".join(" ".join(inner).split())
        if message:
            return message
    lines = [line.strip() for line in lines if line.strip()]
    return lines[-1] if lines else "erreur inconnue"


def docling_ocr_args() -> list[str]:
    """OCR de Docling : Tesseract local, sinon aucun. Jamais le choix
    automatique, qui prend RapidOCR et télécharge ses modèles sur ModelScope."""
    langs = tesseract_langs()
    if not langs:
        return ["--no-ocr"]
    # « tesseract » est le moteur Tesseract en ligne de commande de Docling
    # (« tesserocr » serait la liaison Python, non installée).
    return ["--ocr-engine", "tesseract", "--ocr-lang", ",".join(langs)]


# Docling prend déjà tous les cœurs et beaucoup de mémoire : un document à la fois.
DOCLING_SLOT = threading.Semaphore(1)
# La transcription aussi : une vidéo à la fois.
MEDIA_SLOT = threading.Semaphore(1)


def run_docling(path: Path, attachments: Path, stem: str, warnings: list[str]) -> tuple[str, int]:
    command, guarded = docling_command()
    if command is None:
        raise RuntimeError("Docling introuvable : installez uv (uvx), ou Docling (uv tool install docling).")
    try:
        artifacts = docling_artifacts()
    except model_store.ModelError as error:
        raise RuntimeError(f"Docling : {error}") from error
    if not guarded:
        warnings.append("Docling lancé sans filtre des flux réseau (uvx absent)")
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1",
               "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        done = subprocess.run(command + [str(path), "--to", "md", "--image-export-mode",
                                         "referenced", *docling_ocr_args(), "--artifacts-path", str(artifacts),
                                         "--output", tmp],
                              capture_output=True, text=True, encoding="utf-8", env=env)
        for line in BLOCKED_LINE.findall(done.stderr or ""):
            warnings.append(f"Flux non identifiés refusés (Docling) : {line.strip()}")
        done.check_returncode()
        tmp_dir = Path(tmp)
        markdown = next(tmp_dir.glob("*.md")).read_text(encoding="utf-8")
        count = 0
        for image in sorted(p for p in tmp_dir.rglob("*") if p.suffix.lower() in IMAGES):
            count += 1
            name = f"{stem}-{count}{image.suffix.lower()}"
            attachments.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image, attachments / name)
            relative = image.relative_to(tmp_dir).as_posix()
            markdown = markdown.replace(relative, f"attachments/{name}")
    return markdown, count


def run_classifier(files: list[Path], triage: Path, domains: str | None) -> tuple[dict, str | None]:
    """Lance classify.py dans son propre environnement ; un tri invalide est rendu en avertissement."""
    command = (["uv", "run", "--quiet", str(CLASSIFY)] if shutil.which("uv")
               else [sys.executable, str(CLASSIFY)])
    command += [str(f) for f in files] + ["--triage", str(triage)] + (["--domains", domains] if domains else [])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    try:
        report = json.loads(result.stdout)
        reports = report["results"]
    except (json.JSONDecodeError, KeyError, TypeError):
        lines = (result.stderr or "sortie vide").strip().splitlines()
        return {}, f"Classification impossible : {lines[-1][:300] if lines else '?'}"
    problem = "Tri non appliqué : " + " ; ".join(report["errors"])[:400] if not reports and report.get("errors") else None
    return {Path(r["input"]).resolve(): r for r in reports if "error" not in r}, problem


def unique_stems(files: list[Path]) -> dict[Path, str]:
    """Nom de sortie de chaque document : son nom sans extension, suivi de
    l'extension (rapport-pdf) quand deux documents du lot portent le même nom,
    pour qu'aucun Markdown ni aucune image n'en écrase un autre. Comparaison sans
    casse, comme sous Windows et macOS."""
    stems: dict[Path, str] = {}
    taken: set[str] = set()
    counts: dict[str, int] = {}
    for path in files:
        counts[path.stem.lower()] = counts.get(path.stem.lower(), 0) + 1
    for path in files:
        stem = path.stem if counts[path.stem.lower()] == 1 else f"{path.stem}-{path.suffix[1:].lower()}"
        base, number = stem, 2
        while stem.lower() in taken:
            stem, number = f"{base}-{number}", number + 1
        taken.add(stem.lower())
        stems[path] = stem
    return stems


def expand(paths: list[Path], out: Path) -> list[Path]:
    """Un dossier donne ses documents convertibles (sous-dossiers compris, hors
    Markdown, dossiers cachés et dossier de sortie)."""
    files = []
    for path in paths:
        if path.is_dir():
            files += sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in CONVERTIBLE
                            and not any(part.startswith(".") for part in p.relative_to(path).parts)
                            and out not in p.resolve().parents)
        else:
            files.append(path)
    return list(dict.fromkeys(files))


def run_video(path: Path, out: Path, stem: str, language: str | None) -> dict:
    """Vidéo ou audio : video.py, dans son propre environnement ; une à la fois."""
    command = (["uv", "run", "--quiet", str(VIDEO_SCRIPT)] if shutil.which("uv")
               else [sys.executable, str(VIDEO_SCRIPT)])
    command += [str(path), "--out", str(out), "--stem", stem] + (["--language", language] if language else [])
    with MEDIA_SLOT:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        lines = (result.stderr or "sortie vide").strip().splitlines()
        raise RuntimeError(f"video.py : {lines[-1][:300] if lines else '?'}") from None
    if report["results"]:
        if "error" in report["results"][0]:
            raise RuntimeError(report["results"][0]["error"])
        report["results"][0]["warnings"] += report["warnings"]
        return report["results"][0]
    raise RuntimeError("; ".join(report["errors"]) or "video.py sans résultat")


def duration(seconds: float) -> str:
    """Durée lisible : 42 s, 3 min 05 s, 1 h 02 min."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {seconds:02d} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


class Progress:
    """Avancement du lot sur la sortie d'erreur (la sortie standard ne porte que
    le rapport JSON) : début et fin de chaque document, et toutes les HEARTBEAT
    secondes une ligne par document encore en cours, avec son étape."""

    def __init__(self, files: list[Path], enabled: bool = True, every: float = HEARTBEAT):
        self.enabled, self.every = enabled, every
        # Clé : chemin absolu, celui que reçoit convert().
        self.index = {path.resolve(): f"[{number}/{len(files)}] {path.name}"
                      for number, path in enumerate(files, 1)}
        self.total, self.done = len(files), 0
        self.running: dict[Path, tuple[str, float]] = {}
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.started = time.monotonic()
        self.thread = threading.Thread(target=self.beat, daemon=True)

    def say(self, text: str) -> None:
        if self.enabled:
            print(text, file=sys.stderr, flush=True)

    def __enter__(self) -> "Progress":
        if self.enabled and self.total:
            self.thread.start()
        return self

    def __exit__(self, *_) -> None:
        self.stop.set()

    def step(self, path: Path, label: str, show: bool = True) -> None:
        """Étape en cours d'un document (Docling, MarkItDown...) ; show=False
        la note sans l'afficher (lancement : la ligne suivante le dit)."""
        path = path.resolve()
        with self.lock:
            start = self.running.get(path, ("", time.monotonic()))[1]
            self.running[path] = (label, start)
        if show:
            self.say(f"{self.index.get(path, path.name)} : {label}")

    def finish(self, path: Path, outcome: str) -> None:
        path = path.resolve()
        with self.lock:
            start = self.running.pop(path, ("", time.monotonic()))[1]
            self.done += 1
            done = self.done
        self.say(f"{self.index.get(path, path.name)} : {outcome} en {duration(time.monotonic() - start)} "
                 f"({done}/{self.total} traités)")

    def beat(self) -> None:
        while not self.stop.wait(self.every):
            now = time.monotonic()
            with self.lock:
                running = sorted(self.running.items(), key=lambda item: item[1][1])
            for path, (label, start) in running:
                self.say(f"{self.index.get(path, path.name)} : toujours en cours, {label}, "
                         f"depuis {duration(now - start)}")


# Avancement du lot en cours ; aucun en dehors de main() (appel direct de convert()).
PROGRESS = Progress([], enabled=False)


def convert(path: Path, out: Path, engine: str, classification: dict | None = None,
            clean: bool = True, stem: str | None = None, language: str | None = None,
            read_images: bool = True) -> dict:
    suffix = path.suffix.lower()
    stem = stem or path.stem
    attachments = out / "attachments"
    report = {"input": str(path), "output": str(out / f"{stem}.md"),
              "type": None, "engine": None, "pages": None, "images": 0,
              "needs_vision": False, "warnings": []}
    if classification:
        report["classification"] = {key: classification[key] for key in
                                    ("type", "domaine", "tables", "engine", "method", "warnings")}

    if suffix in MEDIA:
        PROGRESS.step(path, "transcription locale (video.py, une à la fois)")
        return run_video(path, out, stem, language)
    if suffix in IMAGES:
        report["type"], report["engine"] = "image", "copie"
        attachments.mkdir(parents=True, exist_ok=True)
        image = f"{stem}{suffix}"
        shutil.copy2(path, attachments / image)
        markdown = (f"# {path.stem}\n\n![{path.stem}](attachments/{image})\n\n"
                    "<!-- vision : transcrire ici le contenu de l'image -->\n")
        report["images"], report["needs_vision"] = 1, True
        report["vision_pages"] = [str(attachments / image)]
    else:
        profile = {"pages": None, "scanned_pages": [], "images": [], "drawn_pages": []}
        if suffix == ".pdf":
            report["type"] = "pdf"
            PROGRESS.step(path, "inventaire du PDF (texte, images, pages dessinées)")
            with PDFIUM:
                profile = pdf_inventory(path)
                profile.pop("document").close()
            report["pages"] = profile["pages"]
            if profile["scanned_pages"]:
                report["warnings"].append(
                    f"Pages sans texte (scannées ?) : {profile['scanned_pages']}")
                ocr = bool(tesseract_langs())
                if engine == "auto" and ocr:
                    engine = "docling"
                elif not ocr:
                    report["warnings"].append(
                        "OCR local absent (Tesseract) : pages scannées à transcrire par la vision")
                    report["needs_vision"] = True
            if engine == "auto" and classification and classification["engine"] == "docling":
                report["warnings"].append(
                    "Tableaux ou colonnes d'après le tri : Docling")
                engine = "docling"
        elif suffix in OFFICE:
            report["type"] = "office"
        else:
            report["type"] = "autre"
        if engine == "auto":
            engine = "markitdown"

        pages = f"{count(report['pages'], 'page')}, " if report["pages"] else ""
        if engine == "docling":
            PROGRESS.step(path, f"{pages}en attente de Docling (un document à la fois)")
            try:
                with DOCLING_SLOT:
                    PROGRESS.step(path, f"{pages}Docling" + (" avec OCR" if tesseract_langs() else ""))
                    markdown, report["images"] = run_docling(path, attachments, stem, report["warnings"])
            except (RuntimeError, subprocess.CalledProcessError) as error:
                last = failure_line(getattr(error, "stderr", "") or str(error))
                report["warnings"].append(f"Docling a échoué, repli sur MarkItDown : {last[:300]}")
                engine = "markitdown"
        if engine == "markitdown":
            PROGRESS.step(path, f"{pages}MarkItDown")
            markdown, report["images"] = extract_data_uris(run_markitdown(path), attachments, stem)
            if report["type"] == "pdf" and profile["scanned_pages"]:
                report["needs_vision"] = True
        if report["type"] == "pdf" and (profile["drawn_pages"] or profile["images"]):
            # MarkItDown ne lit que le texte d'un PDF : ses images et ses pages dessinées sont
            # extraites ici ; Docling extrait déjà les images, pas les pages dessinées.
            PROGRESS.step(path, "extraction des images et rendu des pages dessinées")
            with PDFIUM:
                inventory = pdf_inventory(path)
                blocks, drawn = pdf_images(inventory, attachments, stem, report["images"],
                                           extract=engine == "markitdown")
                inventory["document"].close()
            markdown = place_blocks(markdown, blocks)
            report["images"] += len(blocks)
            if drawn:
                report["needs_vision"] = True
                report["vision_pages"] = drawn
                report["warnings"].append(
                    f"Dessin vectoriel rendu en image ({pages_text(profile['drawn_pages'])}) : "
                    "à transcrire ou décrire par vision au marqueur <!-- vision -->")
        if profile.get("repeated"):
            report["warnings"].append(
                "Non extraites car répétées sur 3 pages ou plus (logo, en-tête) : "
                + count(profile["repeated"], "image"))
        if engine == "markitdown":
            if report["type"] == "pdf" and clean:
                markdown, report["hints"] = clean_pdf_text(markdown, report["pages"])
        report["engine"] = engine
        if read_images:
            markdown, images = mark_images(markdown, out)
            if images:
                report["needs_vision"] = True
                report["vision_pages"] = report.get("vision_pages", []) + images

    if len(markdown.strip()) < 20:
        report["warnings"].append("Résultat presque vide : document scanné ou protégé ?")
        report["needs_vision"] = True
        profile["scanned_pages"] = list(range(1, (report["pages"] or 0) + 1))
    if report["type"] == "pdf" and report["needs_vision"] and profile["scanned_pages"]:
        PROGRESS.step(path, f"rendu de {count(len(profile['scanned_pages']), 'page')} pour la vision")
        report["vision_pages"] = report.get("vision_pages", []) + render_pages(
            path, profile["scanned_pages"], out / ".myskills-tmp" / f"{stem}-pages")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{stem}.md", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown.rstrip() + "\n")
    if report["type"] == "pdf":
        with PDFIUM:
            result = check(out / f"{stem}.md", obsidian=False, source=path)
    else:
        result = check(out / f"{stem}.md", obsidian=False)
    report["validation"] = {key: result[key] for key in ("ok", "errors", "warnings")}
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path, help="documents ou dossiers")
    parser.add_argument("--out", type=Path, default=Path("."))
    parser.add_argument("--engine", choices=["auto", "markitdown", "docling"], default="auto")
    parser.add_argument("--triage", type=Path,
                        help="tri des documents rendu par un sous-agent (classify.py --candidates)")
    parser.add_argument("--domains", help="avec --triage : domaines permis, séparés par des virgules")
    parser.add_argument("--skip-existing", action="store_true",
                        help="ne pas reconvertir un document dont le Markdown est plus récent")
    parser.add_argument("--no-clean", action="store_true",
                        help="ne pas nettoyer le texte des PDF (paragraphes, césures, en-têtes)")
    parser.add_argument("--no-image-vision", action="store_true",
                        help="ne pas confier à la vision les images extraites d'un document (seulement liées)")
    parser.add_argument("--language", help="vidéo ou audio : langue parlée (fr, en...) ; défaut : détectée")
    parser.add_argument("--quiet", action="store_true",
                        help="ne pas afficher l'avancement sur la sortie d'erreur")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1),
                        help="documents convertis en même temps (défaut : jusqu'à 4 ; 1 : un par un)")
    args = parser.parse_args()
    network_warnings: list[str] = []
    model_store.guard_network(network_warnings)

    reports, failed = [], False
    files = expand(args.files, args.out.resolve())
    stems = unique_stems(files)
    global PROGRESS
    PROGRESS = progress = Progress(files, enabled=not args.quiet)
    jobs = max(1, args.jobs)
    progress.say(f"Conversion de {count(len(files), 'document')}"
                 f"{f', {min(jobs, len(files))} à la fois' if len(files) > 1 else ''} ; "
                 f"une ligne toutes les {HEARTBEAT} s par document long")
    classifications, classify_warning = {}, None
    if args.triage:
        existing = [path.resolve() for path in files
                    if path.is_file() and path.suffix.lower() not in IMAGES | MEDIA]
        if existing:
            progress.say(f"Tri de {count(len(existing), 'document')} (classify.py)")
            classifications, classify_warning = run_classifier(existing, args.triage, args.domains)
    def one(path: Path) -> tuple[dict, bool]:
        """Rapport d'un document et s'il a échoué, avec son avancement."""
        progress.step(path, "lancé", show=False)
        report, failed = convert_one(path)
        if failed:
            progress.finish(path, f"ÉCHEC ({report['error'][:120]})")
        elif report.get("skipped"):
            progress.finish(path, "ignoré (Markdown plus récent)")
        else:
            details = [report.get("engine") or "", count(report["pages"], "page") if report.get("pages") else "",
                       count(report["images"], "image") if report.get("images") else "",
                       "vision à faire" if report.get("needs_vision") else ""]
            progress.finish(path, "converti (" + ", ".join(d for d in details if d) + ")")
        return report, failed

    def convert_one(path: Path) -> tuple[dict, bool]:
        if not path.is_file():
            return {"input": str(path), "error": "Fichier introuvable"}, True
        target = args.out.resolve() / f"{stems[path]}.md"
        if args.skip_existing and target.is_file() and target.stat().st_mtime >= path.stat().st_mtime:
            return {"input": str(path), "output": str(target), "skipped": True}, False
        try:
            report = convert(path.resolve(), args.out.resolve(), args.engine,
                             classifications.get(path.resolve()), not args.no_clean, stems[path],
                             args.language, not args.no_image_vision)
            if stems[path] != path.stem:
                report["warnings"].append(f"Nom déjà pris dans le lot : écrit sous {stems[path]}.md")
            return report, False
        except Exception as error:  # noqa: BLE001 - le rapport doit lister chaque échec
            return {"input": str(path), "error": f"{type(error).__name__}: {error}"}, True

    with progress, concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for report, error in pool.map(one, files):
            reports.append(report)
            failed = failed or error
    failures = sum(1 for report in reports if "error" in report)
    progress.say(f"Terminé en {duration(time.monotonic() - progress.started)} : "
                 f"{len(reports) - failures} sur {len(reports)} sans erreur")
    print_report(reports, warnings=([classify_warning] if classify_warning else []) + network_warnings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
