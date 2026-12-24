"""Mission éphémère : session sans projet GitLab, téléchargée en zip, supprimée après quelques jours sans usage.

Vraie porte (session_entry.py, OpenCode simulé) derrière le vrai hub (Handler et Hub), GitLab remplacé par les seuls
rôles de groupe : création refusée hors du groupe, sans l'option ou pour un parcours mené sur le poste ; aucun jeton
GitLab envoyé à la session ; documents joints à la création relayés à la porte, agent retenu jusqu'à l'entrée ; squelette posé par la porte et message de démarrage sans projet GitLab ; rien n'est
publié ; téléchargement noté, nouveau travail signalé ; suite de la mission dans une conversation neuve ; page des fichiers ouverte depuis la carte ; publication et
relecteur refusés ; arrêt sans publication ; suppression confirmée tant que tout n'est pas téléchargé ; rétention
propre ; droits du groupe revérifiés ; enregistrement dans GitLab (projet, historique, session rattachée puis
redémarrée ; envoi en échec sans projet laissé) ; administration sans contenu ; commentaires d'un relecteur, transmis par le propriétaire seul ; main passée à un collègue ; Kubernetes : annotation relue après redémarrage, ni dépôt, ni titre dans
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
    def do_GET(self):
        busy = self.path == "/api/session/active" and os.path.exists(os.environ["FAKE_CALLS"].replace(".txt", ".busy"))
        self.reply({"data": [1] if busy else []})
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

    def attach(self, sid: str, mission: str, repo: str, base: str) -> None:
        self.change(sid, mission=mission, repo=repo, base=base, ephemeral=None, awake=True)


def config(**ephemeral) -> dict:
    return {"missions": {}, "discovery": {"topic": "myskills-mission"},
            "creation": {"groups": ["archi"], **({"ephemeral": ephemeral} if ephemeral else {})},
            "access": {"provider": "gitlab", "api": "http://127.0.0.1:1/api/v4"}, "allowed_hosts": ["127.0.0.1"],
            "hub": {"url": f"http://hub.localhost:{PORT}", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                    "gitlab": {"url": "http://127.0.0.1:1", "client_id": "hub"},
                    "backend": {"kind": "static", "upstream": f"http://127.0.0.1:{GATE}", "key_env": "SESSION_KEY"}}}


def request(method: str, host: str, path: str, cookie: str = "", form: dict | None = None, body: bytes | None = None, more: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    head = {"Host": f"{host}:{PORT}", "Cookie": cookie, "Accept": "text/html"}
    if form is not None:
        head.update({"Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://hub.localhost:{PORT}"})
    head.update(more or {})
    conn.request(method, path, body=urlencode(form) if form is not None else body, headers=head)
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

    def post(user: str, path: str, more: dict | None = None, **form):
        return request("POST", "hub.localhost", path, f"moi={user}", {"csrf": hub.signer.token("csrf", f"l-{user}"), **form}, more=more)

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

    # Création par documents.js : réponses JSON, deux documents joints, démarrage de l'agent retenu
    script = {"X-Myskills-Creation": "1"}
    status, _, data = create(more=script, titre="?")
    expect("erreur de création en page", status == 400 and "nom de" in json.loads(data)["error"])
    status, _, data = create(more=script, description="Reprise du portail", documents="2")
    location = json.loads(data).get("location", "")
    expect(f"création refusée ({status})", status == 200 and location.startswith("/operations/"))
    record = until(lambda: next(iter(hub.backend.all()), None))
    sid = record["id"]
    until(lambda: hub.backend.get(sid).get("ephemeral"))
    record = hub.backend.get(sid)
    expect("identifiant : titre visible", record["mission"].startswith("~ephemere/") and "tude" not in record["mission"])
    follow = lambda user="alice": json.loads(request("GET", "hub.localhost", location + "/json", f"moi={user}")[2])
    expect("ouverture non suivie", until(lambda: follow().get("sid")) == sid and "error" in follow("bob"))
    check_documents(hub, sid, mission, calls)
    status, headers, _ = request("GET", "hub.localhost", location, "moi=alice")
    expect(f"entrée sans ticket ({status})", status == 303)
    entry = urlparse(headers["Location"])
    cookie = (request("GET", entry.hostname, f"{entry.path}?{entry.query}")[1].get("Set-Cookie") or "").split(";")[0]
    request("GET", entry.hostname, "/", cookie)  # entrée : l'agent démarre, documents présents
    expect("mission non préparée", until(lambda: (hub.saves.get(sid) or {}).get("ready")))
    bodies = [json.loads(b) for b in sent if b]
    expect("jeton GitLab envoyé à la session", bodies and b"tok-" not in b"".join(sent)
           and not any({"token", "sealed_token"} & set(b) or b["publish"] for b in bodies))
    expect("squelette absent", json.loads((mission / "mission.json").read_text("utf-8")).get("name") == TITLE)
    text = calls.read_text("utf-8") if until(calls.is_file) else ""
    expect(f"message de démarrage : {text[:200]}", TITLE in text and "Reprise du portail" in text and "éphémère" in text)
    expect(f"documents joints non annoncés : {text[-300:]}", "documents/Cahier des charges.pdf" in text and "outil" not in text)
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
    entry = urlparse(request("GET", "hub.localhost", f"/entrer/{sid}?page=relire", "moi=alice")[1]["Location"])
    expect("Relire : livrables à relire non ouverts",
           request("GET", entry.hostname, f"{entry.path}?{entry.query}")[1]["Location"] == "/_myskills/fichiers#relire")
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

    # Suite de la mission : conversation neuve, demande transmise ; agent au travail : rien n'est lancé
    page = request("GET", "hub.localhost", f"/sessions/{sid}/suite", "moi=alice")[2].decode()
    expect("page des suites", 'value="evolution"' in page and 'value="restitution"' in page and f"/sessions/{sid}/suite" in home())
    expect("suite ouverte à bob ou inconnue", post("bob", f"/sessions/{sid}/suite", suite="evolution")[0] == 403
           and post("alice", f"/sessions/{sid}/suite", suite="autre")[0] == 403)
    status, headers, _ = post("alice", f"/sessions/{sid}/suite", suite="evolution", demande="Payer en trois fois")
    op, text = settled(sid), calls.read_text("utf-8")
    expect(f"suite : {op.error} {text[-300:]}", status == 303 and "workflow evolution" in text and text.endswith("Ma demande : Payer en trois fois"))
    status, headers, _ = request("GET", "hub.localhost", f"/operations/{op.id}", "moi=alice")
    expect("suite : entrée dans la session", "ticket=" in (headers.get("Location") or ""))
    calls.with_suffix(".busy").touch()
    post("alice", f"/sessions/{sid}/suite", suite="restitution")
    expect("suite lancée pendant que l'agent travaille", "travaille" in settled(sid).error and "restitution" not in calls.read_text("utf-8"))
    calls.with_suffix(".busy").unlink()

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
    check_admin(hub, sid, post)
    before = len(sent)
    post("alice", f"/sessions/{sid}/supprimer")
    expect("session endormie : supprimée sans confirmation ou réveillée",
           settled(sid).status == hub_server.operations.CONFIRM and len(sent) == before)
    check_kept(hub, sid, post, settled, home)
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


def check_documents(hub, sid: str, mission: Path, calls: Path) -> None:
    """Documents joints à la création : relayés à la porte sans copie dans le hub, agent retenu jusqu'à l'entrée."""
    path, token = f"/sessions/{sid}/documents", hub.signer.token("csrf", "l-alice")
    ready = lambda user="alice": request("GET", "hub.localhost", path, f"moi={user}")
    put = lambda name, user="alice", csrf=token, **more: request("PUT", "hub.localhost", f"{path}?{urlencode({'nom': name})}", f"moi={user}",
                                                                 body=b"%PDF contenu", more={"X-Myskills-Csrf": csrf, **more})
    expect("session jamais prête à recevoir", until(lambda: json.loads(ready()[2])["ready"]))
    expect("documents : bob admis", ready("bob")[0] == 403 and put("vol.pdf", "bob", hub.signer.token("csrf", "l-bob"))[0] == 403)
    expect("documents : sans jeton du formulaire ou d'un autre site", put("vol.pdf", csrf="x")[0] == 403
           and put("vol.pdf", Origin="https://ailleurs.exemple")[0] == 403)
    expect("agent démarré avant les documents", not calls.is_file())
    status, _, data = put("Cahier des charges.pdf", Origin=f"http://hub.localhost:{PORT}")
    expect(f"document refusé ({status} {data[:100]})", status == 201
           and (mission / json.loads(data)["path"]).read_bytes() == b"%PDF contenu")
    status, _, data = put("../../outil.exe")
    expect("type interdit accepté", status == 415 and "non accepté" in json.loads(data)["error"])
    expect("fichier gardé par le hub", not [p for p in OUT.glob("*.pdf")])


def check_kept(hub, sid: str, post, settled, home) -> None:
    """Mission éphémère enregistrée dans GitLab : projet créé, travail et historique envoyés, session rattachée ; envoi en
    échec : projet supprimé, mission toujours éphémère."""
    bare, state = OUT / "projet.git", os.environ["GIT_STATE"]
    git = lambda *args: subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8").stdout.strip()
    created: list[tuple] = []
    dropped: list[str] = []
    seed = OUT / "graine"
    seed.mkdir()
    creation.write_skeleton(seed, couches.load("myskills"), {"title": TITLE, "nature": "avant-vente"})
    git("init", "--quiet", "--bare", "-b", "main", str(bare))
    git("-C", str(seed), "init", "--quiet", "-b", "main")
    git("-C", str(seed), "add", "-A")
    git("-C", str(seed), "-c", "user.name=hub", "-c", "user.email=hub@x", "commit", "--quiet", "-m", "squelette")
    git("-C", str(seed), "push", "--quiet", str(bare), "main")

    def create(settings, user, group, title, nature, description="", exits=None):
        created.append((user, group, title, nature, exits))
        repo = str(bare) if title != "Projet injoignable" else str(OUT / "absent.git")
        settings["missions"][f"{group}/garde"] = {"repo": repo, "base": "main"}
        return f"{group}/garde"
    known, make, discard = hub.known, creation.create, creation.discard
    hub.known, creation.create = lambda mission: mission in hub.config["missions"], create
    creation.discard = lambda settings, path: dropped.append(path)
    try:
        page = request("GET", "hub.localhost", f"/sessions/{sid}/gitlab", "moi=alice")
        expect("page d'enregistrement", page[0] == 200 and TITLE in page[2].decode() and f"/sessions/{sid}/gitlab" in home())
        expect("enregistrement : session d'alice ouverte à bob", request("GET", "hub.localhost", f"/sessions/{sid}/gitlab", "moi=bob")[0] == 404
               and post("bob", f"/sessions/{sid}/gitlab", titre="Vol", groupe="archi")[0] == 403 and not created)
        hub.agent_works = lambda record: True
        post("alice", f"/sessions/{sid}/gitlab", titre=TITLE, groupe="archi")
        expect("agent au travail : enregistrement lancé", settled(sid).status == hub_server.operations.FAILED and not created)
        hub.agent_works = lambda record: False
        post("alice", f"/sessions/{sid}/gitlab", titre="Projet injoignable", groupe="archi")
        op = settled(sid)
        expect(f"envoi en échec : {op.error}", op.status == hub_server.operations.FAILED and dropped == ["archi/garde"]
               and hub.backend.get(sid)["ephemeral"] and "archi/garde" not in hub.config["missions"])
        status, headers, _ = post("alice", f"/sessions/{sid}/gitlab", titre="Étude gardée", groupe="archi")
        op = settled(sid)
        expect(f"enregistrement : {status} {op.error}", status == 303 and "archi/garde" in op.notice and len(dropped) == 1)
        expect(f"projet demandé : {created[-1:]}", created[-1] == ("alice", "archi", "Étude gardée", "myskills/avant-vente", []))
        record = hub.backend.get(sid)
        expect("session non rattachée", record["mission"] == "archi/garde" and not record["ephemeral"] and record["repo"] == str(bare))
        expect("travail absent de GitLab", git("--git-dir", str(bare), "show", "session/alice:nouveau.md") == "suite")
        expect("branche sans lien avec le projet", git("--git-dir", str(bare), "merge-base", "main", "session/alice")
               == git("--git-dir", str(bare), "rev-parse", "main"))
        expect("historique de la session perdu", "mission éphémère créée" in git("--git-dir", str(bare), "log", "--format=%s", "session/alice"))
        expect("jeton gardé dans l'état git", "tok-" not in Path(state, "config").read_text("utf-8"))
        expect("carte : mission encore éphémère", f"/sessions/{sid}/publier" in home() and f"/sessions/{sid}/gitlab" not in home())
        expect("second enregistrement accepté", post("alice", f"/sessions/{sid}/gitlab", titre=TITLE, groupe="archi")[0] == 403)
        check_restart(hub, sid, bare, post)
    finally:
        hub.known, creation.create, creation.discard = known, make, discard


def check_admin(hub, sid: str, post) -> None:
    """Administration : occupation sans contenu, pour hub.admins seulement ; mise en pause d'une session active."""
    page = lambda user: request("GET", "hub.localhost", "/administration", f"moi={user}")
    expect("administration ouverte sans hub.admins", page("bob")[0] == 404)
    hub.hub["admins"] = ["Bob"]
    hub.backend.change(sid, awake=True)
    status, _, body = page("bob")
    text = body.decode()
    expect(f"page d'administration ({status})", status == 200 and "alice" in text and "Mission éphémère" in text and "Mettre en pause" in text)
    expect("contenu montré à l'administrateur", TITLE not in text)
    expect("administration ouverte à un autre", page("alice")[0] == 404 and post("alice", "/administration/pause", session=sid)[0] == 404)
    expect("lien d'administration", b'href="/administration"' in request("GET", "hub.localhost", "/", "moi=bob")[2]
           and b'href="/administration"' not in request("GET", "hub.localhost", "/", "moi=alice")[2])
    expect("session d'un autre ouverte par l'administrateur", request("GET", "hub.localhost", f"/entrer/{sid}", "moi=bob")[0] in (403, 404))
    expect("pause par l'administrateur", post("bob", "/administration/pause", session=sid)[0] == 303)
    hub.operations.wait(hub.operations.of_key("session:" + sid), 20)
    expect("session encore active", hub.backend.get(sid)["awake"] is False and "Mettre en pause" not in page("bob")[2].decode())
    expect("administrateur en double", hub_server.administration.problems({"admins": ["bob", "Bob"]}))
    del hub.hub["admins"]


