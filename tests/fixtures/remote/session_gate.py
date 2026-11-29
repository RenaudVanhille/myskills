"""Point d'entrée d'une session (session_entry.py) face à une origine git et un OpenCode simulés.

Variables absentes et branche de départ refusées ; porte : sans signature, mauvaise clé, signature
périmée ou d'un autre chemin refusées (401), requête signée relayée avec le mot de passe d'OpenCode,
sans la signature ; clé et jeton git absents de l'environnement de l'agent ; état git hors de la
copie de travail ; sauvegarde dès que les fichiers ne bougent plus et à l'arrêt poussées sur la branche de la session ;
redémarrage sans état git : fichiers du volume gardés puis poussés.

Usage : python session_gate.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import hashlib
import http.client
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
import relay  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-gate-"))
KEY = "c" * 40
errors: list[str] = []

FAKE = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
Path(os.environ["FAKE_ENV_OUT"]).write_text(json.dumps({"env": sorted(os.environ), "cwd": os.getcwd()}))
Path("note.md").write_text("écrit par l'agent\\n", encoding="utf-8")
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def answer(self, extra=b""):
        body = json.dumps({"authorization": self.headers.get("Authorization"), "path": self.path,
                           "signature": self.headers.get("X-Myskills-Signature"), "cookie": self.headers.get("Cookie"),
                           "body": extra.decode()}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self): self.answer()
    def do_POST(self): self.answer(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def git(*args: str, cwd: Path = OUT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8").stdout


def run_once(env: dict) -> dict:
    result = subprocess.run([sys.executable, str(SCRIPTS / "session_entry.py"), "serve"], env=env, capture_output=True,
                            text=True, encoding="utf-8", timeout=60)
    try:
        return {"code": result.returncode, **json.loads(result.stdout)}
    except ValueError:
        return {"code": result.returncode, "errors": [result.stdout + result.stderr]}


def request(port: int, method: str, path: str, signature: str | None = None, body: str = ""):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Cookie": "ui=1", **({relay.HEADER: signature} if signature else {})}
    conn.request(method, path, body=body.encode() or None, headers=headers)
    response = conn.getresponse()
    data = response.read().decode("utf-8", "replace")
    conn.close()
    return response.status, data


def wait(port: int) -> bool:
    for _ in range(100):
        try:
            if request(port, "GET", "/_gate/sante")[0] == 200:
                return True
        except OSError:
            pass
        time.sleep(0.1)
    return False


def start(env: dict) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, str(SCRIPTS / "session_entry.py"), "serve"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")


def stop(process: subprocess.Popen) -> tuple[dict, str]:
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=60)
    try:
        return json.loads(out), err
    except ValueError:
        return {"errors": [out]}, err


def signed(port: int, method: str, path: str) -> tuple[int, dict]:
    status, body = request(port, method, path, relay.sign(KEY.encode(), method, path))
    try:
        return status, json.loads(body)
    except ValueError:
        return status, {}


def tree(branch: str, origin: Path) -> str:
    return git("--git-dir", str(origin), "ls-tree", "--name-only", branch)


def until(check, seconds: float = 10) -> bool:
    for _ in range(int(seconds / 0.2)):
        if check():
            return True
        time.sleep(0.2)
    return False


def remote_commit(origin: Path, branch: str, name: str, text: str) -> None:
    """Retouche faite dans GitLab sur la branche de la session."""
    other = OUT / f"retouche-{name}"
    git("clone", "--quiet", "--branch", branch, str(origin), str(other))
    (other / name).write_text(text, encoding="utf-8")
    git("add", "-A", cwd=other)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "retouche", cwd=other)
    git("push", "--quiet", "origin", f"HEAD:refs/heads/{branch}", cwd=other)


def main() -> int:
    if not hasattr(signal, "SIGKILL"):  # SIGTERM au processus fils : POSIX seulement (le conteneur est Linux)
        print(json.dumps({"errors": [], "warnings": ["contrôle POSIX ignoré sous Windows"]}))
        return 0
    base = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "SESSION_", "MISSION_", "AGENT_"))}
    missing = run_once(base)
    expect("variables absentes acceptées", missing["code"] == 1 and any("SESSION_KEY" in e for e in missing["errors"]))
    short = run_once({**base, "SESSION_KEY": "court", "OPENCODE_SERVER_PASSWORD": "p", "MISSION_REPO": "x",
                      "MISSION_BRANCH": "main"})
    expect("clé courte acceptée", any("32 caractères" in e for e in short["errors"]))
    expect("branche de départ acceptée comme branche de session", any("MISSION_BRANCH" in e for e in short["errors"]))

    origin, seed = OUT / "origin.git", OUT / "seed"
    git("init", "--quiet", "--bare", str(origin))
    git("clone", "--quiet", str(origin), str(seed))
    (seed / "mission.json").write_text('{"name": "portail"}\n', encoding="utf-8")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "--allow-empty", "-m", "init", cwd=seed)
    git("add", "-A", cwd=seed)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "mission", cwd=seed)
    git("push", "--quiet", "origin", "HEAD:refs/heads/main", cwd=seed)

    fake = OUT / "fake_opencode.py"
    fake.write_text(FAKE, encoding="utf-8")
    port, workspace, state = free_port(), OUT / "workspace", OUT / "git-state"
    env = {**base, "SESSION_KEY": KEY, "OPENCODE_SERVER_PASSWORD": "mdp-opencode", "MISSION_REPO": str(origin),
           "MISSION_BRANCH": "session/alice", "WORKSPACE": str(workspace), "GIT_STATE": str(state), "PORT": str(port),
           "OPENCODE_PORT": str(free_port()), "GIT_TOKEN": "jeton-git", "AUTOSAVE_SECONDS": "300", "WATCH_SECONDS": "0.2", "QUIET_SECONDS": "0.6", "RETRY_SECONDS": "0.5", "PULL_SECONDS": "0.5", "PREPARE_RETRY_SECONDS": "0.3",
           "OPENCODE_COMMAND": f"{shlex.quote(sys.executable)} {shlex.quote(str(fake))} {{port}}",
           "FAKE_ENV_OUT": str(OUT / "agent-env.json")}
    process = start(env)
    try:
        expect("porte non démarrée", wait(port))
        time.sleep(0.5)
        expect("sans signature : non refusé", request(port, "GET", "/api")[0] == 401)
        expect("mauvaise clé : non refusée", request(port, "GET", "/api", relay.sign(b"d" * 40, "GET", "/api"))[0] == 401)
        expect("signature périmée : non refusée",
               request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/api", time.time() - 600))[0] == 401)
        expect("signature d'un autre chemin : non refusée",
               request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/autre"))[0] == 401)
        expect("signature d'une autre méthode : non refusée",
               request(port, "POST", "/api", relay.sign(KEY.encode(), "GET", "/api"), "a=1")[0] == 401)
        status, body = request(port, "GET", "/api?x=1", relay.sign(KEY.encode(), "GET", "/api?x=1"))
        seen = json.loads(body) if status == 200 else {}
        expect(f"requête signée non relayée ({status})", status == 200 and seen.get("path") == "/api?x=1")
        expect("mot de passe d'OpenCode absent", seen.get("authorization", "").startswith("Basic ")
               and seen["authorization"] != "Basic ")
        expect("signature transmise à OpenCode", seen.get("signature") is None)
        status, body = request(port, "POST", "/msg", relay.sign(KEY.encode(), "POST", "/msg"), "texte=bonjour")
        expect("POST signé non relayé", status == 200 and json.loads(body).get("body") == "texte=bonjour")

        agent = json.loads((OUT / "agent-env.json").read_text(encoding="utf-8"))
        expect("clé de la session visible de l'agent", "SESSION_KEY" not in agent["env"])
        expect("jeton git visible de l'agent", "GIT_TOKEN" not in agent["env"] and "GIT_STATE" not in agent["env"])
        expect("agent hors de la copie de travail", Path(agent["cwd"]) == workspace / "mission")
        expect("état git dans la copie de travail", not (workspace / "mission" / ".git").exists() and (state / "HEAD").is_file())

        for _ in range(50):
            if "note.md" in git("--git-dir", str(origin), "ls-tree", "--name-only", "session/alice"):
                break
            time.sleep(0.2)
        expect("sauvegarde à la fin de l'écriture non poussée", "note.md" in git("--git-dir", str(origin), "ls-tree", "--name-only", "session/alice"))
        expect("état non signé lisible", request(port, "GET", "/_gate/etat")[0] == 401)
        expect("état : travail non sauvé", until(lambda: signed(port, "GET", "/_gate/etat")[1].get("saved") is True))

        # Retouche dans GitLab sans conflit : fusionnée, puis poussée.
        remote_commit(origin, "session/alice", "retouche.md", "faite dans GitLab\n")
        (workspace / "mission" / "suite.md").write_text("suite\n", encoding="utf-8")
        expect("retouche GitLab non fusionnée",
               until(lambda: {"retouche.md", "suite.md"} <= set(tree("session/alice", origin).split())))
        expect("fichier de la retouche absent de la copie", until(lambda: (workspace / "mission" / "retouche.md").exists()))

        # GitLab injoignable : commit gardé, état non sauvé, puis poussé au retour.
        hidden = origin.with_name("origin-cache.git")
        origin.rename(hidden)
        (workspace / "mission" / "panne.md").write_text("pendant la panne\n", encoding="utf-8")
        code, answer = signed(port, "POST", "/_gate/sauver")
        expect(f"sauvegarde impossible annoncée réussie ({code})", code == 503 and answer.get("saved") is False and answer.get("error"))
        hidden.rename(origin)
        expect("commit non poussé jamais réessayé", until(lambda: "panne.md" in tree("session/alice", origin)))
        code, answer = signed(port, "POST", "/_gate/sauver")
        expect(f"sauvegarde demandée par le hub ({code})", code == 200 and answer.get("saved") is True and not answer.get("rescue"))
        remote_commit(origin, "session/alice", "ide.md", "poussé depuis l'IDE\n")
        expect("session non mise à jour depuis GitLab", until(lambda: (workspace / "mission" / "ide.md").exists()))
        # Jeton du propriétaire donné par le hub : signé, corps couvert par son empreinte.
        body = json.dumps({"token": "jeton-alice", "name": "Alice Martin", "email": "alice@exemple.local"})
        digest = hashlib.sha256(body.encode()).hexdigest()
        expect("jeton non signé accepté", request(port, "POST", f"/_gate/jeton?h={digest}", None, body)[0] == 401)
        wrong = "/_gate/jeton?h=" + "0" * 64
        expect("jeton à empreinte fausse accepté",
               request(port, "POST", wrong, relay.sign(KEY.encode(), "POST", wrong), body)[0] == 400)
        path = f"/_gate/jeton?h={digest}"
        expect("jeton signé refusé", request(port, "POST", path, relay.sign(KEY.encode(), "POST", path), body)[0] == 200)
        token_file = Path(f"{state}-jeton")
        expect("jeton non gardé par la porte seule", token_file.read_text(encoding="utf-8") == "jeton-alice"
               and token_file.stat().st_mode & 0o077 == 0)
        (workspace / "mission" / "fin.md").write_text("fin\n", encoding="utf-8")
    finally:
        result, log = stop(process)
    expect(f"arrêt en erreur : {result.get('errors')}", result.get("errors") == [] and result.get("saves", 0) >= 1)
    files = git("--git-dir", str(origin), "ls-tree", "--name-only", "session/alice")
    expect("sauvegarde à l'arrêt non poussée", "fin.md" in files and "mission.json" in files)
    expect("commit non signé du nom de l'utilisateur du jeton",
           git("--git-dir", str(origin), "log", "-1", "--format=%an <%ae>", "session/alice").strip()
           == "Alice Martin <alice@exemple.local>")
    expect("branche de départ modifiée", "note.md" not in git("--git-dir", str(origin), "ls-tree", "--name-only", "main"))
    expect("journal sans secret", KEY not in log and "jeton-git" not in log and "mdp-opencode" not in log)

    # Nouveau conteneur : état git perdu, volume gardé avec un fichier non sauvé.
    for item in sorted(state.rglob("*"), reverse=True):
        item.rmdir() if item.is_dir() else item.unlink()
    (workspace / "mission" / "reste.md").write_text("non sauvé\n", encoding="utf-8")
    remote_commit(origin, "session/alice", "fin.md", "corrigé dans l'IDE\n")  # pendant que la session dort
    hidden = origin.with_name("origin-cache.git")
    origin.rename(hidden)  # GitLab injoignable (ou jeton absent) au réveil
    process = start(env)
    try:
        expect("porte non redémarrée", wait(port))
        expect("session non prête relayée", request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/api"))[0] == 503)
        answer = signed(port, "GET", "/_gate/etat")[1]
        expect("session non prête annoncée sauvée", answer.get("saved") is False and "pas encore prête" in str(answer.get("error")))
        hidden.rename(origin)
        expect("copie non réessayée", until(lambda: signed(port, "GET", "/_gate/etat")[1].get("saved") is True))
    finally:
        result, log = stop(process)
    expect("redémarrage : volume non repris", '"etat": "restauree"' in log)

    # Conflit avec une retouche GitLab : rien d'écrasé, travail poussé sur une branche de secours.
    process = start(env)
    try:
        expect("porte non relancée", wait(port))
        remote_commit(origin, "session/alice", "note.md", "version GitLab\n")
        (workspace / "mission" / "note.md").write_text("version de l'agent\n", encoding="utf-8")
        expect("conflit : pas de branche de secours", until(lambda: signed(port, "GET", "/_gate/etat")[1].get("rescue") is True))
        answer = signed(port, "GET", "/_gate/etat")[1]
        rescue = answer.get("branch", "")
        shown = git("--git-dir", str(origin), "show", f"{rescue}:note.md") if rescue.startswith("session/alice-secours-") else ""
        expect("conflit : travail de l'agent absent de la branche de secours", shown == "version de l'agent\n")
        expect("conflit : retouche GitLab écrasée",
               git("--git-dir", str(origin), "show", "session/alice:note.md") == "version GitLab\n")
    finally:
        stop(process)
    files = git("--git-dir", str(origin), "ls-tree", "--name-only", "session/alice")
    expect("redémarrage : fichier du volume perdu", "reste.md" in files and "fin.md" in files)
    expect("redémarrage : travail fait dans l'IDE défait",
           git("--git-dir", str(origin), "show", "session/alice:fin.md") == "corrigé dans l'IDE\n"
           and (workspace / "mission" / "fin.md").read_text(encoding="utf-8") == "corrigé dans l'IDE\n")
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
