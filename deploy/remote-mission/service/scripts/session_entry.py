# /// script
# requires-python = ">=3.10"
# ///
"""Point d'entrée d'une session : copie de la mission, OpenCode web, porte signée, sauvegarde git.

Lancé dans le conteneur de la session (une app Container Apps par session, créée par le hub).
1. Copie de travail : fichiers dans WORKSPACE/mission (volume de la session), état git dans
   GIT_STATE (disque du conteneur, hors de portée de l'agent). Première fois : branche de la
   session reprise depuis GitLab, ou créée depuis MISSION_BASE. Après un redémarrage, les fichiers
   du volume sont gardés tels quels et l'état git est refait depuis GitLab.
2. OpenCode web écoute sur 127.0.0.1 seulement, avec son mot de passe, sous le compte AGENT_USER
   quand la porte tourne en root : l'agent ne lit ni la clé de la session, ni le jeton git, ni
   l'état git (crochets, configuration), réservés à la porte.
3. La porte écoute sur PORT : toute requête sans signature valide du hub (clé SESSION_KEY,
   lib/relay.py) est refusée ; sinon elle est relayée vers OpenCode web, mot de passe ajouté.
   Une autre session de l'environnement, qui n'a pas la clé, reçoit 401.
4. Sauvegarde : dès que les fichiers ne bougent plus depuis QUIET_SECONDS (vérifiés toutes les
   WATCH_SECONDS), au plus tard AUTOSAVE_SECONDS après le premier changement, et à l'arrêt (SIGTERM),
   les changements sont validés et poussés sur la branche de la session. Une réponse de l'agent
   donne ainsi un commit, poussé peu après la fin de son écriture.
5. Jeton : la session pousse avec le jeton GitLab de son propriétaire, que le hub lui donne et
   renouvelle (POST /_gate/jeton, signé, corps couvert par son empreinte) ; gardé dans GIT_TOKEN_FILE,
   lisible de la porte seule, avec le nom et le courriel de l'auteur des commits. Tant qu'il manque,
   la copie de la mission attend (page d'attente) ; un push qui échoue est réessayé.

Variables : SESSION_KEY, OPENCODE_SERVER_PASSWORD, MISSION_REPO, MISSION_BRANCH, MISSION_BASE
(défaut : main), WORKSPACE (/workspace), GIT_STATE (/var/lib/myskills-git), AGENT_USER,
GIT_TOKEN_FILE (GIT_STATE-jeton), GIT_TOKEN (poste seul : jeton fixe, écrit dans GIT_TOKEN_FILE),
PORT (8080), OPENCODE_PORT (4096), OPENCODE_COMMAND (opencode web --hostname 127.0.0.1 --port {port}),
WATCH_SECONDS (5), QUIET_SECONDS (20), AUTOSAVE_SECONDS (300), RETRY_SECONDS (60), PULL_SECONDS (120),
GIT_AUTHOR_NAME, GIT_AUTHOR_EMAIL (remplacés par l'utilisateur du jeton).

    uv run deploy/remote-mission/service/scripts/session_entry.py serve
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import relay  # noqa: E402

REQUIRED = ("SESSION_KEY", "OPENCODE_SERVER_PASSWORD", "MISSION_REPO", "MISSION_BRANCH")
GATE_ONLY = ("SESSION_KEY", "GIT_TOKEN", "GIT_TOKEN_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_STATE")  # jamais transmis à l'agent
HELPER = '!f() { echo username=oauth2; printf "password=%s\\n" "$(cat "$MYSKILLS_TOKEN_FILE")"; }; f'
MAX_TOKEN_BODY = 8192


def log(event: str, **fields) -> None:
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


class Repo:
    """Copie de travail à état git séparé : les fichiers sont à l'agent, .git reste à la porte.

    Configuration système et globale ignorées, crochets coupés : rien de ce que l'agent écrit dans
    les fichiers de la mission ne s'exécute quand la porte valide et pousse.
    """

    def __init__(self, work: Path, state: Path, branch: str, agent: str = ""):
        self.work, self.state, self.branch, self.agent = work, state, branch, agent
        self.marker = work.parent / ".myskills-session.json"  # sur le volume : dernier commit poussé
        self.target = branch          # branche poussée : celle de la session, ou de secours après un conflit
        self.pushed = ""              # dernier commit présent sur GitLab
        self.last_save, self.last_error = 0.0, ""
        self.lock = threading.Lock()  # sauvegarde automatique et demande du hub
        self.token_file = Path(os.environ.get("GIT_TOKEN_FILE") or f"{state}-jeton")
        self.author = (os.environ.get("GIT_AUTHOR_NAME", "myskills-session"),
                       os.environ.get("GIT_AUTHOR_EMAIL", "myskills-session@localhost"))
        self.ready = threading.Event()

    def set_token(self, token: str, name: str = "", email: str = "") -> None:
        """Jeton GitLab du propriétaire : fichier 0600 de la porte, jamais dans l'environnement de l'agent."""
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.token_file.with_name(self.token_file.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token)
        os.replace(tmp, self.token_file)
        if name and email:
            self.author = (name, email)

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
        env = {**env, "GIT_DIR": str(self.state), "GIT_WORK_TREE": str(self.work), "GIT_TERMINAL_PROMPT": "0",
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        options = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", "-c", "safe.directory=*",
                   "-c", "credential.helper="]
        if self.token_file.is_file():
            env["MYSKILLS_TOKEN_FILE"] = str(self.token_file)
            options += ["-c", f"credential.helper={HELPER}"]
        result = subprocess.run(["git", *options, *args], cwd=self.work, capture_output=True, text=True,
                                encoding="utf-8", env=env)
        if check and result.returncode:
            raise RuntimeError(f"git {args[0]} : {(result.stderr or result.stdout).strip()[-300:]}")
        return result

    def prepare(self, repo: str, base: str) -> str:
        """Branche de la session prête ; 'reprise', 'restauree' (fichiers du volume gardés) ou 'copie'."""
        branch = self.branch
        self.work.mkdir(parents=True, exist_ok=True)
        if (self.state / "HEAD").is_file():
            self.pushed = self.head()
            return "reprise"
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.run("init", "--quiet")
        self.run("remote", "add", "origin", repo)
        self.run("fetch", "--quiet", "origin")
        remote = self.run("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}", check=False).returncode == 0
        self.run("update-ref", f"refs/heads/{branch}", f"origin/{branch}" if remote else f"origin/{base}")
        self.run("symbolic-ref", "HEAD", f"refs/heads/{branch}")
        self.pushed = self.head()
        if any(self.work.iterdir()):
            self.restore_base()
            self.run("reset", "--quiet")  # index sur la base des fichiers du volume, fichiers gardés
            return "restauree"
        self.run("reset", "--quiet", "--hard")
        return "copie"

    def restore_base(self) -> None:
        """Après un redémarrage, repart du dernier commit poussé par la session, pas du bout de la branche.

        La branche a pu avancer entre-temps (IDE local, GitLab) : partir de son bout ferait passer
        les fichiers du volume, plus anciens, pour des changements, et la sauvegarde suivante
        déferait ce travail. Depuis la base, ce qui reste est sauvé puis fusionné avec la branche.
        """
        try:
            mark = json.loads(self.marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        sha, target = str(mark.get("commit", "")), str(mark.get("branch", self.branch))
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or not target.startswith(self.branch):
            return
        if self.run("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode:
            return
        if target != self.branch and self.run("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{target}",
                                             check=False).returncode == 0:
            self.target = target  # la session travaillait sur sa branche de secours
        self.run("update-ref", f"refs/heads/{self.branch}", sha)
        self.pushed = sha
        log("base", commit=sha[:12], branch=self.target)

    def remember(self) -> None:
        tmp = self.marker.with_suffix(".tmp")
        tmp.write_text(json.dumps({"commit": self.pushed, "branch": self.target}), encoding="utf-8")
        tmp.replace(self.marker)

    def pull(self) -> bool:
        """Rien à sauver et la branche a avancé dans GitLab (IDE local) : mise à jour en avance rapide."""
        with self.lock:
            if self.run("status", "--porcelain", check=False).stdout.strip() or self.head() != self.pushed:
                return False
            if self.run("fetch", "--quiet", "origin", f"+refs/heads/{self.target}:refs/remotes/origin/{self.target}",
                        check=False).returncode:
                return False
            remote = f"refs/remotes/origin/{self.target}"
            if self.run("rev-parse", remote, check=False).stdout.strip() == self.head():
                return False
            if self.run("merge", "--quiet", "--ff-only", remote, check=False).returncode:
                return False  # branche divergente : la prochaine sauvegarde fusionne
            self.pushed = self.head()
            self.remember()
            if self.agent:
                give(self.work, self.agent)
            log("mise_a_jour", branch=self.target)
            return True

    def head(self) -> str:
        return self.run("rev-parse", "HEAD", check=False).stdout.strip()

    def status(self) -> dict:
        """État de la sauvegarde, pour le hub : tout est-il sur GitLab ?"""
        if not self.ready.is_set():
            return {"saved": False, "dirty": None, "branch": self.target, "rescue": False, "last_save": None,
                    "error": "copie de la mission pas encore prête" + (f" ({self.last_error})" if self.last_error else "")}
        with self.lock:
            dirty = bool(self.run("status", "--porcelain", check=False).stdout.strip())
            saved = not dirty and self.head() == self.pushed
            return {"saved": saved, "dirty": dirty, "branch": self.target, "rescue": self.target != self.branch,
                    "last_save": int(self.last_save) or None, "error": self.last_error or None}

    def changes(self) -> tuple:
        """Empreinte des fichiers changés (état, date, taille) : vide si rien à sauver."""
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

    def save(self, reason: str) -> bool:
        """Valide et pousse ; False si rien à sauver. Un commit non poussé l'est à la sauvegarde suivante.

        Branche modifiée dans GitLab entre-temps : sa version est fusionnée ; en cas de conflit, le
        travail part sur une branche de secours (session/<utilisateur>-secours-<date>), rien n'est écrasé.
        """
        with self.lock:
            try:
                return self._save(reason)
            except RuntimeError as error:
                self.last_error = str(error)[:300]
                raise

    def _save(self, reason: str) -> bool:
        if self.run("status", "--porcelain", check=False).stdout.strip():
            name, email = self.author
            self.run("add", "-A")
            self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "-m", f"session : {reason}")
        elif self.head() == self.pushed:
            return False
        pushed = self.run("push", "--quiet", "origin", f"HEAD:refs/heads/{self.target}", check=False)
        if pushed.returncode and re.search(r"rejected|fetch first|non-fast-forward", pushed.stderr):
            self.merge_remote()
            pushed = self.run("push", "--quiet", "origin", f"HEAD:refs/heads/{self.target}", check=False)
        if pushed.returncode:
            raise RuntimeError(f"git push : {pushed.stderr.strip()[-300:]}")
        self.pushed, self.last_save, self.last_error = self.head(), time.time(), ""
        self.remember()
        log("sauvegarde", branch=self.target, raison=reason)
        return True

    def merge_remote(self) -> None:
        """Fusionne la branche de GitLab ; en cas de conflit, bascule sur une branche de secours."""
        self.run("fetch", "--quiet", "origin", f"+refs/heads/{self.target}:refs/remotes/origin/{self.target}")
        name, email = self.author
        merged = self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "merge", "--quiet", "--no-edit",
                          f"refs/remotes/origin/{self.target}", check=False)
        if merged.returncode == 0:
            log("fusion", branch=self.target)
        else:
            self.run("merge", "--abort", check=False)
            self.target = f"{self.branch}-secours-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"
            log("secours", branch=self.target)
        if self.agent:
            give(self.work, self.agent)


def give(path: Path, user: str) -> None:
    """Rend les fichiers de la mission à l'agent (la porte, en root, vient de les écrire)."""
    for item in [path, *path.rglob("*")]:
        shutil.chown(item, user, user)


