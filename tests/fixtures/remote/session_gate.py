"""Point d'entrée d'une session (session_entry.py) face à une origine git et un OpenCode simulés.

Variables absentes et branche de départ refusées ; porte : sans signature, mauvaise clé, signature
périmée, d'un autre chemin ou d'une autre méthode refusées (401) ; avant le premier appel du hub,
page d'attente ; synchro non signée ou à empreinte fausse refusée ; copie avec le jeton de
l'utilisateur, puis requête signée relayée avec le mot de passe d'OpenCode, sans la signature ; clé
et jeton absents de l'environnement de l'agent et de tout fichier ; commits locaux sans réseau,
publication au nom de l'utilisateur ; retouche GitLab fusionnée, avance depuis un IDE reprise,
GitLab injoignable signalé ; arrêt : commit local ; redémarrage : espace repris sans GitLab ;
conflit : branche de secours, retouche GitLab intacte ; photos d'étape (bouton, demande de l'agent, retour
refusé pendant que l'agent travaille) ; bouton « Prévenir l'agent » ; étape
relue, validée ou à corriger par bouton ; mission créée depuis le hub : conversation
de démarrage ouverte avec l'agent d'orientation et le formulaire, première visite menée à elle ;
fonctions d'OpenCode hors de la mission (terminal, shell, identifiants, dossier extérieur) refusées.
Relecteur invité (rôle du hub) : lectures seules, conversation en texte sans script.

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
TOKEN = "jeton-alice-secret"
errors: list[str] = []

FAKE = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
Path(os.environ["FAKE_ENV_OUT"]).write_text(json.dumps({"env": sorted(os.environ), "cwd": os.getcwd()}))
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def answer(self, extra=b""):
        body = json.dumps({"authorization": self.headers.get("Authorization"), "path": self.path,
                           "signature": self.headers.get("X-Myskills-Signature"), "body": extra.decode()}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path.split("?")[0] == "/api/session":  # conversations de la mission (OpenCode 2.x, démarrage par la porte)
            calls = Path(os.environ["FAKE_CALLS"])
            started = calls.exists() and "/prompt" in calls.read_text(encoding="utf-8")
            chats = [{"id": "ses_autre", "location": {"directory": "/ailleurs"}, "time": {"updated": 9}},
                     {"id": "ses_fille", "parentID": "ses_demarrage", "location": {"directory": os.getcwd()}, "time": {"updated": 8}}]
            body = json.dumps({"data": chats + ([{"id": "ses_demarrage", "location": {"directory": os.getcwd()},
                                                  "time": {"updated": 5}}] if started else [])}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/session/ses_demarrage/message?"):  # messages lus pour un relecteur
            body = json.dumps({"data": [
                {"info": {"role": "assistant", "time": {"created": 1700000002000}},
                 "parts": [{"type": "text", "text": "Réponse <script>alert(1)</script>"}, {"type": "tool", "tool": "read", "state": {"title": "mission.json"}}]},
                {"info": {"role": "user", "time": {"created": 1700000001000}}, "parts": [{"type": "text", "text": "Fais la revue"}]},
                # format d'OpenCode 2.4 : messages à plat (type, text ou content) et événements à ignorer
                {"id": "msg_c", "type": "idle", "time": {"created": 1700000005000}},
                {"id": "msg_b", "type": "assistant", "time": {"created": 1700000004000}, "content": [{"type": "text", "text": "Suite notée"}]},
                {"id": "msg_a", "type": "user", "time": {"created": 1700000003000}, "text": "Et la sécurité ?"}],
                "cursor": None}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if self.path == "/api/session/active":  # agent au travail tant que le fichier .busy existe
            busy = Path(os.environ["FAKE_CALLS"] + ".busy").exists()
            body = json.dumps({"data": {"ses_demarrage": {}} if busy else {}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/page"):  # page de l'interface : la porte y ajoute les boutons de myskills
            body = b"<!doctype html><html><head><title>OpenCode</title></head><body></body></html>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data: https: blob:; connect-src *")
            self.end_headers(); self.wfile.write(body); return
        if not Path("note.md").exists():  # l'agent répond à une requête : un fichier change
            Path("note.md").write_text("écrit par l'agent\\n", encoding="utf-8")
        self.answer()
    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/api/session" or self.path == "/api/session/ses_demarrage/prompt":  # démarrage par l'agent
            with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as out:
                out.write(json.dumps({"path": self.path, "body": json.loads(data)}) + "\\n")
            body = b'{"data": {"id": "ses_demarrage"}}' if self.path == "/api/session" else b'{"data": {"id": "msg_1"}}'
            self.send_response(200); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        self.answer(data)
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
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {**({relay.HEADER: signature} if signature else {}), "Accept": "text/html"}
    conn.request(method, path, body=body.encode() or None, headers=headers)
    response = conn.getresponse()
    data = response.read().decode("utf-8", "replace")
    conn.close()
    return response.status, data


def call(port: int, method: str, path: str, body: bytes = b"", headers: dict | None = None) -> tuple[int, dict, bytes]:
    """Requête signée comme par le hub, en-têtes libres ; (code, en-têtes, corps)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request(method, path, body=body or None, headers={relay.HEADER: relay.sign(KEY.encode(), method, path), **(headers or {})})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, {k.lower(): v for k, v in response.getheaders()}, data


