# /// script
# requires-python = ">=3.10"
# ///
"""Hub des missions : page d'accueil, connexion GitLab, sessions réservées à leur propriétaire.

Seul point exposé. L'utilisateur se connecte avec GitLab (OAuth, PKCE), voit les missions où il
a au moins le rôle de lecture, ouvre une session (une par utilisateur et par mission) et y entre
par l'adresse de la session, https://s-<identifiant>.<sessions_domain>. Le hub relaie chaque
requête de cette adresse vers l'interface de la session (OpenCode web), en flux (SSE compris),
après avoir vérifié son cookie : signé, propre à cet hôte, lié à la session et à l'utilisateur.

    hôte du hub (hub.url)
    GET  /                      missions et sessions de l'utilisateur (connexion sinon)
    GET  /connexion             vers GitLab (OAuth, state, PKCE)
    GET  /oauth/callback        retour de GitLab : cookie du hub
    POST /deconnexion           oublie la connexion
    POST /sessions              mission=groupe/projet : ouvre (ou reprend) la session, puis y entre
    GET  /entrer/ID             ticket à usage unique vers la session (droits GitLab revérifiés)
    POST /sessions/ID/publier   publie le travail de la session sur sa branche GitLab
    POST /sessions/ID/supprimer supprime la session et son espace (confirmation si travail non publié)
    GET  /sante                 état du hub (sans connexion)
    hôte d'une session (s-ID.<sessions_domain>)
    GET  /_hub/entrer?ticket=T  échange le ticket contre le cookie de la session
    *    /...                   relayé vers la session si le cookie est valide

Sessions : backend static (une interface déjà lancée) ou aca (une app Azure Container Apps par
session, lib/aca_sessions.py). Chaque requête relayée est signée avec la clé de la session, que sa
porte vérifie (session_entry.py). Droits d'écriture revérifiés toutes les hub.sweep_minutes ;
session inutilisée depuis hub.retention_days (21) supprimée avec son espace.

Aucun secret dans la configuration : clé de signature (hub.secret_env), secret OAuth
(hub.gitlab.client_secret_env), clé de la porte ou mot de passe de l'interface (backend.key_env,
backend.password_env) lus dans l'environnement. Une session ne publie que sur appel du hub, l'utilisateur
présent, avec son jeton GitLab (OAuth read_api write_repository) passé dans l'appel signé, jamais gardé.
Bibliothèque standard seulement.

    uv run deploy/remote-mission/service/scripts/hub_server.py serve --config hub.json [--host H] [--port P]
    uv run deploy/remote-mission/service/scripts/hub_server.py check --config hub.json
"""

import argparse
import base64
import hashlib
import hmac
import html
import http.client
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(2, str(HERE.parents[3] / "shared" / "scripts"))
import access  # noqa: E402
import aca_sessions  # noqa: E402
import relay  # noqa: E402
import discovery  # noqa: E402
import k8s_sessions  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

BACKEND_ERRORS = (aca_sessions.ArmError, k8s_sessions.KubeError)
SID = re.compile(r"^[a-f0-9]{32}$")
MAX_FORM = 10_000
TICKET_SECONDS = 60


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def audit(event: str, **fields) -> None:
    """Journal du hub : qui, quoi, quelle session ; jamais le contenu."""
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


