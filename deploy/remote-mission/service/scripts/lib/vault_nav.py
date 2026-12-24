"""Navigation dans le vault Obsidian d'une mission, pour l'aperçu des fichiers : rétroliens et tableaux.

- Rétroliens : notes Markdown de la mission qui lient une note (wikilink [[nom]], [[nom|alias]], ![[nom]],
  ou lien Markdown relatif), avec leur titre (# titre, sinon alias, sinon nom du fichier).
- Tableaux : un fichier Obsidian Bases (.base) écrit par myskills (Tableaux.base, vault_ontology.base_text)
  calculé sur les notes de son dossier : filtres file.hasTag, égalités de propriétés (a == "x" || a == "y"),
  colonnes (order), tri par propriété ou par rang d'énumération (formule if(...)). Toute autre forme est
  signalée comme non prise en charge : l'aperçu montre alors le texte du fichier.

Les notes sont écrites par l'agent : lues par Files (ni lien symbolique, ni fichier caché, taille bornée),
rendues en texte par l'aperçu, jamais en HTML. Bibliothèque standard seulement.
"""

import json
import re
from pathlib import PurePosixPath

from fichiers import FilesError

MAX_NOTE = 1024 * 1024
MAX_NOTES = 5000
MAX_ROWS = 500
MAX_CELL = 1000
WIKI = re.compile(r"!?\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\\?\|[^\]\n]*)?\]\]")
MDLINK = re.compile(r"\]\(<?([^)\s>]+\.md)(?:#[^)\s>]*)?>?\)")
FRONT = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?", re.S)

_cache: dict = {}


def _scalar(value: str):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    if value.startswith("[") and value.endswith("]"):
        return [_scalar(v) for v in value[1:-1].split(",") if v.strip()]
    return value


def frontmatter(text: str) -> dict:
    """Propriétés YAML simples d'une note : clé: valeur, listes (- élément ou [a, b])."""
    found, key = {}, None
    match = FRONT.match(text)
    for line in (match.group(1).splitlines() if match else []):
        item = re.match(r"^\s+-\s*(.*)$", line)
        pair = re.match(r"^([\w.-]+):\s*(.*)$", line)
        if pair:
            key, value = pair.group(1), pair.group(2)
            found[key] = _scalar(value) if value.strip() else []
        elif item and key is not None:
            found[key] = (found[key] if isinstance(found[key], list) else [found[key]]) + [_scalar(item.group(1))]
    return found


def title(rel: str, text: str, meta: dict) -> str:
    body = text[FRONT.match(text).end():] if FRONT.match(text) else text
    heading = re.search(r"^#\s+(.+)$", body, re.M)
    aliases = meta.get("aliases")
    alias = aliases[0] if isinstance(aliases, list) and aliases else aliases if isinstance(aliases, str) else ""
    return " ".join(str(heading.group(1) if heading else alias or PurePosixPath(rel).stem).split())[:200]


def read(files, rel: str) -> str | None:
    """Texte d'une note ; None si elle a disparu ou n'est pas un fichier ordinaire (lien, tube nommé, caché)."""
    try:
        path = files.resolve(rel)
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
    except (OSError, ValueError, FilesError):
        return None


def notes(files) -> dict[str, dict]:
    """Notes Markdown de la mission : {chemin: {title, meta, links}} ; recalculé quand un fichier change."""
    listed = [f for f in files.tree() if f["p"].endswith(".md") and f["s"] <= MAX_NOTE][:MAX_NOTES]
    key = (str(files.root()), tuple((f["p"], f["s"], f["t"]) for f in listed))
    if _cache.get("key") == key:
        return _cache["notes"]
    found = {}
    for item in listed:
        text = read(files, item["p"])
        if text is None:
            continue
        meta = frontmatter(text)
        links = {m.group(1).strip().rstrip("\\") for m in WIKI.finditer(text)}
        links |= {"./" + m.group(1) for m in MDLINK.finditer(text) if "://" not in m.group(1)}
        found[item["p"]] = {"title": title(item["p"], text, meta), "meta": meta, "links": links}
    _cache.update(key=key, notes=found)
    return found


