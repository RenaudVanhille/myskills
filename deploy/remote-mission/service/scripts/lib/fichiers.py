"""Fichiers de la mission pour l'utilisateur : lecture (aperçu Markdown, Mermaid, images) et dépôt de documents.

La porte de la session sert ces pages et ces API après la signature du hub, comme le reste de la
session. Lecture seule partout, sauf le dépôt : un fichier nouveau dans le dossier des documents de la
mission (jamais d'écrasement, extensions de documents seulement, taille bornée). Les dossiers et
fichiers cachés (.git, .myskills-tmp...) et les liens symboliques ne sont ni listés ni servis.
"""

import json
import os
import re
import unicodedata
from pathlib import Path

UPLOADS = {".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls", ".odt", ".odp", ".ods", ".rtf", ".txt", ".md",
           ".csv", ".json", ".yaml", ".yml", ".xml", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".drawio",
           ".vsdx", ".mmd", ".puml", ".eml", ".msg", ".mp3", ".mp4", ".m4a", ".wav", ".webm", ".mov"}
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
MEDIA = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav", ".mp4": "video/mp4", ".webm": "video/webm"}
TEXT = {".md", ".txt", ".csv", ".json", ".yaml", ".yml", ".xml", ".drawio", ".mmd", ".puml", ".html", ".htm", ".css",
        ".js", ".py", ".sql", ".tf", ".bicep", ".sh", ".toml", ".ini", ".gitignore", ".base", ".canvas", ".c4", ".dsl"}
MAX_FILES = 10000
MAX_READ = 50 * 1024 * 1024
NAME = re.compile(r"[^\w .()+,'&@-]+")


class FilesError(Exception):
    """Refus affichable : (code HTTP, message)."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class Files:
    def __init__(self, work: Path, agent: str = ""):
        self.work, self.agent = work, agent

    def root(self) -> Path:
        return self.work.resolve()

    def resolve(self, rel: str, must_exist: bool = True) -> Path:
        """Chemin relatif sûr dans la mission : ni absolu, ni .., ni caché, ni lien symbolique."""
        parts = [p for p in str(rel or "").split("/") if p not in ("", ".")]
        text = str(rel or "")
        if (not parts or text.startswith("/") or "\\" in text or "\x00" in text
                or any(p == ".." or p.startswith(".") for p in parts)):
            raise FilesError(400, "chemin refusé")
        root = self.root()
        path = root.joinpath(*parts)
        current = root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise FilesError(403, "lien symbolique refusé")
        if must_exist and not path.exists():
            raise FilesError(404, "fichier introuvable")
        if root not in path.resolve().parents and path.resolve() != root:
            raise FilesError(403, "hors de la mission")
        return path

    def tree(self) -> list[dict]:
        """Fichiers de la mission (chemin, taille, date), dossiers et fichiers cachés exclus."""
        root, found = self.root(), []
        for folder, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(folder, d)))
            for name in sorted(files):
                full = Path(folder) / name
                if name.startswith(".") or full.is_symlink():
                    continue
                try:
                    info = full.stat()
                except OSError:
                    continue
                found.append({"p": full.relative_to(root).as_posix(), "s": info.st_size, "t": int(info.st_mtime)})
                if len(found) >= MAX_FILES:
                    return found
        return found

    def read(self, rel: str) -> tuple[bytes, str, list[tuple[str, str]]]:
        """Contenu à servir, type et en-têtes : texte en clair (jamais interprété), images, PDF ; le reste en téléchargement."""
        path = self.resolve(rel)
        if not path.is_file():
            raise FilesError(404, "fichier introuvable")
        if path.stat().st_size > MAX_READ:
            raise FilesError(413, "fichier trop gros pour l'aperçu")
        data, suffix = path.read_bytes(), (path.suffix or path.name).lower()
        sandbox = [("Content-Security-Policy", "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox")]
        if suffix in TEXT:
            return data, "text/plain; charset=utf-8", sandbox
        if suffix in IMAGES:
            return data, IMAGES[suffix], sandbox
        if suffix in MEDIA:
            return data, MEDIA[suffix], sandbox
        if suffix == ".svg":  # image seulement : scripts coupés par la CSP, même ouverte seule
            return data, "image/svg+xml", sandbox
        if suffix == ".pdf":  # visionneuse du navigateur (incompatible avec sandbox)
            return data, "application/pdf", [("Content-Security-Policy", "default-src 'none'; object-src 'self'"),
                                              ("Content-Disposition", "inline")]
        quoted = re.sub(r'["\\\r\n]', "_", path.name)
        return data, "application/octet-stream", [*sandbox, ("Content-Disposition", f'attachment; filename="{quoted}"')]

    def documents(self) -> str:
        """Dossier des documents de la mission (mission.json, sinon documents)."""
        try:
            mission = json.loads((self.work / "mission.json").read_text(encoding="utf-8"))
            folder = str(mission.get("documents") or "documents") if isinstance(mission, dict) else "documents"
        except (OSError, ValueError):
            folder = "documents"
        try:
            self.resolve(folder, must_exist=False)
        except FilesError:
            folder = "documents"
        return folder.strip("/")

    def deposits(self) -> list[str]:
        """Fichiers présents dans le dossier des documents."""
        folder = self.documents() + "/"
        return [f["p"] for f in self.tree() if f["p"].startswith(folder)]

    def store(self, name: str, folder: str, stream, length: int, limit: int) -> str:
        """Dépose un fichier nouveau dans le dossier des documents (sous-dossier facultatif) ; renvoie son chemin."""
        clean = NAME.sub("_", unicodedata.normalize("NFC", Path(str(name or "").replace("\\", "/")).name)).strip(" .")[:120]
        suffix = Path(clean).suffix.lower()
        if not clean or not Path(clean).stem:
            raise FilesError(400, "nom de fichier vide")
        if suffix not in UPLOADS:
            raise FilesError(415, f"type de fichier non accepté ({suffix or 'sans extension'}) : documents, images, "
                                  "audio ou vidéo attendus")
        if length <= 0:
            raise FilesError(400, "fichier vide")
        if length > limit:
            raise FilesError(413, f"fichier trop gros : {limit // (1024 * 1024)} Mo au plus")
        base = self.documents()
        sub = "/".join(p for p in str(folder or "").split("/") if p)
        target = self.resolve(f"{base}/{sub}" if sub else base, must_exist=False)
        if target.exists() and not target.is_dir():
            raise FilesError(400, "dossier de destination invalide")
        created = [p for p in [target, *target.parents] if not p.exists() and self.root() in p.parents]
        target.mkdir(parents=True, exist_ok=True)
        stem, final = Path(clean).stem, target / clean
        count = 2
        while final.exists():
            final = target / f"{stem} ({count}){suffix}"
            count += 1
        temp = target / f".depot-{os.getpid()}-{final.name}"
        left = length
        try:
            with temp.open("xb") as out:
                while left > 0:
                    chunk = stream.read(min(65536, left))
                    if not chunk:
                        raise FilesError(400, "envoi interrompu")
                    out.write(chunk)
                    left -= len(chunk)
            if final.exists():
                raise FilesError(409, "fichier déposé en même temps sous ce nom : réessayez")
            temp.rename(final)
        finally:
            temp.unlink(missing_ok=True)
        if self.agent:  # le lien qu'un agent poserait à la place du fichier est changé, jamais sa cible
            import pwd  # Linux seulement (porte de la session)
            account = pwd.getpwnam(self.agent)
            for path in [final, *created]:
                os.chown(path, account.pw_uid, account.pw_gid, follow_symlinks=False)
        return final.relative_to(self.root()).as_posix()