def upload(port: int, name: str, data: bytes, headers: dict | None = None) -> tuple[int, dict]:
    from urllib.parse import quote
    code, _, body = call(port, "PUT", "/_myskills/api/depot?nom=" + quote(name), data,
                         {"X-Myskills-Depot": "1", "Content-Type": "application/octet-stream", **(headers or {})})
    try:
        return code, json.loads(body)
    except ValueError:
        return code, {}


def slow_refusal(port: int, name: str, size: int, want: int) -> bool:
    """Dépôt refusé alors que le corps est encore en route : la réponse arrive, et la connexion ressert."""
    path, again = "/_myskills/api/depot?nom=" + name, "/_myskills/api/arbre"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.putrequest("PUT", path)
        for key, value in ((relay.HEADER, relay.sign(KEY.encode(), "PUT", path)), ("X-Myskills-Depot", "1"), ("Content-Length", str(size))):
            conn.putheader(key, value)
        conn.endheaders()
        for part in (size // 2, size - size // 2):
            conn.send(b"x" * part)
            time.sleep(0.3)
        response = conn.getresponse()
        response.read()
        conn.request("GET", again, headers={relay.HEADER: relay.sign(KEY.encode(), "GET", again)})
        return response.status == want and conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def check_files(port: int, mission: Path) -> None:
    """Fichiers de la mission : page et boutons, arborescence sans caché ni lien, lecture bornée, dépôt de documents."""
    code, headers, page = call(port, "GET", "/_myskills/fichiers", headers={"Accept": "text/html"})
    expect(f"fichiers : page absente ({code})", code == 200 and b"/_myskills/static/fichiers.js" in page
           and "script-src 'self'" in headers.get("content-security-policy", ""))
    code, _, script = call(port, "GET", "/_myskills/static/fichiers.js")
    expect("fichiers : script absent", code == 200 and b"DOMPurify" in script)
    expect("fichiers : fichier statique hors liste servi", call(port, "GET", "/_myskills/static/../session_entry.py")[0] == 404)
    code, headers, page = call(port, "GET", "/page/session/x", headers={"Accept": "text/html"})
    expect("OpenCode : boutons Aperçu et Déposer non ajoutés", code == 200 and b"/_myskills/static/barre.js" in page)
    # CSP d'OpenCode (images https:, connexions partout) : une image Markdown de l'agent ferait sortir la mission.
    csp = {part.strip().split(" ", 1)[0]: part.strip() for part in headers.get("content-security-policy", "").split(";")}
    expect(f"OpenCode : images ou connexions hors de la session admises ({csp})",
           csp.get("img-src") == "img-src 'self' data: blob:" and csp.get("connect-src") == "connect-src 'self'"
           and csp.get("script-src") == "script-src 'self' 'wasm-unsafe-eval'" and csp.get("object-src") == "object-src 'none'")
    (mission / ".cache-agent").write_text("caché\n", encoding="utf-8")
    (mission / "lien").symlink_to("/etc/hostname")
    code, _, body = call(port, "GET", "/_myskills/api/arbre")
    listed = [f["p"] for f in json.loads(body).get("files", [])] if code == 200 else []
    expect(f"fichiers : arborescence absente ({code})", "mission.json" in listed and json.loads(body).get("documents") == "documents")
    expect("fichiers : caché ou lien listé", ".cache-agent" not in listed and "lien" not in listed)
    code, headers, body = call(port, "GET", "/_myskills/api/fichier?f=mission.json")
    expect("fichiers : lecture refusée ou interprétée", code == 200 and b"portail" in body
           and headers.get("content-type", "").startswith("text/plain") and "sandbox" in headers.get("content-security-policy", ""))
    for bad, want in (("../git-state/HEAD", 400), (".cache-agent", 400), ("lien", 403), ("/etc/hostname", 400), ("absent.md", 404)):
        expect(f"fichiers : lecture de {bad} non refusée", call(port, "GET", "/_myskills/api/fichier?f=" + bad)[0] == want)
    (mission / ".cache-agent").unlink()
    (mission / "lien").unlink()
    expect("dépôt sans en-tête de la page accepté", call(port, "PUT", "/_myskills/api/depot?nom=a.pdf", b"x")[0] == 403)
    expect("dépôt d'une autre origine accepté", upload(port, "a.pdf", b"x", {"Origin": "https://ailleurs.exemple"})[0] == 403)
    code, answer = upload(port, "Cahier des charges.pdf", b"%PDF-1.4 contenu")
    expect(f"dépôt refusé ({code} {answer})", code == 201 and answer.get("path") == "documents/Cahier des charges.pdf"
           and (mission / "documents" / "Cahier des charges.pdf").read_bytes() == b"%PDF-1.4 contenu")
    code, answer = upload(port, "../../Cahier des charges.pdf", b"autre version")
    expect("dépôt : fichier existant écrasé ou chemin suivi", code == 201 and answer.get("path") == "documents/Cahier des charges (2).pdf"
           and (mission / "documents" / "Cahier des charges.pdf").read_bytes() == b"%PDF-1.4 contenu")
    expect("dépôt d'un exécutable accepté", upload(port, "outil.exe", b"MZ")[0] == 415)
    expect("dépôt trop gros accepté", upload(port, "gros.pdf", b"x" * (1024 * 1024 + 1))[0] == 413)
    expect("dépôt vide accepté", upload(port, "vide.pdf", b"")[0] == 400)
    for name, size, want in (("lent.pdf", 1024 * 1024 + 1, 413), ("lent.exe", 300_000, 415)):
        expect(f"dépôt refusé ({want}) : motif non reçu pendant l'envoi, ou connexion inutilisable", slow_refusal(port, name, size, want))


def photo_call(port: int, action: str, query: str, headers: dict | None = None) -> tuple[int, dict]:
    code, _, body = call(port, "POST", f"/_myskills/api/{action}?{query}", b"", headers if headers is not None else {"X-Myskills-Photo": "1"})
    try:
        return code, json.loads(body)
    except ValueError:
        return code, {}


def photo_list(port: int) -> dict:
    code, _, body = call(port, "GET", "/_myskills/api/photos")
    return json.loads(body) if code == 200 else {}


def check_photos(port: int, mission: Path, inbox: Path) -> None:
    """Photos d'étape : bouton de la page, demande de l'agent, retour refusé pendant que l'agent travaille."""
    expect("photo sans en-tête de la page acceptée", photo_call(port, "photo", "nom=x", {})[0] == 403)
    expect("photo d'une autre origine acceptée",
           photo_call(port, "photo", "nom=x", {"X-Myskills-Photo": "1", "Origin": "https://ailleurs.exemple"})[0] == 403)
    code, answer = photo_call(port, "photo", "nom=avant%20architecture")
    first = answer.get("id", "")
    expect(f"photo refusée ({code} {answer})", code == 201 and len(first) == 40)
    (inbox / "1-1.json").write_text(json.dumps({"kind": "validation", "label": "valide(exigences): relues"}), encoding="utf-8")
    expect("demande de photo de l'agent non prise",
           until(lambda: [p["kind"] for p in photo_list(port).get("photos", [])][:2] == ["validation", "photo"]))
    expect("photos : agent annoncé au travail", photo_list(port).get("busy") is False)
    (mission / "apres.md").write_text("écrit après la photo\n", encoding="utf-8")
    busy = Path(str(OUT / "opencode-calls.jsonl") + ".busy")
    busy.write_text("1", encoding="utf-8")
    expect("retour accepté pendant que l'agent travaille", photo_call(port, "retour", "id=" + first)[0] == 409)
    busy.unlink()
    expect("retour à une photo inconnue accepté", photo_call(port, "retour", "id=" + "0" * 40)[0] == 404)
    code, answer = photo_call(port, "retour", "id=" + first)
    expect(f"retour refusé ({code} {answer})", code == 200 and "avant architecture" in answer.get("label", "")
           and not (mission / "apres.md").exists() and (mission / "mission.json").exists())
    expect("retour : commit retour absent", photo_list(port).get("photos", [{}])[0].get("kind") == "retour")


def told(port: int, data: object, headers: dict | None = None) -> tuple[int, dict]:
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    code, _, answer = call(port, "POST", "/_myskills/api/message", body, {"X-Myskills-Message": "1", **(headers or {})})
    return code, json.loads(answer)


def check_messages(port: int) -> None:
    """Bouton « Prévenir l'agent » : texte écrit par la porte, pour un document ou une photo qui existent."""
    calls = OUT / "opencode-calls.jsonl"

    def last() -> str:
        return json.loads(calls.read_text(encoding="utf-8").splitlines()[-1])["body"].get("text", "")
    before = last()
    document = {"type": "depot", "paths": ["mission.json"]}
    expect("message sans en-tête de la page accepté", told(port, document, {"X-Myskills-Message": "0"})[0] == 403)
    expect("message d'une autre origine accepté", told(port, document, {"Origin": "https://ailleurs.exemple"})[0] == 403)
    for bad, want in ((b"pas du json", 400), ([], 400), ({"type": "libre", "text": "x"}, 400), ({"type": "depot", "paths": []}, 400),
                      ({"type": "depot", "paths": ["absent.pdf"]}, 404), ({"type": "depot", "paths": ["../git-state/HEAD"]}, 400),
                      ({"type": "retour", "id": "0" * 40}, 400), ({"type": "recherche"}, 400)):
        expect(f"message {bad} non refusé", told(port, bad)[0] == want)
    busy = Path(str(calls) + ".busy")
    busy.write_text("1", encoding="utf-8")
    code, answer = told(port, document)
    expect(f"message envoyé pendant que l'agent travaille ({code})", code == 409 and "travaille" in answer.get("error", ""))
    busy.unlink()
    expect("message refusé envoyé quand même", last() == before)
    code, answer = told(port, document)
    expect(f"dépôt : agent non prévenu ({code} {answer})", code == 200 and "ce document : mission.json. Prends-le" in last())
    photo = next(p for p in photo_list(port)["photos"] if p["kind"] == "photo")
    code, answer = told(port, {"type": "retour", "id": photo["id"]})
    expect(f"retour : agent non prévenu ({code} {answer})", code == 200 and f"« {photo['label']} »" in last())


def check_review(port: int, mission: Path) -> None:
    """« Relire et valider » : étapes en revue et leurs livrables, avis envoyé à l'agent, étape changée refusée."""
    calls, flow = OUT / "opencode-calls.jsonl", mission / "avant-vente"

    def ask(data: object, headers: dict | None = None) -> tuple[int, dict, str]:
        code, _, body = call(port, "POST", "/_myskills/api/revue", json.dumps(data).encode(), {"X-Myskills-Revue": "1", **(headers or {})})
        return code, json.loads(body), json.loads(calls.read_text(encoding="utf-8").splitlines()[-1])["body"].get("text", "")

    def shown() -> list[dict]:
        code, _, body = call(port, "GET", "/_myskills/api/revue")
        return json.loads(body)["reviews"] if code == 200 else []
    expect("revue sans workflow", shown() == [])
    flow.mkdir()
    (flow / "exigences.md").write_text("v1\n", encoding="utf-8")
    (flow / "lien.md").symlink_to("/etc/hostname")
    sha = hashlib.sha256(b"v1\n").hexdigest()
    before = (mission / "mission.json").read_text(encoding="utf-8")
    (mission / "mission.json").write_text(json.dumps({**json.loads(before), "workflows": [{"folder": "avant-vente"}]}), encoding="utf-8")

    def state(files: dict) -> None:
        (flow / "workflow.json").write_text(json.dumps({
            "title": "Avant-vente", "definition": {"stages": [{"id": "exigences", "label": "Catalogue des exigences"}]},
            "stages": [{"id": "documents", "status": "validee", "files": {}}, {"id": "exigences", "status": "en-revue", "files": files}]}),
            encoding="utf-8")
    state({"exigences.md": sha})
    listed = shown()
    expect(f"revue : étape ou livrable ({listed})", len(listed) == 1 and listed[0]["stage"] == "Catalogue des exigences"
           and listed[0]["files"] == [{"p": "avant-vente/exigences.md", "changed": False}])
    good = {"id": listed[0]["id"], "digest": listed[0]["digest"], "decision": "valider"}
    expect("avis sans en-tête de la page accepté", ask(good, {"X-Myskills-Revue": "0"})[0] == 403)
    expect("avis d'une autre origine accepté", ask(good, {"Origin": "https://ailleurs.exemple"})[0] == 403)
    expect("avis inconnu accepté", ask({**good, "decision": "effacer"})[0] == 400 and ask([])[0] == 400)
    expect("correction vide acceptée", ask({**good, "decision": "corriger", "text": "  "})[0] == 400)
    code, _, sent = ask(good)
    expect(f"validation non dite à l'agent ({code} {sent})", code == 200
           and sent == "Je valide l’étape « Catalogue des exigences » (parcours « Avant-vente », dossier avant-vente).")
    code, _, sent = ask({**good, "decision": "corriger", "text": "Ajoute le RGAA."})
    expect(f"correction non dite à l'agent ({code} {sent})", code == 200 and "correction de l’étape" in sent and sent.endswith("Ajoute le RGAA."))
    (flow / "exigences.md").write_text("v2\n", encoding="utf-8")
    code, answer, _ = ask(good)
    expect(f"avis sur une version que la page n'a pas montrée ({code})", code == 409 and answer.get("stale") is True)
    listed = shown()
    expect("fichier modifié non signalé", listed[0]["files"][0]["changed"] is True)
    expect("étape au fichier modifié validée", ask({**good, "digest": listed[0]["digest"]})[0] == 400)
    state({"exigences.md": sha, "lien.md": sha, "../mission.json": sha})
    expect("revue : chemin hors du workflow ou lien suivi", [f["p"] for f in shown()[0]["files"] if not f["changed"]] == []
           and all(".." not in f["p"] for f in shown()[0]["files"]))
    (mission / "mission.json").write_text(before, encoding="utf-8")
    for path in flow.iterdir():
        path.unlink()
    flow.rmdir()


def check_routes(port: int, mission: Path) -> None:
    """Fonctions d'OpenCode hors de la mission refusées par la porte (403), le reste relayé avec son corps."""
    work = str(mission.resolve())
    json_type = {"Content-Type": "application/json"}
    for method, path, body, headers in (
            ("GET", "/pty", b"", {}), ("POST", "/api/pty", b"{}", json_type), ("GET", "/api/pty/p1/connect", b"", {}),
            ("POST", "/api/experimental/session/s1/terminal", b"{}", json_type),
            ("POST", "/session/s1/shell", b'{"command": "rm -rf ."}', json_type), ("POST", "/api/shell", b"{}", json_type),
            ("POST", "/api/pair", b"", {}), ("PUT", "/auth/anthropic", b"{}", json_type),
            ("POST", "/api/experimental/fs/write", b"{}", json_type), ("PATCH", "/config", b"{}", json_type),
            ("POST", "/api/vcs/init", b"", {}),
            ("GET", "/file/content?path=/etc/hostname", b"", {}), ("GET", "/api/fs/read/hostname?location[directory]=/etc", b"", {}),
            ("GET", "/api/fs/read/../../etc/hostname", b"", {}), ("GET", "/session", b"", {"x-opencode-directory": "/etc"}),
            ("POST", "/api/session", b'{"location": {"directory": "/"}}', json_type),
            ("POST", "/api/session", b'{"permissions": [{"action": "shell", "resource": "*", "effect": "allow"}]}', json_type),
            ("POST", "/api/session/s1/prompt", b'{"text": "lis", "files": [{"uri": "file:///etc/hostname"}]}', json_type)):
        code, _, answer = call(port, method, path, body, headers)
        expect(f"porte : {method} {path} non refusé ({code})", code == 403 and b"error" in answer)
    allowed = ('{"text": "lis", "files": [{"uri": "file://%s/mission.json"}]}' % work).encode()
    code, _, answer = call(port, "POST", "/api/session/s1/prompt", allowed, json_type)
    seen = json.loads(answer) if code == 200 else {}
    expect(f"porte : message avec fichier de la mission non relayé ({code})", seen.get("body") == allowed.decode())
    code, _, answer = call(port, "GET", "/api/fs/list?location[directory]=" + work, b"", {"x-opencode-directory": work})
    expect(f"porte : lecture dans la mission refusée ({code})", code == 200)


def check_reader(port: int) -> None:
    """Relecteur invité (rôle posé par le hub) : lectures de la liste fermée seulement, conversation en texte."""
    role = {"X-Myskills-Role": "lecteur", "Accept": "text/html"}
    for method, path in (("GET", "/"), ("GET", "/api?x=1"), ("GET", "/page"), ("PUT", "/_myskills/api/depot?nom=a.txt"),
                         ("POST", "/_myskills/api/photo?nom=x"), ("POST", "/_myskills/api/retour?id=x"), ("POST", "/_myskills/api/message"), ("GET", "/_myskills/api/revue"),
                         ("POST", "/_myskills/api/revue"), ("GET", "/_myskills/entree.js")):
        code, _, _ = call(port, method, path, b"", role)
        expect(f"relecteur : {method} {path} accepté ({code})", code == 403)
    code, headers, page = call(port, "GET", "/_myskills/lecture", b"", role)
    text = page.decode("utf-8", "replace")
    expect(f"relecteur : page de lecture refusée ({code})", code == 200 and "Lecture seule" in text)
    expect("relecteur : script dans la page de lecture", "<script" not in text and "&lt;script&gt;" in text
           and headers.get("content-security-policy", "").startswith("default-src 'none'"))
    expect("relecteur : messages absents ou dans le désordre",
           0 < text.find("Fais la revue") < text.find("Réponse") < text.find("Et la sécurité ?") < text.find("Suite notée")
           and "Outil : read · mission.json" in text and "idle" not in text)
    expect("relecteur : formulaire dans la page de lecture", "<form" not in text and "<textarea" not in text)
    code, _, tree = call(port, "GET", "/_myskills/api/arbre", b"", role)
    expect(f"relecteur : fichiers non lisibles ou boutons d'écriture annoncés ({code})",
           code == 200 and json.loads(tree).get("lecture") is True)
    expect("propriétaire annoncé relecteur", json.loads(call(port, "GET", "/_myskills/api/arbre")[2]).get("lecture") is False)


def signed(port: int, method: str, path: str, body: str = "") -> tuple[int, dict]:
    status, data = request(port, method, path, relay.sign(KEY.encode(), method, path), body)
    try:
        return status, json.loads(data)
    except ValueError:
        return status, {"text": data}


def synchro(port: int, token: str = TOKEN, publish: bool = True, kickoff: dict | None = None,
            message: str = "", sealed: bool = True, key: str = KEY) -> tuple[int, dict]:
    secret = {"sealed_token": relay.seal(key.encode(), token)} if sealed else {"token": token}  # chiffré par le hub
    body = json.dumps({**secret, "name": "Alice Martin", "email": "alice@exemple.local", "publish": publish,
                       **({"kickoff": kickoff} if kickoff else {}), **({"message": message} if message else {})})
    return signed(port, "POST", "/_gate/synchro?h=" + hashlib.sha256(body.encode()).hexdigest(), body)


def wait(port: int) -> bool:
    for _ in range(100):
        try:
            if request(port, "GET", "/_gate/sante")[0] == 200:
                return True
        except OSError:
            pass
        time.sleep(0.1)
    return False


def until(check, seconds: float = 10) -> bool:
    for _ in range(int(seconds / 0.2)):
        if check():
            return True
        time.sleep(0.2)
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


def tree(branch: str, origin: Path) -> list[str]:
    return git("--git-dir", str(origin), "ls-tree", "--name-only", branch).split()


def remote_commit(origin: Path, branch: str, name: str, text: str) -> None:
    """Retouche faite dans GitLab ou poussée depuis un IDE local sur la branche de la session."""
    other = OUT / f"retouche-{name}-{time.monotonic_ns()}"
    git("clone", "--quiet", "--branch", branch, str(origin), str(other))
    (other / name).write_text(text, encoding="utf-8")
    git("add", "-A", cwd=other)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "retouche", cwd=other)
    git("push", "--quiet", "origin", f"HEAD:refs/heads/{branch}", cwd=other)