def target(source: str, link: str, index: dict[str, list[str]], known: dict) -> str:
    """Note visée par un lien de source ; vide si elle n'est pas dans la mission."""
    if link.startswith("./"):  # lien Markdown relatif
        parts = []
        for part in [*PurePosixPath(source).parent.parts, *link[2:].split("/")]:
            if part == "..":
                parts = parts[:-1]
            elif part not in ("", "."):
                parts.append(part)
        path = "/".join(parts)
        return path if path in known else ""
    name = link.lower().removesuffix(".md")
    same = index.get(name.rsplit("/", 1)[-1], [])
    # Chemin depuis la racine du vault, qui est un dossier de la mission ; à défaut, la note de ce nom.
    return next((path for path in same if f"/{path.lower()}".endswith(f"/{name}.md")), same[0] if same else "")


def by_name(known: dict) -> dict[str, list[str]]:
    """{nom de fichier sans .md: chemins} ; nom ambigu : le chemin le plus court d'abord (Obsidian)."""
    index: dict[str, list[str]] = {}
    for path in sorted(known, key=len):
        index.setdefault(PurePosixPath(path).stem.lower(), []).append(path)
    return index


def backlinks(files, rel: str) -> list[dict]:
    """Notes qui lient rel (chemin de la mission), triées par titre."""
    known = notes(files)
    index = by_name(known)
    out = [{"p": path, "title": info["title"]} for path, info in known.items()
           if path != rel and any(target(path, link, index, known) == rel for link in info["links"])]
    return sorted(out, key=lambda r: r["title"].lower())


# -- Obsidian Bases -------------------------------------------------------------------------------
class Unsupported(ValueError):
    """Forme de .base non prise en charge par l'aperçu."""


def _yaml_value(text: str) -> str:
    text = text.strip()
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    if text.startswith('"') and text.endswith('"'):
        return json.loads(text)
    return text


def parse_base(text: str) -> dict:
    """Sous-ensemble YAML écrit par vault_ontology.base_text : filtres, formules, propriétés, vues tableau."""
    base = {"filters": [], "formulas": {}, "labels": {}, "views": []}
    section, view, part, prop = "", None, "", None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if indent == 0:
            section = stripped.rstrip(":")
            if section not in ("filters", "formulas", "properties", "views"):
                raise Unsupported(f"section {section}")
            continue
        if section == "filters":
            if stripped.startswith("- "):
                base["filters"].append(_yaml_value(stripped[2:]))
            elif stripped != "and:":
                raise Unsupported("filtre global")
        elif section == "formulas":
            name, _, value = stripped.partition(":")
            base["formulas"][name.strip()] = _yaml_value(value)
        elif section == "properties":
            if indent == 2:
                prop = stripped.rstrip(":")
            elif stripped.startswith("displayName:") and prop:
                base["labels"][prop] = _yaml_value(stripped.split(":", 1)[1])
        elif section == "views":
            if stripped.startswith("- type:"):
                if _yaml_value(stripped.split(":", 1)[1]) != "table":
                    raise Unsupported("vue autre qu'un tableau")
                view = {"name": "", "filters": [], "order": [], "sort": []}
                base["views"].append(view)
            elif view is None:
                raise Unsupported("vue")
            elif indent == 4 and stripped.endswith(":"):
                part = stripped[:-1]
            elif indent == 4 and stripped.startswith("name:"):
                view["name"] = _yaml_value(stripped.split(":", 1)[1])
            elif part == "filters" and stripped.startswith("- "):
                view["filters"].append(_yaml_value(stripped[2:]))
            elif part == "order" and stripped.startswith("- "):
                view["order"].append(stripped[2:].strip())
            elif part == "sort" and stripped.startswith("- property:"):
                view["sort"].append(stripped.split(":", 1)[1].strip())
            elif not (part == "filters" and stripped == "and:") and not stripped.startswith("direction:"):
                raise Unsupported(f"vue : {stripped[:40]}")
    return base