class Signer:
    """Valeurs signées (HMAC-SHA256) avec date d'expiration : cookies du hub et des sessions."""

    def __init__(self, key: bytes):
        self.key = key

    def sign(self, purpose: str, data: dict, seconds: int) -> str:
        body = b64(json.dumps({**data, "p": purpose, "exp": int(time.time()) + seconds}, separators=(",", ":")).encode())
        return body + "." + b64(hmac.new(self.key, body.encode(), hashlib.sha256).digest())

    def read(self, purpose: str, value: str | None) -> dict | None:
        if not value or value.count(".") != 1:
            return None
        body, mac = value.split(".")
        good = b64(hmac.new(self.key, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(mac, good):
            return None
        try:
            data = json.loads(unb64(body))
        except ValueError:
            return None
        if data.get("p") != purpose or data.get("exp", 0) < time.time():
            return None
        return data

    def token(self, purpose: str, value: str) -> str:
        return b64(hmac.new(self.key, f"{purpose}:{value}".encode(), hashlib.sha256).digest())


class StaticBackend:
    """Sessions servies par une interface déjà lancée (hub.backend.upstream) : poste seul, dev, tests.

    Les sessions (identifiant, mission, propriétaire) sont gardées dans un fichier JSON pour survivre
    à un redémarrage du hub. En production : AcaBackend (lib/aca_sessions.py), une app par session.
    """

    def __init__(self, config: dict, state: Path):
        self.backend = config["hub"]["backend"]
        self.state = state
        self.lock = threading.Lock()

    def _read(self) -> dict:
        try:
            return json.loads(self.state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.state.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state)

    def all(self) -> list[dict]:
        with self.lock:
            return list(self._read().values())

    def get(self, sid: str) -> dict | None:
        with self.lock:
            return self._read().get(sid)

    def open(self, mission: str, user: str, sid: str, repo: str = "", base: str = "") -> dict:
        with self.lock:
            data = self._read()
            for record in data.values():
                if record["mission"] == mission and record["owner"] == user:
                    return record
            record = {"id": sid, "mission": mission, "owner": user, "created": int(time.time())}
            data[record["id"]] = record
            self._write(data)
            return record

    def stop(self, sid: str) -> bool:
        with self.lock:
            data = self._read()
            found = data.pop(sid, None)
            self._write(data)
            return found is not None

    def touch(self, sid: str) -> None:
        with self.lock:
            data = self._read()
            if sid in data:
                data[sid]["last_used"] = int(time.time())
                self._write(data)

    def upstream(self, record: dict) -> dict:
        """Adresse de la session, mot de passe de l'interface (sans porte) ou clé de signature (avec porte)."""
        return {"url": self.backend["upstream"],
                "password": os.environ.get(self.backend.get("password_env", ""), ""),
                "key": os.environ.get(self.backend.get("key_env", ""), "").encode()}


class Hub:
    def __init__(self, config: dict, base: Path):
        self.config, self.hub = config, config["hub"]
        self.url = self.hub["url"].rstrip("/")
        self.host = urlparse(self.url).hostname
        self.domain = self.hub["sessions_domain"].lower().strip(".")
        self.session_host = re.compile(r"^s-([a-f0-9]{32})\." + re.escape(self.domain) + r"$")
        self.secure = self.hub.get("secure_cookies", True)
        self.prefix = "__Host-" if self.secure else ""
        key = os.environ.get(self.hub.get("secret_env", "HUB_SECRET"), "")
        self.signer = Signer(key.encode())
        if self.hub["backend"]["kind"] == "aca":
            self.backend = aca_sessions.AcaBackend(config, self.signer.token, audit)
        elif self.hub["backend"]["kind"] == "kubernetes":
            self.backend = k8s_sessions.KubeBackend(config, self.signer.token, audit)
        else:
            self.backend = StaticBackend(config, base / config.get("workdir", "clones") / "_hub_sessions.json")
        self.logins: dict[str, dict] = {}   # identifiant de connexion -> utilisateur, jeton OAuth
        self.states: dict[str, dict] = {}   # state OAuth -> verifier PKCE
        self.tickets: dict[str, dict] = {}  # ticket à usage unique -> session, utilisateur
        self.saves: dict[str, dict] = {}    # session -> dernier état de sauvegarde connu (porte)
        self.revoked: set[str] = set()      # sessions dont le propriétaire a perdu le droit d'écriture
        self.used: dict[str, float] = {}      # session -> dernier usage noté
        self.seen: dict[str, float] = {}      # session -> dernière requête relayée (mise en veille)
        self.started = time.time()
        self.lock = threading.Lock()
        self.api = config["access"]["api"].rstrip("/")
        self.gitlab = self.hub["gitlab"]["url"].rstrip("/")

    # -- URL et cookies -------------------------------------------------------------------------
    def session_url(self, sid: str) -> str:
        scheme = urlparse(self.url).scheme
        port = urlparse(self.url).port
        return f"{scheme}://s-{sid}.{self.domain}" + (f":{port}" if port else "")

    def cookie(self, name: str, value: str, seconds: int) -> str:
        attrs = [f"{self.prefix}{name}={value}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={seconds}"]
        if self.secure:
            attrs.append("Secure")
        return "; ".join(attrs)

    def read_cookie(self, header: str | None, name: str) -> str | None:
        for part in (header or "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == self.prefix + name:
                return value
        return None

    # -- connexion GitLab ---------------------------------------------------------------------------
    def login_start(self) -> str:
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        with self.lock:
            self.states[state] = {"verifier": verifier, "exp": time.time() + 600}
        challenge = b64(hashlib.sha256(verifier.encode()).digest())
        return f"{self.gitlab}/oauth/authorize?" + urlencode({
            "client_id": self.hub["gitlab"]["client_id"], "redirect_uri": self.url + "/oauth/callback",
            "response_type": "code", "scope": "read_api write_repository", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"})

    def login_finish(self, code: str, state: str) -> tuple[str | None, str]:
        """(identifiant de connexion, message d'erreur)."""
        with self.lock:
            pending = self.states.pop(state, None)
        if not pending or pending["exp"] < time.time() or not code:
            return None, "connexion expirée ou invalide, recommencez"
        form = urlencode({"client_id": self.hub["gitlab"]["client_id"],
                          "client_secret": os.environ.get(self.hub["gitlab"].get("client_secret_env", "HUB_GITLAB_SECRET"), ""),
                          "code": code, "grant_type": "authorization_code",
                          "redirect_uri": self.url + "/oauth/callback", "code_verifier": pending["verifier"]}).encode()
        try:
            request = urllib.request.Request(self.gitlab + "/oauth/token", data=form, method="POST",
                                             headers={"Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=10) as response:
                grant = json.loads(response.read())
            token = grant.get("access_token", "")
            user = self.gitlab_get("/user", token)
        except (OSError, ValueError, urllib.error.HTTPError) as error:
            return None, f"GitLab : {type(error).__name__}"
        if not user or user.get("state", "active") != "active" or not user.get("username"):
            return None, "compte GitLab inactif ou illisible"
        login = secrets.token_urlsafe(24)
        with self.lock:
            self.logins[login] = {"user": user["username"].lower(), "name": user.get("name") or user["username"],
                                  "email": user.get("commit_email") or user.get("email") or "",
                                  "token": token,
                                  "exp": time.time() + min(3600 * self.hub.get("login_hours", 8),
                                                           float(grant.get("expires_in") or 7200) - 300)}
        audit("connexion", user=user["username"].lower())
        return login, ""

    def login_of(self, user: str) -> dict | None:
        """Connexion valide la plus récente de l'utilisateur (son jeton GitLab sert à publier)."""
        with self.lock:
            found = [l for l in self.logins.values() if l["user"] == user and l["exp"] > time.time()]
        return max(found, key=lambda l: l["exp"]) if found else None

    def gitlab_get(self, path: str, token: str):
        request = urllib.request.Request(self.api + path, headers={"Authorization": f"Bearer {token}",
                                                                   "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read() or b"null")

    def who(self, cookie_header: str | None) -> tuple[str | None, dict | None]:
        data = self.signer.read("hub", self.read_cookie(cookie_header, "msk"))
        if not data:
            return None, None
        with self.lock:
            login = self.logins.get(data["l"])
        if not login or login["exp"] < time.time():
            return None, None
        return data["l"], login

    # -- missions et sessions -----------------------------------------------------------------------
    def missions(self, login: dict) -> tuple[list[dict], list[str]]:
        """Missions où l'utilisateur a au moins le rôle de lecture, vues avec son propre jeton GitLab."""
        level = self.config["access"].get("read_level", 20)
        if not discovery.enabled(self.config):
            rows = [{"path": name, "title": m.get("title") or name} for name, m in self.config["missions"].items()
                    if access.check(self.config, name, login["user"], write=False) is None]
            return rows, []
        topic = self.config["discovery"]["topic"]
        rows, page = [], 1
        try:
            while True:
                batch = self.gitlab_get(f"/projects?topic={quote(topic)}&min_access_level={level}"
                                        f"&archived=false&per_page=100&page={page}", login["token"]) or []
                rows += [{"path": p["path_with_namespace"], "title": p.get("name") or p["path_with_namespace"],
                          "description": p.get("description") or ""}
                         for p in batch if discovery.in_scope(self.config, p)]
                if len(batch) < 100:
                    break
                page += 1
        except (OSError, ValueError) as error:
            return [], [f"GitLab : liste des missions illisible ({type(error).__name__})"]
        return sorted(rows, key=lambda r: r["path"]), []

    def gate(self, record: dict, method: str, path: str, timeout: float = 150, body: bytes = b"") -> dict | None:
        """Appel signé à la porte de la session (/_gate/etat, /_gate/synchro) ; None sans porte."""
        target = self.backend.upstream(record)
        if not target.get("key"):
            return None
        url = urlparse(target["url"])
        full = (url.path.rstrip("/") + path) or "/"
        conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=timeout)
        try:
            conn.request(method, full, body=body or None, headers={
                relay.HEADER: relay.sign(target["key"], method, full), "Content-Length": str(len(body)),
                "Content-Type": "application/json"})
            response = conn.getresponse()
            data = json.loads(response.read() or b"{}")
        except (OSError, ValueError) as error:
            data = {"ready": False, "published": False, "error": f"session injoignable ({type(error).__name__})"}
        finally:
            conn.close()
        if not isinstance(data, dict) or "published" not in data:
            return None
        data["checked"] = int(time.time())
        with self.lock:
            self.saves[record["id"]] = data
        return data

    def touch(self, record: dict) -> None:
        try:
            self.backend.touch(record["id"])
        except (*BACKEND_ERRORS, OSError) as error:
            audit("usage_non_note", session=record["id"], erreur=str(error)[:200])

    def synchro(self, record: dict, publish: bool = True) -> dict | None:
        """Copie (première fois) puis publication de la session avec le jeton de son propriétaire.

        Le jeton part dans le corps de l'appel signé (empreinte du corps dans le chemin) et ne sert
        qu'à cet appel : la session ne le garde pas. Sans connexion valide du propriétaire, rien.
        """
        login = self.login_of(record["owner"])
        if not login:
            return None
        body = json.dumps({"token": login["token"], "name": login["name"], "publish": publish,
                           "email": login.get("email") or f"{login['user']}@users.noreply.myskills"}).encode()
        state = self.gate(record, "POST", "/_gate/synchro?h=" + hashlib.sha256(body).hexdigest(), 150, body)
        if state:
            audit("publication" if state.get("published") else "publication_echec", user=record["owner"],
                  session=record["id"], erreur=(state.get("error") or "")[:200] or None)
        return state

    def sweep(self) -> int:
        """Droits retirés : entrée coupée tout de suite. Sessions inutilisées depuis retention_days : supprimées.

        L'espace d'une session (fichiers, historique, conversation) est gardé entre deux visites ; il
        disparaît quand l'utilisateur supprime la session ou après retention_days (21) sans usage,
        travail non publié compris.
        """
        removed, days = 0, float(self.hub.get("retention_days", 21))
        for record in self.backend.all():
            if time.time() - record.get("last_used", record["created"]) > days * 86400:
                self.backend.stop(record["id"])
                audit("session_expiree", user=record["owner"], session=record["id"], mission=record["mission"])
                removed += 1
                continue
            if record["id"] not in self.revoked and access.check(self.config, record["mission"], record["owner"],
                                                                 write=True, action="start"):
                with self.lock:
                    self.revoked.add(record["id"])
                audit("session_revoquee", user=record["owner"], session=record["id"], mission=record["mission"])
        sleep = getattr(self.backend, "sleep", None)  # kubernetes : pas de mise à zéro automatique
        idle = 60 * float(self.hub["backend"].get("idle_minutes", 60))
        for record in self.backend.all() if sleep else []:
            if record.get("awake") and time.time() - self.seen.get(record["id"], self.started) > idle:
                sleep(record["id"])
                audit("session_en_veille", user=record["owner"], session=record["id"])
        return removed

    def sweeper(self, stop: threading.Event) -> None:
        every = 60 * float(self.hub.get("sweep_minutes", 10))
        while not stop.wait(every):
            try:
                self.sweep()
            except (*BACKEND_ERRORS, OSError, ValueError, PermissionError) as error:
                audit("controle_echec", erreur=str(error)[:200])

    def known(self, mission: str) -> bool:
        if mission in self.config["missions"]:
            return True
        return discovery.enabled(self.config) and discovery.register(self.config, mission)

    def ticket(self, sid: str, user: str) -> str:
        value = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.tickets = {k: v for k, v in self.tickets.items() if v["exp"] > now}
            self.tickets[value] = {"sid": sid, "user": user, "exp": now + TICKET_SECONDS}
        return value

    def take_ticket(self, value: str, sid: str) -> str | None:
        with self.lock:
            found = self.tickets.pop(value or "", None)
        if not found or found["exp"] < time.time() or found["sid"] != sid:
            return None
        return found["user"]


def save_label(state: dict | None) -> str:
    """Ce qui manque à GitLab pour une session (dernier état vu par le hub)."""
    if not state or "published" not in state:
        return '<span class="muted">publication : état inconnu</span>'
    if state.get("rescue"):
        return f'<span class="err">conflit avec GitLab : travail publié sur la branche {html.escape(str(state.get("branch")))}</span>'
    if state.get("error"):
        return f'<span class="err">publication en échec : {html.escape(str(state["error"])[:120])}</span>'
    when = time.strftime("%d/%m %H:%M", time.localtime(state["last_publish"])) if state.get("last_publish") else ""
    if state.get("published"):
        return f'<span class="muted">publiée{" le " + when if when else ""}</span>'
    count = state.get("unpublished") or 0
    return f'<span class="err">{count} changement{"s" if count > 1 else ""} non publié{"s" if count > 1 else ""}</span>'


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1d1d1f;background:#fff}}
h1{{font-size:1.4rem}}h2{{font-size:1.1rem;margin-top:2rem}}table{{border-collapse:collapse;width:100%}}
td,th{{text-align:left;padding:.45rem .5rem;border-bottom:1px solid #ddd;vertical-align:top}}
button{{font:inherit;padding:.3rem .8rem;border:1px solid #888;border-radius:6px;background:#f5f5f7;cursor:pointer}}
.muted{{color:#666}}.err{{color:#a00}}form{{display:inline}}
@media (prefers-color-scheme:dark){{body{{background:#1c1c1e;color:#eee}}td,th{{border-color:#444}}
button{{background:#2c2c2e;color:#eee;border-color:#666}}.muted{{color:#aaa}}.err{{color:#f77}}}}</style>
</head><body>{body}</body></html>""".encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hub: Hub

    def log_message(self, *args):
        pass

    # -- réponses -----------------------------------------------------------------------------
    def send(self, code: int, body: bytes = b"", kind: str = "text/plain; charset=utf-8", headers=()) -> None:
        self.send_response(code)
        for key, value in [("Content-Type", kind), ("Content-Length", str(len(body))),
                           ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                           ("X-Content-Type-Options", "nosniff"), *headers]:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def html(self, title: str, body: str, code: int = 200, headers=()) -> None:
        self.send(code, page(title, body), "text/html; charset=utf-8",
                  [("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self' "
                    + self.hub.url + " " + "https://*." + self.hub.domain + "; frame-ancestors 'none'"),
                   ("X-Frame-Options", "DENY"), *headers])

    def redirect(self, location: str, headers=()) -> None:
        self.send(303, b"", headers=[("Location", location), *headers])

    def host(self) -> str:
        return (self.headers.get("Host") or "").split(":")[0].lower()

    # -- aiguillage ---------------------------------------------------------------------------
    def dispatch(self) -> None:
        host = self.host()
        match = self.hub.session_host.match(host)
        if match:
            return self.session(match.group(1))
        if host != self.hub.host:
            return self.send(404, "hôte inconnu\n".encode())
        url = urlparse(self.path)
        if self.command == "GET" and url.path == "/sante":
            return self.send(200, b'{"ok":true}', "application/json")
        if self.command == "GET" and url.path == "/connexion":
            return self.redirect(self.hub.login_start())
        if self.command == "GET" and url.path == "/oauth/callback":
            query = parse_qs(url.query)
            login, error = self.hub.login_finish(query.get("code", [""])[0], query.get("state", [""])[0])
            if not login:
                return self.html("Connexion", f'<p class="err">{html.escape(error)}</p><p><a href="/connexion">Se connecter</a></p>', 400)
            value = self.hub.signer.sign("hub", {"l": login}, 3600 * self.hub.hub.get("login_hours", 8))
            return self.redirect("/", [("Set-Cookie", self.hub.cookie("msk", value, 3600 * self.hub.hub.get("login_hours", 8)))])
        login_id, login = self.hub.who(self.headers.get("Cookie"))
        if login is None:
            if self.command == "GET" and (url.path in ("/", "") or url.path.startswith("/entrer/")):
                return self.html("Missions", '<h1>Missions</h1><p><a href="/connexion">Se connecter avec GitLab</a></p>')
            return self.send(401, "connexion requise\n".encode())
        if self.command == "GET" and url.path == "/":
            return self.home(login_id, login)
        if self.command == "GET" and url.path.startswith("/entrer/"):
            return self.enter(url.path.split("/")[2], login)
        if self.command == "POST":
            form = self.form(login_id)
            if form is None:
                return self.send(403, "requête refusée (origine ou jeton du formulaire)\n".encode())
            if url.path == "/deconnexion":
                with self.hub.lock:
                    self.hub.logins.pop(login_id, None)
                audit("deconnexion", user=login["user"])
                return self.redirect("/", [("Set-Cookie", self.hub.cookie("msk", "", 0))])
            if url.path == "/sessions":
                return self.open_session(form.get("mission", ""), login)
            parts = url.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "publier":
                return self.publish_session(parts[1], login)
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "supprimer":
                return self.delete_session(parts[1], login, form.get("confirmer") == "1")
        return self.send(404, "inconnu\n".encode())

    def form(self, login_id: str) -> dict | None:
        """Formulaire POST du hub : même origine et jeton anti-CSRF lié à la connexion."""
        origin = self.headers.get("Origin")
        if origin and origin.rstrip("/") != self.hub.url:
            return None
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_FORM:
            return None
        fields = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode("utf-8", "replace")).items()}
        if not hmac.compare_digest(fields.get("csrf", ""), self.hub.signer.token("csrf", login_id)):
            return None
        return fields

    # -- pages du hub -------------------------------------------------------------------------
    def home(self, login_id: str, login: dict) -> None:
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        missions, errors = self.hub.missions(login)
        try:
            sessions = self.hub.backend.all()
        except BACKEND_ERRORS as error:
            sessions, errors = [], [*errors, f"sessions illisibles : {error}"]
        mine = [s for s in sessions if s["owner"] == login["user"]]
        allowed = {m["path"] for m in missions}
        others: dict[str, list[str]] = {}
        for s in sessions:
            if s["owner"] != login["user"] and s["mission"] in allowed:
                others.setdefault(s["mission"], []).append(s["owner"])
        rows = "".join(
            f'<tr><td><a href="/entrer/{s["id"]}">{html.escape(s["mission"])}</a></td>'
            f'<td class="muted">{time.strftime("%d/%m %H:%M", time.localtime(s["created"]))}</td>'
            f'<td>{save_label(self.hub.saves.get(s["id"]))}</td>'
            f'<td><form method="post" action="/sessions/{s["id"]}/publier"><input type="hidden" name="csrf" value="{csrf}">'
            f'<button>Publier</button></form> '
            f'<form method="post" action="/sessions/{s["id"]}/supprimer"><input type="hidden" name="csrf" value="{csrf}">'
            f'<button>Supprimer</button></form></td></tr>' for s in mine) or '<tr><td class="muted" colspan="4">Aucune session ouverte.</td></tr>'
        lines = "".join(
            f'<tr><td><b>{html.escape(m["path"])}</b><br><span class="muted">{html.escape(m.get("description") or m["title"])}</span>'
            + (f'<br><span class="muted">Session ouverte par {html.escape(", ".join(sorted(others[m["path"]])))}</span>' if m["path"] in others else "")
            + f'</td><td><form method="post" action="/sessions"><input type="hidden" name="csrf" value="{csrf}">'
            f'<input type="hidden" name="mission" value="{html.escape(m["path"])}"><button>Ouvrir</button></form></td></tr>'
            for m in missions) or '<tr><td class="muted" colspan="2">Aucune mission ne vous est ouverte.</td></tr>'
        problems = "".join(f'<p class="err">{html.escape(e)}</p>' for e in errors)
        self.html("Missions", f"""<h1>Missions</h1>
<p class="muted">Connecté : {html.escape(login["name"])} ({html.escape(login["user"])})
<form method="post" action="/deconnexion"><input type="hidden" name="csrf" value="{csrf}"><button>Se déconnecter</button></form></p>
{problems}<h2>Vos sessions</h2><table>{rows}</table><h2>Missions</h2><table>{lines}</table>""")

    def open_session(self, mission: str, login: dict) -> None:
        mission = mission.strip().strip("/")
        try:
            known = bool(mission) and self.hub.known(mission)
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.html("Missions", '<p class="err">Mission inconnue.</p><p><a href="/">Retour</a></p>', 404)
        refused = access.check(self.hub.config, mission, login["user"], write=True, action="start")
        if refused:
            audit("session_refusee", user=login["user"], mission=mission)
            return self.html("Missions", f'<p class="err">{html.escape(refused)}</p><p><a href="/">Retour</a></p>', 403)
        info = self.hub.config["missions"].get(mission, {})
        try:
            record = self.hub.backend.open(mission, login["user"], secrets.token_hex(16), info.get("repo", ""),
                                           info.get("base", "main"))
        except BACKEND_ERRORS as error:
            audit("session_echec", user=login["user"], mission=mission, erreur=str(error)[:200])
            return self.html("Missions", f'<p class="err">Session non créée : {html.escape(str(error))}</p><p><a href="/">Retour</a></p>', 503)
        audit("session_ouverte", user=login["user"], mission=mission, session=record["id"])
        self.redirect(self.hub.session_url(record["id"]) + "/_hub/entrer?ticket=" + self.hub.ticket(record["id"], login["user"]))

    def enter(self, sid: str, login: dict) -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not record or record["owner"] != login["user"]:
            audit("entree_refusee", user=login["user"], session=sid)
            return self.html("Missions", '<p class="err">Session introuvable.</p><p><a href="/">Retour</a></p>', 403)
        refused = access.check(self.hub.config, record["mission"], login["user"], write=True, action="start")
        if refused:
            audit("entree_refusee", user=login["user"], session=sid, mission=record["mission"])
            return self.html("Missions", f'<p class="err">{html.escape(refused)}</p><p><a href="/">Retour</a></p>', 403)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login["user"]))

    def own(self, sid: str, login: dict) -> dict | None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        return record if record and record["owner"] == login["user"] else None

    def publish_session(self, sid: str, login: dict) -> None:
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        state = self.hub.synchro(record)
        if not state or not state.get("published"):
            why = (state or {}).get("error") or "session sans porte ou injoignable"
            return self.html("Missions", f'<p class="err">Publication impossible : {html.escape(why)}</p>'
                             '<p><a href="/">Retour</a></p>', 503)
        self.redirect("/")

    def delete_session(self, sid: str, login: dict, confirmed: bool) -> None:
        """Supprime la session et son espace ; publie d'abord, et avertit si du travail serait perdu."""
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if not confirmed:
            state = self.hub.synchro(record)
            if state is not None and not state.get("published"):
                csrf = html.escape(self.hub.signer.token("csrf", self.hub.who(self.headers.get("Cookie"))[0] or ""))
                why = html.escape(state.get("error") or "publication incomplète")
                audit("suppression_a_confirmer", user=login["user"], session=sid)
                return self.html("Missions", f"""<h1>Supprimer la session ?</h1>
<p class="err">Le travail non publié sur GitLab sera perdu ({why}).</p>
<form method="post" action="/sessions/{sid}/supprimer"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="confirmer" value="1"><button>Supprimer quand même</button></form>
<p><a href="/">Garder la session</a></p>""", 409)
        try:
            self.hub.backend.stop(sid)
        except BACKEND_ERRORS as error:
            audit("suppression_echec", user=login["user"], session=sid, erreur=str(error)[:200])
            return self.html("Missions", f'<p class="err">Session non supprimée : {html.escape(str(error))}</p><p><a href="/">Retour</a></p>', 503)
        with self.hub.lock:
            self.hub.saves.pop(sid, None)
        audit("session_supprimee", user=login["user"], session=sid, mission=record["mission"], confirmee=confirmed)
        self.redirect("/")

    # -- hôte d'une session -------------------------------------------------------------------
    def session(self, sid: str) -> None:
        url = urlparse(self.path)
        record = self.hub.backend.get(sid)
        if url.path == "/_hub/entrer":
            user = self.hub.take_ticket(parse_qs(url.query).get("ticket", [""])[0], sid)
            if not user or not record or record["owner"] != user:
                audit("ticket_refuse", session=sid)
                return self.send(403, "ticket invalide ou expiré\n".encode())
            minutes = self.hub.hub.get("session_cookie_minutes", 60)
            value = self.hub.signer.sign("session", {"s": sid, "u": user}, 60 * minutes)
            audit("entree", user=user, session=sid, mission=record["mission"])
            threading.Thread(target=self.hub.synchro, args=(record,), daemon=True).start()  # copie ou publication
            return self.redirect("/", [("Set-Cookie", self.hub.cookie("msk_s", value, 60 * minutes))])
        data = self.hub.signer.read("session", self.hub.read_cookie(self.headers.get("Cookie"), "msk_s"))
        if sid in self.hub.revoked:
            return self.send(403, "session fermée : droit d'écriture retiré dans GitLab\n".encode())
        if not data or data.get("s") != sid or not record or record["owner"] != data.get("u"):
            if self.command == "GET" and "text/html" in (self.headers.get("Accept") or "") and record:
                return self.redirect(f"{self.hub.url}/entrer/{sid}")
            return self.send(401, "session : connexion requise\n".encode())
        self.relay(record)

    def relay(self, record: dict) -> None:
        self.hub.seen[record["id"]] = time.time()  # dernière requête : mise en veille après inactivité
        if time.time() - self.hub.used.get(record["id"], 0) > 3600:  # dernier usage, pour la durée de conservation
            self.hub.used[record["id"]] = time.time()
            threading.Thread(target=self.hub.touch, args=(record,), daemon=True).start()
        known = self.hub.saves.get(record["id"], {})
        if time.time() - known.get("checked", 0) > 60:  # session éveillée : état de sauvegarde rafraîchi
            with self.hub.lock:
                self.hub.saves.setdefault(record["id"], {})["checked"] = int(time.time())
            threading.Thread(target=self.hub.gate, args=(record, "GET", "/_gate/etat", 10), daemon=True).start()
        target = self.hub.backend.upstream(record)
        headers = {"X-Forwarded-Proto": urlparse(self.hub.url).scheme, "X-Forwarded-Host": self.headers.get("Host", "")}
        if target.get("password"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"opencode:{target['password']}".encode()).decode()
        if target.get("key"):
            path = (urlparse(target["url"]).path.rstrip("/") + self.path) or "/"
            headers[relay.HEADER] = relay.sign(target["key"], self.command, path)
        ours = self.hub.prefix + "msk"
        relay.forward(self, target["url"], headers, keep_cookie=lambda name: not name.startswith(ours),
                      keep_set_cookie=lambda value: not value.lstrip().startswith(ours))

    def unreachable(self, error: OSError) -> None:
        """Session injoignable (création ou démarrage à froid) : page qui se recharge pour le navigateur."""
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            body = page("Session", '<h1>La session démarre</h1><p class="muted">Cette page se recharge toute seule '
                        "(une minute environ la première fois).</p>").replace(b"<head>", b'<head><meta http-equiv="refresh" content="5">', 1)
            return self.send(503, body, "text/html; charset=utf-8", [("Retry-After", "5")])
        self.send(502, f"session injoignable : {type(error).__name__}\n".encode())

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = lambda self: self.dispatch()


def host_of(value: str) -> str | None:
    parsed = urlparse(value)
    if parsed.scheme in ("http", "https", "ssh", "git"):
        return parsed.hostname
    match = re.match(r"^[\w.-]+@([\w.-]+):", value)  # git@gitlab.local:groupe/mission.git
    return match.group(1) if match else None


def allowed(host: str, patterns: list[str]) -> bool:
    return any(host == p or (p.startswith("*.") and host.endswith(p[1:])) for p in patterns)


def check(config: dict, base: Path) -> list[str]:
    """Contrôles hors schéma : hôtes autorisés, aucun identifiant dans une URL, domaine des sessions,
    cookies sûrs et clé de la porte hors de la machine."""
    errors, hub, hosts = [], config["hub"], config.get("allowed_hosts", [])
    for name, mission in config["missions"].items():
        repo = mission["repo"]
        if re.match(r"^\w+://[^/@]+@", repo):
            errors.append(f"missions/{name}/repo : identifiants dans l'URL ; la session clone avec le jeton de l'utilisateur")
        host = host_of(repo)
        if host and not allowed(host, hosts):
            errors.append(f"missions/{name}/repo : hôte « {host} » absent de allowed_hosts")
        if not host and not (base / repo).is_dir():
            errors.append(f"missions/{name}/repo : dossier local « {repo} » introuvable")
    if not config["missions"] and not config.get("discovery"):
        errors.append("missions : au moins une mission, ou discovery pour les trouver dans GitLab")
    host = host_of(config["access"]["api"])
    if not host:
        errors.append("access/api : adresse de l'API GitLab attendue (https://gitlab.../api/v4)")
    elif not allowed(host, hosts):
        errors.append(f"access/api : hôte « {host} » absent de allowed_hosts")
    url = urlparse(hub["url"])
    domain = hub["sessions_domain"].lower().strip(".")
    if url.hostname and (url.hostname == domain or url.hostname.endswith("." + domain)):
        errors.append("hub/sessions_domain : l'hôte du hub ne doit pas être dans le domaine des sessions")
    local = url.hostname in ("localhost", "127.0.0.1") or (url.hostname or "").endswith(".localhost")
    if not local and (url.scheme != "https" or not hub.get("secure_cookies", True)):
        errors.append("hub/url : https et secure_cookies attendus hors de la machine")
    backend = hub["backend"]
    if backend["kind"] in ("aca", "kubernetes"):
        default = "https://management.azure.com" if backend["kind"] == "aca" else "https://kubernetes.default.svc"
        api = urlparse(backend.get("management_url") or backend.get("api") or default)
        if api.scheme != "https" and api.hostname not in ("localhost", "127.0.0.1"):
            errors.append(f"hub/backend/{'management_url' if backend['kind'] == 'aca' else 'api'} : https attendu hors de la machine")
    elif backend.get("key_env") is None and not local:
        errors.append("hub/backend/key_env : clé de signature attendue hors de la machine (porte de la session)")
    gitlab = urlparse(hub["gitlab"]["url"]).hostname
    if gitlab and not allowed(gitlab, hosts):
        errors.append(f"hub/gitlab/url : hôte « {gitlab} » absent de allowed_hosts")
    return errors


def load_config(path: Path) -> tuple[dict | None, list[str]]:
    """Configuration validée contre le schéma du contrat, puis contrôlée (check)."""
    config, errors = read_spec(path, __file__)
    if config is None or errors:
        return None, errors
    config.setdefault("missions", {})
    return config, check(config, path.resolve().parent)


def report(command: str, **fields) -> dict:
    return {"command": command, "url": None, "sessions": 0, "errors": [], "warnings": [], **fields}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=["serve", "check"])
    parser.add_argument("--config", type=Path, help="configuration du hub (hub.json), schéma : --schema")
    parser.add_argument("--host", help="adresse d'écoute (défaut : 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8780, help="port (défaut : 8780)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.command or not args.config:
        parser.error("commande et --config attendus")
    config, errors = load_config(args.config)
    if config is None or errors:
        print(json.dumps(report(args.command, errors=errors), ensure_ascii=False))
        return 1
    config["_base"] = str(args.config.resolve().parent)
    errors = []
    secret = os.environ.get(config["hub"].get("secret_env", "HUB_SECRET"), "")
    if args.command == "serve" and len(secret) < 32:
        errors.append(f"variable {config['hub'].get('secret_env', 'HUB_SECRET')} : clé de signature de 32 caractères au moins attendue")
    if errors:
        print(json.dumps(report(args.command, errors=errors), ensure_ascii=False))
        return 1
    if args.command == "check":
        print(json.dumps(report("check", url=config["hub"]["url"]), ensure_ascii=False))
        return 0
    hub = Hub(config, Path(config["_base"]))
    handler = type("BoundHandler", (Handler,), {"hub": hub})
    server = ThreadingHTTPServer((args.host or "127.0.0.1", args.port), handler)
    server.daemon_threads = True
    stop = threading.Event()
    threading.Thread(target=hub.sweeper, args=(stop,), daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    print(json.dumps({"listening": f"http://{args.host or '127.0.0.1'}:{server.server_port}"}), file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    print(json.dumps(report("serve", url=config["hub"]["url"], sessions=len(hub.backend.all())), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