def secret_on_disk(*roots: Path) -> bool:
    for root in roots:
        for item in root.rglob("*"):
            if item.is_file() and TOKEN.encode() in item.read_bytes():
                return True
    return False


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
    git("add", "-A", cwd=seed)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "mission", cwd=seed)
    git("push", "--quiet", "origin", "HEAD:refs/heads/main", cwd=seed)

    fake = OUT / "fake_opencode.py"
    fake.write_text(FAKE, encoding="utf-8")
    port, workspace, state = free_port(), OUT / "workspace", OUT / "git-state"
    env = {**base, "SESSION_KEY": KEY, "OPENCODE_SERVER_PASSWORD": "mdp-opencode", "MISSION_REPO": str(origin),
           "MISSION_BRANCH": "session/alice", "WORKSPACE": str(workspace), "GIT_STATE": str(state), "PORT": str(port),
           "OPENCODE_PORT": str(free_port()), "UPLOAD_MAX_MB": "1", "AUTOSAVE_SECONDS": "300", "WATCH_SECONDS": "0.2", "QUIET_SECONDS": "0.6",
           "OPENCODE_COMMAND": f"{shlex.quote(sys.executable)} {shlex.quote(str(fake))} {{port}}",
           "FAKE_ENV_OUT": str(OUT / "agent-env.json"), "FAKE_CALLS": str(OUT / "opencode-calls.jsonl")}
    mission = workspace / "mission"
    process = start(env)
    try:
        expect("porte non démarrée", wait(port))
        expect("sans signature : non refusé", request(port, "GET", "/api")[0] == 401)
        expect("mauvaise clé : non refusée", request(port, "GET", "/api", relay.sign(b"d" * 40, "GET", "/api"))[0] == 401)
        expect("signature périmée : non refusée",
               request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/api", time.time() - 600))[0] == 401)
        expect("signature d'un autre chemin : non refusée",
               request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/autre"))[0] == 401)
        expect("signature d'une autre méthode : non refusée",
               request(port, "POST", "/api", relay.sign(KEY.encode(), "GET", "/api"), "a=1")[0] == 401)
        status, page = request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/api"))
        expect("avant le hub : pas de page d'attente", status == 503 and "Votre session démarre" in page and 'class="now"' in page)
        expect("avant le hub : espace annoncé prêt", signed(port, "GET", "/_gate/etat")[1].get("ready") is False)
        expect("avant le hub : agent annoncé au travail", signed(port, "GET", "/_gate/etat")[1].get("busy") is False)

        body = json.dumps({"token": TOKEN})
        digest = hashlib.sha256(body.encode()).hexdigest()
        expect("synchro non signée acceptée", request(port, "POST", f"/_gate/synchro?h={digest}", None, body)[0] == 401)
        wrong = "/_gate/synchro?h=" + "0" * 64
        expect("synchro à empreinte fausse acceptée",
               request(port, "POST", wrong, relay.sign(KEY.encode(), "POST", wrong), body)[0] == 400)
        code, _ = synchro(port, key="e" * 40)
        expect(f"jeton chiffré avec une autre clé accepté ({code})", code == 400)
        code, answer = synchro(port, kickoff={"title": "Portail sinistres", "nature": "revue", "project": "archi/portail",
                                              "user": "alice", "description": "Revue du portail"})
        expect(f"copie et publication refusées ({code} {answer})", code == 200 and answer.get("ready") is True)
        calls = [json.loads(line) for line in (OUT / "opencode-calls.jsonl").read_text(encoding="utf-8").splitlines()] \
            if (OUT / "opencode-calls.jsonl").exists() else []
        expect("démarrage : conversation de l'agent d'orientation non ouverte",
               answer.get("kickoff") is True and [c["path"] for c in calls] == ["/api/session", "/api/session/ses_demarrage/prompt"]
               and calls[0]["body"].get("agent") == "orientation"
               and "Portail sinistres" in calls[1]["body"]["text"] and "Revue du portail" in calls[1]["body"]["text"])
        status, page = request(port, "GET", "/", relay.sign(KEY.encode(), "GET", "/"))
        expect(f"entrée : non menée à la conversation de la mission ({status})",
               status == 200 and 'name="myskills-chat" content="ses_demarrage"' in page and "/_myskills/entree.js" in page)
        status, script = request(port, "GET", "/_myskills/entree.js", relay.sign(KEY.encode(), "GET", "/_myskills/entree.js"))
        expect("entrée : panneau des fichiers non ouvert", status == 200 and "tabs.panes" in script and "/server/" in script
               and "location.replace" in script)
        expect("branche de la session non créée", "mission.json" in tree("session/alice", origin))

        status, data = request(port, "GET", "/api?x=1", relay.sign(KEY.encode(), "GET", "/api?x=1"))
        seen = json.loads(data) if status == 200 else {}
        expect(f"requête signée non relayée ({status})", status == 200 and seen.get("path") == "/api?x=1")
        expect("mot de passe d'OpenCode absent", seen.get("authorization", "").startswith("Basic ")
               and seen["authorization"] != "Basic ")
        expect("signature transmise à OpenCode", seen.get("signature") is None)
        check_files(port, mission)
        check_routes(port, mission)
        check_photos(port, mission, workspace / "home" / ".myskills-photos")
        check_messages(port)
        check_review(port, mission)
        check_reader(port)

        expect("OpenCode non lancé", until(lambda: (OUT / "agent-env.json").exists()))
        agent = json.loads((OUT / "agent-env.json").read_text(encoding="utf-8"))
        expect("clé de la session visible de l'agent", "SESSION_KEY" not in agent["env"] and "GIT_STATE" not in agent["env"])
        expect("jeton visible de l'agent", "MYSKILLS_TOKEN" not in agent["env"])
        expect("dossier des demandes de photo absent de l'environnement de l'agent", "MYSKILLS_PHOTO_INBOX" in agent["env"])
        expect("configuration d'OpenCode de la mission prise en compte", "OPENCODE_DISABLE_PROJECT_CONFIG" in agent["env"])
        expect("agent hors de la copie de travail", Path(agent["cwd"]) == mission)
        expect("état git dans la copie de travail", not (mission / ".git").exists() and (state / "HEAD").is_file())

        # Commit local sans réseau, puis publication au nom de l'utilisateur.
        expect("commit local absent", until(lambda: signed(port, "GET", "/_gate/etat")[1].get("unpublished", 0) >= 1
                                            and not signed(port, "GET", "/_gate/etat")[1].get("dirty")))
        expect("commit local poussé sans publication", "note.md" not in tree("session/alice", origin))
        code, answer = synchro(port, sealed=False)  # hub d'avant le chiffrement du jeton
        expect(f"publication refusée ({code})", code == 200 and answer.get("published") is True and answer.get("last_publish"))
        expect("publication absente de GitLab", "note.md" in tree("session/alice", origin))
        expect("commit non signé du nom de l'utilisateur",
               git("--git-dir", str(origin), "log", "-1", "--format=%an <%ae>", "session/alice").strip()
               == "Alice Martin <alice@exemple.local>")

        # Retouche dans GitLab et travail local : fusionnés.
        remote_commit(origin, "session/alice", "retouche.md", "faite dans GitLab\n")
        (mission / "suite.md").write_text("suite\n", encoding="utf-8")
        code, answer = synchro(port, message="Suite de la revue\n-- détail")
        expect("message de commit de l'utilisateur non repris", "Suite de la revue -- détail" in
               git("--git-dir", str(origin), "log", "-3", "--format=%s", "session/alice").splitlines())
        expect("retouche GitLab non fusionnée", code == 200 and {"retouche.md", "suite.md"} <= set(tree("session/alice", origin))
               and (mission / "retouche.md").exists())

        # Avance depuis un IDE, rien en local : reprise dans l'espace.
        remote_commit(origin, "session/alice", "ide.md", "poussé depuis l'IDE\n")
        code, answer = synchro(port)
        expect("avance de l'IDE non reprise", code == 200 and (mission / "ide.md").exists() and not answer.get("rescue"))

        # GitLab injoignable : échec signalé, travail gardé.
        hidden = origin.with_name("origin-cache.git")
        origin.rename(hidden)
        (mission / "panne.md").write_text("pendant la panne\n", encoding="utf-8")
        code, answer = synchro(port)
        expect(f"publication impossible annoncée réussie ({code})", code == 503 and answer.get("published") is False
               and answer.get("error"))
        hidden.rename(origin)
        (mission / "fin.md").write_text("fin\n", encoding="utf-8")
    finally:
        result, log = stop(process)
    expect(f"arrêt en erreur : {result.get('errors')}", result.get("errors") == [] and result.get("commits", 0) >= 1)
    expect("arrêt : poussé sans publication", "fin.md" not in tree("session/alice", origin))
    expect("branche de départ modifiée", "note.md" not in tree("main", origin))
    expect("journal sans secret", KEY not in log and TOKEN not in log and "mdp-opencode" not in log)
    expect("jeton écrit sur disque", not secret_on_disk(workspace, state))

    # Nouveau conteneur, volumes gardés : espace repris sans GitLab ni jeton.
    origin.rename(hidden)
    process = start(env)
    try:
        expect("porte non redémarrée", wait(port))
        answer = signed(port, "GET", "/_gate/etat")[1]
        expect(f"redémarrage : espace non repris ({answer})", answer.get("ready") is True and answer.get("unpublished", 0) >= 2)
        expect("redémarrage : OpenCode non relancé",
               request(port, "GET", "/api", relay.sign(KEY.encode(), "GET", "/api"))[0] == 200)
        hidden.rename(origin)
        code, answer = synchro(port)
        expect("redémarrage : travail non publié", code == 200 and {"panne.md", "fin.md"} <= set(tree("session/alice", origin)))

        # Conflit avec une retouche GitLab : rien d'écrasé, travail sur une branche de secours.
        remote_commit(origin, "session/alice", "note.md", "version GitLab\n")
        (mission / "note.md").write_text("version de l'agent\n", encoding="utf-8")
        code, answer = synchro(port)
        rescue = answer.get("branch", "")
        expect(f"conflit : pas de branche de secours ({answer})", code == 200 and answer.get("rescue") is True
               and rescue.startswith("session/alice-secours-"))
        expect("conflit : travail de l'agent absent de la branche de secours",
               git("--git-dir", str(origin), "show", f"{rescue}:note.md") == "version de l'agent\n")
        expect("conflit : retouche GitLab écrasée",
               git("--git-dir", str(origin), "show", "session/alice:note.md") == "version GitLab\n")
    finally:
        stop(process)
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
