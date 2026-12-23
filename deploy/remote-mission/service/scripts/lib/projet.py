"""Projet complet d'une session en archive zip, à reprendre sur le poste (page des fichiers).

L'archive contient les fichiers du dernier enregistrement de la porte : exactement ce qu'une publication enverrait
sur GitLab, donc sans .git, ni fichiers ignorés par la mission (.gitignore), ni gardes de la session en ligne (la
configuration d'OpenCode du projet y est celle de la mission). git l'écrit depuis l'historique de la porte, jamais
depuis le système de fichiers : un lien posé par l'agent ne mène nulle part. Les liens symboliques et les noms
inutilisables sous Windows sont écartés ; au-delà de MAX_TOTAL, les plus gros fichiers aussi. Tous sont nommés dans
LISEZMOI.md, à côté du dossier de la mission, avec la conversation (conversation.md). L'archive est écrite dans un fichier temporaire (rien en mémoire) dont
le volume est borné dans le pod de la porte. Bibliothèque standard seulement.
"""

import datetime
import os
import re
import zipfile
from pathlib import Path

MAX_TOTAL = 800 * 1024 * 1024  # sous la taille de /tmp de la porte (1 Gio, k8s_sessions.py)
LISTED = 200  # fichiers écartés nommés dans LISEZMOI.md
ENTRY = re.compile(r"^(\d{6}) (\w+) [0-9a-f]{40,64} +(\d+|-)\t(.+)$", re.S)
# Un attribut export-ignore ou export-subst de la mission retirerait ou changerait des fichiers en silence.
ATTRIBUTES = "* -export-ignore -export-subst\n"


def stem(mission: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", mission or "mission").strip("-")[:60] or "mission"


def filename(mission: str, when: datetime.datetime | None = None) -> str:
    """Nom du fichier téléchargé : « <mission>-projet-<date>.zip », en caractères sûrs."""
    return f"{stem(mission)}-projet-{(when or datetime.datetime.now()).strftime('%Y-%m-%d')}.zip"


def listing(run, commit: str) -> tuple[list[tuple[str, int]], list[dict]]:
    """(fichiers retenus : chemin, taille ; écartés : chemin, raison) du commit."""
    kept, skipped = [], []
    for line in run("ls-tree", "-r", "-l", "-z", "--full-tree", commit).stdout.split("\0"):
        match = ENTRY.match(line)
        if not match:
            continue
        mode, kind, size, path = match.groups()
        if mode == "120000" or kind != "blob":
            skipped.append({"path": path, "reason": "lien symbolique" if mode == "120000" else "dépôt git imbriqué"})
        elif "\\" in path or any(ord(c) < 32 for c in path):
            skipped.append({"path": path, "reason": "nom de fichier inutilisable sous Windows"})
        else:
            kept.append((path, int(size)))
    total = sum(size for _, size in kept)
    for item in sorted(kept, key=lambda k: -k[1]):
        if total <= MAX_TOTAL:
            break
        kept.remove(item)
        total -= item[1]
        skipped.append({"path": item[0], "reason": f"archive pleine ({MAX_TOTAL // (1024 * 1024)} Mo au plus)"})
    return kept, skipped


def readme(mission: str, folder: str, count: int, skipped: list[dict], when: datetime.datetime,
           conversation: bool = False) -> str:
    lines = [f"# Projet : {mission or 'mission'}", "",
             f"Archive faite le {when.strftime('%d/%m/%Y à %H:%M')} depuis la session, au dernier enregistrement : "
             f"{count} fichier{'s' if count > 1 else ''} dans le dossier `{folder}/`.", "",
             "Pour continuer sur votre poste, décompressez l'archive et ouvrez ce dossier avec votre agent. "
             + ("La conversation est dans `conversation.md`. Les photos d'étape et l'historique de la session n'y sont pas."
                if conversation else "La conversation, les photos d'étape et l'historique de la session n'y sont pas.")]
    if skipped:
        lines += ["", "## Fichiers écartés", ""]
        lines += [f"- `{' '.join(s['path'].split())}` : {s['reason']}" for s in skipped[:LISTED]]
        if len(skipped) > LISTED:
            lines.append(f"- et {len(skipped) - LISTED} de plus")
    return "\n".join(lines) + "\n"


def archive(repo, mission: str, target: Path, when: datetime.datetime | None = None,
            conversation: str = "") -> dict:
    """Écrit l'archive du dernier commit dans target ; compte rendu {commit, files, skipped, full}.

    full : aucun fichier écarté faute de place. RuntimeError si l'historique est illisible."""
    when = when or datetime.datetime.now()
    commit = repo.head()
    kept, skipped = listing(repo.run, commit)
    folder = stem(mission)
    attributes = repo.state / "info" / "attributes"
    attributes.parent.mkdir(parents=True, exist_ok=True)
    attributes.write_text(ATTRIBUTES, encoding="utf-8")
    if kept:
        out = [f":(top,exclude,literal){s['path']}" for s in skipped]
        repo.run("archive", "--format=zip", f"--prefix={folder}/", "-o", os.fspath(target), f"{commit}^{{tree}}", "--", ".", *out)
    with zipfile.ZipFile(target, "a" if kept else "w", zipfile.ZIP_DEFLATED) as out_zip:
        out_zip.writestr("LISEZMOI.md", readme(mission, folder, len(kept), skipped, when, bool(conversation)))
        if conversation:
            out_zip.writestr("conversation.md", conversation)
    return {"commit": commit, "files": len(kept), "skipped": len(skipped),
            "full": not any(s["reason"].startswith("archive pleine") for s in skipped)}
