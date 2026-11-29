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
   les changements sont validés et poussés sur la branche de la session, avec le jeton GIT_TOKEN.
   Une réponse de l'agent donne ainsi un commit, poussé peu après la fin de son écriture.

Variables : SESSION_KEY, OPENCODE_SERVER_PASSWORD, MISSION_REPO, MISSION_BRANCH, MISSION_BASE
(défaut : main), WORKSPACE (/workspace), GIT_STATE (/var/lib/myskills-git), AGENT_USER, GIT_TOKEN,
PORT (8080), OPENCODE_PORT (4096), OPENCODE_COMMAND (opencode web --hostname 127.0.0.1 --port {port}),
WATCH_SECONDS (5), QUIET_SECONDS (20), AUTOSAVE_SECONDS (300), GIT_AUTHOR_NAME, GIT_AUTHOR_EMAIL.

    uv run deploy/remote-mission/service/scripts/session_entry.py serve
"""

import argparse
import base64
import json
import os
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
GATE_ONLY = ("SESSION_KEY", "GIT_TOKEN", "GIT_DIR", "GIT_WORK_TREE", "GIT_STATE")  # jamais transmis à l'agent
HELPER = '!f() { echo username=oauth2; echo "password=$GIT_TOKEN"; }; f'


def log(event: str, **fields) -> None:
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


class Repo:
    """Copie de travail à état git séparé : les fichiers sont à l'agent, .git reste à la porte.

    Configuration système et globale ignorées, crochets coupés : rien de ce que l'agent écrit dans
    les fichiers de la mission ne s'exécute quand la porte valide et pousse.
    """

    def __init__(self, work: Path, state: Path):
        self.work, self.state = work, state

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = {**os.environ, "GIT_DIR": str(self.state), "GIT_WORK_TREE": str(self.work), "GIT_TERMINAL_PROMPT": "0",
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        options = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", "-c", "safe.directory=*",
                   "-c", "credential.helper="]
        if os.environ.get("GIT_TOKEN"):
            options += ["-c", f"credential.helper={HELPER}"]
        result = subprocess.run(["git", *options, *args], cwd=self.work, capture_output=True, text=True,
                                encoding="utf-8", env=env)
        if check and result.returncode:
            raise RuntimeError(f"git {args[0]} : {(result.stderr or result.stdout).strip()[-300:]}")
        return result

    def prepare(self, repo: str, branch: str, base: str) -> str:
        """Branche de la session prête ; 'reprise', 'restauree' (fichiers du volume gardés) ou 'copie'."""
        self.work.mkdir(parents=True, exist_ok=True)
        if (self.state / "HEAD").is_file():
            return "reprise"
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.run("init", "--quiet")
        self.run("remote", "add", "origin", repo)
        self.run("fetch", "--quiet", "origin")
        remote = self.run("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}", check=False).returncode == 0
        self.run("update-ref", f"refs/heads/{branch}", f"origin/{branch}" if remote else f"origin/{base}")
        self.run("symbolic-ref", "HEAD", f"refs/heads/{branch}")
        if any(self.work.iterdir()):
            self.run("reset", "--quiet")  # index sur la branche, fichiers du volume gardés
            return "restauree"
        self.run("reset", "--quiet", "--hard")
        return "copie"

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

    def save(self, branch: str, reason: str) -> bool:
        """Valide et pousse les changements ; False si rien à sauver."""
        if not self.run("status", "--porcelain", check=False).stdout.strip():
            return False
        name = os.environ.get("GIT_AUTHOR_NAME", "myskills-session")
        email = os.environ.get("GIT_AUTHOR_EMAIL", "myskills-session@localhost")
        self.run("add", "-A")
        self.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "-m", f"session : {reason}")
        self.run("push", "--quiet", "origin", f"HEAD:refs/heads/{branch}")
        log("sauvegarde", branch=branch, raison=reason)
        return True


def give(path: Path, user: str) -> None:
    """Rend les fichiers de la mission à l'agent (la porte, en root, vient de les écrire)."""
    for item in [path, *path.rglob("*")]:
        shutil.chown(item, user, user)


class Gate(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    key: bytes = b""
    upstream = ""
    auth = ""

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
        relay.forward(self, self.upstream, {"Authorization": self.auth})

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
    repo = Repo(values["workspace"] / "mission", values["state"])
    try:
        how = repo.prepare(os.environ["MISSION_REPO"], branch, os.environ.get("MISSION_BASE", "main"))
    except RuntimeError as error:
        print(json.dumps({"command": "serve", "saves": 0, "errors": [f"copie de la mission : {error}"],
                          "warnings": warnings}, ensure_ascii=False))
        return 1
    log("copie", branch=branch, etat=how)
    env = {k: v for k, v in os.environ.items() if k not in GATE_ONLY}
    options: dict = {}
    if agent:
        home = values["workspace"] / "home"
        home.mkdir(parents=True, exist_ok=True)
        give(values["workspace"], agent)
        env.update(HOME=str(home), USER=agent, LOGNAME=agent)
        options = {"user": agent, "group": agent, "extra_groups": []}
    port = int(os.environ.get("OPENCODE_PORT", "4096"))
    command = shlex.split(os.environ.get("OPENCODE_COMMAND", "opencode web --hostname 127.0.0.1 --port {port}").format(port=port))
    opencode = subprocess.Popen(command, cwd=repo.work, env=env, **options)
    auth = "Basic " + base64.b64encode(f"opencode:{os.environ['OPENCODE_SERVER_PASSWORD']}".encode()).decode()
    handler = type("BoundGate", (Gate,), {"key": os.environ["SESSION_KEY"].encode(),
                                          "upstream": f"http://127.0.0.1:{port}", "auth": auth})
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), handler)
    server.daemon_threads = True
    stop = threading.Event()
    saves = [0]

    def autosave() -> None:
        """Sauve quand les fichiers ne bougent plus (fin d'une réponse de l'agent), ou au plus tard après every."""
        watch = float(os.environ.get("WATCH_SECONDS", "5"))
        quiet = float(os.environ.get("QUIET_SECONDS", "20"))
        every = float(os.environ.get("AUTOSAVE_SECONDS", "300"))
        last, moved, dirty, retry = (), 0.0, 0.0, 0.0
        while not stop.wait(watch):
            now, mark = time.monotonic(), repo.changes()
            if not mark:
                last = ()
                continue
            if mark != last:
                last, moved, dirty = mark, now, dirty if last else now
            if now < retry or (now - moved < quiet and now - dirty < every):
                continue
            try:
                saves[0] += repo.save(branch, "sauvegarde automatique")
                last = ()
            except RuntimeError as error:
                retry = now + 60
                log("sauvegarde_echec", erreur=str(error)[:200])

    def shutdown(*_):
        stop.set()
        threading.Thread(target=server.shutdown).start()

    signal.signal(signal.SIGTERM, shutdown)
    threading.Thread(target=autosave, daemon=True).start()
    log("prete", port=server.server_port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop.set()
    opencode.terminate()
    try:
        opencode.wait(timeout=20)
    except subprocess.TimeoutExpired:
        opencode.kill()
    try:
        saves[0] += repo.save(branch, "arrêt de la session")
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
