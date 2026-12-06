"""Archive des livrables validés d'une mission, téléchargée depuis l'aperçu des fichiers d'une session.

Livrable validé : fichier d'une étape au statut « validee » dans un workflow.json de la mission (skill
decision-log), dans la version que l'utilisateur a validée (empreinte gardée par journal.py). Tout est lu dans
l'historique git de la porte, jamais sur le système de fichiers : un lien posé par l'agent ne mène nulle part,
un fichier changé depuis sa validation est repris dans le dernier commit où il avait l'empreinte validée, et un
fichier introuvable dans cette version est écarté et nommé dans LISEZMOI.md. Rien n'est écrit dans la mission :
l'archive est faite en mémoire, bornée en nombre de fichiers et en taille. Bibliothèque standard seulement.
"""

import datetime
import hashlib
import importlib.util
import io
import re
import zipfile
from pathlib import Path

import avancement

MAX_FILE = 50 * 1024 * 1024
MAX_TOTAL = 200 * 1024 * 1024
MAX_FILES = 2000
MAX_HISTORY = 50  # commits remontés pour retrouver la version validée d'un fichier changé depuis
SHA = re.compile(r"^[0-9a-f]{64}$")
TREE = re.compile(r"^(\d{6}) blob ([0-9a-f]{40,64})\t")


