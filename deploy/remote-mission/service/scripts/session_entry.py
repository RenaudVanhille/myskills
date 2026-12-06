# /// script
# requires-python = ">=3.10"
# ///
"""Point d'entrée d'une session : espace de travail persistant, OpenCode web, porte signée, publication.

Lancé dans le conteneur de la session (une app Container Apps par session, créée par le hub).
L'espace de la session vit sur deux volumes persistants (Azure Files), gardés quand le conteneur
s'arrête : WORKSPACE (fichiers de la mission, conversation d'OpenCode, accessibles à l'agent) et
GIT_STATE (historique git, réservé à la porte). Au retour de l'utilisateur, tout est là.

1. Copie : la première fois, la mission est clonée avec le jeton de l'utilisateur que le hub
   passe dans l'appel signé POST /_gate/synchro ; la branche de la session est reprise de GitLab
   ou créée depuis MISSION_BASE. Ensuite, l'espace est repris tel quel, sans GitLab.
2. OpenCode web écoute sur 127.0.0.1 seulement, avec son mot de passe, sous le compte AGENT_USER
   quand la porte tourne en root : l'agent ne lit ni la clé de la session ni l'état git
   (crochets, configuration ignorés et coupés par la porte). Skills, agents et configuration
   d'OpenCode sont dans un dossier de la porte (OPENCODE_CONFIG_DIR), en lecture seule pour l'agent :
   il ne peut pas s'y donner d'autres droits. Sans root (AGENT_LAUNCH, pod à deux conteneurs), la porte
   tourne sous son propre compte, seule avec la clé de la session, l'état git et le jeton de l'appel en cours ;
   elle écrit le lancement d'OpenCode (commande, dossier, variables) dans ce dossier partagé, en lecture seule
   pour l'agent, et agent_entry.py le lance dans le conteneur de l'agent (même réseau du pod).
3. La porte écoute sur PORT : toute requête sans signature valide du hub (clé SESSION_KEY,
   lib/relay.py) est refusée ; sinon elle est relayée vers OpenCode web, mot de passe ajouté. Les
   fonctions qui sortiraient de la mission ou la modifieraient hors de l'agent sont refusées (403,
   lib/opencode_routes.py) : terminal, commandes shell, identifiants et appairage, écriture de
   fichiers ou de configuration, dossier ou fichier hors de l'espace, règles de permission élargies.
4. Commits locaux : dès que les fichiers ne bougent plus depuis QUIET_SECONDS (vérifiés toutes les
   WATCH_SECONDS), au plus tard AUTOSAVE_SECONDS après le premier changement, et à l'arrêt
   (SIGTERM). Une réponse de l'agent donne un commit ; rien ne part sur le réseau.
5. Publication : POST /_gate/synchro (signé, corps couvert par son empreinte, jeton de
   l'utilisateur, nom et courriel de l'auteur) valide, fusionne la branche de GitLab si elle a
   avancé (IDE local) et pousse ; en cas de conflit, le travail part sur une branche de secours
   (session/<utilisateur>-secours-<date>), rien n'est écrasé. Le jeton ne sert qu'à cet appel :
   jamais écrit, jamais dans l'environnement de l'agent. Publier depuis le hub ouvre aussi une demande
   de fusion GitLab vers la branche de base (options de push, sans autre droit que write_repository).
6. Entrée : / mène à la dernière conversation de la mission, panneau des fichiers ouvert (une fois
   par navigateur, /_myskills/entree.js). Sans conversation, la porte en ouvre une avec l'agent de
   démarrage de la couche (orientation pour myskills) : démarrage d'une mission créée depuis le hub (formulaire passé par la
   première synchro, kickoff) ou reprise d'une mission existante (mission.json). Une fois par session.
7. Fichiers : /_myskills/fichiers montre les fichiers de la mission (Markdown mis en forme, schémas
   Mermaid, images, PDF ; lecture seule) et dépose des documents dans le dossier des documents de la
   mission (fichier nouveau seulement, extensions de documents, UPLOAD_MAX_MB). Deux boutons, Aperçu
   et Déposer, sont ajoutés aux pages d'OpenCode (/_myskills/static/barre.js). « Livrables validés » donne une archive
   zip des fichiers des étapes validées, dans leur version validée, lue dans l'historique git (lib/livrables.py). Les fichiers ajoutés,
   changés ou supprimés (dépôt, scripts des skills) sont signalés au panneau des fichiers d'OpenCode
   par des événements ajoutés au flux /api/event (lib/arbre.py).
8. Photos d'étape (lib/photos.py) : commits nommés de l'historique de la porte, pris par le bouton
   « Prendre une photo » de la page des fichiers, à chaque validation d'étape (journal.py) ou à la demande
   de l'utilisateur dans la conversation (mission.py photo), demandés par l'agent dans le dossier
   MYSKILLS_PHOTO_INBOX ; « Revenir à cette photo » remet la mission dans son état par un nouveau
   commit, refusé tant que l'agent travaille.

Variables : SESSION_KEY, OPENCODE_SERVER_PASSWORD, MISSION_REPO, MISSION_BRANCH, MISSION_BASE
(défaut : main), WORKSPACE (/workspace), GIT_STATE (/var/lib/myskills-git), AGENT_USER (porte en root) ou
AGENT_LAUNCH (porte sans root, dossier partagé avec le conteneur de l'agent), PORT (8080),
OPENCODE_PORT (4096), OPENCODE_COMMAND (opencode serve --hostname 127.0.0.1 --port {port}, OpenCode 2.x),
WATCH_SECONDS (5), QUIET_SECONDS (20), AUTOSAVE_SECONDS (300), SESSION_LAYER (couche de l'image, défaut : myskills ;
layers/<id>/layer.json : skills, consignes, commandes du shell, démarrage), SKILLS_SOURCE (/opt/myskills : skills
de la couche myskills copiés pour OpenCode à chaque démarrage), KICKOFF_AGENT (agent du démarrage, défaut : celui
de la couche), SKILLS_MODELS (modèles par niveau, install.py --models),
VIEWER_LIBS (/opt/myskills-viewer : marked, DOMPurify, Mermaid), UPLOAD_MAX_MB (50), LLM_TELEMETRY
(facultative, posée par le hub : en-têtes de suivi et traces LiteLLM Lens vers LiteLLM, lib/telemetrie.py),
LENS_PLUGIN (/opt/litellm-lens-opencode).

    uv run deploy/remote-mission/service/scripts/session_entry.py serve
"""

import argparse
import base64
import hashlib
import hmac
import html
import http.client
import io
import json
import os
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import arbre  # noqa: E402
import avancement  # noqa: E402
import demarrage  # noqa: E402
import couches  # noqa: E402
import egress  # noqa: E402
import livrables  # noqa: E402
import llm_relay  # noqa: E402
import lecture  # noqa: E402
import relay  # noqa: E402
import relecteurs  # noqa: E402
import vault_nav  # noqa: E402
from fichiers import Files, FilesError  # noqa: E402
import opencode_routes  # noqa: E402
import photos  # noqa: E402
import telemetrie  # noqa: E402

