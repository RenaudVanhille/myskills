"""Copie de travail de la mission dans une session : fichiers à l'agent, état git à la porte seule.

Repo fait tout le git de la porte (copie avec le jeton de l'utilisateur, commits locaux, état des
publications, fusion de la branche de GitLab, push au nom de l'utilisateur avec options de demande de fusion).
Avant chaque commande, l'état git est vérifié (state_unsafe) : un état que l'agent pourrait écrire ferait
exécuter un filtre ou un crochet par la porte. own_state le remet en ordre au démarrage. Le jeton de
l'utilisateur ne vit que le temps d'un appel (MYSKILLS_TOKEN, credential.helper), jamais dans l'état git.
Bibliothèque standard seulement.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import avancement
import commentaires

HELPER = '!f() { echo username=oauth2; echo "password=$MYSKILLS_TOKEN"; }; f'


def log(event: str, **fields) -> None:
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


def state_unsafe(state: Path, owner: int = 0) -> str:
    """Raison pour laquelle l'état git ne peut pas servir à la porte (vide : sûr) : lien, ou dossier qui n'est pas
    à owner (root, ou le compte de la porte sans root) ou que d'autres peuvent écrire. L'agent qui le posséderait y écrirait une configuration (filtre, crochet)
    exécutée par la porte. Lire l'état ne donne rien de plus que les fichiers de la mission : seule l'écriture compte."""
    try:
        info = os.lstat(state)
    except FileNotFoundError:
        return ""
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        return f"{state} n'est pas un dossier"
    if info.st_uid != owner or info.st_mode & 0o022:
        who = "root" if owner == 0 else f"la porte ({owner})"
        return (f"{state} n'est pas à {who} sans écriture pour les autres (propriétaire {info.st_uid}, "
                f"droits {oct(info.st_mode & 0o777)})")
    return ""


# Réglages que la porte écrit dans l'état git ; tout autre (filtre, pilote de diff ou de fusion, alias, gpg,
# include, credential, url, core.pager, core.sshCommand...) peut exécuter une commande en root : retiré au démarrage.
STATE_KEYS = re.compile(r"^(?:core\.(?:repositoryformatversion|filemode|bare|logallrefupdates|worktree)"
                        r"|remote\.origin\.(?:url|fetch)|myskills\.[a-z-]+)$")


def own_state(state: Path) -> list[str]:
    """État git rendu à root (0700 à la racine), liens compris sans les suivre, et configuration réduite aux
    réglages de la porte : au démarrage de la porte. Sans root (pod à deux conteneurs), l'état reste au compte de
    la porte, que l'agent n'a pas : seuls les droits et la configuration sont remis. Rend les réglages retirés."""
    if os.geteuid() == 0:
        os.chown(state, 0, 0, follow_symlinks=False)
        for folder, dirs, files in os.walk(state, followlinks=False):
            for name in dirs + files:
                os.chown(os.path.join(folder, name), 0, 0, follow_symlinks=False)
    state.chmod(0o700)
    config = state / "config"
    if config.is_symlink():
        config.unlink()
    if not config.is_file():
        return []
    listed = subprocess.run(["git", "config", "--file", str(config), "--name-only", "--list"], capture_output=True,
                            text=True, encoding="utf-8", env={"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                                                              "PATH": os.environ.get("PATH", "")})
    removed = sorted({key for key in listed.stdout.split() if not STATE_KEYS.match(key)})
    for key in removed:
        subprocess.run(["git", "config", "--file", str(config), "--unset-all", key], capture_output=True,
                       env={"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "PATH": os.environ.get("PATH", "")})
    if removed:
        log("configuration_git_nettoyee", reglages=removed[:20])
    return removed


class Repo:
    """Copie de travail à état git séparé : les fichiers sont à l'agent, l'état git reste à la porte.

    Configuration système et globale ignorées, crochets coupés : rien de ce que l'agent écrit dans
    les fichiers de la mission ne s'exécute quand la porte valide, fusionne ou pousse.
    """

    def __init__(self, work: Path, state: Path, branch: str, agent: str = ""):
        self.work, self.state, self.branch, self.agent = work, state, branch, agent
        # Propriétaire exigé de l'état git avant chaque commande : root quand la porte change de compte pour
        # l'agent, la porte elle-même dans un pod à deux conteneurs (serve) ; None : poste seul, tests.
        self.owner: int | None = 0 if agent and hasattr(os, "geteuid") and os.geteuid() == 0 else None
        self.author = ("myskills-session", "myskills-session@localhost")
        self.last_error = ""
        self.lock = threading.Lock()  # commits automatiques et demandes du hub
        self.writing = threading.Lock()  # réglages : git refuse d'écrire sa configuration deux fois en même temps
        self.seen_progress: tuple[str, list] = ("", [])  # (commit, avancement) : relu quand HEAD change
        self.ready = threading.Event()
        self.stage = "copie"  # étape du démarrage montrée pendant l'attente (lib/demarrage.py)
        self.started = time.time()
        self.ephemeral = False  # mission sans projet GitLab : jamais de copie ni de push, téléchargée en zip
        self.resumed: bool | None = None  # espace repris sans GitLab (connu au lancement)

    def run(self, *args: str, check: bool = True, token: str = "", text: bool = True) -> subprocess.CompletedProcess:
        unsafe = state_unsafe(self.state, self.owner) if self.owner is not None else ""
        if unsafe:  # configuration git changée par l'agent : un filtre ou un crochet s'exécuterait dans la porte
            log("etat_git_refuse", raison=unsafe)
            raise RuntimeError(f"état git de la porte refusé : {unsafe}")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
        # GIT_OPTIONAL_LOCKS=0 : un « git status » de la sauvegarde automatique (hors verrou) ne prend pas
        # index.lock, qui ferait échouer le « git add » d'une publication lancée au même moment.
        env.update(GIT_DIR=str(self.state), GIT_WORK_TREE=str(self.work), GIT_TERMINAL_PROMPT="0",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0")
        options = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", "-c", "safe.directory=*",
                   "-c", "credential.helper="]
        if token:  # jeton de l'appel en cours seulement
            env["MYSKILLS_TOKEN"] = token
            options += ["-c", f"credential.helper={HELPER}"]
        result = subprocess.run(["git", *options, *args], cwd=self.work if self.work.is_dir() else None, capture_output=True, text=text,
                                encoding="utf-8" if text else None, env=env)
        if check and result.returncode:
            detail = result.stderr or result.stdout
            detail = detail.decode("utf-8", "replace") if isinstance(detail, bytes) else detail
            raise RuntimeError(f"git {args[0]} : {detail.strip()[-300:]}")
        return result

    # -- état persistant ----------------------------------------------------------------------------
    def setting(self, name: str, value: str | None = None) -> str:
        """Réglage gardé dans l'état git (volume de la porte) : branche poussée, dernière publication."""
        if value is not None:
            with self.writing:
                self.run("config", f"myskills.{name}", value)
            return value
        return self.run("config", "--get", f"myskills.{name}", check=False).stdout.strip()

    @property
    def target(self) -> str:
        return self.setting("target") or self.branch

    def prepared(self) -> bool:
        return (self.state / "HEAD").is_file() and bool(self.run("rev-parse", "--verify", "--quiet", "HEAD",
                                                                 check=False).stdout.strip())

    def prepare(self, repo: str, base: str, token: str, start: str = "") -> str:
        """Clone la mission dans l'espace de la session : branche reprise de GitLab ou créée depuis base ; start : branche
        d'un collègue qui passe la main, point de départ si elle existe encore (sinon fusionnée : règle ordinaire)."""
        self.work.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        for item in self.state.iterdir():  # essai précédent interrompu
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        self.run("init", "--quiet")
        self.run("remote", "add", "origin", repo)
        self.run("fetch", "--quiet", "origin", token=token)
        exists = lambda name: self.run("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}",  # noqa: E731
                                       check=False).returncode == 0
        passed, remote = bool(start) and exists(start), exists(self.branch)
        source = start if passed else self.branch if remote else base
        self.run("update-ref", f"refs/heads/{self.branch}", f"origin/{source}")
        self.run("symbolic-ref", "HEAD", f"refs/heads/{self.branch}")
        self.setting("base", base)
        if any(self.work.iterdir()):
            self.run("reset", "--quiet")  # fichiers déjà là (volume repris sans état git) : gardés
        else:
            self.run("reset", "--quiet", "--hard")
        return "passation" if passed else "reprise" if remote else "nouvelle"

    def create(self, write) -> None:
        """Mission éphémère : état git neuf, fichiers posés par write(dossier) et premier commit ; aucun dépôt distant."""
        self.work.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        for item in self.state.iterdir():  # essai précédent interrompu
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        self.run("init", "--quiet")
        self.run("symbolic-ref", "HEAD", f"refs/heads/{self.branch}")
        write(self.work)
        name, email = self.author
        self.run("add", "-A")
        self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "--allow-empty", "-m",
                 "session : mission éphémère créée")

    def downloaded(self, commit: str) -> None:
        """Projet complet téléchargé dans l'état de commit (mission éphémère : ce qui serait perdu à la suppression)."""
        with self.lock:
            self.setting("downloaded", commit)
            self.setting("downloaded-at", str(int(time.time())))

    def head(self) -> str:
        return self.run("rev-parse", "HEAD", check=False).stdout.strip()

    def changes(self) -> tuple:
        """Empreinte des fichiers changés (état, date, taille) : vide si rien à valider."""
        out = self.run("status", "--porcelain=v1", "-z", "--untracked-files=all", check=False).stdout
        found, parts = [], iter(out.split("\0"))
        for entry in parts:
            if len(entry) < 4:
                continue
            if entry[0] in "RC":
                next(parts, None)  # chemin d'origine d'un renommage
            try:
                info = (self.work / entry[3:]).stat()
                found.append((entry, info.st_mtime_ns, info.st_size))
            except OSError:
                found.append((entry, 0, 0))
        return tuple(found)

    # -- commits et publication ---------------------------------------------------------------------
    def commit(self, reason: str) -> bool:
        """Commit local de tout ce qui a changé ; False si rien à valider."""
        with self.lock:
            return self._commit(reason)

    def _commit(self, reason: str, message: str = "") -> bool:
        """message : texte de l'utilisateur, pris tel quel ; sinon « session : <raison> »."""
        if not self.ready.is_set() or not self.run("status", "--porcelain", check=False).stdout.strip():
            return False
        name, email = self.author
        self.run("add", "-A")
        self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "-m",
                 message or f"session : {reason}")
        log("commit", raison=reason, message=bool(message) or None)
        return True

    def unpublished(self) -> int:
        """Commits de la session absents de GitLab (d'après la dernière publication)."""
        remote = f"refs/remotes/origin/{self.target}"
        if self.run("rev-parse", "--verify", "--quiet", remote, check=False).returncode:
            remote = self.setting("base-commit") or remote
        out = self.run("rev-list", "--count", f"{remote}..HEAD", check=False).stdout.strip()
        return int(out) if out.isdigit() else 0

    def committed(self, path: str) -> bytes | None:
        """Fichier du dernier commit (git, jamais le système de fichiers : un lien de l'agent n'y mène nulle part)."""
        size = self.run("cat-file", "-s", f"HEAD:{path}", check=False).stdout.strip()
        if not size.isdigit() or int(size) > avancement.MAX_FILE:
            return None
        found = self.run("cat-file", "blob", f"HEAD:{path}", check=False)
        return found.stdout.encode("utf-8") if found.returncode == 0 else None

    def progress(self) -> list[dict]:
        """Avancement des workflows au dernier commit (commits automatiques compris), recalculé quand HEAD change."""
        head = self.run("rev-parse", "--verify", "--quiet", "HEAD", check=False).stdout.strip()
        if head and head != self.seen_progress[0]:
            try:
                self.seen_progress = (head, avancement.summary(self.committed))
            except (OSError, RuntimeError, subprocess.SubprocessError):
                self.seen_progress = (head, [])
        return self.seen_progress[1]

    def status(self) -> dict:
        """État pour le hub : ce qui manque à GitLab, et l'avancement de la mission."""
        if not self.ready.is_set():
            return {"ready": False, "published": False, "unpublished": 0, "dirty": False, "branch": self.branch,
                    "rescue": False, "last_publish": None, "error": self.last_error or None, "stage": self.stage}
        with self.lock:
            dirty = bool(self.run("status", "--porcelain", check=False).stdout.strip())
            if self.ephemeral:
                return self.ephemeral_status(dirty)
            count = self.unpublished()
            last = self.setting("published-at")
            return {"ready": True, "published": not dirty and count == 0, "unpublished": count + (1 if dirty else 0),
                    "dirty": dirty, "branch": self.target, "rescue": self.target != self.branch,
                    "last_publish": int(last) if last.isdigit() else None, "error": self.last_error or None,
                    "progress": self.progress(), "merge_request": self.merge_request(),
                    "comments": commentaires.pending(self.state)}

    def ephemeral_status(self, dirty: bool) -> dict:
        """Mission éphémère : « published » dit que tout le travail a été téléchargé, « unpublished » ce qui manque."""
        done, last = self.setting("downloaded"), self.setting("downloaded-at")
        out = self.run("rev-list", "--count", f"{done}..HEAD" if done else "HEAD", check=False).stdout.strip()
        count = (int(out) if out.isdigit() else 1) + (1 if dirty else 0)
        return {"ready": True, "ephemeral": True, "published": count == 0, "unpublished": count, "dirty": dirty,
                "branch": self.branch, "rescue": False, "last_publish": int(last) if last.isdigit() else None,
                "error": self.last_error or None, "progress": self.progress(), "merge_request": None}

    def merge_request(self) -> int | None:
        """Numéro de la demande de fusion GitLab de la branche poussée (lu dans la réponse du dernier push)."""
        number = self.setting("merge-request")
        return int(number) if number.isdigit() and self.setting("merge-request-branch") == self.target else None

    def push_options(self, message: str) -> list[str]:
        """Options de push GitLab : demande de fusion ouverte (ou reprise) vers la branche de base de la mission,
        vers la branche de la session pour une branche de secours. Jamais de suppression de la branche source."""
        base = self.branch if self.target != self.branch else (self.setting("base") or os.environ.get("MISSION_BASE", "main"))
        name = " ".join(self.author[0].split())[:80]
        title = message or f"Session de {name}"
        return ["-o", "merge_request.create", "-o", f"merge_request.target={base}", "-o", f"merge_request.title={title}"]

    def publish(self, token: str, message: str = "", merge_request: bool = False) -> None:
        """Commit (message de l'utilisateur s'il y en a un), fusion de la branche de GitLab si elle a avancé,
        push ; branche de secours en cas de conflit. Sans changement à valider, le message n'est pas utilisé.
        merge_request : demande de fusion GitLab ouverte au push (options de push, droit write_repository seul) ;
        un serveur sans options de push reçoit le push simple."""
        if self.ephemeral:
            raise RuntimeError("mission éphémère : rien n'est publié sur GitLab")
        with self.lock:
            try:
                self._commit("publication", message)
                target = self.target
                fetched = self.run("fetch", "--quiet", "origin", f"+refs/heads/{target}:refs/remotes/origin/{target}",
                                   check=False, token=token)
                remote = f"refs/remotes/origin/{target}"
                if fetched.returncode == 0 and self.run("merge-base", "--is-ancestor", remote, "HEAD",
                                                        check=False).returncode:
                    self.merge(remote)
                self.push(token, self.push_options(message) if merge_request else [])
                self.run("update-ref", f"refs/remotes/origin/{self.target}", "HEAD")
                self.setting("published-at", str(int(time.time())))
                self.last_error = ""
                log("publication", branch=self.target)
            except RuntimeError as error:
                self.last_error = str(error)[:300]
                raise

    def adopt(self, url: str, base: str, token: str) -> None:
        """Mission éphémère enregistrée dans le projet GitLab url, neuf : historique de la session rattaché à sa branche
        base (fichiers de la session gardés tels quels), puis branche de la session poussée. La porte reste éphémère
        jusqu'à son redémarrage par le hub, qui change la mission de la session."""
        with self.lock:
            self._commit("enregistrement dans GitLab")
            known = self.run("remote", check=False).stdout.split()
            self.run("remote", "set-url" if "origin" in known else "add", "origin", url)
            remote = f"refs/remotes/origin/{base}"
            self.run("fetch", "--quiet", "origin", f"+refs/heads/{base}:{remote}", token=token)
            if self.run("merge-base", "--is-ancestor", remote, "HEAD", check=False).returncode:
                name, email = self.author
                joined = self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit-tree", "HEAD^{tree}", "-p", "HEAD",
                                  "-p", remote, "-m", "session : mission enregistrée dans GitLab").stdout.strip()
                self.run("update-ref", "HEAD", joined)
            self.setting("base", base)
            self.push(token, [])
            self.run("update-ref", f"refs/remotes/origin/{self.target}", "HEAD")
            now = str(int(time.time()))
            for name, value in (("published-at", now), ("downloaded", self.head()), ("downloaded-at", now)):
                self.setting(name, value)
            log("mission_enregistree", branch=self.target)

    def push(self, token: str, options: list[str]) -> None:
        ref = f"HEAD:refs/heads/{self.target}"
        pushed = self.run("push", *options, "origin", ref, check=False, token=token)
        if pushed.returncode and options and "push options" in pushed.stderr:  # serveur sans options de push
            log("options_push_refusees")
            pushed = self.run("push", "origin", ref, check=False, token=token)
        if pushed.returncode:
            raise RuntimeError(f"git push : {(pushed.stderr or pushed.stdout).strip()[-300:]}")
        found = re.search(r"/-/merge_requests/(\d{1,9})\b", pushed.stderr)  # GitLab : lien de la demande de fusion
        if found:
            self.setting("merge-request", found.group(1))
            self.setting("merge-request-branch", self.target)
            log("demande_de_fusion", numero=int(found.group(1)), branch=self.target)

    def merge(self, remote: str) -> None:
        name, email = self.author
        merged = self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "merge", "--quiet", "--no-edit",
                          remote, check=False)
        if merged.returncode == 0:
            log("fusion", branch=self.target)
        else:
            self.run("merge", "--abort", check=False)
            rescue = f"{self.branch}-secours-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"
            self.setting("target", rescue)
            log("secours", branch=rescue)
        from gardes import hand_over  # gardes importe repo : import ici, sans cycle au chargement
        hand_over(self)
