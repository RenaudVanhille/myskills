"""Mission éphémère : session sans projet GitLab, téléchargée en zip, supprimée après quelques jours sans usage.

Vraie porte (session_entry.py, OpenCode simulé) derrière le vrai hub (Handler et Hub), GitLab remplacé par les seuls
rôles de groupe : création refusée hors du groupe, sans l'option ou pour un parcours mené sur le poste ; aucun jeton
GitLab envoyé à la session ; squelette posé par la porte et message de démarrage sans projet GitLab ; rien n'est
publié ; téléchargement noté, nouveau travail signalé ; page des fichiers ouverte depuis la carte ; publication et
relecteur refusés ; arrêt sans publication ; suppression confirmée tant que tout n'est pas téléchargé ; rétention
propre ; droits du groupe revérifiés ; Kubernetes : annotation relue après redémarrage, ni dépôt, ni titre dans
l'identifiant, ni traces Lens.

Usage : python ephemere.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import http.client
import io
import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
import access  # noqa: E402
import backends  # noqa: E402
import couches  # noqa: E402
import creation  # noqa: E402
import hub_server  # noqa: E402
import k8s_sessions  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-ephemere-"))
KEY = "c" * 40
TITLE = "Étude confidentielle"
LEVELS = {"alice": 30, "bob": 30, "carol": 20}
errors: list[str] = []

FAKE = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, body):
        body = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self): self.reply({"data": []})
    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        if self.path.endswith("/prompt"):
            open(os.environ["FAKE_CALLS"], "a", encoding="utf-8").write(json.loads(data)["text"])
        self.reply({"data": {"id": "ses_demarrage"}})
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(check, seconds: float = 20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = check()
        if found:
            return found
        time.sleep(0.05)
    return None


class OneGate(backends.StaticBackend):
    """Backend de test : la porte lancée ici, avec la veille et les missions éphémères."""
    can_sleep = True
    can_ephemeral = True

    def open(self, mission, user, sid, repo="", base="", layer=None, exits=None, ephemeral=None):
        record = super().open(mission, user, sid, repo, base, layer, exits)
        self.change(sid, ephemeral=ephemeral, awake=True, repo=repo)
        return {**record, "ephemeral": ephemeral}

    def change(self, sid: str, **fields) -> None:
        with self.lock:
            data = self._read()
            data[sid].update(fields)
            self._write(data)

    def sleep(self, sid: str) -> None:
        self.change(sid, awake=False)


def config(**ephemeral) -> dict:
    return {"missions": {}, "discovery": {"topic": "myskills-mission"},
            "creation": {"groups": ["archi"], **({"ephemeral": ephemeral} if ephemeral else {})},
            "access": {"provider": "gitlab", "api": "http://127.0.0.1:1/api/v4"}, "allowed_hosts": ["127.0.0.1"],
            "hub": {"url": f"http://hub.localhost:{PORT}", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                    "gitlab": {"url": "http://127.0.0.1:1", "client_id": "hub"},
                    "backend": {"kind": "static", "upstream": f"http://127.0.0.1:{GATE}", "key_env": "SESSION_KEY"}}}


def request(method: str, host: str, path: str, cookie: str = "", form: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    head = {"Host": f"{host}:{PORT}", "Cookie": cookie, "Accept": "text/html"}
    if form is not None:
        head.update({"Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://hub.localhost:{PORT}"})
    conn.request(method, path, body=urlencode(form) if form is not None else None, headers=head)
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, response.headers, data


def check_hub(mission: Path, calls: Path) -> None:
    hub = hub_server.Hub(config(retention_days=3), OUT)
    hub.backend = OneGate(hub.config, OUT / "sessions.json")
    logins = {u: {"user": u, "name": u.title(), "token": f"tok-{u}"} for u in LEVELS}
    hub.who = lambda header: next(((f"l-{u}", d) for u, d in logins.items() if f"moi={u}" in (header or "")), (None, None))
    hub.login_of = logins.get
    hub.fetch_missions = lambda login: ([], [])
    sent: list[bytes] = []
    gate = hub.gate
    hub.gate = lambda record, method, path, timeout=150, body=b"": (sent.append(body), gate(record, method, path, timeout, body))[1]
    server = ThreadingHTTPServer(("127.0.0.1", PORT), type("H", (hub_server.Handler,), {"hub": hub}))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(user: str, path: str, **form):
        return request("POST", "hub.localhost", path, f"moi={user}", {"csrf": hub.signer.token("csrf", f"l-{user}"), **form})

    def create(user: str = "alice", **more):
        return post(user, "/missions", **{"titre": TITLE, "groupe": "archi", "nature": "myskills/avant-vente", "ephemere": "1", **more})

    def settled(sid: str):
        op = hub.operations.of_key("session:" + sid)
        hub.operations.wait(op, 20)
        return op

    page = request("GET", "hub.localhost", "/missions/nouvelle", "moi=alice")[2].decode()
    expect("formulaire : choix éphémère absent ou coché d'office", 'name="ephemere" value="1"><' in page
           and 'name="ephemere" value="0" checked' in page and "3 jours" in page)
    expect("carol sans rôle : mission éphémère créée", create("carol")[0] in (400, 403))
    expect("groupe hors de la liste accepté", create(groupe="autre")[0] == 400)
    local = next(k for k, v in hub.layers["myskills"].get("nature_cards", {}).items() if v.get("where") == "local")
    expect("parcours mené sur le poste accepté", create(nature=f"myskills/{local}")[0] == 400)
    settings = hub.config["creation"].pop("ephemeral")
    expect("mission éphémère créée sans l'option", create()[0] == 400)
    expect("choix proposé sans l'option",
           b'name="ephemere"' not in request("GET", "hub.localhost", "/missions/nouvelle", "moi=alice")[2])
    hub.config["creation"]["ephemeral"] = settings
    expect("session ouverte par une demande refusée", not hub.backend.all())

    status, headers, _ = create(description="Reprise du portail")
    expect(f"création refusée ({status})", status == 303 and headers["Location"].startswith("/operations/"))
    record = until(lambda: next(iter(hub.backend.all()), None))
    sid = record["id"]
    until(lambda: hub.backend.get(sid).get("ephemeral"))
    record = hub.backend.get(sid)
    expect("identifiant : titre visible", record["mission"].startswith("~ephemere/") and "tude" not in record["mission"])
    status, headers, _ = until(lambda: (lambda a: a if "ticket=" in (a[1].get("Location") or "") else None)(
        request("GET", "hub.localhost", headers["Location"], "moi=alice"))) or (0, {}, b"")
    expect(f"entrée sans ticket ({status})", status == 303)
    entry = urlparse(headers["Location"])
    request("GET", entry.hostname, f"{entry.path}?{entry.query}")
    expect("mission non préparée", until(lambda: (hub.saves.get(sid) or {}).get("ready")))
    bodies = [json.loads(b) for b in sent if b]
    expect("jeton GitLab envoyé à la session", bodies and b"tok-" not in b"".join(sent)
           and not any({"token", "sealed_token"} & set(b) or b["publish"] for b in bodies))
    expect("squelette absent", json.loads((mission / "mission.json").read_text("utf-8")).get("name") == TITLE)
    text = calls.read_text("utf-8") if until(calls.is_file) else ""
    expect(f"message de démarrage : {text[:200]}", TITLE in text and "Reprise du portail" in text and "éphémère" in text)
    state = hub.saves[sid]
    expect(f"état avant téléchargement : {state}", state["ephemeral"] and not state["published"] and state["last_publish"] is None)

    # Page des fichiers depuis la carte, puis projet complet téléchargé : plus rien à perdre
    home = lambda: request("GET", "hub.localhost", "/", "moi=alice")[2].decode()
    card = home()
    expect("carte : titre, état ou date de suppression", TITLE in card and "pas encore téléchargé" in card and "Supprimée" in card)
    expect("carte : publication, relecteurs ou branche", f"/sessions/{sid}/publier" not in card
           and f"/sessions/{sid}/relecteurs" not in card and "session/alice" not in card)
    entry = urlparse(request("GET", "hub.localhost", f"/entrer/{sid}?page=fichiers", "moi=alice")[1].get("Location") or "")
    status, headers, _ = request("GET", entry.hostname or "x", f"{entry.path}?{entry.query}")
    expect(f"Télécharger : page des fichiers non ouverte ({headers.get('Location')})", headers.get("Location") == "/_myskills/fichiers")
    cookie = (headers.get("Set-Cookie") or "").split(";")[0]
    entry = urlparse(request("GET", "hub.localhost", f"/entrer/{sid}?page=https://ailleurs.exemple", "moi=alice")[1]["Location"])
    expect("page d'entrée hors liste suivie", request("GET", entry.hostname, f"{entry.path}?{entry.query}")[1]["Location"] == "/")
    expect("bob entre dans la session d'alice", request("GET", "hub.localhost", f"/entrer/{sid}", "moi=bob")[0] == 403)
    session = f"s-{sid}.sessions.localhost"
    status, _, data = request("GET", session, "/_myskills/api/projet", cookie)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist() if status == 200 else []
    expect(f"projet complet non téléchargé ({status} {names[:3]})", any(n.endswith("/mission.json") for n in names))
    fresh = lambda: gate(hub.backend.get(sid), "GET", "/_gate/etat", 10)
    expect("téléchargement non noté", until(lambda: fresh()["published"], 10) and fresh()["last_publish"])
    expect("carte : téléchargement non affiché", "Projet téléchargé" in home())
    (mission / "nouveau.md").write_text("suite\n", encoding="utf-8")
    state = fresh()
    expect(f"nouveau travail non signalé ({state['unpublished']})", not state["published"] and state["unpublished"] >= 1)

    # Rien vers GitLab ; arrêt sans publication ; suppression confirmée
    expect("publication acceptée", post("alice", f"/sessions/{sid}/publier")[0] == 400)
    expect("relecteur accepté", post("alice", f"/sessions/{sid}/relecteurs", nom="bob")[0] == 400)
    remote = subprocess.run(["git", "--git-dir", os.environ["GIT_STATE"], "remote"], capture_output=True, text=True).stdout
    expect("dépôt distant dans l'état git", remote.strip() == "")
    sent.clear()
    post("alice", f"/sessions/{sid}/supprimer")
    op = settled(sid)
    expect(f"suppression sans confirmation ({op.status})", op.status == hub_server.operations.CONFIRM)
    expect("confirmation : texte", "sera perdu" in home() and hub.backend.get(sid) is not None)
    post("alice", f"/sessions/{sid}/garder")
    post("alice", f"/sessions/{sid}/arreter")
    op = settled(sid)
    expect(f"arrêt : {op.notice}", "télécharger" in op.notice and hub.backend.get(sid)["awake"] is False and not any(sent))
    before = len(sent)
    post("alice", f"/sessions/{sid}/supprimer")
    expect("session endormie : supprimée sans confirmation ou réveillée",
           settled(sid).status == hub_server.operations.CONFIRM and len(sent) == before)
    post("alice", f"/sessions/{sid}/supprimer", confirmer="1")
    settled(sid)
    expect("session non supprimée après confirmation", hub.backend.get(sid) is None)

    # Rétention propre et droits du groupe
    info = {"title": TITLE, "group": "archi", "nature": "avant-vente", "exits": []}
    now = int(time.time())
    for user, sid, days in (("alice", "1" * 32, 2), ("bob", "2" * 32, 4)):
        hub.backend.open(f"~ephemere/{user}", user, sid, ephemeral=info)
        hub.backend.change(sid, last_used=now - days * 86400)
    hub.sweep()
    expect("rétention de 3 jours", {r["owner"] for r in hub.backend.all()} == {"alice"} and "1" * 32 not in hub.revoked)
    LEVELS["alice"] = 20
    hub.sweep()
    expect("rôle retiré : entrée gardée", "1" * 32 in hub.revoked)
    expect("rôle retiré : nouvelle entrée", request("GET", "hub.localhost", "/entrer/" + "1" * 32, "moi=alice")[0] == 403)
    server.shutdown()


def check_skeleton() -> None:
    """Volume repris sans état git : travail gardé, liens posés par l'agent non suivis."""
    folder, outside = OUT / "repris", OUT / "ailleurs"
    folder.mkdir()
    outside.mkdir()
    (folder / "mission.json").write_text("mon travail", encoding="utf-8")
    (folder / "vault").symlink_to(outside)
    creation.write_skeleton(folder, couches.load("myskills"), {"title": TITLE, "nature": "avant-vente"})
    expect("fichier existant écrasé par le squelette", (folder / "mission.json").read_text("utf-8") == "mon travail")
    expect("lien de l'agent suivi par la porte", not any(outside.iterdir()))