class Gate(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    key: bytes = b""
    upstream = ""
    auth = ""
    repo: "Repo | None" = None

    def log_message(self, *args):
        pass

    def handle_any(self) -> None:
        if self.path == "/_gate/sante" and self.command == "GET":
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
            return
        if not relay.verify(self.key, self.headers.get(relay.HEADER), self.command, self.path):
            log("refus", path=self.path.split("?")[0][:80])
            body = "signature du hub absente ou invalide\n".encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/_gate/etat" and self.command == "GET":
            return self.json(200, self.repo.status())
        if self.path == "/_gate/sauver" and self.command == "POST":
            if self.repo.ready.wait(30):
                try:
                    self.repo.save("demande du hub")
                except RuntimeError as error:
                    log("sauvegarde_echec", erreur=str(error)[:200])
            state = self.repo.status()
            return self.json(200 if state["saved"] else 503, state)
        if self.path.startswith("/_gate/jeton?h=") and self.command == "POST":
            return self.token()
        if self.path.startswith("/_gate/"):
            return self.json(404, {"error": "inconnu"})
        if not self.repo.ready.is_set():
            return self.waiting()
        relay.forward(self, self.upstream, {"Authorization": self.auth})

    def token(self) -> None:
        """Jeton du propriétaire donné par le hub : empreinte du corps signée avec le chemin."""
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_TOKEN_BODY:
            return self.json(400, {"ok": False, "error": "corps attendu"})
        body = self.rfile.read(length)
        if not hmac.compare_digest(hashlib.sha256(body).hexdigest(), self.path.split("?h=", 1)[1]):
            log("refus", path="/_gate/jeton")
            return self.json(400, {"ok": False, "error": "empreinte du corps invalide"})
        try:
            data = json.loads(body)
            self.repo.set_token(str(data["token"]), str(data.get("name", "")), str(data.get("email", "")))
        except (ValueError, KeyError, TypeError, OSError):
            return self.json(400, {"ok": False, "error": "jeton illisible"})
        log("jeton")
        return self.json(200, {"ok": True})

    def waiting(self) -> None:
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            body = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta http-equiv="refresh" content="3">'
                    '<title>Session</title></head><body style="font:15px system-ui;margin:2rem">'
                    "<h1>La session se prépare</h1><p>Copie de la mission en cours ; cette page se recharge toute seule.</p>"
                    "</body></html>").encode("utf-8")
            self.send_response(503)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            body = "session en préparation\n".encode("utf-8")
            self.send_response(503)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Retry-After", "3")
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

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = handle_any


