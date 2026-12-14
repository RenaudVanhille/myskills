"""Panneau des fichiers d'OpenCode et configuration de l'agent dans une session (session_entry.py, lib/arbre.py).

Fichiers changés d'après git status : ajout, changement, suppression, rien pour un fichier qui vient
d'être validé (commit) ; événements filesystem.changed pour le fichier et ses dossiers parents, dans
le dossier réel de la mission ; flux /api/event relayé avec les événements de la porte entre deux
événements d'OpenCode, jamais au milieu d'un ; skills et agents installés dans un dossier de la
porte en lecture seule (OPENCODE_CONFIG_DIR), modèle de chaque niveau dans les agents.

Usage : python arbre.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import http.client
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
import arbre  # noqa: E402

errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def check_changes(work: Path) -> None:
    (work / "documents").mkdir(parents=True)
    (work / "a.md").write_text("a", encoding="utf-8")
    before = (("?? a.md", 1, 1), (" M b.md", 1, 1), (" M c.md", 1, 1))
    after = (("?? a.md", 1, 1), (" M b.md", 2, 3), ("?? documents/sous/n.pdf", 1, 1), (" D d.md", 0, 0))
    found = dict(arbre.changed(before, after, work))
    expect(f"changements : {found}", found == {"b.md": "change", "documents/sous/n.pdf": "add", "d.md": "unlink",
                                               "c.md": "unlink"})
    (work / "c.md").write_text("c", encoding="utf-8")
    found = dict(arbre.changed(before, after, work))
    expect("fichier validé (sorti de git status, présent) : rien à publier", "c.md" not in found)
    events = [json.loads(e[len(b"data: "):]) for e in arbre.payloads([("documents/sous/n.pdf", "add")], work)]
    root = os.path.realpath(work)
    expect("événements : dossiers parents puis fichier",
           [(e["data"]["file"], e["data"]["event"]) for e in events] ==
           [(os.path.join(root, "documents"), "add"), (os.path.join(root, "documents", "sous"), "add"),
            (os.path.join(root, "documents", "sous", "n.pdf"), "add")])
    expect("événements : type et dossier de la mission",
           all(e["type"] == "filesystem.changed" and e["location"]["directory"] == root for e in events))
    expect("identifiants distincts", len({e["id"] for e in events}) == len(events))


class Upstream(BaseHTTPRequestHandler):
    """OpenCode simulé : flux SSE envoyé par morceaux coupés au milieu d'un événement."""
    protocol_version = "HTTP/1.1"
    release = threading.Event()

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Authorization-Seen", self.headers.get("Authorization") or "")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(b'data: {"type":"server.connected"}\n\ndata: {"type":"un')
        self.wfile.flush()
        self.release.wait(5)
        self.wfile.write(b'","n":1}\n\n: heartbeat\n\n')
        self.wfile.flush()
        time.sleep(0.3)


def serve(handler) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def check_stream(work: Path) -> None:
    upstream = serve(Upstream)
    bus = arbre.Bus()

    class Gate(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            arbre.stream(self, f"http://127.0.0.1:{upstream.server_port}", {"Authorization": "Basic secret"}, bus)

    gate = serve(Gate)
    conn = http.client.HTTPConnection("127.0.0.1", gate.server_port, timeout=10)
    conn.request("GET", "/api/event", headers={"Cookie": "hub=1"})
    response = conn.getresponse()
    expect("mot de passe d'OpenCode ajouté par la porte", response.getheader("Authorization-Seen") == "Basic secret")
    first = response.read1(65536)
    for _ in range(50):  # abonnement du flux au bus, fait juste après l'envoi des en-têtes
        if bus.queues:
            break
        time.sleep(0.05)
    bus.publish(arbre.payloads([("x.md", "add")], work))
    time.sleep(0.3)
    Upstream.release.set()
    body = first
    try:
        while chunk := response.read1(65536):
            body += chunk
    except OSError:
        pass
    conn.close()
    events = [part for part in body.decode().split("\n\n") if part]
    kinds = [part for part in events if part.startswith("data:")]
    expect(f"flux : événement d'OpenCode entier, puis celui de la porte, puis la suite ({events})",
           len(kinds) == 3 and '"server.connected"' in kinds[0] and "filesystem.changed" in kinds[1]
           and '"un","n":1' in kinds[2])
    for _ in range(50):
        if not bus.queues:
            break
        time.sleep(0.05)
    expect("flux fermé : désabonné du bus", not bus.queues)
    upstream.shutdown()
    gate.shutdown()


def check_install(folder: Path) -> None:
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    folder.mkdir(parents=True)
    models = folder / "models.json"
    models.write_text(json.dumps({"opencode": {"simple": "foundry/claude-haiku-5-5", "moyen": "foundry/claude-sonnet-5-5",
                                               "complexe": "foundry/claude-opus-5-5"}}), encoding="utf-8")
    os.environ.update(SKILLS_SOURCE=str(SKILLS.parent), SKILLS_MODELS=str(models))
    env = {k: v for k, v in os.environ.items()}
    env["HOME"] = str(folder / "home-agent")
    outside = folder / "interpreteur"  # cible d'un lien du dossier de configuration (environnement de uv)
    outside.write_text("#!/bin/sh\n", encoding="utf-8")
    outside.chmod(0o755)
    (folder / "config").mkdir(mode=0o755)
    (folder / "config" / "python").symlink_to(outside)
    entry.install_skills(env, folder)
    expect("droits posés sans suivre un lien (interpréteur partagé de uv gardé exécutable)",
           outside.stat().st_mode & 0o777 == 0o755)
    config = Path(env.get("OPENCODE_CONFIG_DIR", "/absent"))
    expect("OPENCODE_CONFIG_DIR : dossier de la porte, hors du HOME de l'agent",
           config.is_dir() and folder in config.parents and not (folder / "home-agent").exists())
    agent = config / "agents" / "document-extractor.md"
    expect("agents installés avec le modèle de leur niveau",
           agent.is_file() and "model: foundry/claude-sonnet-5-5" in agent.read_text(encoding="utf-8"))
    expect("skills installés", (config / "skills" / "doc-to-markdown" / "SKILL.md").is_file())
    rules = config / "AGENTS.md"
    expect("consignes de la session pour tous les agents (AGENTS.md) : scripts par uv run, glob et grep",
           rules.is_file() and "uv run" in rules.read_text(encoding="utf-8") and "glob" in rules.read_text(encoding="utf-8"))
    expect("configuration en lecture seule pour les autres comptes",
           all(not (p.stat().st_mode & 0o022) for p in [config, *config.rglob("*")]))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-arbre-") as temp:
        check_changes(Path(temp) / "mission")
        check_stream(Path(temp) / "mission")
        check_install(Path(temp) / "porte")
    print(json.dumps({"checks": "arbre", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