REQUIRED = ("SESSION_KEY", "OPENCODE_SERVER_PASSWORD", "MISSION_REPO", "MISSION_BRANCH")
GATE_ONLY = ("SESSION_KEY", "GIT_DIR", "GIT_WORK_TREE", "GIT_STATE")  # jamais transmis à l'agent
# Pod à deux conteneurs sans root (AGENT_LAUNCH) : la porte décrit le lancement d'OpenCode dans ce dossier partagé
# (lecture seule pour l'agent), agent_entry.py le lance dans le conteneur de l'agent. Réglages propres à la porte retirés.
LAUNCH_ENV = "AGENT_LAUNCH"
LAUNCH_FILE = "launch.json"
SPLIT_ONLY = ("UV_NO_CACHE", LAUNCH_ENV)
HELPER = '!f() { echo username=oauth2; echo "password=$MYSKILLS_TOKEN"; }; f'
MAX_BODY = 8192
STATIC = HERE.parent / "static"
LIBS = {"marked.js": "marked.umd.js", "purify.js": "purify.min.js", "mermaid.js": "mermaid.min.js"}
KINDS = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8"}
BAR = b'<script src="/_myskills/static/barre.js" defer></script>'
PAGE_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "media-src 'self'; frame-src 'self'; connect-src 'self'; font-src 'self' data:; base-uri 'none'; form-action 'none'")


def load_assets() -> dict:
    """Pages et scripts des fichiers de la mission, lus une fois au démarrage (root) : l'agent ne peut pas les changer.

    Bibliothèques d'aperçu (marked, DOMPurify, Mermaid) depuis VIEWER_LIBS, versions épinglées dans l'image."""
    assets = {}
    for path in STATIC.glob("*.*"):
        assets[path.name] = (path.read_bytes(), KINDS.get(path.suffix, "application/octet-stream"))
    libs = Path(os.environ.get("VIEWER_LIBS", "/opt/myskills-viewer"))
    for name, source in LIBS.items():
        if (libs / source).is_file():
            assets[name] = ((libs / source).read_bytes(), KINDS[".js"])
    return assets


def log(event: str, **fields) -> None:
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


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
        self.seen_progress: tuple[str, list] = ("", [])  # (commit, avancement) : relu quand HEAD change
        self.ready = threading.Event()
        self.stage = "copie"  # étape du démarrage montrée pendant l'attente (lib/demarrage.py)
        self.started = time.time()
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
            self.run("config", f"myskills.{name}", value)
            return value
        return self.run("config", "--get", f"myskills.{name}", check=False).stdout.strip()

    @property
    def target(self) -> str:
        return self.setting("target") or self.branch

    def prepared(self) -> bool:
        return (self.state / "HEAD").is_file() and bool(self.run("rev-parse", "--verify", "--quiet", "HEAD",
                                                                 check=False).stdout.strip())

    def prepare(self, repo: str, base: str, token: str) -> str:
        """Clone la mission dans l'espace de la session : branche reprise de GitLab ou créée depuis base."""
        self.work.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        for item in self.state.iterdir():  # essai précédent interrompu
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        self.run("init", "--quiet")
        self.run("remote", "add", "origin", repo)
        self.run("fetch", "--quiet", "origin", token=token)
        remote = self.run("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{self.branch}", check=False).returncode == 0
        self.run("update-ref", f"refs/heads/{self.branch}", f"origin/{self.branch}" if remote else f"origin/{base}")
        self.run("symbolic-ref", "HEAD", f"refs/heads/{self.branch}")
        self.setting("base", base)
        if any(self.work.iterdir()):
            self.run("reset", "--quiet")  # fichiers déjà là (volume repris sans état git) : gardés
        else:
            self.run("reset", "--quiet", "--hard")
        return "reprise" if remote else "nouvelle"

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
            count = self.unpublished()
            last = self.setting("published-at")
            return {"ready": True, "published": not dirty and count == 0, "unpublished": count + (1 if dirty else 0),
                    "dirty": dirty, "branch": self.target, "rescue": self.target != self.branch,
                    "last_publish": int(last) if last.isdigit() else None, "error": self.last_error or None,
                    "progress": self.progress(), "merge_request": self.merge_request()}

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
        hand_over(self)




ENTRY_JS = """(function () {
  // OpenCode 2.x : conversation à /server/<origine en base64>/session/<id>, panneau latéral ouvert sur les fichiers.
  var meta = function (name) { return document.querySelector('meta[name="' + name + '"]').content; };
  var chat = meta("myskills-chat"), dir = meta("myskills-dir");
  var b64 = function (text) { return btoa(unescape(encodeURIComponent(text))).replace(/=+$/, ""); };
  var path = "/server/" + b64(location.origin) + "/session/" + chat;
  try {
    var read = function (key, empty) { return JSON.parse(localStorage.getItem(key) || empty); };
    var tabs = read("opencode.window.browser.dat:tabs", "[]");
    if (!tabs.some(function (t) { return t.sessionId === chat; }))
      tabs.push({type: "session", server: location.origin, sessionId: chat});
    localStorage.setItem("opencode.window.browser.dat:tabs", JSON.stringify(tabs));
    var panes = read("opencode.window.browser.dat:tabs.panes", "{}"), pane = location.origin + "\\n" + path;
    var layout = read("opencode.global.dat:layout", "{}"), key = "local\\u0000" + b64(dir) + "/" + chat;
    layout.sessionTabs = layout.sessionTabs || {};
    if (!layout.sessionTabs[key]) {  // première entrée dans cette conversation : arborescence des fichiers
      panes[pane] = Object.assign({}, panes[pane], {review: true});
      layout.sessionTabs[key] = {all: ["file:open:myskills"], active: "file:open:myskills",
                                 selected: {side: "file:open:myskills"}};
    }
    localStorage.setItem("opencode.window.browser.dat:tabs.panes", JSON.stringify(panes));
    localStorage.setItem("opencode.global.dat:layout", JSON.stringify(layout));
  } catch (e) {}
  location.replace(path);
})();
"""


def current_layer() -> dict:
    """Couche de l'image (SESSION_LAYER, défaut : myskills) : skills, consignes, shell, démarrage (lib/couches.py)."""
    return couches.load(os.environ.get("SESSION_LAYER", couches.DEFAULT))


def kickoff_text(info: dict, layer: dict | None = None) -> str:
    """Premier message à l'agent : mission créée depuis le hub (formulaire) ou reprise, texte de la couche."""
    return couches.kickoff_text(layer or current_layer(), info)


def project_name() -> str:
    """Nom du projet GitLab de la mission (fin de MISSION_REPO), pour une mission sans mission.json."""
    return Path(urllib.parse.urlparse(os.environ.get("MISSION_REPO", "")).path).stem


def chat_id(value: str) -> str:
    """Identifiant d'une conversation gardé dans l'état (une adresse d'OpenCode 1.x se terminait par lui)."""
    return value.rsplit("/", 1)[-1]