def check_comments(hub, sid: str, post, state: Path) -> None:
    """Commentaires : bob (relecteur) écrit, alice (propriétaire) transmet ou écarte ; gardés par la porte, pas par le hub."""
    path, calls = f"/sessions/{sid}/commentaires", OUT / "demarrage.txt"
    page = lambda user: request("GET", "hub.localhost", path, f"moi={user}")
    check, hub_server.access.check = hub_server.access.check, lambda *args, **more: None

    def act(user: str, **form):
        status = post(user, path, **form)[0]
        op = hub.operations.of_key(f"commentaire:{sid}:{user}")
        if op:
            hub.operations.wait(op, 20)
        return status, op.error if op else ""
    try:
        expect("commentaires ouverts sans invitation", page("bob")[0] == 404 and act("bob", action="ajouter", texte="x")[0] == 403)
        hub.readers.add(sid, "bob")
        expect("relecteur : champ de commentaire", b'name="texte"' in page("bob")[2] and b'name="texte"' not in page("alice")[2])
        for text in ("Chiffrer la reprise <script>", "Hors sujet", "Revoir le coût"):
            expect(f"commentaire refusé ({text})", act("bob", action="ajouter", texte=text) == (303, ""))
        listed = json.loads((state / "myskills-commentaires.json").read_text("utf-8"))
        ids = [c["id"] for c in listed]
        body = page("alice")[2].decode()
        expect("propriétaire : commentaires", "Chiffrer la reprise &lt;script&gt;" in body and "Transmettre les 3 nouveaux" in body)
        expect("commentaires gardés par le hub", "Hors sujet" not in json.dumps(hub.saves, default=str) and hub.gate(
            hub.backend.get(sid), "GET", "/_gate/etat", 10)["comments"] == 3)
        expect("carte : commentaires à lire", "3 commentaires de relecteur" in request("GET", "hub.localhost", "/", "moi=alice")[2].decode())
        expect("relecteur transmet lui-même", act("bob", action="transmettre", ids=ids[0])[0] == 403)
        before = calls.read_text("utf-8")
        expect("commentaire parti sans le propriétaire", "Chiffrer" not in before)
        act("alice", action="ecarter", ids=ids[1])
        calls.with_suffix(".busy").touch()
        expect("transmis pendant que l'agent travaille", "travaille" in act("alice", action="transmettre", ids=",".join(ids))[1])
        calls.with_suffix(".busy").unlink()
        expect("transmission", act("alice", action="transmettre", ids=",".join(ids)) == (303, ""))
        sent = calls.read_text("utf-8").removeprefix(before)
        expect(f"message à l'agent : {sent}", "bob : « Chiffrer la reprise" in sent and "Revoir le coût" in sent and "Hors sujet" not in sent
               and "avant mon accord" in sent)
        expect("transmis deux fois", "aucun commentaire" in act("alice", action="transmettre", ids=ids[0])[1])
        expect("états des commentaires", [c["status"] for c in json.loads((state / "myskills-commentaires.json").read_text("utf-8"))]
               == ["transmis", "ecarte", "transmis"] and "Transmis à l’agent" in page("bob")[2].decode())
    finally:
        hub_server.access.check = check