def _unlink_notes():
    """Empreinte d'un Markdown sans les liens posés sur les exigences : fonction de la source unique (decision-log)."""
    source = Path(__file__).resolve().parents[5] / "skills" / "decision-log" / "scripts" / "lib" / "text_tools.py"
    try:
        spec = importlib.util.spec_from_file_location("myskills_text_tools", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.unlink_notes
    except (OSError, ImportError, AttributeError, ValueError, TypeError):
        return None


UNLINK = _unlink_notes()


def digest(path: str, data: bytes) -> str:
    """Même empreinte que journal.py (digest) : celle d'un Markdown ne dépend pas des liens sur les exigences."""
    if path.lower().endswith(".md") and UNLINK is not None:
        text = data.decode("utf-8", errors="surrogateescape")
        plain = UNLINK(text)
        data = plain.encode("utf-8", errors="surrogateescape") if plain != text else data
    return hashlib.sha256(data).hexdigest()


def _safe(rel: str) -> str:
    """Chemin relatif sûr dans la mission (ni absolu, ni .., ni caché), sinon vide."""
    text = str(rel or "").replace("\\", "/")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts or text.startswith("/") or "\x00" in text or any(p == ".." or p.startswith(".") for p in parts):
        return ""
    return "/".join(parts)


def validated(read) -> tuple[list[dict], list[str]]:
    """Fichiers validés de chaque workflow : [{path, sha, stage, workflow}], et les entrées refusées."""
    found, refused, seen = [], [], set()
    for state_path in avancement.workflow_paths(read):
        state = avancement._json(read, state_path)
        if not isinstance(state, dict) or not isinstance(state.get("stages"), list):
            continue
        folder = state_path.rpartition("/")[0]
        definition = state.get("definition") if isinstance(state.get("definition"), dict) else {}
        labels = {d.get("id"): d.get("label") for d in definition.get("stages") or [] if isinstance(d, dict)}
        title = avancement._text(state.get("title") or folder or "workflow")
        for stage in state["stages"]:
            if not isinstance(stage, dict) or stage.get("status") != "validee" or not isinstance(stage.get("files"), dict):
                continue
            label = avancement._text(labels.get(stage.get("id")) or stage.get("id") or "")
            for rel, sha in stage["files"].items():
                path = _safe(f"{folder}/{rel}" if folder else rel)
                if not path or not isinstance(sha, str) or not SHA.match(sha):
                    refused.append(avancement._text(rel, 200))
                    continue
                if path not in seen and len(found) < MAX_FILES:
                    seen.add(path)
                    found.append({"path": path, "sha": sha, "stage": label, "workflow": title})
    return found, refused


class Git:
    """Lectures dans l'historique de la porte par sa fonction git (Repo.run) : texte, ou octets (text=False)."""

    def __init__(self, run):
        self.run = run

    def read(self, path: str) -> bytes | None:
        """Fichier du dernier commit (fichier ordinaire seulement), pour mission.json et les workflow.json."""
        return self.blob("HEAD", path, avancement.MAX_FILE)

    def blob(self, commit: str, path: str, limit: int = MAX_FILE) -> bytes | None:
        listed = self.run("ls-tree", commit, "--", path, check=False)
        match = TREE.match(listed.stdout or "") if listed.returncode == 0 else None
        if not match or match.group(1) not in ("100644", "100755"):  # ni lien symbolique, ni sous-module
            return None
        size = self.run("cat-file", "-s", match.group(2), check=False).stdout.strip()
        if not size.isdigit() or int(size) > limit:
            return None
        found = self.run("cat-file", "blob", match.group(2), check=False, text=False)
        return found.stdout if found.returncode == 0 else None

    def history(self, path: str) -> list[str]:
        out = self.run("rev-list", f"--max-count={MAX_HISTORY}", "HEAD", "--", path, check=False).stdout or ""
        return [line for line in out.split() if re.match(r"^[0-9a-f]{40,64}$", line)]


def collect(git: Git) -> tuple[list[dict], list[dict]]:
    """(fichiers retenus avec leur contenu, fichiers écartés avec la raison)."""
    wanted, refused = validated(git.read)
    kept, skipped, total = [], [{"path": r, "reason": "chemin refusé"} for r in refused], 0
    for item in wanted:
        data, origin = git.blob("HEAD", item["path"]), "actuelle"
        if data is None or digest(item["path"], data) != item["sha"]:
            data, origin = None, ""
            for commit in git.history(item["path"]):
                old = git.blob(commit, item["path"])
                if old is not None and digest(item["path"], old) == item["sha"]:
                    data, origin = old, "reprise de l'historique (fichier changé depuis la validation)"
                    break
        if data is None:
            skipped.append({**item, "reason": "version validée introuvable dans l'historique de la session"})
            continue
        if total + len(data) > MAX_TOTAL:
            skipped.append({**item, "reason": f"archive pleine ({MAX_TOTAL // (1024 * 1024)} Mo au plus)"})
            continue
        total += len(data)
        kept.append({**item, "data": data, "origin": origin})
    return kept, skipped


def readme(mission: str, kept: list[dict], skipped: list[dict], when: datetime.datetime) -> str:
    """LISEZMOI.md de l'archive : livrables par workflow et étape, fichiers écartés."""
    lines = [f"# Livrables validés : {mission or 'mission'}", "",
             f"Archive faite le {when.strftime('%d/%m/%Y à %H:%M')} depuis la session, au dernier enregistrement. "
             "Chaque fichier est dans la version validée par l'utilisateur.", ""]
    if not kept:
        lines += ["Aucun livrable validé pour l'instant.", ""]
    current = None
    for item in kept:
        group = f"{item['workflow']} · {item['stage']}"
        if group != current:
            lines += ["", f"## {group}", ""] if current else [f"## {group}", ""]
            current = group
        note = "" if item["origin"] == "actuelle" else f" ({item['origin']})"
        lines.append(f"- `{item['path']}`{note}")
    if skipped:
        lines += ["", "## Fichiers écartés", ""]
        lines += [f"- `{s['path']}` : {s['reason']}" for s in skipped]
    return "\n".join(lines) + "\n"


def archive(git: Git, mission: str, when: datetime.datetime | None = None) -> tuple[bytes, dict]:
    """Archive zip des livrables validés et son compte rendu (fichiers, écartés)."""
    when = when or datetime.datetime.now()
    kept, skipped = collect(git)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        stamp = when.timetuple()[:6]
        for item in kept:
            out.writestr(zipfile.ZipInfo(item["path"], stamp), item["data"], zipfile.ZIP_DEFLATED)
        out.writestr(zipfile.ZipInfo("LISEZMOI.md", stamp), readme(mission, kept, skipped, when), zipfile.ZIP_DEFLATED)
    return buffer.getvalue(), {"files": len(kept), "skipped": len(skipped)}


def filename(mission: str, when: datetime.datetime | None = None) -> str:
    """Nom du fichier téléchargé : « <mission>-livrables-<date>.zip », en caractères sûrs."""
    when = when or datetime.datetime.now()
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", mission or "mission").strip("-")[:60] or "mission"
    return f"{stem}-livrables-{when.strftime('%Y-%m-%d')}.zip"

