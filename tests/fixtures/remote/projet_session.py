"""Projet complet d'une session téléchargé en archive zip (lib/projet.py, session_entry.py).

Archive de tous les fichiers du dernier enregistrement, travail en cours compris : accents, binaire et fichiers
cachés de la mission gardés, fichiers ignorés absents, configuration d'OpenCode de la mission et non les gardes de
la session, export-ignore de la mission sans effet, lien symbolique de l'agent jamais suivi, plus gros fichier
écarté quand l'archive est pleine. Porte : route signée, relecteur refusé, une archive à la fois. Conversation :
export Markdown paginé, joint à l'archive, sans les sous-agents ; OpenCode muet : archive sans conversation.

Usage : python projet_session.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import http.client
import importlib.util
import io
import json
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
import projet  # noqa: E402
import relay  # noqa: E402
import relecteurs  # noqa: E402

KEY = "k" * 40
API, CHAT = "/_myskills/api/projet", "/_myskills/api/conversation"
errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class Agent(BaseHTTPRequestHandler):
    """OpenCode simulé : une conversation de deux pages et celle d'un sous-agent."""
    work = ""

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        place = {"location": {"directory": self.work}}
        if url.path == "/api/session":
            data = {"data": [{"id": "ses_a", "title": "Démarrage", **place}, {"id": "ses_b", "parentID": "ses_a", "title": "Sous-agent", **place}]}
        elif query.get("cursor") == "p2/=":
            data = {"data": [{"type": "assistant", "time": {"created": 1700000002000}, "content": [
                {"type": "text", "text": "Voici **l'analyse**"}, {"type": "tool", "tool": "read", "state": {"title": "mission.json", "output": "contenu lu"}}]}], "cursor": {}}
        else:
            expect("ordre et curseur ensemble", "cursor" not in query)
            data = {"data": [{"type": "user", "time": {"created": 1700000001000}, "text": "Fais la revue"}], "cursor": {"next": "p2/="}}
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check_conversation(gate, port: int, work: Path) -> None:
    expect("export sans agent", call(port, path=CHAT)[0] == 404)
    agent = ThreadingHTTPServer(("127.0.0.1", 0), type("A", (Agent,), {"work": str(work)}))
    threading.Thread(target=agent.serve_forever, daemon=True).start()
    gate.upstream, before = f"http://127.0.0.1:{agent.server_address[1]}", gate.upstream
    try:
        code, headers, data = call(port, path=CHAT)
        text = data.decode("utf-8")
        expect(f"conversation ({code} {text[:200]!r})", code == 200 and "Portail-sinistres-conversation.md" in headers.get("content-disposition", "")
               and text.startswith("# Conversation : Portail sinistres") and "## Démarrage" in text and "Sous-agent" not in text
               and 0 < text.find("Fais la revue") < text.find("Voici **l'analyse**") < text.find("*Outil : read · mission.json*")
               and "contenu lu" not in text)
        expect("conversation servie à un relecteur", call(port, {relecteurs.ROLE_HEADER: relecteurs.READER}, path=CHAT)[0] == 403)
        read = contents(call(port)[2])
        expect("archive sans la conversation", "Fais la revue" in read.get("conversation.md", b"").decode("utf-8")
               and "dans `conversation.md`" in read["LISEZMOI.md"].decode("utf-8"))
    finally:
        gate.upstream = before
        agent.shutdown()