def check_handover(hub, sid: str, bare: Path, post, env: dict) -> None:
    """Passer la main : alice publie et désigne bob ; la session de bob part de la branche d'alice, l'agent résume."""
    path, check, fetch = f"/sessions/{sid}/passation", hub_server.access.check, hub.fetch_missions
    mission = hub.backend.get(sid)["mission"]
    hub_server.access.check = lambda config, name, user, **more: "rôle insuffisant" if user == "carol" else None
    hub.fetch_missions = lambda login: ([{"path": mission, "title": "Étude gardée", "description": "", "level": 30, "updated": 0}], [])
    hub.forget_missions()
    home = lambda user: request("GET", "hub.localhost", "/", f"moi={user}")[2].decode()
    port, folder = free_port(), OUT / "espace-bob"
    env = {**env, "MISSION_BRANCH": "session/bob", "WORKSPACE": str(folder), "GIT_STATE": str(OUT / "etat-bob"), "PORT": str(port),
           "OPENCODE_PORT": str(free_port()), "FAKE_CALLS": str(OUT / "bob.txt")}
    gate = None
    try:
        expect("page de passation ouverte à un autre", request("GET", "hub.localhost", path, "moi=bob")[0] == 404)
        expect("passation sans droit d'écriture", post("alice", path, nom="carol")[0] == 403)
        expect("passation à soi-même", post("alice", path, nom="alice")[0] == 400)
        (OUT / "espace" / "mission" / "passe.md").write_text("pour bob\n", encoding="utf-8")
        expect("passation", post("alice", path, nom="@Bob")[0] == 303)
        op = hub.operations.of_key("session:" + sid)
        hub.operations.wait(op, 60)
        expect(f"passation : {op.error}", "bob" in op.notice and hub.backend.get(sid)["awake"] is False)
        expect("accueil de bob", "vous passe la main" in home("bob") and "vous passe la main" not in home("alice"))
        expect("page : en attente", b"En attente de <b>bob</b>" in request("GET", "hub.localhost", path, "moi=alice")[2])
        expect("passation prise par un autre", post("carol", "/passations", mission=mission, de="alice")[0] == 404)
        with (OUT / "porte-bob.log").open("w") as log:
            gate = subprocess.Popen([sys.executable, str(SCRIPTS / "session_entry.py"), "serve"], env=env, stdout=log, stderr=log)
        expect("reprise", post("bob", "/passations", mission=mission, de="alice")[0] == 303)
        op = hub.operations.of_key(f"ouvrir:bob:{mission}")
        hub.operations.wait(op, 30)
        record = {**hub.backend.get(op.result["sid"]), "owner": "bob"}
        upstream = hub.backend.upstream
        hub.backend.upstream = lambda r: {**upstream(r), "url": f"http://127.0.0.1:{port}"} if r["owner"] == "bob" else upstream(r)
        state = until(lambda: (lambda s: s if s and s.get("ready") else None)(hub.synchro(record))) or {}
        hub.backend.upstream = upstream
        expect(f"reprise : {state}", (folder / "mission" / "passe.md").is_file() and state.get("branch") == "session/bob" and state.get("published"))
        expect("passation encore proposée", not hub.passations.received("bob") and "vous passe la main" not in home("bob"))
        text = hub_server.couches.kickoff_text(couches.load("myskills"), {"resume": True, "title": "T", "passed_by": "Alice"})
        expect("résumé demandé à l'agent", "Alice me passe la main" in text and "décisions" in text)
        name = subprocess.run(["git", "config", "--get", "myskills.passed-by"], env={**os.environ, "GIT_DIR": str(OUT / "etat-bob")},
                              capture_output=True, text=True, encoding="utf-8").stdout.strip()
        expect(f"nom du collègue ({name})", name == "Alice")
        hub.backend.stop(record["id"])
    finally:
        if gate:
            gate.terminate()
            gate.wait(timeout=30)
        hub_server.access.check, hub.fetch_missions = check, fetch
        hub.forget_missions()