def settings() -> tuple[dict, list[str], list[str]]:
    """Variables lues et contrôlées : (valeurs, erreurs, avertissements)."""
    errors = [f"variable absente : {name}" for name in REQUIRED if not os.environ.get(name)]
    if os.environ.get("SESSION_KEY") and len(os.environ["SESSION_KEY"]) < 32:
        errors.append("variable SESSION_KEY : 32 caractères au moins")
    agent, warnings = os.environ.get("AGENT_USER", ""), []
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    if agent and not root:
        errors.append("AGENT_USER demande une porte lancée en root (changement de compte de l'agent)")
    elif not agent:
        warnings.append("AGENT_USER absent : l'agent tourne sous le compte de la porte (poste seul, tests)")
    if os.environ.get("MISSION_BRANCH", "").strip("/") in ("", os.environ.get("MISSION_BASE", "main")):
        errors.append("MISSION_BRANCH : branche propre à la session attendue, distincte de MISSION_BASE")
    workspace = Path(os.environ.get("WORKSPACE", "/workspace"))
    return {"workspace": workspace, "state": Path(os.environ.get("GIT_STATE", "/var/lib/myskills-git")),
            "branch": os.environ.get("MISSION_BRANCH", ""), "agent": agent}, errors, warnings


def serve() -> int:
    values, errors, warnings = settings()
    if errors:
        print(json.dumps({"command": "serve", "saves": 0, "errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 1
    for warning in warnings:
        log("avertissement", message=warning)
    branch, agent = values["branch"], values["agent"]
    repo = Repo(values["workspace"] / "mission", values["state"], branch, agent)
    if os.environ.get("GIT_TOKEN"):
        repo.set_token(os.environ["GIT_TOKEN"])
    port = int(os.environ.get("OPENCODE_PORT", "4096"))
    auth = "Basic " + base64.b64encode(f"opencode:{os.environ['OPENCODE_SERVER_PASSWORD']}".encode()).decode()
    handler = type("BoundGate", (Gate,), {"key": os.environ["SESSION_KEY"].encode(), "repo": repo,
                                          "upstream": f"http://127.0.0.1:{port}", "auth": auth})
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), handler)
    server.daemon_threads = True
    stop = threading.Event()
    saves = [0]
    opencode: list[subprocess.Popen] = []

    def start() -> None:
        """Copie de la mission (réessayée tant que le jeton manque ou que GitLab ne répond pas), puis OpenCode."""
        while not stop.is_set():
            try:
                how = repo.prepare(os.environ["MISSION_REPO"], os.environ.get("MISSION_BASE", "main"))
                break
            except RuntimeError as error:
                repo.last_error = str(error)[:300]
                for item in sorted(repo.state.glob("*"), reverse=True) if repo.state.is_dir() else []:
                    shutil.rmtree(item) if item.is_dir() else item.unlink()  # état git refait au prochain essai
                log("copie_attente", erreur=repo.last_error[:200])
                stop.wait(float(os.environ.get("PREPARE_RETRY_SECONDS", "3")))
        else:
            return
        repo.last_error = ""
        log("copie", branch=branch, etat=how)
        repo.ready.set()
        try:
            repo.remember()
            if how == "restauree":
                repo.save("reprise après redémarrage")  # restes du volume, puis fusion de la branche
            repo.pull()
        except (RuntimeError, OSError) as error:
            log("sauvegarde_echec", erreur=str(error)[:200])
        env = {k: v for k, v in os.environ.items() if k not in GATE_ONLY}
        options: dict = {}
        if agent:
            home = values["workspace"] / "home"
            home.mkdir(parents=True, exist_ok=True)
            give(values["workspace"], agent)
            env.update(HOME=str(home), USER=agent, LOGNAME=agent)
            options = {"user": agent, "group": agent, "extra_groups": []}
        command = shlex.split(os.environ.get("OPENCODE_COMMAND", "opencode web --hostname 127.0.0.1 --port {port}").format(port=port))
        if not stop.is_set():
            opencode.append(subprocess.Popen(command, cwd=repo.work, env=env, **options))
            threading.Thread(target=autosave, daemon=True).start()

    def autosave() -> None:
        """Sauve quand les fichiers ne bougent plus (fin d'une réponse de l'agent), ou au plus tard après every."""
        watch = float(os.environ.get("WATCH_SECONDS", "5"))
        quiet = float(os.environ.get("QUIET_SECONDS", "20"))
        every = float(os.environ.get("AUTOSAVE_SECONDS", "300"))
        pull_every = float(os.environ.get("PULL_SECONDS", "120"))
        last, moved, dirty, retry, pulled = (), 0.0, 0.0, 0.0, time.monotonic()
        while not stop.wait(watch):
            now, mark = time.monotonic(), repo.changes()
            if not mark and repo.head() == repo.pushed:
                last = ()
                if now - pulled >= pull_every:
                    pulled = now
                    repo.pull()
                continue
            if mark != last:
                last, moved, dirty = mark, now, dirty if last else now
            if now < retry or (mark and now - moved < quiet and now - dirty < every):
                continue  # commit non poussé (GitLab injoignable) : réessayé dès retry
            try:
                saves[0] += repo.save("sauvegarde automatique")
                last = ()
            except RuntimeError as error:
                retry = now + float(os.environ.get("RETRY_SECONDS", "60"))
                log("sauvegarde_echec", erreur=str(error)[:200])

    def shutdown(*_):
        stop.set()
        threading.Thread(target=server.shutdown).start()

    signal.signal(signal.SIGTERM, shutdown)
    threading.Thread(target=start, daemon=True).start()
    log("prete", port=server.server_port)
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
    if not repo.ready.is_set():
        warnings.append(f"copie de la mission jamais prête : {repo.last_error or 'arrêt pendant la préparation'}")
    else:
        try:
            saves[0] += repo.save("arrêt de la session")
        except RuntimeError as error:
            errors.append(f"sauvegarde à l'arrêt : {error}")
    print(json.dumps({"command": "serve", "saves": saves[0], "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["serve"])
    parser.parse_args()
    return serve()


if __name__ == "__main__":
    sys.exit(main())