def opencode_call(port: int, auth: str, method: str, path: str, body: dict | None, timeout: float = 90) -> tuple[int, object]:
    """Appel à l'API d'OpenCode ; la première requête attend la fin de son initialisation (une minute au plus)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers={
            "Authorization": auth, "Content-Type": "application/json", "Accept": "application/json"})
        response = conn.getresponse()
        data = response.read()
        return response.status, json.loads(data) if data.strip() else {}
    finally:
        conn.close()


def give(path: Path, user: str) -> None:
    """Rend les fichiers de la mission à l'agent (la porte, en root, vient de les écrire).

    Un lien symbolique posé par l'agent est changé lui-même, jamais sa cible, et la porte ne descend pas dans
    un dossier lié : sinon, un lien vers l'état git (ou tout autre fichier) le donnerait à l'agent."""
    import pwd  # Linux seulement (porte de la session)
    account = pwd.getpwnam(user)
    os.chown(path, account.pw_uid, account.pw_gid, follow_symlinks=False)
    if path.is_symlink():
        return
    for folder, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            os.chown(os.path.join(folder, name), account.pw_uid, account.pw_gid, follow_symlinks=False)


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


# Configuration d'OpenCode lue dans le projet et ses dossiers parents. OpenCode 2.x les charge même avec
# OPENCODE_DISABLE_PROJECT_CONFIG (vérifié avec 2.4.3), et leurs règles passent après celles de la porte : un
# opencode.json, un .opencode/opencode.json ou un agent .opencode/agents/*.md écrit dans la mission lèverait les
# limites du shell. La porte les remplace par des gardes à root, que l'agent ne peut ni changer, ni renommer, ni
# supprimer : dossier de la mission à root en 1777 (sticky : chacun ne touche qu'à ses fichiers), espace à root
# en 755, opencode.json(c) vides, .opencode à root en lecture seule dont seules les commandes (gabarits de
# messages, sans droits) sont gardées. Rien de cela n'est validé : chemins suivis marqués skip-worktree, gardes
# ignorées (info/exclude de l'état git).
PROJECT_CONFIG = ("opencode.json", "opencode.jsonc")
OPENCODE_KEPT = ("commands", "command")


def guard(repo: "Repo") -> list[str]:
    """Gardes de la configuration du projet (voir PROJECT_CONFIG) ; renvoie les chemins retirés de l'espace."""
    work, removed = repo.work, []
    if not work.is_dir():
        return removed
    for name in PROJECT_CONFIG:
        target = work / name
        if target.is_symlink() or target.is_file():
            if target.is_symlink() or target.stat().st_size > 64 or target.read_bytes().strip() != b"{}":
                removed.append(name)
                target.unlink()
        elif target.exists():
            removed += [p.relative_to(work).as_posix() for p in target.rglob("*") if not p.is_dir()]
            shutil.rmtree(target)
        if not os.path.lexists(target):  # sans suivre un lien posé entre-temps par l'agent
            with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644), "w",
                      encoding="utf-8") as out:
                out.write("{}\n")
    folder = work / ".opencode"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        removed.append(".opencode")
        folder.unlink()
    folder.mkdir(exist_ok=True)
    if folder.is_symlink():  # lien posé entre-temps par l'agent : la porte n'en vide pas la cible
        raise RuntimeError(".opencode remplacé par un lien pendant la pose des gardes")
    for item in list(folder.iterdir()):
        if item.name in OPENCODE_KEPT and item.is_dir() and not item.is_symlink():
            for inner in sorted(item.rglob("*"), reverse=True):
                if inner.is_symlink() or not (inner.is_dir() or inner.is_file()):
                    removed.append(inner.relative_to(work).as_posix())
                    inner.unlink()
            continue
        if item.is_dir() and not item.is_symlink():
            removed += [p.relative_to(work).as_posix() for p in item.rglob("*") if not p.is_dir()]
            shutil.rmtree(item)
        else:
            removed.append(item.relative_to(work).as_posix())
            item.unlink()
    if repo.state.is_dir():
        tracked = set(repo.run("ls-files", "-z", "--", *PROJECT_CONFIG, ".opencode", check=False).stdout.split("\0")) - {""}
        hidden = sorted(tracked & (set(removed) | set(PROJECT_CONFIG)))
        if hidden:
            repo.run("update-index", "--skip-worktree", "--", *hidden, check=False)
        exclude = repo.state / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        wanted = [f"/{name}" for name in PROJECT_CONFIG]
        lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.is_file() else []
        if any(line not in lines for line in wanted):
            exclude.write_text("\n".join(lines + [w for w in wanted if w not in lines]) + "\n", encoding="utf-8")
    if repo.agent and os.geteuid() == 0:  # gardes à root ; le reste de la mission à l'agent
        for item in [folder, *folder.rglob("*")]:
            os.chown(item, 0, 0, follow_symlinks=False)
            if not item.is_symlink():  # chmod suit les liens
                item.chmod(0o755 if item.is_dir() else 0o644)
        for name in PROJECT_CONFIG:
            os.chown(work / name, 0, 0, follow_symlinks=False)
            if not (work / name).is_symlink():
                (work / name).chmod(0o644)
        os.chown(work, 0, 0)
        work.chmod(0o1777)
        os.chown(work.parent, 0, 0)
        work.parent.chmod(0o755)
    elif os.environ.get(LAUNCH_ENV):
        # Sans root : gardes à la porte en lecture seule pour le groupe ; mission et espace au groupe de la session
        # (porte et agent). L'agent peut supprimer une garde et la recréer : la porte la remet (guards_intact).
        guarded = [(folder, 0o755), *((work / name, 0o644) for name in PROJECT_CONFIG)]
        for item, mode in guarded + [(work, 0o2775), (work.parent, 0o2775)]:
            chmod_nofollow(item, mode)
    if removed:
        log("configuration_projet_retiree", chemins=removed[:20], total=len(removed))
    return removed


def chmod_nofollow(path: Path, mode: int) -> None:
    """chmod sans suivre un lien que l'agent aurait posé entre-temps (sinon la porte changerait les droits de sa
    cible : état git, lancement) ; sans effet sur un partage Azure Files (SMB), dont les droits sont fixés au montage."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # NONBLOCK : tube nommé de l'agent
    except OSError:
        return
    try:
        os.fchmod(fd, mode)
    except OSError:
        pass
    finally:
        os.close(fd)


def guards_intact(work: Path) -> bool:
    """Gardes de la configuration du projet toujours en place (vérifié à chaque tour de la sauvegarde automatique) :
    sans root, l'agent peut les supprimer et les recréer, la porte les remet aussitôt (voir guard)."""
    try:
        for name in PROJECT_CONFIG:
            target = work / name
            if target.is_symlink() or not target.is_file() or target.stat().st_size > 64 \
                    or target.read_bytes().strip() != b"{}":
                return False
        folder = work / ".opencode"
        if folder.is_symlink() or not folder.is_dir():
            return False
        return all(item.name in OPENCODE_KEPT and item.is_dir() and not item.is_symlink() for item in folder.iterdir())
    except OSError:
        return False


def hand_over(repo: "Repo") -> None:
    """Fichiers de la mission à l'agent, puis gardes de la configuration du projet."""
    if repo.agent:
        give(repo.work, repo.agent)
    guard(repo)


