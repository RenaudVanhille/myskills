# /// script
# requires-python = ">=3.10"
# ///
"""Télécharge avant l'analyse les bases publiques de fin de support et de vulnérabilités.

Seul script du skill qui utilise le réseau. Il prend des bases entières (tous
les produits d'endoflife.date, tous les avis OSV d'un écosystème) : la liste
des composants du client ne sort jamais. Hôtes joints : endoflife.date et
storage.googleapis.com ; toute redirection vers un autre hôte est refusée.
--from-dir copie les mêmes fichiers depuis un dossier (poste sans accès) :
produits.json, et <écosystème>.zip ou un dossier <écosystème>/ d'avis JSON.

    uv run scripts/lifecycle_data.py [--ecosystems PyPI,npm,Maven] [--data DOSSIER] [--from-dir DOSSIER]
    uv run scripts/lifecycle_data.py --status
"""

import argparse
import datetime
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lifecycle_store import DATABASE, ECOSYSTEMS, PRODUCTS, STATE, compact, data_root, state  # noqa: E402
from text_tools import near  # noqa: E402

PRODUCTS_URL = "https://endoflife.date/api/v1/products/full"
OSV_URL = "https://storage.googleapis.com/osv-vulnerabilities/{}/all.zip"
HOSTS = {"endoflife.date", "storage.googleapis.com"}
MAX_BYTES = 1_500_000_000


class SameHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.hostname not in HOSTS:
            raise OSError(f"redirection refusée vers {target.hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "myskills"})
    with urllib.request.build_opener(SameHosts).open(request, timeout=60) as answer, open(target, "wb") as handle:
        size = 0
        while block := answer.read(1 << 20):
            size += len(block)
            if size > MAX_BYTES:
                raise OSError("fichier plus gros que prévu")
            handle.write(block)


def records(source: Path):
    """Avis JSON d'un fichier zip ou d'un dossier."""
    if source.is_dir():
        for path in sorted(source.glob("*.json")):
            yield json.loads(path.read_text(encoding="utf-8"))
        return
    with zipfile.ZipFile(source) as archive:
        for name in archive.namelist():
            if name.endswith(".json"):
                yield json.loads(archive.read(name))


def index(root: Path, ecosystem: str, source: Path) -> int:
    """Remplace les avis de l'écosystème dans une copie de la base, posée d'un coup : une lecture interrompue garde
    l'ancienne, et un lecteur (dossier partagé avec les sessions à distance) n'en voit jamais une à moitié écrite."""
    rows = ((ecosystem, package, json.dumps(entry, ensure_ascii=False)) for record in records(source)
            for package, entry in compact(record, ecosystem))
    ready = root / (DATABASE + ".tmp")
    with tempfile.TemporaryDirectory() as folder:  # SQLite travaille sur le disque local, jamais dans le partage
        copy = Path(folder) / DATABASE
        if (root / DATABASE).exists():
            shutil.copyfile(root / DATABASE, copy)
        base = sqlite3.connect(copy)
        try:
            with base:
                base.execute("CREATE TABLE IF NOT EXISTS avis (ecosystem TEXT, package TEXT, data TEXT)")
                base.execute("CREATE INDEX IF NOT EXISTS cle ON avis (ecosystem, package)")
                base.execute("DELETE FROM avis WHERE ecosystem = ?", (ecosystem,))
                base.executemany("INSERT INTO avis VALUES (?, ?, ?)", rows)
            count = base.execute("SELECT count(*) FROM avis WHERE ecosystem = ?", (ecosystem,)).fetchone()[0]
            if not count:
                raise ValueError("aucun avis lu")
            base.execute("VACUUM")  # place des avis remplacés rendue
        finally:
            base.close()
        shutil.copyfile(copy, ready)
    os.replace(ready, root / DATABASE)
    return count


def save_products(root: Path, source: Path) -> int:
    text = source.read_text(encoding="utf-8")
    items = json.loads(text)["result"]
    if not items or not all({"name", "releases"} <= set(i) for i in items):
        raise ValueError("liste de produits attendue")
    temporary = root / (PRODUCTS + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, root / PRODUCTS)
    return len(items)


def fetch(args, root: Path, wanted: list[str], report: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    dates, today = state(root), datetime.date.today().isoformat()
    with tempfile.TemporaryDirectory() as folder:
        for name in ["products", *wanted]:
            try:
                if args.from_dir:
                    source = args.from_dir / (PRODUCTS if name == "products" else name)
                    source = source if source.exists() else source.with_name(source.name + ".zip")
                else:
                    source = Path(folder) / "base"
                    print(f"{name} : téléchargement...", file=sys.stderr, flush=True)
                    download(PRODUCTS_URL if name == "products" else OSV_URL.format(quote(name)), source)
                report["entries"][name] = save_products(root, source) if name == "products" else index(root, name, source)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile, sqlite3.Error) as error:
                report["errors"].append(f"{name} : {error} ; base précédente gardée. Sans accès : copier les fichiers et relancer avec --from-dir")
                continue
            dates[name] = today
            (root / STATE).write_text(json.dumps(dates, indent=1) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ecosystems", default="", help=f"écosystèmes séparés par des virgules : {', '.join(ECOSYSTEMS)}")
    parser.add_argument("--data", type=Path, help="dossier des bases (défaut : cache de myskills)")
    parser.add_argument("--from-dir", type=Path, help="copier depuis ce dossier au lieu de télécharger")
    parser.add_argument("--status", action="store_true", help="dire quelles bases sont présentes, sans rien télécharger")
    args = parser.parse_args()
    root = data_root(args.data)
    report = {"data": str(root), "entries": {}, "dates": {}, "errors": [], "warnings": []}
    by_case = {e.lower(): e for e in ECOSYSTEMS}
    wanted = [by_case.get(e.strip().lower(), e.strip()) for e in args.ecosystems.split(",") if e.strip()]
    report["errors"] += [f"--ecosystems : {e} inconnu{near(e, ECOSYSTEMS)}" for e in wanted if e not in ECOSYSTEMS]
    if not report["errors"] and not args.status:
        fetch(args, root, wanted, report)
    report["dates"] = state(root)
    if args.status and not report["dates"]:
        report["warnings"].append("aucune base : lancer lifecycle_data.py --ecosystems ...")
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
