"""Fichiers de la mission pour l'utilisateur : lecture (aperçu Markdown, Mermaid, images) et dépôt de documents.

La porte de la session sert ces pages et ces API après la signature du hub, comme le reste de la
session. Lecture seule partout, sauf le dépôt : un fichier nouveau dans le dossier des documents de la
mission (jamais d'écrasement, extensions de documents seulement, taille bornée). Les dossiers et
fichiers cachés (.git, .myskills-tmp...) et les liens symboliques ne sont ni listés ni servis.

L'agent écrit dans ces dossiers pendant que la porte les lit : un chemin contrôlé puis rouvert pourrait être
devenu un lien entre-temps. Lecture et dépôt ouvrent donc chaque dossier depuis le précédent, sans suivre de
lien (dir_fd, O_NOFOLLOW), et contrôlent ce qui est ouvert.
"""

import json
import os
import re
import stat
import unicodedata
from contextlib import contextmanager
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

    @staticmethod
    def parts(rel: str) -> list[str]:
        """Morceaux d'un chemin relatif sûr : ni absolu, ni .., ni caché."""
        parts = [p for p in str(rel or "").split("/") if p not in ("", ".")]
        text = str(rel or "")
        if (not parts or text.startswith("/") or "\\" in text or "\x00" in text
                or any(p == ".." or p.startswith(".") for p in parts)):
            raise FilesError(400, "chemin refusé")
        return parts

    @contextmanager
    def folder(self, parts: list[str], created: list[int] | None = None):
        """Descripteur d'un dossier de la mission, ouvert un cran à la fois sans suivre de lien. Avec created, les
        dossiers absents sont créés et leurs descripteurs y sont rangés."""
        current, made = os.open(self.root(), os.O_RDONLY | os.O_DIRECTORY), []
        try:
            for part in parts:
                new = False
                if created is not None:
                    try:
                        os.mkdir(part, 0o755, dir_fd=current)
                        new = True
                    except FileExistsError:
                        pass
                try:
                    inner = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current)
                except FileNotFoundError:
                    raise FilesError(404, "fichier introuvable") from None
                except OSError:  # lien, ou fichier à la place d'un dossier
                    raise FilesError(403, "lien symbolique refusé") from None
                if new:
                    made.append(os.dup(inner))
                    created.append(made[-1])
                os.close(current)
                current = inner
            yield current
        finally:
            for handle in [current, *made]:
                os.close(handle)

    def data(self, rel: str, limit: int = MAX_READ) -> bytes:
        """Octets d'un fichier ordinaire de la mission : ce qui est contrôlé est ce qui est lu."""
        *folders, name = self.parts(rel)
        with self.folder(folders) as folder:
            try:  # NONBLOCK : un tube nommé posé par l'agent ne bloque pas la porte
                handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
            except FileNotFoundError:
                raise FilesError(404, "fichier introuvable") from None
            except OSError:
                raise FilesError(403, "lien symbolique ou fichier refusé") from None
        try:
            info = os.fstat(handle)
            if not stat.S_ISREG(info.st_mode):
                raise FilesError(404, "fichier introuvable")
            if info.st_size > limit:
                raise FilesError(413, "fichier trop gros pour l'aperçu")
            with os.fdopen(handle, "rb", closefd=False) as source:
                return source.read(limit)
        finally:
            os.close(handle)

    def text(self, rel: str) -> str:
        return self.data(rel).decode("utf-8", errors="replace")

    def mission(self) -> dict:
        """mission.json de la mission ; {} s'il est absent, refusé ou illisible."""
        try:
            found = json.loads(self.data("mission.json"))
        except (OSError, ValueError, FilesError):
            return {}
        return found if isinstance(found, dict) else {}

    def resolve(self, rel: str, must_exist: bool = True) -> Path:
        """Chemin contrôlé d'un fichier de la mission, pour dire s'il existe ; le lire passe par data ou text."""
        parts, root = self.parts(rel), self.root()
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
        data, path = self.data(rel), Path(self.parts(rel)[-1])
        suffix = (path.suffix or path.name).lower()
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
        folder = str(self.mission().get("documents") or "documents")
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
        sub = "/".join(p for p in str(folder or "").split("/") if p)
        parts = self.parts(f"{self.documents()}/{sub}")
        account = None
        if self.agent:
            import pwd  # Linux seulement (porte de la session)
            account = pwd.getpwnam(self.agent)
        created: list[int] = []
        with self.folder(parts, created) as target:
            stem, final, count = Path(clean).stem, clean, 2
            while self.taken(final, target):
                final = f"{stem} ({count}){suffix}"
                count += 1
            temp, left = f".depot-{os.getpid()}-{final}", length
            handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=target)
            try:
                with os.fdopen(handle, "wb") as out:
                    while left > 0:
                        chunk = stream.read(min(65536, left))
                        if not chunk:
                            raise FilesError(400, "envoi interrompu")
                        out.write(chunk)
                        left -= len(chunk)
                    out.flush()
                    if account:  # par descripteur : jamais un autre fichier que l'agent aurait mis à cette place
                        for item in [out.fileno(), *created]:
                            os.fchown(item, account.pw_uid, account.pw_gid)
                if self.taken(final, target):
                    raise FilesError(409, "fichier déposé en même temps sous ce nom : réessayez")
                os.rename(temp, final, src_dir_fd=target, dst_dir_fd=target)
            except BaseException:
                try:
                    os.unlink(temp, dir_fd=target)
                except FileNotFoundError:
                    pass
                raise
        return "/".join([*parts, final])

    @staticmethod
    def taken(name: str, folder: int) -> bool:
        try:
            os.stat(name, dir_fd=folder, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False