class Gate(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    key: bytes = b""
    upstream = ""
    auth = ""
    repo: "Repo | None" = None
    start = None  # copie puis lancement d'OpenCode, au premier jeton reçu
    kickoff = None  # conversation de démarrage ou de reprise avec l'agent d'orientation
    assets: dict = {}
    upload_max = 50 * 1024 * 1024
    bus: "arbre.Bus | None" = None  # événements de fichiers ajoutés au flux /api/event (panneau des fichiers)

    def log_message(self, *args):
        pass

    def handle_any(self) -> None:
        if self.path == "/_gate/sante" and self.command == "GET":
            return self.json(200, {"ok": True})
        if not relay.verify(self.key, self.headers.get(relay.HEADER), self.command, self.path):
            log("refus", path=self.path.split("?")[0][:80])
            return self.json(401, {"error": "signature du hub absente ou invalide"})
        if self.path == "/_gate/etat" and self.command == "GET":
            return self.json(200, self.repo.status())
        if self.path.startswith("/_gate/synchro?h=") and self.command == "POST":
            return self.synchro()
        if self.path.startswith("/_gate/"):
            return self.json(404, {"error": "inconnu"})
        if self.reader() and not relecteurs.allowed(self.command, self.path):  # rôle posé par le hub, signé avec lui
            log("refus_relecteur", path=self.path.split("?")[0][:80])
            return self.json(403, {"error": "lecture seule : action réservée au propriétaire de la session"})
        if not self.repo.ready.is_set():
            return self.waiting()
        if self.command == "GET" and self.path == "/_myskills/entree.js":
            return self.raw(200, ENTRY_JS.encode(), "text/javascript; charset=utf-8")
        if self.path.startswith("/_myskills/"):
            return self.mission_files()
        if not self.allowed():
            return None
        if self.command == "GET" and self.path == "/" and "text/html" in (self.headers.get("Accept") or ""):
            chat = self.last_chat()
            if chat:  # entrée : dernière conversation, fichiers visibles
                page = ('<!doctype html><html lang="fr"><head><meta charset="utf-8">'
                        f'<meta name="myskills-chat" content="{html.escape(chat)}">'
                        f'<meta name="myskills-dir" content="{html.escape(str(self.repo.work))}"><title>Mission</title>'
                        '<script src="/_myskills/entree.js"></script></head><body></body></html>')
                return self.raw(200, page.encode(), "text/html; charset=utf-8",
                                [("Content-Security-Policy", "default-src 'none'; script-src 'self'"),
                                 ("Cache-Control", "no-store")])
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            return self.opencode_page()
        if self.command == "GET" and self.bus is not None and arbre.EVENTS.match(self.path):
            return arbre.stream(self, self.upstream, {"Authorization": self.auth}, self.bus)
        relay.forward(self, self.upstream, {"Authorization": self.auth})
        self.rfile = self.stream

    def reader(self) -> bool:
        """Requête d'un relecteur invité (en-tête de rôle posé par le hub, celui du navigateur retiré)."""
        return self.headers.get(relecteurs.ROLE_HEADER) == relecteurs.READER

    def reading(self, args: dict) -> None:
        """Page de lecture : conversations de la mission et messages de celle choisie, en texte, sans script."""
        port, work = int(self.upstream.rsplit(":", 1)[1]), str(self.repo.work)
        try:
            code, answer = opencode_call(port, self.auth, "GET", "/api/session?directory=" + urllib.parse.quote(work), None, 30)
            listed = lecture.chats(answer if code == 200 else None, work)
            wanted = args.get("c", "")
            current = wanted if any(c["id"] == wanted for c in listed) else (listed[0]["id"] if listed else "")
            read = []
            if current:
                code, answer = opencode_call(port, self.auth, "GET", f"/api/session/{current}/message?limit=200&order=desc",
                                             None, 30)
                read = lecture.messages(answer if code == 200 else None)
        except (OSError, ValueError):
            return self.json(502, {"error": "conversations illisibles : OpenCode injoignable"})
        body = lecture.page(self.mission_name(), "", listed, current, read).encode("utf-8")
        return self.raw(200, body, "text/html; charset=utf-8",
                        [("Content-Security-Policy", lecture.CSP), ("Cache-Control", "no-store")])

    def allowed(self) -> bool:
        """Requête vers OpenCode admise (opencode_routes) ; le corps lu est rejoué pour le relais."""
        self.stream = self.rfile
        if self.headers.get("Transfer-Encoding"):
            self.json(411, {"error": "taille du corps attendue"})
            return False
        length = int(self.headers.get("Content-Length") or 0)
        if length > opencode_routes.MAX_BODY:
            self.close_connection = True
            self.json(413, {"error": "corps trop gros"})
            return False
        body = self.rfile.read(length) if length else None
        if body is not None:
            self.rfile = io.BytesIO(body)
        reason = opencode_routes.refused(self.command, self.path, self.headers, body, str(self.repo.work))
        if reason:
            self.rfile = self.stream
            log("refus_opencode", path=self.path.split("?")[0][:80], raison=reason)
            self.json(403, {"error": reason})
            return False
        return True

    def mission_files(self) -> None:
        """Fichiers de la mission : page, scripts, arborescence, contenu (lecture seule) et dépôt de documents."""
        path, _, query = self.path.partition("?")
        files = Files(self.repo.work, self.repo.agent)
        args = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        try:
            if self.command == "GET" and path == "/_myskills/lecture":
                return self.reading(args)
            if self.command == "GET" and path == "/_myskills/fichiers":
                body, kind = self.assets["fichiers.html"]
                return self.raw(200, body, kind, [("Content-Security-Policy", PAGE_CSP), ("Cache-Control", "no-store")])
            if self.command == "GET" and path.startswith("/_myskills/static/") and path[18:] in self.assets:
                body, kind = self.assets[path[18:]]
                return self.raw(200, body, kind, [("Cache-Control", "private, max-age=300")])
            if self.command == "GET" and path == "/_myskills/api/arbre":
                return self.json(200, {"files": files.tree(), "documents": files.documents(), "mission": self.mission_name(),
                                       "max_mb": self.upload_max // (1024 * 1024),
                                       "preview": all(name in self.assets for name in LIBS), "lecture": self.reader()})
            if self.command == "GET" and path == "/_myskills/api/fichier":
                body, kind, headers = files.read(args.get("f", ""))
                return self.raw(200, body, kind, [*headers, ("Cache-Control", "no-store")])
            if self.command == "GET" and path == "/_myskills/api/retroliens":  # vault : notes qui lient celle-ci
                target = args.get("f", "")
                files.resolve(target)
                return self.json(200, {"links": vault_nav.backlinks(files, target)})
            if self.command == "GET" and path == "/_myskills/api/tableau":  # vault : tableaux d'un fichier .base
                if not args.get("f", "").endswith(".base"):
                    raise FilesError(400, "fichier .base attendu")
                try:
                    return self.json(200, vault_nav.table(files, args["f"]))
                except vault_nav.Unsupported as error:
                    return self.json(422, {"error": f"tableau non pris en charge par l'aperçu ({error})"})
            if self.command == "PUT" and path == "/_myskills/api/depot":
                return self.upload(files, args)
            if self.command == "GET" and path == "/_myskills/api/livrables":  # archive des livrables validés
                return self.deliverables()
            if self.command == "GET" and path == "/_myskills/api/photos":
                return self.json(200, {"photos": photos.listing(self.repo), "busy": self.agent_busy()})
            if self.command == "POST" and path in ("/_myskills/api/photo", "/_myskills/api/retour"):
                return self.photo(path.rsplit("/", 1)[1], args)
        except FilesError as error:
            return self.json(error.code, {"error": str(error)})
        except OSError as error:
            log("fichiers_echec", erreur=type(error).__name__)
            return self.json(500, {"error": f"lecture ou écriture impossible ({type(error).__name__})"})
        return self.json(404, {"error": "inconnu"})

    def deliverables(self) -> None:
        """Archive zip des livrables validés, lue dans l'historique de la porte (lecture seule, rien n'est écrit)."""
        try:
            body, counts = livrables.archive(livrables.Git(self.repo.run), self.mission_name())
        except (RuntimeError, subprocess.SubprocessError) as error:
            log("livrables_echec", erreur=str(error)[:200])
            return self.json(500, {"error": "historique de la mission indisponible"})
        log("livrables", fichiers=counts["files"], ecartes=counts["skipped"], relecteur=self.reader())
        name = livrables.filename(self.mission_name())
        return self.raw(200, body, "application/zip", [("Content-Disposition", f'attachment; filename="{name}"'),
                                                       ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")])

    def upload(self, files: Files, args: dict) -> None:
        """Dépôt d'un document : requête du script de la page (en-tête propre, même origine), corps de taille connue."""
        if not self.page_request("X-Myskills-Depot"):
            return self.json(403, {"error": "dépôt refusé : envoyez les fichiers depuis la page de la mission"})
        if self.headers.get("Transfer-Encoding"):
            return self.json(411, {"error": "taille du fichier attendue"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > self.upload_max:
            self.close_connection = True
        path = files.store(args.get("nom", ""), args.get("dossier", ""), self.rfile, length, self.upload_max)
        log("depot", taille=length)
        if self.bus is not None:  # le document apparaît tout de suite dans le panneau des fichiers d'OpenCode
            self.bus.publish(arbre.payloads([(path, "add")], self.repo.work))
        return self.json(201, {"path": path})

    def page_request(self, header: str) -> bool:
        """Requête du script de la page (en-tête propre, même origine) : pas d'une autre page du navigateur."""
        origin = self.headers.get("Origin")
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        return self.headers.get(header) == "1" and not (origin and urllib.parse.urlparse(origin).netloc != host)

    def agent_busy(self) -> bool:
        """L'agent travaille (une conversation de la session est en cours) ; OpenCode injoignable : oui, par prudence."""
        try:
            code, answer = opencode_call(int(self.upstream.rsplit(":", 1)[1]), self.auth, "GET", "/api/session/active", None, 10)
        except (OSError, ValueError):
            return True
        return code != 200 or not isinstance(answer, dict) or bool(answer.get("data"))

    def photo(self, action: str, args: dict) -> None:
        """Prendre une photo (nom) ou revenir à une photo (id), depuis la page des fichiers."""
        if not self.page_request("X-Myskills-Photo"):
            return self.json(403, {"error": "refusé : utilisez la page des fichiers de la mission"})
        try:
            if action == "photo":
                name = photos.clean(args.get("nom", "")) or time.strftime("%d/%m/%Y %H:%M", time.localtime())
                photo_id = photos.take(self.repo, f"photo : {name}", "photo")
                log("photo", type="photo", source="utilisateur")
                return self.json(201, {"id": photo_id})
            if self.agent_busy():
                return self.json(409, {"error": "l'agent travaille : attendez la fin de sa réponse, puis revenez à la photo"})
            photo, changed = photos.restore(self.repo, args.get("id", ""))
        except ValueError as error:
            return self.json(404, {"error": str(error)})
        except RuntimeError as error:
            log("photo_echec", erreur=str(error)[:200])
            return self.json(500, {"error": "historique de la mission indisponible"})
        hand_over(self.repo)
        if self.bus is not None and changed:
            self.bus.publish(arbre.payloads(changed, self.repo.work))
        log("retour_photo", fichiers=len(changed))
        return self.json(200, {"label": photo["label"], "changed": len(changed)})

    def mission_name(self) -> str:
        try:
            mission = json.loads((self.repo.work / "mission.json").read_text(encoding="utf-8"))
            return str(mission.get("name") or "")[:120] if isinstance(mission, dict) else ""
        except (OSError, ValueError):
            return ""

    def opencode_page(self) -> None:
        """Page d'OpenCode chargée par le navigateur : relayée, boutons de myskills ajoutés avant </head>."""
        sent = {k: v for k, v in self.headers.items() if k.lower() not in relay.HOP | {"accept-encoding", "host"}}
        sent["Authorization"] = self.auth
        target = urllib.parse.urlparse(self.upstream)
        conn = http.client.HTTPConnection(target.hostname, target.port, timeout=120)
        try:
            conn.request("GET", self.path, headers=sent)
            response = conn.getresponse()
            body = response.read()
        except OSError as error:
            conn.close()
            return self.json(502, {"error": f"OpenCode injoignable : {type(error).__name__}"})
        conn.close()
        if response.status == 200 and (response.getheader("Content-Type") or "").startswith("text/html"):
            body = body.replace(b"</head>", BAR + b"</head>", 1)
        headers = [(k, v) for k, v in response.getheaders()
                   if k.lower() not in relay.HOP | {"content-length", "content-encoding", "content-type",
                                                    "content-security-policy"}]
        headers.append(("Content-Security-Policy", opencode_routes.page_csp(response.getheader("Content-Security-Policy"))))
        self.raw(response.status, body, response.getheader("Content-Type") or "application/octet-stream", headers)

    def synchro(self) -> None:
        """Jeton de l'utilisateur pour cet appel : copie la première fois, sinon publication."""
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self.json(400, {"error": "corps attendu"})
        body = self.rfile.read(length)
        if not hmac.compare_digest(hashlib.sha256(body).hexdigest(), self.path.split("?h=", 1)[1]):
            log("refus", path="/_gate/synchro")
            return self.json(400, {"error": "empreinte du corps invalide"})
        try:
            data = json.loads(body)
            # Jeton chiffré par le hub avec la clé de la session (relay.seal) ; en clair : hub d'avant ce chiffrement.
            token = relay.unseal(self.key, data["sealed_token"]) if "sealed_token" in data else str(data["token"])
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            return self.json(400, {"error": "corps illisible"})
        if data.get("name") and data.get("email"):
            self.repo.author = (str(data["name"]), str(data["email"]))
        try:
            if not self.repo.ready.is_set():
                kickoff = data.get("kickoff")
                self.start(token, kickoff if isinstance(kickoff, dict) else None)
            if data.get("publish", True):
                self.repo.publish(token, " ".join(str(data.get("message") or "").split())[:200],
                                  data.get("merge_request") is True)
        except RuntimeError as error:
            log("synchro_echec", erreur=str(error)[:200])
        state = self.repo.status()
        state["kickoff"] = bool(state["ready"] and self.repo.setting("kickoff-chat"))
        return self.json(200 if state["ready"] and (state["published"] or not data.get("publish", True)) else 503, state)

    def last_chat(self) -> str:
        """Identifiant de la dernière conversation d'OpenCode de la mission ; sans conversation, une est ouverte."""
        port = int(self.upstream.rsplit(":", 1)[1])
        work = str(self.repo.work)
        try:
            code, answer = opencode_call(port, self.auth, "GET", "/api/session?directory=" + urllib.parse.quote(work), None, 30)
        except (OSError, ValueError):
            return ""
        chats = answer.get("data") if code == 200 and isinstance(answer, dict) else None
        mine = [c for c in chats if isinstance(c, dict) and not c.get("parentID")
                and (c.get("location") or {}).get("directory") == work] if isinstance(chats, list) else []
        if mine:
            return max(mine, key=lambda c: (c.get("time") or {}).get("updated", 0))["id"]
        if self.kickoff and not self.repo.setting("kickoff-chat"):  # mission existante, nouvelle session : reprise
            try:
                mission = json.loads((self.repo.work / "mission.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                mission = {}
            if isinstance(mission, dict):
                self.kickoff({"resume": True, "title": mission.get("name") or project_name() or self.repo.work.name,
                              "nature": mission.get("nature") or ""})
        return chat_id(self.repo.setting("kickoff-chat") or "")

    def raw(self, code: int, body: bytes, kind: str, headers=()) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def waiting(self) -> None:
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            repo = self.repo
            resumed = repo.resumed if repo.resumed is not None else repo.prepared()
            body = demarrage.gate_page(repo.stage, resumed, time.time() - repo.started)
            kind = "text/html; charset=utf-8"
        else:
            body, kind = "session en préparation\n".encode("utf-8"), "text/plain; charset=utf-8"
        self.send_response(503)
        self.send_header("Content-Type", kind)
        self.send_header("Retry-After", "3")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = handle_any


def settings() -> tuple[dict, list[str], list[str]]:
    """Variables lues et contrôlées : (valeurs, erreurs, avertissements)."""
    errors = [f"variable absente : {name}" for name in REQUIRED if not os.environ.get(name)]
    if os.environ.get("SESSION_KEY") and len(os.environ["SESSION_KEY"]) < 32:
        errors.append("variable SESSION_KEY : 32 caractères au moins")
    agent, warnings = os.environ.get("AGENT_USER", ""), []
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    launch = os.environ.get(LAUNCH_ENV, "")
    if launch and agent:
        errors.append(f"{LAUNCH_ENV} et AGENT_USER s'excluent : l'agent a son propre conteneur ou la porte change de compte")
    elif launch and root:
        warnings.append(f"{LAUNCH_ENV} avec une porte en root : inutile, l'agent a déjà son propre conteneur")
    elif agent and not root:
        errors.append("AGENT_USER demande une porte lancée en root (changement de compte de l'agent)")
    elif not agent and not launch:
        warnings.append("AGENT_USER absent : l'agent tourne sous le compte de la porte (poste seul, tests)")
    if os.environ.get("MISSION_BRANCH", "").strip("/") in ("", os.environ.get("MISSION_BASE", "main")):
        errors.append("MISSION_BRANCH : branche propre à la session attendue, distincte de MISSION_BASE")
    workspace = Path(os.environ.get("WORKSPACE", "/workspace"))
    return {"workspace": workspace, "state": Path(os.environ.get("GIT_STATE", "/var/lib/myskills-git")),
            "branch": os.environ.get("MISSION_BRANCH", ""), "agent": agent,
            "launch": Path(launch) if launch else None}, errors, warnings


def listening(port: int, process: subprocess.Popen | None, seconds: float = 60) -> bool:
    """Attend qu'OpenCode écoute (sinon les premières requêtes relayées échoueraient) ; process None : OpenCode
    lancé dans le conteneur de l'agent (même réseau du pod)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and (process is None or process.poll() is None):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.2)
    log("opencode_injoignable", port=port, code=process.poll() if process else None)
    return False


def write_launch(folder: Path, command: list[str], cwd: Path, env: dict) -> None:
    """Lancement d'OpenCode décrit pour le conteneur de l'agent (agent_entry.py), écrit d'un coup : commande,
    dossier et variables, jamais la clé de la session ni l'état git (GATE_ONLY)."""
    spec = {"command": command, "cwd": str(cwd), "env": {k: v for k, v in env.items() if k not in SPLIT_ONLY},
            "generation": time.time_ns()}
    temp = folder / f".{LAUNCH_FILE}.tmp"
    temp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    temp.chmod(0o644)
    os.replace(temp, folder / LAUNCH_FILE)


def apply_telemetry(env: dict, folder: Path) -> None:
    """Télémétrie LiteLLM facultative (LLM_TELEMETRY, posée par le hub) : copie de la configuration d'OpenCode
    avec les en-têtes de suivi et le plugin Lens (LENS_PLUGIN), hors de l'espace et en lecture seule pour l'agent.
    Sans la variable, rien ne change."""
    raw = env.pop(telemetrie.VARIABLE, "")
    if not raw:
        return
    source = env.get("OPENCODE_CONFIG", "")
    try:
        config = json.loads(Path(source).read_text(encoding="utf-8")) if source else None
    except (OSError, ValueError) as error:
        log("avertissement", message=f"télémétrie désactivée, OPENCODE_CONFIG illisible : {error}"[:200])
        return
    if not isinstance(config, dict):
        log("avertissement", message="télémétrie désactivée : OPENCODE_CONFIG absent")
        return
    plugin = env.get("LENS_PLUGIN", "/opt/litellm-lens-opencode")
    plugin = plugin if plugin and Path(plugin, "index.js").is_file() else ""
    copy, warnings = telemetrie.opencode_config(config, raw, plugin, env.get("LITELLM_BASE_URL", ""))
    for warning in warnings:
        log("avertissement", message=warning)
    if copy is None:
        return
    if copy.get("plugins") != config.get("plugins"):  # traces Lens : clé des sessions, jamais écrite dans le fichier
        env["LITELLM_LENS_OPENCODE_API_KEY"] = env.get("LITELLM_API_KEY", "")
    target = folder / "opencode.json"
    target.write_text(json.dumps(copy, ensure_ascii=False, indent=1), encoding="utf-8")
    target.chmod(0o644)
    env["OPENCODE_CONFIG"] = str(target)
    log("telemetrie", fournisseur=telemetrie.PROVIDER, entetes=sorted(copy["providers"][telemetrie.PROVIDER].get("headers") or {}),
        lens=bool(env.get("LITELLM_LENS_OPENCODE_API_KEY")))


RELAYS: list = []  # relais LLM de la porte, lancé une fois


def apply_relay(env: dict, folder: Path) -> None:
    """Relais LLM (lib/llm_relay.py) : la configuration d'OpenCode générée appelle la porte, qui garde la clé du
    modèle ; l'agent n'en reçoit qu'une valeur de substitution. LLM_RELAY=0 : désactivé (clé chez l'agent)."""
    if env.get("LLM_RELAY", "1") == "0":
        log("avertissement", message="relais LLM désactivé (LLM_RELAY=0) : la clé du modèle est lisible par l'agent")
        return
    source = env.get("OPENCODE_CONFIG", "")
    try:
        config = json.loads(Path(source).read_text(encoding="utf-8")) if source else None
    except (OSError, ValueError) as error:
        log("avertissement", message=f"relais LLM non appliqué, OPENCODE_CONFIG illisible : {error}"[:200])
        return
    if not isinstance(config, dict):
        return
    port = int(env.get("LLM_RELAY_PORT", "8081"))
    copy, routes, warnings = llm_relay.plan(config, env, port)
    for warning in warnings:
        log("avertissement", message=warning)
    if not routes:
        return
    if not RELAYS:
        RELAYS.append(llm_relay.Relay(port, routes, log))
    else:
        RELAYS[0].routes = routes
    target = folder / "opencode.json"
    target.write_text(json.dumps(copy, ensure_ascii=False, indent=1), encoding="utf-8")
    target.chmod(0o644)
    env["OPENCODE_CONFIG"] = str(target)
    log("relais_llm", port=port, fournisseurs=[r["prefix"][1:] for r in routes])


def install_skills(env: dict, folder: Path, layer: dict | None = None) -> None:
    """Skills et agents de la couche copiés pour OpenCode (à chaque démarrage) dans un dossier de configuration de
    la porte (folder), lisible et non modifiable par l'agent : OPENCODE_CONFIG_DIR le désigne à OpenCode à la place
    de ~/.config/opencode, qui est dans le HOME de l'agent. Un agent ne peut donc ni écrire une configuration ou un
    agent aux règles élargies (shell), ni changer ceux de la couche : OpenCode recharge à chaud ce qu'il trouve dans
    son dossier de configuration. Couche myskills : install.py sync depuis SKILLS_SOURCE ; couche copy : dossiers
    de skills de l'image copiés tels quels. Consignes de la couche dans AGENTS.md."""
    layer = layer or current_layer()
    home = folder / "config"
    home.mkdir(mode=0o755, exist_ok=True)
    config = home / ".config" / "opencode"
    if layer["skills"]["mode"] == "myskills":
        install_myskills(env, home)
    elif layer["skills"]["mode"] == "project":
        pass  # skills et commandes du dépôt de la mission : un skill global passerait devant celui du projet
    else:
        source = Path(layer["skills"]["path"])
        skipped = set(layer["skills"].get("exclude", []))
        found = sorted(p for p in source.iterdir() if (p / "SKILL.md").is_file() and p.name not in skipped) \
            if source.is_dir() else []
        if not found:
            log("skills_echec", erreur=f"aucun skill dans {source}")
        for skill in found:
            target = config / "skills" / skill.name
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(skill, target, symlinks=False, ignore=shutil.ignore_patterns("__pycache__"))
    config.mkdir(parents=True, exist_ok=True)
    (config / "AGENTS.md").write_text(couches.rules(layer), encoding="utf-8")
    for item in [home, *home.rglob("*")]:
        item.chmod(0o755 if item.is_dir() else 0o644)
    env["OPENCODE_CONFIG_DIR"] = str(config)


def install_myskills(env: dict, home: Path) -> None:
    source = Path(os.environ.get("SKILLS_SOURCE", "/opt/myskills"))
    script = source / "scripts" / "install.py"
    if not script.is_file():
        log("skills_echec", erreur=f"{script} absent")
        return
    command = ["uv", "run", "--quiet", str(script), "sync", "--source", str(source), "--global", "--tools", "opencode"]
    if os.environ.get("SKILLS_MODELS"):
        command += ["--models", os.environ["SKILLS_MODELS"]]
    try:  # sous le compte de la porte (root en production) : fichiers en lecture seule pour l'agent
        done = subprocess.run(command, env={**env, "HOME": str(home)}, capture_output=True, text=True, timeout=300)
        if done.returncode:
            log("skills_echec", erreur=(done.stdout + done.stderr)[-300:])
    except (OSError, subprocess.SubprocessError) as error:
        log("skills_echec", erreur=str(error)[:300])


def seed_project(repo: "Repo", layer: dict) -> bool:
    """Couche project : une mission sans le marqueur de la méthode (_bmad pour BMAD) reçoit le projet type de l'image
    (fichiers déjà là gardés ; {project} des fichiers de fill remplacé par le nom du projet GitLab), commité aussitôt ; une mission qui l'a garde sa version. True si la méthode est posée."""
    skills = layer["skills"]
    if skills["mode"] != "project" or (repo.work / skills["marker"]).exists():
        return False
    seed = Path(skills["seed"])
    if not seed.is_dir():
        log("methode_absente", couche=layer["id"], projet=str(seed))
        return False
    copied = set()
    # Copie à la main plutôt que copytree : un lien de l'agent (dossier ou fichier, même cassé) n'est jamais suivi,
    # sinon la porte (root) écrirait le projet type hors de la mission.
    for folder, dirs, files in os.walk(seed, followlinks=False):
        rel = Path(folder).relative_to(seed)
        target_dir = repo.work / rel
        if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
            log("methode_lien_ignore", chemin=rel.as_posix()[:200])
            dirs[:] = []
            continue
        target_dir.mkdir(exist_ok=True)
        for name in files:
            source, dst = Path(folder) / name, target_dir / name
            if source.is_symlink() or os.path.lexists(dst):
                continue
            with source.open("rb") as src, open(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644),
                                                "wb") as out:
                shutil.copyfileobj(src, out)
            copied.add(dst)
    name = re.sub(r"[^A-Za-z0-9_.-]", "-", project_name()) or "mission"
    for path in skills.get("fill", []):
        target = repo.work / path
        if target in copied and not target.is_symlink() and target.is_file():
            target.write_text(target.read_text(encoding="utf-8").replace("{project}", name), encoding="utf-8")
    hand_over(repo)
    name, email = repo.author
    repo.run("add", "-A")
    repo.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "-m",
             f"session : méthode {layer['label']} {layer['source']['version']} installée", check=False)
    log("methode_installee", couche=layer["id"], version=layer["source"]["version"])
    return True


def apply_layer(env: dict, folder: Path, layer: dict) -> None:
    """Règles shell de la couche dans une copie de la configuration d'OpenCode (OPENCODE_CONFIG), hors de l'espace
    et en lecture seule pour l'agent : seules les commandes de la couche passent, quelle que soit la configuration
    montée. Sans configuration lisible, rien ne change (signalé)."""
    source = env.get("OPENCODE_CONFIG", "")
    try:
        config = json.loads(Path(source).read_text(encoding="utf-8")) if source else None
    except (OSError, ValueError) as error:
        log("avertissement", message=f"règles shell de la couche non appliquées, OPENCODE_CONFIG illisible : {error}"[:200])
        return
    if not isinstance(config, dict):
        log("avertissement", message="règles shell de la couche non appliquées : OPENCODE_CONFIG absent")
        return
    target = folder / "opencode.json"
    target.write_text(json.dumps(couches.with_shell(config, layer), ensure_ascii=False, indent=1), encoding="utf-8")
    target.chmod(0o644)
    env["OPENCODE_CONFIG"] = str(target)
    log("couche", couche=layer["id"], shell=len(layer["shell"]))


def serve() -> int:
    values, errors, warnings = settings()
    try:
        layer = current_layer()
    except couches.LayerError as error:
        errors.append(f"SESSION_LAYER : {error}")
    if errors:
        print(json.dumps({"command": "serve", "commits": 0, "errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 1
    for warning in warnings:
        log("avertissement", message=warning)
    branch, agent, split = values["branch"], values["agent"], values["launch"]
    if split:  # fichiers de la porte au groupe de la session : l'agent les modifie, la porte lit les siens
        os.umask(0o002)
        split.mkdir(mode=0o755, parents=True, exist_ok=True)
        unsafe = state_unsafe(split, os.geteuid())
        if unsafe:  # dossier posé par l'agent (Azure Container Apps : volume partagé inscriptible par les deux)
            print(json.dumps({"command": "serve", "commits": 0, "errors": [f"{LAUNCH_ENV} refusé : {unsafe}"],
                              "warnings": warnings}, ensure_ascii=False))
            return 1
        (split / LAUNCH_FILE).unlink(missing_ok=True)  # lancement d'une porte précédente : OpenCode arrêté
    if agent or split:  # état git à la porte seule, quel que soit le volume (PVC Kubernetes, disque local)
        values["state"].mkdir(parents=True, exist_ok=True)
        own_state(values["state"])
    repo = Repo(values["workspace"] / "mission", values["state"], branch, agent)
    if split:
        repo.owner = os.geteuid()
    port = int(os.environ.get("OPENCODE_PORT", "4096"))
    stop = threading.Event()
    commits = [0]
    bus = arbre.Bus()
    opencode: list[subprocess.Popen] = []
    starting = threading.Lock()
    if split:  # configuration générée lue par le conteneur de l'agent (dossier partagé, en lecture seule pour lui)
        generated = split / "opencode"
        shutil.rmtree(generated, ignore_errors=True)
        generated.mkdir()
    else:  # configuration d'OpenCode générée, supprimée à l'arrêt
        generated = Path(tempfile.mkdtemp(prefix="myskills-opencode-"))
    generated.chmod(0o755)
    inbox = values["workspace"] / "home" / ".myskills-photos"  # demandes de photo des scripts de l'agent
    auth = "Basic " + base64.b64encode(f"opencode:{os.environ['OPENCODE_SERVER_PASSWORD']}".encode()).decode()

    def autocommit() -> None:
        """Commit local quand les fichiers ne bougent plus (fin d'une réponse de l'agent), au plus tard après every."""
        watch = float(os.environ.get("WATCH_SECONDS", "5"))
        quiet = float(os.environ.get("QUIET_SECONDS", "20"))
        every = float(os.environ.get("AUTOSAVE_SECONDS", "300"))
        last, moved, dirty, seen = (), 0.0, 0.0, ()
        while not stop.wait(watch):
            for kind, message in photos.requests(inbox):  # validation d'étape, photo demandée dans la conversation
                try:
                    photos.take(repo, message, kind)
                    log("photo", type=kind, source="agent")
                except RuntimeError as error:
                    log("photo_echec", erreur=str(error)[:200])
            if split and repo.work.is_dir() and not guards_intact(repo.work):
                log("configuration_projet_modifiee")  # par l'agent : gardes remises (OpenCode n'en tient plus compte)
                try:
                    guard(repo)
                except (OSError, RuntimeError) as error:
                    log("garde_echec", erreur=str(error)[:200])
            now, mark = time.monotonic(), repo.changes()
            if mark != seen:  # fichiers ajoutés, changés ou supprimés : panneau des fichiers d'OpenCode à jour
                bus.publish(arbre.payloads(arbre.changed(seen, mark, repo.work), repo.work))
                seen = mark
            if not mark:
                last = ()
                continue
            if mark != last:
                last, moved, dirty = mark, now, dirty if last else now
            if now - moved < quiet and now - dirty < every:
                continue
            try:
                commits[0] += repo.commit("sauvegarde automatique")
                last = ()
            except RuntimeError as error:
                log("commit_echec", erreur=str(error)[:200])

    opening = threading.Lock()

    def kickoff(info: dict) -> None:
        """Conversation de démarrage (ou de reprise) avec l'agent d'orientation, une seule fois par session."""
        with opening:
            if not repo.setting("kickoff-chat"):
                open_chat(info)

    def open_chat(info: dict) -> None:
        agent_name = os.environ.get("KICKOFF_AGENT") or layer["kickoff"].get("agent", "")
        body = {"title": f"{'Reprise' if info.get('resume') else 'Démarrage'} : {str(info.get('title') or '')[:80]}"}
        if agent_name:  # sinon : agent par défaut d'OpenCode
            body["agent"] = agent_name
        try:
            code, answer = opencode_call(port, auth, "POST", "/api/session", body)
            chat = answer.get("data") if isinstance(answer, dict) else None
            if code != 200 or not isinstance(chat, dict) or not str(chat.get("id", "")).startswith("ses"):
                raise OSError(f"session OpenCode non créée (code {code})")
            code, _ = opencode_call(port, auth, "POST", f"/api/session/{chat['id']}/prompt", {"text": kickoff_text(info, layer)})
            if code != 200:
                raise OSError(f"message de démarrage refusé (code {code})")
        except (OSError, ValueError) as error:
            log("demarrage_echec", erreur=str(error)[:200])
            return
        repo.setting("kickoff-chat", chat["id"])
        log("reprise_agent" if info.get("resume") else "demarrage", agent=agent_name or "défaut", conversation=chat["id"])

    def launch(token: str = "", start_info: dict | None = None) -> None:
        """Espace prêt (copie la première fois, avec le jeton de l'appel), puis OpenCode et les commits automatiques."""
        with starting:
            if repo.ready.is_set():
                return
            if not repo.prepared():
                if not token:
                    return  # attend le premier appel du hub avec le jeton de l'utilisateur
                try:
                    how = repo.prepare(os.environ["MISSION_REPO"], os.environ.get("MISSION_BASE", "main"), token)
                except RuntimeError as error:
                    repo.last_error = f"copie de la mission : {error}"[:300]
                    raise
                repo.setting("base-commit", repo.head())
                repo.resumed = False
                log("copie", branch=branch, etat=how)
            else:
                repo.run("remote", "set-url", "origin", os.environ["MISSION_REPO"])  # dépôt du hub, quoi que dise l'état
                repo.resumed = True
                log("reprise", branch=repo.target)
            repo.last_error = ""
            repo.stage = "outils"
            seed_project(repo, layer)
            env = {k: v for k, v in os.environ.items() if k not in GATE_ONLY}
            egress.agent_env(env)  # jamais le relais de sortie de la porte : celui de l'agent, s'il en a un
            # Seule la configuration d'OpenCode de la session compte : celle du projet est neutralisée par les gardes
            # (guard) ; la variable reste pour les versions d'OpenCode qui la respectent.
            env["OPENCODE_DISABLE_PROJECT_CONFIG"] = "true"
            options: dict = {}
            inbox.mkdir(parents=True, exist_ok=True)
            env[photos.INBOX_ENV] = str(inbox)
            if agent or split:
                home = values["workspace"] / "home"
                home.mkdir(parents=True, exist_ok=True)
                env["HOME"] = str(home)
            if agent:
                give(values["workspace"], agent)
                env.update(USER=agent, LOGNAME=agent)
                options = {"user": agent, "group": agent, "extra_groups": []}
            elif split:
                for item in (values["workspace"], home):
                    chmod_nofollow(item, 0o2775)
            guard(repo)
            install_skills(env, generated, layer)
            apply_layer(env, generated, layer)
            apply_telemetry(env, generated)
            apply_relay(env, generated)
            repo.stage = "opencode"
            command = shlex.split(os.environ.get("OPENCODE_COMMAND",
                                                 "opencode serve --hostname 127.0.0.1 --port {port}").format(port=port))
            if split:  # OpenCode lancé par le conteneur de l'agent (agent_entry.py), qui peut démarrer après la porte
                write_launch(split, command, repo.work, env)
                log("lancement_ecrit", dossier=str(split))
                listening(port, None, 300)
            else:
                opencode.append(subprocess.Popen(command, cwd=repo.work, env=env, **options))
                listening(port, opencode[-1])
            try:  # première requête : OpenCode finit de s'initialiser (jusqu'à une minute), avant l'entrée de l'utilisateur
                opencode_call(port, auth, "GET", "/api/session", None, 120)
            except (OSError, ValueError) as error:
                log("opencode_lent", erreur=str(error)[:200])
            repo.stage = "conversation"
            if start_info:
                kickoff(start_info)
            repo.ready.set()
            threading.Thread(target=autocommit, daemon=True).start()

    handler = type("BoundGate", (Gate,), {"key": os.environ["SESSION_KEY"].encode(), "repo": repo,
                                          "upstream": f"http://127.0.0.1:{port}", "auth": auth,
                                          "start": staticmethod(launch), "kickoff": staticmethod(kickoff),
                                          "assets": load_assets(), "bus": bus,
                                          "upload_max": int(float(os.environ.get("UPLOAD_MAX_MB", "50")) * 1024 * 1024)})
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), handler)
    server.daemon_threads = True

    def shutdown(*_):
        stop.set()
        threading.Thread(target=server.shutdown).start()

    signal.signal(signal.SIGTERM, shutdown)
    launch()  # espace déjà copié : reprise immédiate, sans GitLab
    log("prete", port=server.server_port, espace="repris" if repo.ready.is_set() else "en attente du hub")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop.set()
    for process in opencode:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
    if split:
        (split / LAUNCH_FILE).unlink(missing_ok=True)
    else:
        shutil.rmtree(generated, ignore_errors=True)
    try:
        commits[0] += repo.commit("arrêt de la session")
    except RuntimeError as error:
        errors.append(f"commit à l'arrêt : {error}")
    print(json.dumps({"command": "serve", "commits": commits[0], "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["serve"])
    parser.parse_args()
    return serve()


if __name__ == "__main__":
    sys.exit(main())
