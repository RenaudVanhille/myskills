# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdfium2>=4,<6"]
# ///
"""Vérifie un fichier Markdown issu d'une conversion.

Erreurs (code de sortie 1) : fichier vide, image ou lien local introuvable,
tableau mal formé, image restée en base64.
Avertissements : aucun titre, saut de niveau de titre, en-tête de tableau
vide, contenu à transcrire par vision, frontmatter absent (avec --obsidian).

Avec --obsidian, vérifie aussi les embeds `![[...]]` (erreur s'ils sont
introuvables) et les wikilinks `[[...]]` (avertissement), en cherchant dans
--vault ou, à défaut, dans le dossier de la note.

Avec --source DOCUMENT.pdf (un seul Markdown), compare le Markdown au PDF
d'origine : erreur s'il référence moins d'images que le PDF n'en contient
(images notables et pages dessinées en vectoriel, voir pdf_inventory) ;
convert.py fait ce contrôle sur chaque PDF qu'il convertit.

Avec --quiet, seuls les fichiers qui ont une erreur ou un avertissement sont
listés : utile sur un lot.

Usage : uv run scripts/validate.py FICHIER.md [...] [--obsidian] [--vault DOSSIER]
    [--source DOCUMENT.pdf] [--quiet]
"""

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from script_report import print_report  # noqa: E402

LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^(#{1,6})\s+\S")
FENCE = re.compile(r"^(```|~~~)")
WIKI = re.compile(r"(!?)\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".svg", ".jp2")
# Inventaire d'un PDF : une image plus petite que MIN_IMAGE_PX (côté le plus court) est
# décorative ; une image présente sur REPEATED_PAGES pages ou plus est un logo d'en-tête ;
# une page d'au moins VECTOR_MIN_PATHS tracés est dessinée (schéma, calendrier, plan) et
# n'a pas d'image à extraire : elle se rend en PNG. Une page de moins de MIN_CHARS
# caractères est scannée : son image est la page elle-même (OCR ou vision).
MIN_IMAGE_PX = 48
REPEATED_PAGES = 3
VECTOR_MIN_PATHS = 150
MIN_CHARS = 30


def pdf_inventory(pdf: Path) -> dict:
    """Pages scannées, images notables et pages dessinées d'un PDF (pypdfium2, sans modèle).

    `images` : une entrée par image notable (page, top, objet pypdfium2 retenu tant que le
    document est ouvert : `document` est rendu pour que l'appelant le ferme)."""
    import hashlib

    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    document = pdfium.PdfDocument(str(pdf))
    scanned, drawn, found, pages_of = [], [], [], {}
    for number, page in enumerate(document, 1):
        chars = len(page.get_textpage().get_text_range().strip())
        if chars < MIN_CHARS:
            scanned.append(number)
        paths = 0
        for obj in page.get_objects(max_depth=4):
            if obj.type == raw.FPDF_PAGEOBJ_PATH:
                paths += 1
            elif obj.type == raw.FPDF_PAGEOBJ_IMAGE and chars >= MIN_CHARS:
                width, height = obj.get_px_size()
                if min(width, height) < MIN_IMAGE_PX:
                    continue
                key = hashlib.sha1(obj.get_data(decode_simple=False)).hexdigest()
                pages_of.setdefault(key, set()).add(number)
                found.append({"page": number, "top": obj.get_bounds()[3], "key": key, "object": obj})
        if paths >= VECTOR_MIN_PATHS and chars >= MIN_CHARS:
            drawn.append(number)
    repeated = {key for key, pages in pages_of.items() if len(pages) >= REPEATED_PAGES}
    images, seen = [], set()
    for image in found:
        if image["key"] not in repeated and image["key"] not in seen:
            seen.add(image["key"])
            images.append(image)
    return {"document": document, "pages": len(document), "scanned_pages": scanned,
            "images": images, "repeated": len(repeated), "drawn_pages": drawn}


def count(number: int, word: str, plural: str | None = None) -> str:
    """« 1 image », « 3 images », « 2 pages dessinées »."""
    return f"{number} {word if number <= 1 else plural or word + 's'}"


def pages_text(pages: list[int]) -> str:
    return f"page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}"


def source_errors(text: str, source: Path) -> list[str]:
    """Le Markdown référence-t-il au moins autant d'images que le PDF d'origine en contient ?"""
    if source.suffix.lower() != ".pdf":
        return []
    inventory = pdf_inventory(source)
    inventory["document"].close()
    expected = len(inventory["images"]) + len(inventory["drawn_pages"])
    targets = {t for t in LINK.findall(text) if t.split("#")[0].lower().endswith(IMAGE_SUFFIXES)}
    targets |= {t for bang, t in WIKI.findall(text) if bang and t.lower().endswith(IMAGE_SUFFIXES)}
    if len(targets) >= expected:
        return []
    parts = []
    if inventory["images"]:
        pages = sorted({image["page"] for image in inventory["images"]})
        parts.append(f"{count(len(inventory['images']), 'image')} ({pages_text(pages)})")
    if inventory["drawn_pages"]:
        parts.append(f"{count(len(inventory['drawn_pages']), 'page dessinée', 'pages dessinées')} en vectoriel "
                     f"({pages_text(inventory['drawn_pages'])}) à rendre en image")
    return [f"Images manquantes : {source.name} contient {' et '.join(parts)}, le Markdown n'en "
            f"référence {'aucune' if not targets else f'que {len(targets)}'} ; reconvertir avec convert.py (moteur markitdown), "
            "qui les extrait dans attachments/."]


def cells(line: str) -> list[str]:
    return line.strip().strip("|").split("|")


def check(path: Path, obsidian: bool, vault: Path | None = None, source: Path | None = None) -> dict:
    errors, warnings = [], []
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")

    if len(text.strip()) < 20:
        errors.append("Fichier vide ou presque vide.")
    if "data:image/" in text:
        errors.append("Image restée en base64 : à extraire dans attachments/.")
    if "<!-- vision" in text:
        warnings.append("Contenu à transcrire par vision (marqueur <!-- vision -->).")
    if obsidian and not text.startswith("---\n"):
        warnings.append("Frontmatter absent (attendu pour Obsidian).")

    root = vault or path.parent
    names = {p.name for p in root.rglob("*") if p.is_file()} if obsidian else set()
    in_code, level, has_heading, i = False, 0, False, 0
    while i < len(lines):
        line = lines[i]
        number = i + 1
        if FENCE.match(line.strip()):
            in_code = not in_code
        if in_code:
            i += 1
            continue

        match = HEADING.match(line)
        if match:
            new = len(match.group(1))
            if has_heading and new > level + 1:
                warnings.append(f"Ligne {number} : saut de titre H{level} vers H{new}.")
            has_heading, level = True, new

        for bang, target in (WIKI.findall(line) if obsidian else []):
            target = target.strip()
            if bang and Path(target).name not in names:
                errors.append(f"Ligne {number} : embed introuvable : {target}")
            elif not bang and f"{Path(target).name}.md" not in names and Path(target).name not in names:
                warnings.append(f"Ligne {number} : note liée absente : {target}")

        for target in LINK.findall(line):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            local = (path.parent / unquote(target.split("#")[0])).resolve()
            if not local.exists():
                errors.append(f"Ligne {number} : cible introuvable : {target}")

        if line.strip().startswith("|"):
            start = i
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            width = len(cells(block[0]))
            if len(block) < 2 or not set(block[1].replace("|", "").strip()) <= {"-", ":", " "}:
                errors.append(f"Ligne {start + 1} : tableau sans ligne de séparation.")
            for offset, row in enumerate(block):
                if len(cells(row)) != width:
                    errors.append(f"Ligne {start + offset + 1} : {len(cells(row))} colonnes au lieu de {width}.")
            if not "".join(cells(block[0])).strip():
                warnings.append(f"Ligne {start + 1} : en-tête de tableau vide.")
            continue
        i += 1

    if source is not None:
        errors += source_errors(text, source)
    if not has_heading:
        warnings.append("Aucun titre : structurer le document avec # et ##.")
    return {"file": str(path), "ok": not errors, "errors": errors, "warnings": warnings}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--obsidian", action="store_true",
                        help="vérifie aussi le frontmatter, les embeds et les wikilinks")
    parser.add_argument("--vault", type=Path, help="racine du vault Obsidian")
    parser.add_argument("--source", type=Path,
                        help="PDF d'origine (un seul Markdown) : erreur s'il a des images que le Markdown ne référence pas")
    parser.add_argument("--quiet", action="store_true",
                        help="ne lister que les fichiers avec une erreur ou un avertissement")
    args = parser.parse_args()
    vault = args.vault.resolve() if args.vault else None
    if args.source and (len(args.files) > 1 or not args.source.is_file()):
        print_report([], ["--source : un seul Markdown, et un document d'origine existant"
                          + ("" if args.source.is_file() else f" ({args.source} introuvable)")])
        return 1
    results = [check(p, args.obsidian, vault, args.source) if p.is_file()
               else {"file": str(p), "ok": False, "errors": ["Fichier introuvable."], "warnings": []}
               for p in args.files]
    shown = [r for r in results if r["errors"] or r["warnings"]] if args.quiet else results
    print_report(shown)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