def check_kubernetes() -> None:
    expect("backend static : missions éphémères acceptées", any("creation/ephemeral" in e for e in hub_server.check(config(retention_days=3), OUT)))
    settings = config(retention_days=3)
    settings["hub"]["backend"] = {"kind": "kubernetes", "image": "r/s:1", "namespace": "m", "api": "http://127.0.0.1:1",
                                  "telemetry": {"lens": True}}
    backend = hub_server.Hub(settings, OUT).backend
    info = {"title": TITLE, "group": "archi", "nature": "avant-vente", "exits": ["x"]}
    named: list[dict] = []
    original = k8s_sessions.telemetrie.session_env
    k8s_sessions.telemetrie.session_env = lambda options, *rest, **more: (named.append(options), {})[1]
    try:
        items = dict(backend.resources("~ephemere/ab12", "alice", "d" * 32, "", "main", 1, ephemeral=info))
        dict(backend.resources("archi/portail", "alice", "e" * 32, "r", "main", 1))
    finally:
        k8s_sessions.telemetrie.session_env = original
    expect(f"traces Lens d'une mission éphémère ({named})", [bool(o["telemetry"].get("lens")) for o in named] == [False, True])
    deployment = items["deployments"]
    env = {e["name"]: e.get("value") for e in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
    expect("variables de la porte", env.get("MISSION_EPHEMERAL") == "1" and env.get("MISSION_NAME") == TITLE and not env.get("MISSION_REPO"))
    notes = deployment["metadata"]["annotations"]
    expect("annotation non relue", k8s_sessions.ephemeral_of(notes) == {"ephemeral": info})
    expect("annotation abîmée : session prise pour une mission GitLab",
           k8s_sessions.ephemeral_of({k8s_sessions.EPHEMERAL: "{"})["ephemeral"]["group"] == "")
    expect("session GitLab prise pour éphémère", k8s_sessions.ephemeral_of({}) == {})


def main() -> int:
    global PORT, GATE
    PORT, GATE = free_port(), free_port()
    access.group_level = lambda settings, group, user: LEVELS[user]
    fake, calls = OUT / "opencode.py", OUT / "demarrage.txt"
    fake.write_text(FAKE, encoding="utf-8")
    base = {k: v for k, v in os.environ.items() if k not in ("MISSION_REPO", "SESSION_LAYER", "AGENT_USER")}
    os.environ.update(HUB_SECRET="h" * 40, SESSION_KEY=KEY, GIT_STATE=str(OUT / "etat"))
    env = {**base, "SESSION_KEY": KEY, "OPENCODE_SERVER_PASSWORD": "mdp", "MISSION_EPHEMERAL": "1", "MISSION_NAME": TITLE,
           "MISSION_BRANCH": "session/alice", "WORKSPACE": str(OUT / "espace"), "GIT_STATE": str(OUT / "etat"), "PORT": str(GATE),
           "OPENCODE_PORT": str(free_port()), "AUTOSAVE_SECONDS": "300", "FAKE_CALLS": str(calls),
           "OPENCODE_COMMAND": f"{shlex.quote(sys.executable)} {shlex.quote(str(fake))} {{port}}"}
    with (OUT / "porte.log").open("w") as log:
        gate = subprocess.Popen([sys.executable, str(SCRIPTS / "session_entry.py"), "serve"], env=env, stdout=log, stderr=log)
        try:
            check_hub(OUT / "espace" / "mission", calls)
        except Exception as error:  # noqa: BLE001 : rapport lisible, avec le journal de la porte
            errors.append(f"{type(error).__name__} : {error} (ligne {error.__traceback__.tb_next.tb_lineno}) ; porte : "
                          + (OUT / "porte.log").read_text("utf-8", "replace")[-1500:])
        finally:
            gate.terminate()
            gate.wait(timeout=30)
    check_skeleton()
    check_kubernetes()
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
