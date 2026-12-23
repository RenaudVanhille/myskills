"""Bases publiques locales : fin de support (endoflife.date) et vulnérabilités (OSV), écrites par
lifecycle_data.py et lues sans réseau par lifecycle_build.py."""
from __future__ import annotations

import datetime
import json
import os
import re
import sqlite3
from pathlib import Path

PRODUCTS, DATABASE, STATE = "produits.json", "vulnerabilites.db", "etat.json"
# Écosystème OSV -> type de purl.
ECOSYSTEMS = {"PyPI": "pypi", "npm": "npm", "Maven": "maven", "NuGet": "nuget", "Go": "golang", "Packagist": "composer",
              "crates.io": "cargo", "RubyGems": "gem"}
SEVERITIES = {"CRITICAL": "critique", "HIGH": "haute", "MODERATE": "moyenne", "MEDIUM": "moyenne", "LOW": "faible"}
PRERELEASE = re.compile(r"(?i)(alpha|beta|cr|rc|m|snapshot|dev|pre|preview|a|b)(?![a-z])")


def data_root(given: Path | None = None) -> Path:
    if given:
        return given
    if os.environ.get("MYSKILLS_LIFECYCLE"):
        return Path(os.environ["MYSKILLS_LIFECYCLE"])
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    return (Path(base) if base else Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))) / "myskills" / "lifecycle"


def state(root: Path) -> dict:
    """Date de chaque base présente : {"products": "2026-12-21", "PyPI": ...} ; vide si rien n'est téléchargé."""
    try:
        return json.loads((root / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def package_name(ecosystem: str, name: str) -> str:
    """Nom comparé : casse et séparateurs sans effet dans PyPI et NuGet."""
    if ecosystem == "PyPI":
        return re.sub(r"[-_.]+", "-", name).lower()
    return name.lower() if ecosystem in ("NuGet", "Packagist") else name


def version_key(version: str) -> tuple:
    """Ordre des versions : nombres, puis préversion avant la version finale. Suffit aux versions courantes de
    chaque écosystème ; un doute est rendu « probable », jamais sûr (affected_by)."""
    text = version.strip().lstrip("vV").split("+")[0]
    numbers = re.match(r"\d+(?:\.\d+)*", text)
    parts = [int(n) for n in numbers.group(0).split(".")] if numbers else [0]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    rest = text[numbers.end():].lstrip(".-_") if numbers else text
    if not rest or not PRERELEASE.match(rest):
        return (parts, 1, [])
    return (parts, 0, [(0, int(x), "") if x.isdigit() else (1, 0, x.lower()) for x in re.findall(r"\d+|[A-Za-z]+", rest)])


def in_range(version: str, events: list[dict]) -> tuple[bool, str | None]:
    """(touchée, première version corrigée) pour une plage OSV : événements introduced, fixed, last_affected."""
    here, hit, fixed = version_key(version), False, None
    order = {"introduced": 0, "fixed": 0, "last_affected": 1}
    steps = sorted(((version_key(v), order[k], k, v) for e in events for k, v in e.items() if k in order), key=lambda s: s[:2])
    for key, _, kind, value in steps:
        if kind == "introduced" and (value == "0" or key <= here):
            hit, fixed = True, None
        elif kind == "fixed":
            if key <= here:
                hit = False
            elif hit and fixed is None:
                fixed = value
        elif kind == "last_affected" and key < here:
            hit = False
    return hit, fixed


def affected_by(version: str, entry: dict) -> dict | None:
    """Résultat pour une version : {"sure": bool, "fixed": version ou None}, None si elle n'est pas touchée."""
    listed = version in entry["versions"] or version.lstrip("vV") in entry["versions"]
    fixes, hit, exact = [], listed, listed
    for span in entry["ranges"]:
        inside, fixed = in_range(version, span["events"])
        if inside:
            hit, exact = True, exact or span["type"] == "SEMVER"
            if fixed:
                fixes.append(fixed)
    if entry["versions"] and not listed and not exact:
        return None  # la base énumère les versions touchées : celle-ci n'y est pas
    return {"sure": exact, "fixed": min(fixes, key=version_key) if fixes else None} if hit else None


def compact(record: dict, ecosystem: str) -> list[tuple[str, dict]]:
    """Avis OSV réduit à ce que lit le rapport : une ligne par paquet touché de
    l'écosystème ; un avis retiré n'en a pas."""
    if record.get("withdrawn"):
        return []
    level = str((record.get("database_specific") or {}).get("severity") or "").upper()
    severity = "critique" if record["id"].startswith("MAL-") else SEVERITIES.get(level, "inconnue")
    rows = []
    for item in record.get("affected", []):
        package = item.get("package") or {}
        ranges = [{"type": r["type"], "events": r["events"]} for r in item.get("ranges", []) if r.get("type") in ("SEMVER", "ECOSYSTEM")]
        if package.get("ecosystem") == ecosystem and package.get("name") and (ranges or item.get("versions")):
            rows.append((package_name(ecosystem, package["name"]),
                         {"id": record["id"], "aliases": record.get("aliases", []), "severity": severity,
                          "summary": (record.get("summary") or "").strip()[:200], "ranges": ranges, "versions": item.get("versions", [])}))
    return rows


def advisories(root: Path, ecosystem: str, name: str) -> list[dict]:
    with sqlite3.connect(f"{(root / DATABASE).resolve().as_uri()}?mode=ro&immutable=1", uri=True) as base:
        found = base.execute("SELECT data FROM avis WHERE ecosystem = ? AND package = ?", (ecosystem, package_name(ecosystem, name)))
        return [json.loads(row[0]) for row in found]


def products(root: Path) -> dict[str, dict]:
    """Produits par nom et alias."""
    path = root / PRODUCTS
    if not path.is_file():
        return {}
    known: dict[str, dict] = {}
    for item in json.loads(path.read_text(encoding="utf-8"))["result"]:
        known[item["name"]] = item
        for alias in item.get("aliases", []):
            known.setdefault(alias, item)
    return known


def release_of(product: dict, version: str) -> dict | None:
    """Cycle de versions qui contient la version : le nom le plus long qui en est le début (3.12 pour 3.12.4)."""
    text = version.lstrip("vV")
    fits = [r for r in product["releases"] if text == r["name"] or text.startswith((r["name"] + ".", r["name"] + "-"))]
    return max(fits, key=lambda r: len(r["name"]), default=None)


def age(day: str, today: datetime.date) -> int:
    return (today - datetime.date.fromisoformat(day)).days
