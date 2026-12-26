"""Lien entre deux workflows d'une même mission (journal.py) : reprise des étapes déjà validées à l'ouverture
d'un second workflow (init --from), et report dans le dossier validé de ce qu'une évolution a changé (integrate).

Un fichier copié garde ses liens et chemins relatifs valables : les liens d'un Markdown et les chemins cités par
un JSON sont recalés sur leur nouvel emplacement quand le fichier visé n'a pas été copié avec lui."""

import fnmatch
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote, unquote

from .text_tools import DATA_DIR, unlink_notes

LINK = re.compile(r"(!?\[[^\]]*\]\()<?([^)>\s]+)>?((?:\s+\"[^\"]*\")?\))")


def _bases(path: Path) -> list[Path]:
    """Dossiers d'où un chemin cité dans ce fichier se lit : le sien, et la racine du workflow depuis donnees/."""
    return [path.parent] + ([path.parent.parent] if path.parent.name == DATA_DIR else [])


def _moved(value: str, src: Path, dst: Path) -> str:
    """Chemin relatif cité par src, tel que dst doit le citer ; inchangé s'il se lit aussi depuis dst."""
    if any((base / value).is_file() for base in _bases(dst)):
        return value
    target = next((base / value for base in _bases(src) if (base / value).is_file()), None)
    if target is None:
        return value
    try:
        return Path(os.path.relpath(target.resolve(), dst.parent.resolve())).as_posix()
    except ValueError:  # autre lecteur sous Windows
        return target.resolve().as_posix()


def _walk(value, src: Path, dst: Path):
    if isinstance(value, dict):
        return {k: _walk(v, src, dst) for k, v in value.items()}
    if isinstance(value, list):
        return [_walk(v, src, dst) for v in value]
    if isinstance(value, str) and 0 < len(value) < 260 and "\n" not in value and "://" not in value \
            and Path(value).suffix and not Path(value).is_absolute():
        return _moved(value, src, dst)
    return value


def copy_files(pairs: list[tuple[Path, Path]]) -> None:
    """Copie chaque fichier, puis recale liens et chemins une fois toutes les copies en place."""
    for src, dst in pairs:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for src, dst in pairs:
        if dst.suffix.lower() == ".md":
            old = dst.read_text(encoding="utf-8", errors="surrogateescape")
            # Les liens vers les notes du vault sont ceux de l'autre workflow : journal.py pose les siens ensuite.
            text = LINK.sub(lambda m: m.group(0) if re.match(r"^([a-z]+:|#|/)", m.group(2)) else
                            f"{m.group(1)}{_link(m.group(2), src, dst)}{m.group(3)}", unlink_notes(old))
        elif dst.suffix.lower() == ".json":
            old = dst.read_text(encoding="utf-8")
            data = json.loads(old)
            new = _walk(data, src, dst)
            text = old if new == data else json.dumps(new, ensure_ascii=False, indent=2) + "\n"
        else:
            continue
        if text != old:
            with open(dst, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
                handle.write(text)


def _link(value: str, src: Path, dst: Path) -> str:
    path, mark, anchor = value.partition("#")
    plain = unquote(path)
    moved = _moved(plain, src, dst)
    return value if moved == plain else quote(moved, safe="/.") + mark + anchor


def matching(files: dict, patterns: list[str]) -> list[str]:
    return [f for f in files if any(fnmatch.fnmatch(f, p) for p in patterns)]


def reusable(definition: dict, source: dict, unchanged) -> dict[str, str]:
    """Étapes de la nouvelle définition déjà faites dans l'autre workflow -> étape d'où elles viennent : celle du même
    identifiant, sinon celles de `reuse_from` (la décision d'un cadrage, prise ailleurs à l'étape schemas), validée par
    l'utilisateur, fichiers inchangés, tous ses livrables présents, et aucune étape obligatoire en amont à faire, même
    derrière une étape facultative absente (les risques d'une migration ne sont pas ceux d'une offre dont rien n'est chiffré). Le champ `reuse` d'une
    étape l'écarte : « entrante » (livrable propre à ce workflow, jamais donné à un autre), « aucune » (ni l'un ni l'autre)."""
    records = {s["id"]: s for s in source["stages"]}
    stages = definition["stages"]
    given = {s["id"]: s.get("reuse") for s in (source.get("definition") or {}).get("stages", [])}
    before = {s["id"]: s["after"] if "after" in s else [p["id"] for p in stages[max(i - 1, 0):i]]
              for i, s in enumerate(stages)}
    optional = {s["id"] for s in stages if s.get("facultative")}
    done: dict[str, str] = {}

    def todo(name: str) -> bool:
        return any(i not in done and (i not in optional or todo(i)) for i in before[name])

    def fits(stage: dict, record: dict) -> bool:
        return record["status"] == "validee" and not record.get("provisional") and not given.get(record["id"]) \
            and all(matching(record["files"], [p]) for p in stage["deliverables"]) and unchanged(record)

    for stage in stages:
        if stage.get("reuse") == "aucune" or not stage.get("deliverables") or todo(stage["id"]):
            continue
        origin = next((records[i] for i in [stage["id"], *stage.get("reuse_from", [])]
                       if i in records and fits(stage, records[i])), None)
        if origin:
            done[stage["id"]] = origin["id"]
    return done


def counterpart(state: dict, rel: str) -> tuple[dict | None, str | None]:
    """Étape et fichier du dossier validé qui correspondent à un livrable : même chemin, sinon même nom."""
    for test in (lambda f: f == rel, lambda f: Path(f).name == Path(rel).name):
        found = [(s, f) for s in state["stages"] for f in s.get("files", {}) if test(f)]
        if len(found) == 1:
            return found[0]
    return None, None