def _values(meta: dict, name: str) -> list[str]:
    value = meta.get(name)
    return [str(v) for v in value] if isinstance(value, list) else [] if value in (None, "") else [str(value)]


def _match(rule: str, path: str, meta: dict) -> bool:
    rule = rule.strip()
    tag = re.fullmatch(r'file\.hasTag\("([^"]+)"\)', rule)
    if tag:
        wanted = tag.group(1).lstrip("#")
        return any(t.lstrip("#") == wanted or t.lstrip("#").startswith(wanted + "/") for t in _values(meta, "tags"))
    if re.fullmatch(r'file\.inFolder\("[^"]*"\)', rule):
        return True  # notes déjà prises dans le dossier du fichier .base
    options = [re.fullmatch(r'\s*([\w.-]+) == ("(?:[^"\\]|\\.)*")\s*', o) for o in rule.split("||")]
    if all(options):
        return any(json.loads(o.group(2)) in _values(meta, o.group(1)) for o in options)
    raise Unsupported(f"filtre : {rule[:60]}")


def _cell(source: str, meta: dict, name: str, index: dict, known: dict) -> list[list[str]]:
    """Valeur d'une colonne en morceaux [texte, note visée] : un wikilink [[cible|alias]] montre alias (sinon cible)."""
    text, out, last = ", ".join(_values(meta, name)), [], 0
    for m in re.finditer(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\\?\|([^\]]+))?\]\]", text):
        link = m.group(1).strip().rstrip("\\")
        out += [[text[last:m.start()], ""], [(m.group(2) or link).strip(), target(source, link, index, known)]]
        last = m.end()
        if last > MAX_CELL:
            return [p for p in out if p[0]] + [[" …", ""]]
    return [p for p in [*out, [text[last:last + MAX_CELL], ""]] if p[0]]


def _rank(formula: str) -> tuple[str, list[str]]:
    found = re.findall(r'if\(([\w.-]+) == ("(?:[^"\\]|\\.)*")', formula)
    if not found or len({name for name, _ in found}) != 1:
        raise Unsupported("formule")
    return found[0][0], [json.loads(v) for _, v in found]


def table(files, rel: str) -> dict:
    """Vues tableau d'un .base sur les notes de son dossier : {views: [{name, columns, rows}]}."""
    text = files.resolve(rel).read_text(encoding="utf-8", errors="replace")
    base = parse_base(text)
    folder = str(PurePosixPath(rel).parent)
    prefix = "" if folder == "." else folder + "/"
    every = notes(files)
    index = by_name(every)
    known = {p: n for p, n in every.items() if p.startswith(prefix)}
    views = []
    for view in base["views"]:
        rows = [(p, n) for p, n in known.items()
                if all(_match(r, p, n["meta"]) for r in base["filters"] + view["filters"])]
        keys = []
        for prop in reversed(view["sort"]):
            if prop.startswith("formula."):
                name, order = _rank(base["formulas"].get(prop[8:], ""))
                keys.append(lambda r, name=name, order=order: min([order.index(v) for v in _values(r[1]["meta"], name)
                                                                    if v in order] or [len(order)]))
            elif prop.startswith("note."):
                keys.append(lambda r, name=prop[5:]: ", ".join(_values(r[1]["meta"], name)).lower())
            elif prop == "file.name":
                keys.append(lambda r: PurePosixPath(r[0]).stem.lower())
            else:
                raise Unsupported(f"tri : {prop}")
        rows.sort(key=lambda r: r[1]["title"].lower())
        for key in keys:
            rows.sort(key=key)
        columns = [c for c in view["order"] if c not in ("file.name", "note.aliases")]
        for column in columns:
            if not column.startswith("note."):
                raise Unsupported(f"colonne : {column}")
        views.append({"name": view["name"] or "Tableau",
                      "columns": ["Note"] + [base["labels"].get(c) or c[5:] for c in columns],
                      "rows": [{"p": p, "title": n["title"],
                                "cells": [_cell(p, n["meta"], c[5:], index, every) for c in columns]}
                               for p, n in rows[:MAX_ROWS]],
                      "more": max(0, len(rows) - MAX_ROWS)})
    return {"views": views}
