"""Notes d'une mission par type, et recherche dans leur texte (onglet « Notes » de la page des fichiers).

- Types : propriété `type` d'une note, sinon tag type/<type> ; libellés et ordre de l'ontologie du vault de l'image
  (vault-ontology.json, copie en lecture seule de la porte) ; un type inconnu garde son nom, une note sans type va
  dans le dernier groupe. L'ontologie peut manquer (couche sans les skills de myskills).
- Recherche : tous les mots, sans tenir compte des majuscules ni des accents, dans le titre, le nom du fichier, les
  propriétés et le texte ; les notes dont le titre répond d'abord. Rien n'est écrit, aucun index gardé.

Les notes sont écrites par l'agent : lues comme dans vault_nav, rendues en texte (extraits en morceaux), jamais en HTML.
Bibliothèque standard seulement.
"""

import json
import re
import unicodedata
from pathlib import Path, PurePosixPath

import vault_nav

ONTOLOGY = "skills/markdown-to-obsidian/scripts/lib/vault-ontology.json"
MIN_QUERY, MAX_QUERY, MAX_WORDS = 2, 200, 8
MAX_RESULTS = 50
MAX_SCAN = 64 * 1024 * 1024  # texte lu par recherche
BEFORE, AFTER = 60, 140  # caractères gardés autour du premier mot trouvé
# Une lettre pour une lettre : une position dans le texte replié est la même dans le texte lu.
FOLD = {c: unicodedata.normalize("NFD", chr(c))[0].lower()[0] for c in range(0xC0, 0x250)} | {0x2019: "'"}
MARKUP = [(re.compile(r"!?\[\[([^\]|\n]+?)(?:\\?\|([^\]\n]*))?\]\]"), lambda m: m.group(2) or m.group(1)),
          (re.compile(r"!?\[([^\]\n]*)\]\([^)\n]*\)"), lambda m: m.group(1)),
          (re.compile(r"\[![\w-]+\][+-]?|<!--.*?-->|[*`#>|]+", re.S), lambda m: " "),
          (re.compile(r"\s+"), lambda m: " ")]


def fold(text: str) -> str:
    """Minuscules sans accents, même longueur que le texte (en NFC)."""
    return text.translate(FOLD).translate({c: chr(c + 32) for c in range(65, 91)})


def ontology(source: Path) -> dict:
    """Ontologie du vault de l'image (types, relations) ; vide si elle manque."""
    try:
        return json.loads((source / ONTOLOGY).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def labels(onto: dict) -> dict[str, str]:
    """{type: libellé} dans l'ordre de l'ontologie."""
    return {name: str(spec.get("label") or name) for name, spec in (onto.get("types") or {}).items()}


def kind(meta: dict) -> str:
    """Type d'une note : propriété type, sinon premier tag type/<type> ; vide sans type."""
    if isinstance(meta.get("type"), str) and meta["type"]:
        return meta["type"][:60]
    tags = meta.get("tags")
    for tag in tags if isinstance(tags, list) else [tags or ""]:
        if str(tag).lstrip("#").startswith("type/"):
            return str(tag).lstrip("#")[5:65]
    return ""


def label(name: str, named: dict[str, str]) -> str:
    return named.get(name) or name.replace("-", " ").capitalize() or "Autres notes"


def listing(files, named: dict[str, str]) -> dict:
    """Notes rangées par type : {groups: [{type, label, notes: [{p, title}]}]}, titres triés."""
    groups: dict[str, list] = {}
    for path, info in vault_nav.notes(files).items():
        groups.setdefault(kind(info["meta"]), []).append({"p": path, "title": info["title"]})
    order = {name: rank for rank, name in enumerate(named)}
    names = sorted(groups, key=lambda n: (not n, order.get(n, len(order)), n))
    return {"groups": [{"type": n, "label": label(n, named),
                        "notes": sorted(groups[n], key=lambda r: fold(r["title"]))} for n in names]}


def _marked(text: str, words: list[str]) -> list[list]:
    """Texte en morceaux [texte, trouvé] : la page met les mots trouvés en évidence sans HTML."""
    out, last = [], 0
    for found in re.finditer("|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)), fold(text)):
        if found.start() > last:
            out.append([text[last:found.start()], False])
        out.append([text[found.start():found.end()], True])
        last = found.end()
    return out + ([[text[last:], False]] if last < len(text) else [])


def excerpt(body: str, words: list[str]) -> list[list]:
    """Extrait lisible autour du premier mot trouvé dans le texte (son début sinon), sans balises Markdown."""
    folded = fold(body)
    at = min((i for i in (folded.find(w) for w in words) if i >= 0), default=0)
    start = max(0, at - 4 * BEFORE)
    piece = body[start:at + 4 * AFTER]
    for pattern, replace in MARKUP:
        piece = pattern.sub(replace, piece)
    piece, folded = piece.strip(), fold(piece.strip())
    at = min((i for i in (folded.find(w) for w in words) if i >= 0), default=0)
    first = piece.find(" ", at - BEFORE) + 1 if at > BEFORE else 0
    if first > at:
        first = at
    text = piece[first:at + AFTER]
    return _marked(("… " if start or first else "") + text + (" …" if first + len(text) < len(piece) else ""), words)


def search(files, query: str, named: dict[str, str]) -> dict:
    """Notes qui contiennent tous les mots : {results: [{p, title, label, excerpt}], more, partial}."""
    words = list(dict.fromkeys(fold(unicodedata.normalize("NFC", query[:MAX_QUERY])).split()))[:MAX_WORDS]
    if sum(map(len, words)) < MIN_QUERY:
        return {"results": [], "more": 0, "partial": False}
    found, read, partial = [], 0, False
    for path, info in vault_nav.notes(files).items():
        if read > MAX_SCAN:
            partial = True
            break
        text = vault_nav.read(files, path)
        if text is None:
            continue
        read += len(text)
        text = unicodedata.normalize("NFC", text)
        name = fold(info["title"] + "\n" + PurePosixPath(path).stem)
        whole = fold(text)
        if not all(w in name or w in whole for w in words):
            continue
        in_title = all(w in name for w in words)
        found.append((not in_title, -sum(whole.count(w) for w in words), fold(info["title"]), path, info, text))
        if len(found) > 4 * MAX_RESULTS:  # textes gardés bornés ; le compte reste juste
            found.sort(key=lambda r: r[:4])
            found[MAX_RESULTS:] = [(*r[:5], "") for r in found[MAX_RESULTS:]]
    found.sort(key=lambda r: r[:4])
    results = []
    for _, _, _, path, info, text in found[:MAX_RESULTS]:
        front = vault_nav.FRONT.match(text)
        body = re.sub(r"\A\s*#\s+.*\n?", "", text[front.end():] if front else text)  # titre déjà affiché
        results.append({"p": path, "title": _marked(info["title"], words), "label": label(kind(info["meta"]), named),
                        "excerpt": excerpt(body, words)})
    return {"results": results, "more": max(0, len(found) - MAX_RESULTS), "partial": partial}