def check_restart(hub, sid: str, bare: Path, post) -> None:
    """Porte redémarrée comme celle d'une mission ordinaire, sur le même espace : reprise, puis publication."""
    port = free_port()
    env = {**{k: v for k, v in ENV.items() if k not in ("MISSION_EPHEMERAL", "MISSION_NAME")}, "MISSION_REPO": str(bare),
           "MISSION_BASE": "main", "PORT": str(port), "OPENCODE_PORT": str(free_port())}
    with (OUT / "porte-gitlab.log").open("w") as log:
        gate = subprocess.Popen([sys.executable, str(SCRIPTS / "session_entry.py"), "serve"], env=env, stdout=log, stderr=log)
        upstream = hub.backend.upstream
        hub.backend.upstream = lambda record: {**upstream(record), "url": f"http://127.0.0.1:{port}"}
        try:
            record = hub.backend.get(sid)
            state = until(lambda: (lambda s: s if s and s.get("ready") else None)(hub.gate(record, "GET", "/_gate/etat", 10))) or {}
            expect(f"reprise après rattachement : {state}", state.get("published") and "ephemeral" not in state)
            (OUT / "espace" / "mission" / "apres.md").write_text("après\n", encoding="utf-8")
            state = hub.synchro(record) or {}
            expect(f"publication après rattachement : {state.get('error')}", state.get("published"))
            check_comments(hub, sid, post, Path(ENV["GIT_STATE"]))
            check_handover(hub, sid, bare, post, env)
            expect("commentaires publiés", "Chiffrer" not in subprocess.run(["git", "--git-dir", str(bare), "log", "-p", "session/alice"],
                                                                            capture_output=True, text=True, encoding="utf-8").stdout)
        finally:
            hub.backend.upstream = upstream
            gate.terminate()
            gate.wait(timeout=30)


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
        usual = dict(backend.resources("archi/portail", "alice", "e" * 32, "r", "main", 1))
    finally:
        k8s_sessions.telemetrie.session_env = original
    expect(f"traces Lens d'une mission éphémère ({named})", [bool(o["telemetry"].get("lens")) for o in named] == [False, True])
    marked = lambda found: [k8s_sessions.NO_BACKUP in found[k]["metadata"]["labels"] for k in ("secrets", "persistentvolumeclaims")]  # noqa: E731
    expect("volumes : mission éphémère sauvegardée, ou mission ordinaire écartée", marked(items) == [True, True] and marked(usual) == [False, False])
    deployment = items["deployments"]
    env = {e["name"]: e.get("value") for e in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
    expect("variables de la porte", env.get("MISSION_EPHEMERAL") == "1" and env.get("MISSION_NAME") == TITLE and not env.get("MISSION_REPO"))
    notes = deployment["metadata"]["annotations"]
    patches: list[dict] = []
    backend.call = lambda method, path, body=None, **more: patches.append(body) or {} if method == "PATCH" else json.loads(json.dumps(deployment))
    backend.cache = {"d" * 32: {"id": "d" * 32, "mission": "~ephemere/ab12", "ephemeral": info, "awake": False}}
    backend.attach("d" * 32, "archi/garde", "https://gitlab/archi/garde.git", "main")
    patch = patches[0]
    after = {e["name"]: e.get("value") for e in patch["spec"]["template"]["spec"]["containers"][0]["env"]}
    expect("rattachement : annotations", patch["metadata"]["annotations"] == {k8s_sessions.EPHEMERAL: None, "myskills/mission": "archi/garde"})
    expect("rattachement : variables de la porte", after.get("MISSION_REPO") == "https://gitlab/archi/garde.git"
           and not {"MISSION_EPHEMERAL", "MISSION_NAME"} & set(after) and after["GIT_STATE"] == env["GIT_STATE"])
    expect("rattachement : session encore éphémère", backend.cache["d" * 32]["mission"] == "archi/garde"
           and "ephemeral" not in backend.cache["d" * 32])
    expect("annotation non relue", k8s_sessions.ephemeral_of(notes) == {"ephemeral": info})
    expect("annotation abîmée : session prise pour une mission GitLab",
           k8s_sessions.ephemeral_of({k8s_sessions.EPHEMERAL: "{"})["ephemeral"]["group"] == "")
    expect("session GitLab prise pour éphémère", k8s_sessions.ephemeral_of({}) == {})


def main() -> int:
    global PORT, GATE, ENV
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
    ENV = env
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
