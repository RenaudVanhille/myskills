"""Liens d'une note et cartes Obsidian (.canvas), pour les dessiner dans la page des fichiers.

- Autour d'une note : notes qui la lient (à gauche) et notes qu'elle lie (à droite), avec le libellé de la relation
  de l'ontologie quand le lien vient d'une propriété, au plus SIDE par côté.
- Graphe : toutes les notes et leurs liens, comme la vue graphe d'Obsidian.
- Carte : fichier JSON Canvas (Carte.canvas de myskills, ou une carte dessinée dans Obsidian), nœuds et liens
  vérifiés et bornés ; un nœud « fichier » porte le titre de la note et son chemin dans la mission.

Fichiers écrits par l'agent : tout est rendu en texte et en nombres, jamais en HTML. Bibliothèque standard seulement.
"""

import json
import math
import re
from pathlib import PurePosixPath

import vault_nav
import vault_notes
from fichiers import FilesError

SIDE = 12
MAX_CANVAS = 4 * 1024 * 1024
MAX_NODES, MAX_EDGES = 1000, 3000
MAX_LINKS = 20000
HIDDEN = ("mission", "workflow", "etape", "revue", "decision")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
PRESETS = {"1": "#ef4444", "2": "#f97316", "3": "#eab308", "4": "#16a34a", "5": "#0891b2", "6": "#a855f7"}  # couleurs d'Obsidian


class Unreadable(ValueError):
    """Fichier .canvas qui n'est pas une carte JSON Canvas."""


def _color(value) -> str:
    return PRESETS.get(str(value), str(value) if COLOR.fullmatch(str(value)) else "")


def _card(path: str, info: dict, onto: dict) -> dict:
    name = vault_notes.kind(info["meta"])
    return {"p": path, "title": info["title"], "label": vault_notes.label(name, vault_notes.labels(onto)),
            "color": _color((onto.get("types") or {}).get(name, {}).get("color"))}


def _relations(source: str, target: str, info: dict, index: dict, known: dict, onto: dict) -> str:
    """Relations typées (propriétés) de source vers target, en français ; vide pour un lien du texte."""
    named = onto.get("relations") or {}
    found = []
    for name, value in info["meta"].items():
        links = vault_nav.WIKI.findall(", ".join(map(str, value)) if isinstance(value, list) else str(value))
        if any(vault_nav.target(source, link.strip().rstrip("\\"), index, known) == target for link in links):
            found.append(str(named.get(name, {}).get("label") or name))
    return ", ".join(found)


def around(files, center: str, onto: dict) -> dict:
    """{note, before, after, more_before, more_after} ; before : notes qui lient center, after : notes qu'elle lie."""
    known = vault_nav.notes(files)
    if center not in known:
        return {"note": None, "before": [], "after": [], "more_before": 0, "more_after": 0}
    index = vault_nav.by_name(known)
    order = {name: rank for rank, name in enumerate(vault_notes.labels(onto).values())}

    def side(pairs: list[tuple[str, str, str]]) -> list[dict]:  # (note montrée, source, cible)
        cards = [{**_card(p, known[p], onto), "relation": _relations(a, b, known[a], index, known, onto)} for p, a, b in pairs]
        return sorted(cards, key=lambda c: (order.get(c["label"], len(order)), vault_notes.fold(c["title"])))
    before = side([(r["p"], r["p"], center) for r in vault_nav.backlinks(files, center)])
    linked = {vault_nav.target(center, link, index, known) for link in known[center]["links"]} - {"", center}
    after = side([(p, center, p) for p in linked])
    return {"note": _card(center, known[center], onto), "before": before[:SIDE], "after": after[:SIDE],
            "more_before": max(0, len(before) - SIDE), "more_after": max(0, len(after) - SIDE)}


