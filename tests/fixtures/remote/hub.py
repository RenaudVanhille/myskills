"""Hub des missions face à un GitLab et une interface de session simulés en local.

Connexion OAuth (state, PKCE), missions vues avec le jeton de l'utilisateur, ouverture refusée sans
droit d'écriture ou sans jeton anti-CSRF, ticket à usage unique, cookie propre à la session,
relais (mot de passe ajouté, cookies du hub retirés dans les deux sens, flux SSE, POST), sessions
d'un autre utilisateur inaccessibles, cookie falsifié refusé, synchro à l'entrée avec le jeton de l'utilisateur
(signée, empreinte du corps), publication, suppression avertie puis confirmée si du travail n'est pas
publié (état affiché), session supprimée fermée ; nouvelle mission (jeton de groupe, rôle Developer
sur le groupe, projet privé avec topic et squelette, utilisateur Maintainer, échec sans projet laissé,
doublon signalé), arrêt de session refusé sans veille possible ; Déconnecter depuis la session (en-tête du
bouton, même origine, cookie de la session) : publication, accueil, cookie de la session oublié.
Relecteur invité : invitation par le propriétaire, entrée en lecture seule, lectures seules relayées, retrait.

Usage : python hub.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import base64
import hashlib
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlparse

SKILLS = Path(sys.argv[1]).resolve()
HUB_SCRIPT = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts" / "hub_server.py"
sys.path.insert(0, str(HUB_SCRIPT.parent / "lib"))
import relay  # noqa: E402
SESSION_KEY = b"s" * 40
GATE = {"published": True, "error": None}
TOKENS: list[dict] = []  # jetons reçus par la porte simulée
OUT = Path(tempfile.mkdtemp(prefix="myskills-hub-"))
errors: list[str] = []
CHALLENGES: dict[str, str] = {}  # code OAuth -> défi PKCE vu par GitLab
USERS = {"alice": 7, "bob": 8, "carol": 9}
LEVELS = {"alice": 30, "bob": 30, "carol": 20}
PROJECTS = {"archi/portail": {"path_with_namespace": "archi/portail", "name": "Portail", "description": "Portail sinistres",
                              "http_url_to_repo": "http://127.0.0.1/archi/portail.git", "web_url": "http://127.0.0.1/archi/portail",
                              "default_branch": "main", "topics": ["myskills-mission"]}}
CREATED: dict[int, dict] = {}  # projets créés par le hub (jeton de création) : chemin, fichiers, membres
FAIL = {"commit": False}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class GitLab(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def api(self, method: str, path: str, body: dict) -> None:
        """Création de mission, avec le seul jeton de création (jeton de groupe)."""
        if self.headers.get("PRIVATE-TOKEN") != "jeton-creation":
            return self.reply(401, {"message": "401 Unauthorized"})
        if method == "GET" and path == "/api/v4/groups/archi":
            return self.reply(200, {"id": 50, "full_path": "archi"})
        if method == "POST" and path == "/api/v4/projects":
            full = "archi/" + body["path"]
            if body.get("namespace_id") != 50 or body.get("visibility") != "private":
                return self.reply(400, {"message": "groupe ou visibilité"})
            if full in PROJECTS:
                return self.reply(400, {"message": {"path": ["has already been taken"]}})
            pid = 100 + len(CREATED)
            CREATED[pid] = {"path": full, "files": {}, "members": {}, "body": body}
            PROJECTS[full] = {"id": pid, "path_with_namespace": full, "name": body["name"], "description": body.get("description", ""),
                              "http_url_to_repo": f"http://127.0.0.1/{full}.git", "web_url": f"http://127.0.0.1/{full}",
                              "default_branch": "main", "topics": body.get("topics", [])}
            return self.reply(201, PROJECTS[full])
        parts = path.split("/")
        pid = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
        if pid not in CREATED:
            return self.reply(404, {"message": "404 Project Not Found"})
        if method == "POST" and path.endswith("/repository/commits"):
            if FAIL["commit"]:
                return self.reply(500, {"message": "panne"})
            CREATED[pid]["files"] = {a["file_path"]: base64.b64decode(a["content"]) for a in body["actions"]}
            return self.reply(201, {"id": "c0ffee"})
        if method == "POST" and path.endswith("/members"):
            CREATED[pid]["members"][body["user_id"]] = body["access_level"]
            return self.reply(201, {})
        if method == "DELETE" and len(parts) == 5:
            PROJECTS.pop(CREATED.pop(pid)["path"], None)
            return self.reply(202, {})
        return self.reply(404, {"message": "404"})

    def do_DELETE(self):
        self.api("DELETE", urlparse(self.path).path, {})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"] or 0))
        if self.path.startswith("/api/v4/"):
            return self.api("POST", urlparse(self.path).path, json.loads(raw or b"{}"))
        form = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        code = form.get("code", "")
        verifier_ok = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode() \
            == CHALLENGES.get(code)
        if self.path == "/oauth/token" and form.get("client_secret") == "secret-oauth" and verifier_ok:
            user = code.split("-")[1]
            return self.reply(200, {"access_token": "tok-" + user, "expires_in": 7200})
        return self.reply(401, {"error": "invalid_grant"})

    def do_GET(self):
        url = urlparse(self.path)
        path, query = unquote(url.path), parse_qs(url.query)
        bearer = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        if self.headers.get("PRIVATE-TOKEN") == "jeton-creation":
            return self.api("GET", path, {})
        if bearer.startswith("tok-"):
            user = bearer[4:].split(".")[0]
            if path == "/api/v4/user":
                return self.reply(200, {"username": user, "name": user.title(), "state": "active"})
            if path == "/api/v4/projects":
                level = int(query.get("min_access_level", ["0"])[0])
                return self.reply(200, [{**p, "permissions": {"project_access": {"access_level": LEVELS[user]}, "group_access": None}}
                                        for p in PROJECTS.values() if LEVELS[user] >= level])
        if self.headers.get("PRIVATE-TOKEN") == "jeton-lecture":
            if path == "/api/v4/users":
                name = query.get("username", [""])[0]
                return self.reply(200, [{"id": USERS[name]}] if name in USERS else [])
            if "/members/all/" in path:
                uid = int(path.rsplit("/", 1)[1])
                user = next(u for u, i in USERS.items() if i == uid)
                return self.reply(200, {"access_level": LEVELS[user]})
            name = path.removeprefix("/api/v4/projects/")
            if name in PROJECTS:
                return self.reply(200, PROJECTS[name])
        return self.reply(404, {"message": "404"})


class Upstream(BaseHTTPRequestHandler):
    """Interface de session simulée (OpenCode web) : écho des en-têtes, flux SSE, POST."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/sse":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for i in range(3):
                self.wfile.write(f"data: {i}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.4)
            self.close_connection = True
            return
        body = json.dumps({"authorization": self.headers.get("Authorization"), "cookie": self.headers.get("Cookie"),
                           "host": self.headers.get("X-Forwarded-Host"), "path": self.path,
                           "role": self.headers.get("X-Myskills-Role"), "web": self.headers.get_all("X-Myskills-Web"),
                           "signed": relay.verify(SESSION_KEY, self.headers.get(relay.HEADER), "GET", self.path)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", "msk_s=pirate; Path=/")
        self.send_header("Set-Cookie", "ui=1; Path=/")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/_gate/synchro?h="):  # porte simulée : publication réussie ou non (GATE)
            ok = relay.verify(SESSION_KEY, self.headers.get(relay.HEADER), "POST", self.path) \
                and hashlib.sha256(body).hexdigest() == self.path.split("?h=")[1]
            if ok:
                received = json.loads(body)
                if "sealed_token" in received:  # jeton chiffré avec la clé de la session, jamais en clair
                    received["token"] = relay.unseal(SESSION_KEY, received.pop("sealed_token"))
                    received["sealed"] = b"tok-" not in body
                TOKENS.append(received)
            body = json.dumps({"ready": ok, "published": ok and GATE["published"], "error": GATE["error"],
                               "unpublished": 0 if GATE["published"] else 2, "rescue": False,
                               "branch": "session/alice", "last_publish": None}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(handler) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port


GITLAB, UPSTREAM, PORT = serve(GitLab), serve(Upstream), free_port()
HUB_HOST = f"hub.localhost:{PORT}"
CONFIG = {
    "missions": {}, "workdir": str(OUT / "travail"), "allowed_hosts": ["127.0.0.1"],
    "discovery": {"topic": "myskills-mission"},
    "creation": {"groups": ["archi"]},
    "access": {"provider": "gitlab", "api": f"http://127.0.0.1:{GITLAB}/api/v4", "token_env": "GITLAB_ACCESS_TOKEN"},
    "hub": {"url": f"http://{HUB_HOST}", "sessions_domain": "sessions.localhost", "secure_cookies": False,
            "gitlab": {"url": f"http://127.0.0.1:{GITLAB}", "client_id": "hub", "client_secret_env": "HUB_GITLAB_SECRET"},
            "backend": {"kind": "static", "upstream": f"http://127.0.0.1:{UPSTREAM}", "password_env": "OPENCODE_SERVER_PASSWORD",
                        "key_env": "SESSION_KEY"}},
}
(OUT / "hub.json").write_text(json.dumps(CONFIG), encoding="utf-8")
ENV = {**os.environ, "HUB_SECRET": "k" * 40, "HUB_GITLAB_SECRET": "secret-oauth", "GITLAB_ACCESS_TOKEN": "jeton-lecture",
       "GITLAB_CREATE_TOKEN": "jeton-creation",
       "OPENCODE_SERVER_PASSWORD": "mot-de-passe", "SESSION_KEY": SESSION_KEY.decode()}
# GitLab et l'interface simulés sur 127.0.0.1 : jamais par un relais HTTP de la machine (runner GitLab derrière un
# proxy d'entreprise sans NO_PROXY local : appels du hub sans réponse, TimeoutError)
LOCAL = "127.0.0.1,localhost"
ENV["NO_PROXY"] = ENV["no_proxy"] = ",".join(filter(None, [LOCAL, os.environ.get("NO_PROXY") or os.environ.get("no_proxy")]))


def request(method: str, host: str, path: str, cookie: str = "", body: str = "", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    head = {"Host": host, **({"Cookie": cookie} if cookie else {}), **(headers or {})}
    if body:
        head["Content-Type"] = "application/x-www-form-urlencoded"
    conn.request(method, path, body=body.encode() if body else None, headers=head)
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, dict(response.getheaders()), response.headers.get_all("Set-Cookie") or [], data.decode("utf-8", "replace")


def until(check, seconds: float = 5) -> bool:
    for _ in range(int(seconds / 0.1)):
        if check():
            return True
        time.sleep(0.1)
    return False


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def cookie_of(set_cookies: list[str], name: str) -> str:
    for value in set_cookies:
        if value.startswith(name + "="):
            return value.split(";")[0]
    return ""


def login(user: str) -> tuple[str, str]:
    """(cookie du hub, jeton anti-CSRF lu dans la page d'accueil)."""
    status, headers, _, _ = request("GET", HUB_HOST, "/connexion")
    query = parse_qs(urlparse(headers.get("Location", "")).query)
    expect(f"{user} : connexion sans PKCE S256", query.get("code_challenge_method") == ["S256"])
    expect(f"{user} : portée write_repository non demandée", query.get("scope") == ["read_api write_repository"])
    code = f"code-{user}"
    CHALLENGES[code] = query["code_challenge"][0]
    status, _, cookies, _ = request("GET", HUB_HOST, "/oauth/callback?" + urlencode({"code": code, "state": query["state"][0]}))
    hub = cookie_of(cookies, "msk")
    expect(f"{user} : connexion refusée ({status})", status == 303 and bool(hub))
    _, _, _, page = request("GET", HUB_HOST, "/", hub)
    csrf = page.split('name="csrf" value="')[1].split('"')[0] if 'name="csrf"' in page else ""
    return hub, csrf


def open_session(hub: str, csrf: str, mission: str = "archi/portail", origin: str | None = None):
    """POST /sessions ; création suivie sur /operations/<id> (étapes relues par htmx) jusqu'au ticket de la session."""
    headers = {"Origin": origin or f"http://{HUB_HOST}"}
    answer = request("POST", HUB_HOST, "/sessions", hub, urlencode({"mission": mission, "csrf": csrf}), headers)
    location = answer[1].get("Location", "")
    if answer[0] != 303 or not location.startswith("/operations/"):
        return answer
    status, _, _, page = request("GET", HUB_HOST, location, hub)
    expect(f"suivi de l'ouverture : page des étapes ({status})", status in (200, 303) and (status == 303 or "hx-get" in page))
    for _ in range(100):
        partial = request("GET", HUB_HOST, location + "/etat", hub, headers={"HX-Request": "true"})
        if "HX-Redirect" in partial[1] or "HX-Refresh" in partial[1]:
            break
        time.sleep(0.05)
    return request("GET", HUB_HOST, location, hub)


def settle(sid: str, hub: str) -> str:
    """Attend la fin de l'action en cours sur la session (carte relue comme htmx) ; rend la dernière carte."""
    card = ""
    for _ in range(100):
        status, headers, _, card = request("GET", HUB_HOST, f"/sessions/{sid}/carte", hub, headers={"HX-Request": "true"})
        if status != 200 or 'hx-trigger="every 2s"' not in card:
            trigger = json.loads(headers["HX-Trigger"]) if headers.get("HX-Trigger") else {}
            return card + json.dumps(trigger, ensure_ascii=False)
        time.sleep(0.05)
    return card


def check_readers(sid: str, host: str, alice: str, alice_csrf: str, bob: str, bob_csrf: str, carol: str) -> None:
    """Relecteur invité : invitation par le propriétaire seul, entrée par /suivre, lectures seules, retrait immédiat."""
    origin, path = {"Origin": f"http://{HUB_HOST}"}, f"/sessions/{sid}/relecteurs"
    invite = lambda who, csrf, name, **more: request("POST", HUB_HOST, path, who, urlencode({"csrf": csrf, "nom": name, **more}), origin)[0]
    expect("carol suit une session sans invitation", request("GET", HUB_HOST, f"/suivre/{sid}", carol)[0] == 403)
    expect("bob invite sur la session d'alice", invite(bob, bob_csrf, "carol") == 403)
    expect("invitation sans jeton anti-CSRF", invite(alice, "", "carol") == 403)
    expect("alice s'invite elle-même", invite(alice, alice_csrf, "alice") == 400)
    expect("utilisateur inconnu de GitLab invité", invite(alice, alice_csrf, "inconnu") == 403)
    expect("invitation de carol refusée", invite(alice, alice_csrf, "@Carol") == 303)
    expect("relecteurs absents de la carte d'alice", 'value="carol"' in request("GET", HUB_HOST, "/", alice)[3])
    page = request("GET", HUB_HOST, "/", carol)[3]
    expect("carol : session à relire absente de l'accueil", "À relire" in page and f"/suivre/{sid}" in page)
    expect("carol entre en propriétaire", request("GET", HUB_HOST, f"/entrer/{sid}", carol)[0] == 403)
    status, headers, _, _ = request("GET", HUB_HOST, f"/suivre/{sid}", carol)
    entry = urlparse(headers.get("Location", ""))
    expect(f"carol : suivre refusé ({status})", status == 303 and entry.path == "/_hub/entrer")
    status, headers, cookies, _ = request("GET", host, f"{entry.path}?{entry.query}")
    carol_s = cookie_of(cookies, "msk_s")
    expect("carol : pas menée à la lecture", status == 303 and headers.get("Location") == "/_myskills/lecture" and bool(carol_s))
    before = len(TOKENS)
    status, _, _, body = request("GET", host, "/_myskills/lecture", carol_s, headers={"X-Myskills-Role": "proprietaire"})
    seen = json.loads(body) if status == 200 else {}
    expect(f"carol : lecture non relayée ({status})", status == 200 and seen.get("signed") is True)
    expect("carol : rôle du navigateur gardé ou rôle de lecteur absent", seen.get("role") == "lecteur")
    expect("carol : entrée du relecteur synchronisée comme le propriétaire", len(TOKENS) == before)
    status, headers, _, _ = request("GET", host, "/", carol_s, headers={"Accept": "text/html"})
    expect("carol : accueil de la session ouvert", status == 303 and headers.get("Location") == "/_myskills/lecture")
    for method, where in (("GET", "/echo"), ("POST", "/post"), ("PUT", "/_myskills/api/depot?nom=a.txt"),
                          ("POST", "/_myskills/api/photo"), ("GET", "/_myskills/api/fichier/../../etc")):
        expect(f"carol : {method} {where} relayé", request(method, host, where, carol_s, "a=1" if method != "GET" else "")[0] == 403)
    expect("carol : fichiers illisibles", request("GET", host, "/_myskills/api/arbre", carol_s)[0] == 200)
    expect("retrait de carol refusé", invite(alice, alice_csrf, "carol", retirer="1") == 303)
    expect("carol lit encore après son retrait", request("GET", host, "/_myskills/lecture", carol_s)[0] == 403)
    expect("carol suit encore après son retrait", request("GET", HUB_HOST, f"/suivre/{sid}", carol)[0] == 403)
    expect("session encore à relire chez carol", "À relire" not in request("GET", HUB_HOST, "/", carol)[3])


hub_proc = subprocess.Popen([sys.executable, str(HUB_SCRIPT), "serve", "--config", str(OUT / "hub.json"), "--port", str(PORT)],
                            env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
try:
    for _ in range(50):
        try:
            if request("GET", HUB_HOST, "/sante")[0] == 200:
                break
        except OSError:
            time.sleep(0.1)

    status, _, _, page = request("GET", HUB_HOST, "/")
    # Recette lancée dans le conteneur du hub après un déploiement (ci/deployer.sh) : son port en direct, son nom en Host.
    for name, passed in ((HUB_HOST, True), ("ailleurs.exemple.fr", False)):
        done = subprocess.run([sys.executable, str(HUB_SCRIPT.parent / "recette.py"), "web", "--hub", f"http://127.0.0.1:{PORT}", "--hote", name],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        expect(f"recette du hub par son port ({name}) : {done.stdout[-400:]}", (done.returncode == 0) is passed)
    expect("accueil sans connexion : lien de connexion absent", "/connexion" in page)
    status, _, _, _ = request("GET", HUB_HOST, "/oauth/callback?code=code-alice&state=faux")
    expect("state OAuth inconnu accepté", status == 400)
    expect("hôte inconnu servi", request("GET", "ailleurs.localhost", "/")[0] == 404)

    alice, alice_csrf = login("alice")
    _, headers, _, page = request("GET", HUB_HOST, "/", alice)
    expect("accueil : mission archi/portail absente", "archi/portail" in page)
    # no-referrer ferait envoyer « Origin: null » au navigateur et refuser chaque formulaire du hub
    expect("accueil : politique de référent incompatible avec le contrôle d'origine",
           headers.get("Referrer-Policy") == "same-origin")
    expect("accueil : redirection vers la session bloquée par form-action",
           "http://*.sessions.localhost:" in headers.get("Content-Security-Policy", ""))
    policy = headers.get("Content-Security-Policy", "")
    expect("accueil : scripts permis hors du hub, en ligne ou par eval",
           "script-src 'self';" in policy and "unsafe-eval" not in policy and "default-src 'none'" in policy)
    script = page.split('<script src="')[1].split('"')[0] if '<script src="' in page else ""
    status, head, _, _ = request("GET", HUB_HOST, script)
    expect(f"bibliothèque du hub non servie ({script} : {status})", script.startswith("/_static/") and status == 200
           and "immutable" in head.get("Cache-Control", "") and head.get("Content-Type", "").startswith("text/javascript"))
    expect("bibliothèque servie sous une autre empreinte",
           request("GET", HUB_HOST, "/_static/000000000000/" + script.rsplit("/", 1)[-1])[0] == 404)
    expect("accueil : repères de la visite guidée absents", all(f'data-tour="{k}"' in page for k in ("recherche", "ouvrir")))
    expect("POST sans jeton anti-CSRF accepté", open_session(alice, "")[0] == 403)
    expect("POST d'une autre origine accepté", open_session(alice, alice_csrf, origin="http://pirate.localhost")[0] == 403)
    expect("mission inconnue ouverte", open_session(alice, alice_csrf, "archi/inconnue")[0] == 404)

    status, headers, _, _ = open_session(alice, alice_csrf)
    location = urlparse(headers.get("Location", ""))
    sid = (location.hostname or "").split(".")[0].removeprefix("s-")
    session_host = f"{location.hostname}:{PORT}"
    expect(f"ouverture : redirection vers l'hôte de session attendue ({status})",
           status == 303 and location.hostname == f"s-{sid}.sessions.localhost" and len(sid) == 32)
    ticket_path = f"{location.path}?{location.query}"

    status, headers, _, _ = request("GET", session_host, "/", headers={"Accept": "text/html"})
    expect("session sans cookie : renvoi au hub attendu", status == 303 and headers.get("Location") == f"http://{HUB_HOST}/entrer/{sid}")
    expect("session sans cookie (API) : 401 attendu", request("GET", session_host, "/echo")[0] == 401)

    status, _, cookies, _ = request("GET", session_host, ticket_path)
    alice_s = cookie_of(cookies, "msk_s")
    expect("ticket refusé", status == 303 and bool(alice_s))
    expect("ticket rejoué accepté", request("GET", session_host, ticket_path)[0] == 403)

    status, _, cookies, body = request("GET", session_host, "/echo", f"{alice}; {alice_s}; ui=1")
    seen = json.loads(body) if status == 200 else {}
    expect(f"relais : échec ({status})", status == 200)
    expect("relais : mot de passe de l'interface absent",
           seen.get("authorization") == "Basic " + base64.b64encode(b"opencode:mot-de-passe").decode())
    expect("relais : cookie du hub transmis à la session", seen.get("cookie") == "ui=1")
    expect("relais : requête non signée avec la clé de la session", seen.get("signed") is True)
    expect("relais : rôle du propriétaire absent", seen.get("role") == "proprietaire")
    for path in ("/_myskills/api/recherche", "//_myskills/api/recherche", "/echo"):  # hub sans web_search
        forged = json.loads(request("GET", session_host, path, alice_s, headers={"x-myskills-web": "1"})[3])
        expect(f"relais : recherche web ouverte par le navigateur ({path})", forged.get("web") == ["0"])
    expect("entrée : session non synchronisée avec le jeton de l'utilisateur",
           until(lambda: any(t.get("token") == "tok-alice" and t.get("publish") for t in TOKENS)))
    expect("jeton de l'utilisateur en clair vers la session", TOKENS and all(t.get("sealed") for t in TOKENS))
    expect("auteur des commits absent de la synchro", TOKENS and TOKENS[-1].get("name") == "Alice")
    expect("relais : cookie de session posé par l'interface transmis au navigateur",
           not any(c.startswith("msk") for c in cookies) and any(c.startswith("ui=1") for c in cookies))
    expect("relais : POST", request("POST", session_host, "/post", alice_s, "a=1")[3] == "a=1")
    expect("appel de la porte relayé pour le navigateur", request("GET", session_host, "/_gate/etat", alice_s)[0] == 404)

    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    conn.request("GET", "/sse", headers={"Host": session_host, "Cookie": alice_s})
    response, start = conn.getresponse(), time.time()
    first = response.read1(100)
    first_at = time.time() - start
    rest = response.read()
    expect("SSE : premier événement retenu jusqu'à la fin du flux", first.startswith(b"data: 0") and first_at < 0.3)
    expect("SSE : événements perdus", (first + rest).count(b"data:") == 3)
    conn.close()

    forged = alice_s[:-3] + ("AAA" if not alice_s.endswith("AAA") else "BBB")
    expect("cookie falsifié accepté", request("GET", session_host, "/echo", forged)[0] == 401)

    bob, bob_csrf = login("bob")
    _, _, _, page = request("GET", HUB_HOST, "/", bob)
    expect("accueil de bob : session d'alice non signalée", "Session ouverte par alice" in page)
    expect("bob entre dans la session d'alice", request("GET", HUB_HOST, f"/entrer/{sid}", bob)[0] == 403)
    status, headers, _, _ = open_session(bob, bob_csrf)
    bob_host = f"{urlparse(headers['Location']).hostname}:{PORT}"
    expect("bob : même session qu'alice", bob_host != session_host)
    expect("cookie d'alice accepté sur la session de bob", request("GET", bob_host, "/echo", alice_s)[0] == 401)
    expect("ticket de bob accepté sur la session d'alice",
           request("GET", session_host, f"{urlparse(headers['Location']).path}?{urlparse(headers['Location']).query}")[0] == 403)

    carol, carol_csrf = login("carol")
    page = request("GET", HUB_HOST, "/", carol)[3]
    expect("accueil de carol (Reporter) : lecture seule non signalée", "Lecture seule" in page and 'name="mission"' not in page)
    page = request("GET", HUB_HOST, "/?q=introuvable", bob)[3]
    expect("recherche sans effet", "Aucune mission ne correspond" in page)
    page = request("GET", HUB_HOST, "/?filtre=equipe&q=portail", bob)[3]
    expect("filtre « où d'autres travaillent » sans la mission d'alice", "archi/portail" in page and 'aria-current="page">Où' in page)
    expect("carol (Reporter) ouvre une session", open_session(carol, carol_csrf)[0] == 403)
    check_readers(sid, session_host, alice, alice_csrf, bob, bob_csrf, carol)

    # Nouvelle mission : jeton de groupe côté hub, rôle Developer sur le groupe exigé, utilisateur Maintainer.
    post = {"Origin": f"http://{HUB_HOST}"}
    expect("carol (Reporter) : bouton Nouvelle mission", "/missions/nouvelle" not in request("GET", HUB_HOST, "/", carol)[3])
    expect("carol (Reporter) : formulaire de création ouvert", request("GET", HUB_HOST, "/missions/nouvelle", carol)[0] == 403)
    created = urlencode({"csrf": carol_csrf, "titre": "Mission de carol", "groupe": "archi", "nature": "revue"})
    expect("carol (Reporter) : mission créée", request("POST", HUB_HOST, "/missions", carol, created, post)[0] == 403
           and "archi/mission-de-carol" not in PROJECTS)
    expect("alice : bouton Nouvelle mission absent", "/missions/nouvelle" in request("GET", HUB_HOST, "/", alice)[3])
    status, _, _, page = request("GET", HUB_HOST, "/missions/nouvelle", alice)
    expect("alice : formulaire de création", status == 200 and 'value="archi"' in page and 'value="myskills/avant-vente"' in page
           and "<optgroup" not in page)
    expect("catalogue : parcours en local, suites ou filtres absents", "À mener sur votre poste" in page
           and 'value="myskills/retro-documentation"' in page and 'data-where="local"' in page
           and "Suites d’une mission existante" in page and "data-catalog-search" in page and 'value="myskills/cadrage" required data-where="hub"' in page)
    expect("alice : création en étapes par cartes absente", "data-wizard" in page and 'class="nat"' in page
           and 'data-step="1"' in page and "Créer et ouvrir" in page)
    expect("aide fermée ou vide", request("GET", HUB_HOST, "/aide", alice)[0] == 200 and "<dt>" in request("GET", HUB_HOST, "/aide", alice)[3])
    status, _, set_cookies, _ = request("POST", HUB_HOST, "/mode", alice, urlencode({"csrf": alice_csrf, "mode": "expert"}), post)
    expect(f"mode expert non retenu ({status})", status == 303 and any("mode=expert" in c and "Max-Age=" in c for c in set_cookies))
    expect("mode sans jeton anti-CSRF accepté", request("POST", HUB_HOST, "/mode", alice, urlencode({"mode": "expert"}), post)[0] == 403)
    expect("rythme de l'agent absent du formulaire", all(f'name="rythme-myskills" value="{v}"' in page for v in ("pas-a-pas", "semi-auto", "auto"))
           and 'data-pace="myskills/avant-vente"' in page)
    form = {"csrf": alice_csrf, "titre": "Sinistres été 2027", "groupe": "archi", "nature": "cadrage", "description": "Revue du portail"}
    expect("création sans jeton anti-CSRF", request("POST", HUB_HOST, "/missions", alice,
                                                    urlencode({**form, "csrf": ""}), post)[0] == 403)
    expect("nom invalide accepté", request("POST", HUB_HOST, "/missions", alice, urlencode({**form, "titre": "x"}), post)[0] == 400)
    expect("groupe hors création accepté", request("POST", HUB_HOST, "/missions", alice,
                                                   urlencode({**form, "groupe": "autre"}), post)[0] == 400)
    FAIL["commit"] = True
    status, _, _, page = request("POST", HUB_HOST, "/missions", alice, urlencode(form), post)
    FAIL["commit"] = False
    expect("échec du squelette : projet laissé à moitié", status == 400 and "archi/sinistres-ete-2027" not in PROJECTS and not CREATED)
    status, headers, _, _ = request("POST", HUB_HOST, "/missions", alice, urlencode(form), post)
    expect(f"création : suivi de l'ouverture attendu ({status})", status == 303 and headers.get("Location", "").startswith("/operations/"))
    if headers.get("Location", "").startswith("/operations/"):
        until(lambda: request("GET", HUB_HOST, headers["Location"], alice)[0] == 303)
        status, headers, _, _ = request("GET", HUB_HOST, headers["Location"], alice)
    made = next(iter(CREATED.values()), {})
    expect(f"mission non créée ni ouverte ({status})", status == 303 and "/_hub/entrer?ticket=" in headers.get("Location", ""))
    entry = urlparse(headers.get("Location", ""))
    request("GET", f"{entry.hostname}:{PORT}", f"{entry.path}?{entry.query}")
    expect("démarrage par l'agent d'orientation : formulaire absent de la copie",
           until(lambda: any((t.get("kickoff") or {}).get("title") == "Sinistres été 2027"
                             and t["kickoff"].get("description") == "Revue du portail" for t in TOKENS)))
    expect("projet créé sans le topic ou public", made.get("path") == "archi/sinistres-ete-2027"
           and made["body"].get("topics") == ["myskills-mission", "couche-myskills"] and made["body"].get("visibility") == "private")
    expect("squelette de mission absent", "mission.json" in made.get("files", {})
           and json.loads(made["files"]["mission.json"]).get("nature") == "cadrage")
    expect("alice non Maintainer du projet créé", made.get("members") == {USERS["alice"]: 40})
    expect("mission créée absente de l'accueil", "archi/sinistres-ete-2027" in request("GET", HUB_HOST, "/", alice)[3])
    status, _, _, page = request("POST", HUB_HOST, "/missions", alice, urlencode(form), post)
    expect("mission en double non signalée", status == 400 and "existe déjà" in page)
    sessions_before = len(TOKENS)
    status, _, _, page = request("POST", HUB_HOST, "/missions", alice, urlencode({**form, "titre": "Rétro facturation",
                                                                                  "nature": "retro-documentation"}), post)
    local = next((c for c in CREATED.values() if c["path"] == "archi/retro-facturation"), {})
    expect(f"parcours en local : projet non créé ou session ouverte ({status})", status == 200 and "projet créé" in page
           and "git clone" in page and local.get("path") == "archi/retro-facturation" and len(TOKENS) == sessions_before
           and json.loads(local.get("files", {}).get("mission.json", "{}")).get("nature") == "retro-documentation")
    expect("mission locale sans son topic", "mission-locale" in (local.get("body") or {}).get("topics", [])
           and "mission-locale" not in made["body"].get("topics", []))
    home = request("GET", HUB_HOST, "/", alice)[3]
    expect("mission locale : lien GitLab ou étiquette absents de l'accueil", "Sur votre poste" in home
           and "/archi/retro-facturation\" target=\"_blank\"" in home)
    status, _, _, page = request("POST", HUB_HOST, "/sessions", alice, urlencode({"csrf": alice_csrf, "mission": "archi/retro-facturation"}), post)
    expect(f"mission locale : session ouverte ({status})", status == 409 and "votre poste" in page)

    status, headers, _, _ = request("GET", HUB_HOST, f"/entrer/{sid}", alice)
    expect("alice : nouvelle entrée refusée", status == 303 and "/_hub/entrer?ticket=" in headers.get("Location", ""))

    form, origin = urlencode({"csrf": alice_csrf}), {"Origin": f"http://{HUB_HOST}"}
    before = len(TOKENS)
    status, _, _, card = request("POST", HUB_HOST, f"/sessions/{sid}/publier", alice, form, {**origin, "HX-Request": "true"})
    expect(f"publier (htmx) : carte de la session non rendue ({status})", status == 200 and f'id="s-{sid}"' in card)
    done = settle(sid, alice)
    expect("publication refusée", len(TOKENS) == before + 1 and "Travail publié sur GitLab" in done)
    expect("champ de message absent de Publier", 'name="message"' in request("GET", HUB_HOST, "/", alice)[3])
    request("POST", HUB_HOST, f"/sessions/{sid}/publier", alice,
            urlencode({"csrf": alice_csrf, "message": "  Revue   du lot 2\n" + "x" * 300}), origin)
    settle(sid, alice)
    expect("message de commit non transmis à la session",
           TOKENS[-1].get("message") == ("Revue du lot 2 " + "x" * 300)[:200] and "message" not in TOKENS[-2])
    expect("arrêt proposé sans veille possible (backend static)",
           "/arreter" not in request("GET", HUB_HOST, "/", alice)[3]
           and request("POST", HUB_HOST, f"/sessions/{sid}/arreter", alice, form, origin)[0] == 404)
    expect("arrêt de la session d'un autre", request("POST", HUB_HOST, f"/sessions/{sid}/arreter", bob,
                                                      urlencode({"csrf": bob_csrf}), origin)[0] == 403)
    status, headers, _, body = request("GET", session_host, "/sw.js")  # sans cookie : mise à jour du service worker
    expect(f"service worker d'OpenCode relayé ou non désinscrit ({status})",
           status == 200 and headers.get("Content-Type", "").startswith("text/javascript")
           and "registration.unregister()" in body and "fetch" not in body)
    quit_head = {"X-Myskills-Quitter": "1", "Origin": f"http://{session_host}"}
    expect("Déconnecter sans l'en-tête du bouton accepté",
           request("POST", session_host, "/_hub/quitter", f"{alice}; {alice_s}")[0] == 403)
    expect("Déconnecter depuis une autre origine accepté", request("POST", session_host, "/_hub/quitter", f"{alice}; {alice_s}",
                                                                 headers={**quit_head, "Origin": "http://ailleurs.exemple"})[0] == 403)
    expect("Déconnecter sans cookie de la session accepté",
           request("POST", session_host, "/_hub/quitter", alice, headers=quit_head)[0] == 401)
    before = len(TOKENS)
    status, _, cookies, body = request("POST", session_host, "/_hub/quitter", f"{alice}; {alice_s}", headers=quit_head)
    answer = json.loads(body) if status == 200 else {}
    follow = answer.get("next", "")
    expect(f"Déconnecter : page de suivi non rendue ({status} {body[:120]})", follow.startswith(f"http://{HUB_HOST}/operations/"))
    path = urlparse(follow).path
    expect("Déconnecter : non publié", until(lambda: len(TOKENS) == before + 1))
    expect("Déconnecter : suivi sans retour à l'accueil", until(lambda: request("GET", HUB_HOST, path, alice)[1].get("Location") == "/"))
    expect("Déconnecter : résultat non notifié à l'accueil", "Travail publié sur GitLab" in request("GET", HUB_HOST, "/", alice)[3])
    expect("Déconnecter : suivi ouvert à un autre", request("GET", HUB_HOST, path, bob)[0] == 404)
    expect("Déconnecter : cookie de la session gardé", any(c.startswith("msk_s=;") and "Max-Age=0" in c for c in cookies))
    GATE.update(published=False, error="git push : connexion refusée")
    status, _, _, body = request("POST", HUB_HOST, f"/sessions/{sid}/publier", alice, form, origin)
    expect(f"publier (formulaire) : retour à l'accueil attendu ({status})", status == 303)
    body = settle(sid, alice)
    expect("échec de publication non signalé", "Publication impossible" in body and "connexion refusée" in body)
    expect("échec de publication sans marche à suivre", "Réessayez avec Envoyer" in body)
    expect("échec de publication sans notification", '"kind": "err"' in body)
    expect("accueil : échec de publication sans marche à suivre", "Réessayez avec Envoyer" in request("GET", HUB_HOST, "/", alice)[3])
    GATE["error"] = "git push : HTTP 403 access denied"
    request("POST", HUB_HOST, f"/sessions/{sid}/publier", alice, form, origin)
    settle(sid, alice)
    expect("refus de GitLab sans marche à suivre", "reconnectez-vous" in request("GET", HUB_HOST, "/", alice)[3])
    GATE["error"] = "git push : connexion refusée"
    status, _, _, body = request("POST", HUB_HOST, f"/sessions/{sid}/supprimer", alice, form, {**origin, "HX-Request": "true"})
    body = settle(sid, alice)
    expect("suppression sans avertissement malgré du travail non publié",
           "sera perdu" in body and "Supprimer sans publier" in body and "Publier puis supprimer" in body and "Garder la session" in body)
    expect("session non publiée supprimée sans confirmation", request("GET", session_host, "/echo", alice_s)[0] == 200)
    page = request("GET", HUB_HOST, "/", alice)[3]
    expect("échec de publication absent de la page d'accueil", "Envoi en échec" in page and "Supprimer sans publier" in page)
    expect("garder la session : confirmation encore affichée", request(
        "POST", HUB_HOST, f"/sessions/{sid}/garder", alice, form, {**origin, "HX-Request": "true"})[0] == 200
        and "Supprimer sans publier" not in request("GET", HUB_HOST, "/", alice)[3])
    status, _, _, _ = request("POST", HUB_HOST, f"/sessions/{sid}/supprimer", alice,
                              urlencode({"csrf": alice_csrf, "confirmer": "1"}), origin)
    expect("suppression confirmée refusée", status == 303)
    status, headers, _, _ = request("GET", HUB_HOST, f"/sessions/{sid}/carte", alice, headers={"HX-Request": "true"})
    expect("session supprimée : accueil non relu", until(lambda: request("GET", HUB_HOST, f"/sessions/{sid}/carte", alice,
                                                                         headers={"HX-Request": "true"})[1].get("HX-Refresh") == "true"
                                                         or "Session supprimée" in request("GET", HUB_HOST, "/", alice)[3]))
    expect("session arrêtée encore joignable", request("GET", session_host, "/echo", alice_s)[0] == 401)

    status, _, cookies, _ = request("POST", HUB_HOST, "/deconnexion", alice, urlencode({"csrf": alice_csrf}),
                                    {"Origin": f"http://{HUB_HOST}"})
    expect("déconnexion refusée", status == 303)
    expect("connexion encore valide après déconnexion", request("GET", HUB_HOST, f"/entrer/{sid}", alice)[0] != 303)
finally:
    hub_proc.terminate()
    out, err = hub_proc.communicate(timeout=10)
    log = [json.loads(line) for line in err.splitlines() if line.startswith('{"t"')]
    expect("journal : ouverture de session absente", any(e["event"] == "session_ouverte" for e in log))
    expect("journal : contenu ou secret dans le journal", not any("mot-de-passe" in line or "tok-" in line for line in err.splitlines()))

for args, code, label in [(["check", "--config", str(OUT / "hub.json")], 0, "check valide"),
                          (["serve", "--config", str(OUT / "hub.json"), "--port", "0"], 1, "serve sans clé")]:
    env = {k: v for k, v in ENV.items() if k != "HUB_SECRET"}
    result = subprocess.run([sys.executable, str(HUB_SCRIPT), *args], env=env, capture_output=True, text=True, encoding="utf-8")
    expect(f"{label} : code {result.returncode}, {code} attendu", result.returncode == code)

bad = {**CONFIG, "hub": {**CONFIG["hub"], "url": "http://missions.sessions.exemple.fr", "sessions_domain": "sessions.exemple.fr",
                         "secure_cookies": True}}
(OUT / "mauvais.json").write_text(json.dumps(bad), encoding="utf-8")
result = subprocess.run([sys.executable, str(HUB_SCRIPT), "check", "--config", str(OUT / "mauvais.json")],
                        env=ENV, capture_output=True, text=True, encoding="utf-8")
found = json.loads(result.stdout).get("errors", []) if result.stdout.strip() else []
expect("check : hôte du hub dans le domaine des sessions non signalé", any("domaine des sessions" in e for e in found))
expect("check : http hors de la machine non signalé", any("https" in e for e in found))

print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
sys.exit(1 if errors else 0)