def call(port: int, headers: dict | None = None, signed: bool = True, path: str = API) -> tuple[int, dict, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    sign = {relay.HEADER: relay.sign(KEY.encode(), "GET", path)} if signed else {}
    conn.request("GET", path, headers={**sign, **(headers or {})})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, {k.lower(): v for k, v in response.getheaders()}, data


def contents(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        expect("archive abîmée", archive.testzip() is None)
        return {n: archive.read(n) for n in archive.namelist() if not n.endswith("/")}


def check(temp: Path) -> None:
    spec = importlib.util.spec_from_file_location("session_entry_projet", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    work = temp / "mission"
    (work / "vault" / "Été").mkdir(parents=True)
    png = bytes(range(256)) * 40
    (work / "mission.json").write_text(json.dumps({"name": "Portail sinistres"}), encoding="utf-8")
    (work / "vault" / "Été" / "note à lire.md").write_text("bonjour\n", encoding="utf-8")
    (work / "schema.png").write_bytes(png)
    (work / ".gitignore").write_text(".myskills-tmp/\n", encoding="utf-8")
    (work / ".gitattributes").write_text("schema.png export-ignore\n", encoding="utf-8")
    (work / ".myskills-tmp").mkdir()
    (work / ".myskills-tmp" / "brouillon.json").write_text("{}", encoding="utf-8")
    (work / "opencode.json").write_text('{"model": "local"}\n', encoding="utf-8")
    secret = temp / "secret.txt"
    secret.write_text("secret de la porte", encoding="utf-8")
    (work / "lien.md").symlink_to(secret)
    repo = entry.Repo(work, temp / "etat", "session/test")
    repo.run("init", "--quiet")
    repo.run("symbolic-ref", "HEAD", "refs/heads/session/test")
    repo.ready.set()
    repo.commit("copie")
    entry.guard(repo)  # opencode.json de la mission remplacé par une garde dans l'espace
    (work / "en-cours.md").write_text("pas encore enregistré\n", encoding="utf-8")

    gate = entry.Gate
    gate.key, gate.repo, gate.upstream, gate.auth = KEY.encode(), repo, "http://127.0.0.1:9", ""
    server = ThreadingHTTPServer(("127.0.0.1", 0), gate)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        code, headers, data = call(port)
        expect(f"porte : archive servie ({code})", code == 200 and headers.get("content-type") == "application/zip"
               and 'attachment; filename="Portail-sinistres-projet-' in headers.get("content-disposition", ""))
        read = contents(data) if code == 200 else {}
        root = "Portail-sinistres/"
        expect(f"fichiers de l'archive ({sorted(read)})", set(read) == {"LISEZMOI.md", *(root + n for n in (
            "mission.json", "vault/Été/note à lire.md", "schema.png", ".gitignore", ".gitattributes", "opencode.json",
            "en-cours.md"))})
        expect("binaire intact", read.get(root + "schema.png") == png)
        expect("configuration de la mission, pas la garde", b'"local"' in read.get(root + "opencode.json", b""))
        expect("lien symbolique suivi", not any(b"secret de la porte" in v for v in read.values()))
        text = read.get("LISEZMOI.md", b"").decode("utf-8")
        expect(f"LISEZMOI ({text!r})", "7 fichiers" in text and "`lien.md` : lien symbolique" in text)
        expect("relecteur servi", call(port, {relecteurs.ROLE_HEADER: relecteurs.READER})[0] == 403)
        expect("requête sans signature servie", call(port, signed=False)[0] == 401)
        check_conversation(gate, port, work)
        with gate.zipping:
            expect("deux archives à la fois", call(port)[0] == 409)
        gate.zipping.acquire()  # archive d'avant déjà reçue, encore en cours de rangement
        threading.Timer(0.5, gate.zipping.release).start()
        expect("téléchargement refusé juste après le précédent", call(port)[0] == 200)
        limit, projet.MAX_TOTAL = projet.MAX_TOTAL, 5000
        try:
            read = contents(call(port)[2])
        finally:
            projet.MAX_TOTAL = limit
        expect("archive pleine : plus gros fichier écarté et nommé, le reste gardé", root + "schema.png" not in read
               and root + "mission.json" in read and "`schema.png` : archive pleine" in read["LISEZMOI.md"].decode("utf-8"))
        expect("verrou gardé", gate.zipping.acquire(timeout=10))
    finally:
        server.shutdown()
    page = (SCRIPTS.parent / "static" / "fichiers.html").read_text(encoding="utf-8")
    expect("aperçu : bouton Projet complet", f'href="{API}" download' in page)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-projet-") as temp:
        check(Path(temp))
    print(json.dumps({"checks": "projet", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