def _number(value, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Unreadable("position ou taille d'un nœud")
    return min(max(value, low), high)


def _located(folder: PurePosixPath, file: str, tree: set[str]) -> str:
    """Chemin dans la mission d'un fichier cité depuis la racine du vault, un des dossiers au-dessus de la carte."""
    for parent in [folder, *folder.parents]:
        path = (parent / file).as_posix()
        if path in tree:
            return path
    return ""


def canvas(files, rel: str, onto: dict) -> dict:
    """Carte prête à dessiner : {width, height, nodes: [{kind, x, y, w, h, ...}], edges: [{from, to, label, sides}]}."""
    try:
        content = files.data(rel, MAX_CANVAS)
    except FilesError as error:
        if error.code == 413:
            raise Unreadable("fichier trop gros ou illisible") from None
        raise
    try:
        data = json.loads(content or "{}")
        raw, links = data.get("nodes") or [], data.get("edges") or []
        if not all(isinstance(item, dict) for item in [*raw, *links]):
            raise Unreadable("nœud ou lien")
    except (ValueError, AttributeError, TypeError, RecursionError) as error:
        raise error if isinstance(error, Unreadable) else Unreadable("JSON Canvas attendu") from error
    known, tree = vault_nav.notes(files), {f["p"] for f in files.tree()}
    nodes, place = [], {}
    for item in raw[:MAX_NODES]:
        node = {"kind": "text", "x": _number(item.get("x"), -1e5, 1e5), "y": _number(item.get("y"), -1e5, 1e5),
                "w": _number(item.get("width"), 20, 1e4), "h": _number(item.get("height"), 20, 1e4),
                "color": _color(item.get("color"))}
        if item.get("type") == "file":
            file = str(item.get("file") or "")
            found = _located(PurePosixPath(rel).parent, file, tree) if file and ".." not in file and not file.startswith("/") else ""
            card = _card(found, known[found], onto) if found in known else {"p": found, "title": PurePosixPath(file).name, "label": ""}
            node.update(card, kind="file", color=node["color"] or card.get("color", ""))
        elif item.get("type") == "group":
            node.update(kind="group", title=str(item.get("label") or "")[:200])
        else:
            node["title"] = str(item.get("text") or item.get("url") or "")[:2000]
        place[str(item.get("id"))] = len(nodes)
        nodes.append(node)
    left, top = min((n["x"] for n in nodes), default=0), min((n["y"] for n in nodes), default=0)
    for node in nodes:
        node["x"] -= left
        node["y"] -= top
    edges = [{"from": place[str(e.get("fromNode"))], "to": place[str(e.get("toNode"))], "label": str(e.get("label") or "")[:200],
              "sides": [s if s in ("left", "right", "top", "bottom") else "" for s in (e.get("fromSide"), e.get("toSide"))]}
             for e in links[:MAX_EDGES] if str(e.get("fromNode")) in place and str(e.get("toNode")) in place]
    return {"width": max((n["x"] + n["w"] for n in nodes), default=0), "height": max((n["y"] + n["h"] for n in nodes), default=0),
            "nodes": nodes, "edges": edges, "more": max(0, len(raw) - MAX_NODES)}


def network(files, onto: dict) -> dict:
    """Toutes les notes et leurs liens : {types: [{label, color, hidden}], nodes: [{p, title, type}], edges: [[i, j]]}.

    Un nœud nomme son type par son rang ; un lien va de la note qui cite à la note citée, une fois par paire.
    Types cachés au départ (HIDDEN) : ils citent presque tout et masquent les autres liens."""
    known = vault_nav.notes(files)
    index, named = vault_nav.by_name(known), vault_notes.labels(onto)
    rank = {path: i for i, path in enumerate(known)}
    kinds = {path: vault_notes.kind(info["meta"]) for path, info in known.items()}
    order = {name: i for i, name in enumerate(named)}
    present = sorted(set(kinds.values()), key=lambda n: (not n, order.get(n, len(order)), n))
    place = {name: i for i, name in enumerate(present)}
    edges = {(rank[path], rank[found]) for path, info in known.items() for link in info["links"]
             if (found := vault_nav.target(path, link, index, known)) and found != path}
    return {"types": [{"label": vault_notes.label(n, named), "hidden": n in HIDDEN,
                       "color": _color((onto.get("types") or {}).get(n, {}).get("color"))} for n in present],
            "nodes": [{"p": path, "title": info["title"], "type": place[kinds[path]]} for path, info in known.items()],
            "edges": [list(e) for e in sorted(edges)[:MAX_LINKS]], "more": max(0, len(edges) - MAX_LINKS)}
