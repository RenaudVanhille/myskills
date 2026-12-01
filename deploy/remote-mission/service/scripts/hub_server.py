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
    GET  /missions/nouvelle     formulaire de nouvelle mission (creation : groupes où l'utilisateur a le rôle requis)
    POST /missions              crée le projet GitLab, le squelette, l'utilisateur Maintainer, puis ouvre la session
    POST /sessions              mission=groupe/projet : ouvre (ou reprend) la session, puis y entre
    GET  /entrer/ID             ticket à usage unique vers la session (droits GitLab revérifiés)
    POST /sessions/ID/publier   publie le travail de la session sur sa branche GitLab
    POST /sessions/ID/arreter   arrête la session (publiée d'abord) ; l'espace reste, elle redémarre à l'entrée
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
import creation  # noqa: E402
import relay  # noqa: E402
import discovery  # noqa: E402
import k8s_sessions  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

BACKEND_ERRORS = (aca_sessions.ArmError, k8s_sessions.KubeError)
SID = re.compile(r"^[a-f0-9]{32}$")
MAX_FORM = 10_000
TICKET_SECONDS = 60
FILTERS = {"toutes": "Toutes", "miennes": "Avec ma session", "equipe": "Où d’autres travaillent"}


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
        self.copying: set[str] = set()        # sessions dont la copie est en cours (prepare)
        self.kickoffs: dict[str, dict] = {}   # session -> formulaire de la mission créée (démarrage par l'agent)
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
        step = "jeton"
        try:
            request = urllib.request.Request(self.gitlab + "/oauth/token", data=form, method="POST",
                                             headers={"Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=10) as response:
                grant = json.loads(response.read())
            token = grant.get("access_token", "")
            step = "utilisateur"
            user = self.gitlab_get("/user", token)
        except urllib.error.HTTPError as error:
            detail = error.read(300).decode("utf-8", "replace")
            audit("connexion_echec", etape=step, code=error.code, detail=detail[:200])
            return None, f"GitLab a refusé la connexion ({step}, code {error.code}) : recommencez"
        except (OSError, ValueError) as error:
            audit("connexion_echec", etape=step, erreur=type(error).__name__)
            return None, f"GitLab injoignable ({step}, {type(error).__name__})"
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
            rows = [{"path": name, "title": m.get("title") or name, "description": m.get("description") or "",
                     "write": access.check(self.config, name, login["user"], write=True) is None}
                    for name, m in self.config["missions"].items()
                    if access.check(self.config, name, login["user"], write=False) is None]
            return rows, []
        topic = self.config["discovery"]["topic"]
        write_level = self.config["access"].get("write_level", 30)
        rows, page = [], 1
        try:
            while True:
                batch = self.gitlab_get(f"/projects?topic={quote(topic)}&min_access_level={level}"
                                        f"&archived=false&per_page=100&page={page}", login["token"]) or []
                rows += [{"path": p["path_with_namespace"], "title": p.get("name") or p["path_with_namespace"],
                          "description": p.get("description") or "", "write": can_write(p, write_level)}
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
            data = {"ready": False, "published": False, "unreachable": True,
                    "error": f"session injoignable ({type(error).__name__})"}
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

    def synchro(self, record: dict, publish: bool = True, message: str = "") -> dict | None:
        """Copie (première fois) puis publication de la session avec le jeton de son propriétaire.

        Le jeton part dans le corps de l'appel signé (empreinte du corps dans le chemin) et ne sert
        qu'à cet appel : la session ne le garde pas. Sans connexion valide du propriétaire, rien.
        message : message du commit de publication (une ligne, 200 caractères), facultatif.
        """
        login = self.login_of(record["owner"])
        if not login:
            return None
        data = {"token": login["token"], "name": login["name"], "publish": publish,
                "email": login.get("email") or f"{login['user']}@users.noreply.myskills"}
        message = " ".join(str(message or "").split())[:200]
        if message:
            data["message"] = message
        if record["id"] in self.kickoffs:
            data["kickoff"] = self.kickoffs[record["id"]]
        body = json.dumps(data).encode()
        state = self.gate(record, "POST", "/_gate/synchro?h=" + hashlib.sha256(body).hexdigest(), 150, body)
        if state and state.get("ready"):  # copie faite : démarrage lancé ou sans objet
            with self.lock:
                self.kickoffs.pop(record["id"], None)
        if state:
            audit("publication" if state.get("published") else "publication_echec", user=record["owner"],
                  session=record["id"], erreur=(state.get("error") or "")[:200] or None,
                  message=bool(message) or None)
        return state

    def prepare(self, record: dict, seconds: float = 300, pause: float = 3) -> dict | None:
        """Synchro répétée tant que la session n'est pas prête : pod ou app encore en démarrage à l'entrée,
        ou réveillé après une veille. Sans elle, la session attendrait sans fin le jeton de la copie."""
        with self.lock:
            if record["id"] in self.copying:
                return None
            self.copying.add(record["id"])
        try:
            end = time.monotonic() + seconds
            while True:
                state = self.synchro(record)
                if state is None or state.get("ready") or time.monotonic() > end:
                    return state
                time.sleep(pause)
        finally:
            with self.lock:
                self.copying.discard(record["id"])

    def refresh(self, record: dict) -> None:
        """État de sauvegarde rafraîchi ; session pas encore copiée : copie relancée."""
        state = self.gate(record, "GET", "/_gate/etat", 10)
        if not state or not state.get("ready"):
            self.prepare(record)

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

    def pause(self, record: dict, user: str) -> dict | None:
        """Arrêt demandé par l'utilisateur : publication tentée, puis réplique à 0 (backends qui savent
        mettre en veille). L'espace reste sur ses volumes ; la session redémarre à la prochaine entrée."""
        state = self.synchro(record)
        self.backend.sleep(record["id"])
        self.seen.pop(record["id"], None)
        audit("session_arretee", user=user, session=record["id"], publiee=bool(state and state.get("published")))
        return state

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


def can_write(project: dict, level: int) -> bool | None:
    """Droit d'écriture lu dans la liste des projets GitLab (permissions) ; None si GitLab ne le dit pas."""
    perms = project.get("permissions")
    if not isinstance(perms, dict):
        return None
    return max((perms.get(k) or {}).get("access_level", 0) for k in ("project_access", "group_access")) >= level


def when(stamp: float) -> str:
    return time.strftime("le %d/%m à %H:%M", time.localtime(stamp))


def save_state(state: dict | None, starting: bool = False) -> tuple[str, str]:
    """Ce qui manque à GitLab pour une session (dernier état vu par le hub) : classe et texte."""
    if starting and (not state or state.get("unreachable") or not state.get("ready")):
        return "muted", "La session démarre : copie de la mission dès qu’elle est prête"
    if not state or "published" not in state:
        return "muted", "Publication : état inconnu"
    if state.get("rescue"):
        return "err", f"Conflit avec GitLab : travail publié sur la branche {state.get('branch')}"
    if state.get("error"):
        return "err", f"Publication en échec : {str(state['error'])[:120]}"
    if state.get("published"):
        return "ok", "Tout est publié" + (f" ({when(state['last_publish'])})" if state.get("last_publish") else "")
    count = state.get("unpublished") or 0
    return "warn", f"{count} changement{'s' if count > 1 else ''} non publié{'s' if count > 1 else ''}"


def remedy(state: dict | None, branch: str) -> str:
    """Que faire, pour l'utilisateur, d'après le dernier état de la session (vide : rien à faire)."""
    if not state or "published" not in state:
        return "Entrez dans la session pour actualiser son état."
    error = str(state.get("error") or "").lower()
    if state.get("rescue"):
        return (f"Rien n’est perdu : votre travail est sur la branche {branch}. Fusionnez-la dans GitLab (demande de "
                "fusion), ou demandez au mainteneur de la mission.")
    if state.get("unreachable"):
        return ("La session est arrêtée ou redémarre. Cliquez sur Entrer pour la relancer (une minute environ), "
                "puis sur Publier.")
    if not error:
        return ""
    if any(word in error for word in ("403", "401", "authentication failed", "access denied", "permission denied", "not allowed")):
        return ("GitLab a refusé la publication : déconnectez-vous puis reconnectez-vous, et vérifiez que vous avez "
                "toujours le rôle Developer sur le projet de la mission.")
    if "copie de la mission" in error:
        return "Le dépôt de la mission n’a pas pu être copié : entrez de nouveau dans la session pour réessayer."
    return ("Réessayez avec Publier dans quelques minutes. Si l’erreur reste, transmettez ce message à "
            "l’administrateur des missions ; votre travail reste dans la session.")


ICONS = {
    "logo": '<path d="M3 7l9-4 9 4-9 4-9-4z"/><path d="M3 12l9 4 9-4"/><path d="M3 17l9 4 9-4"/>',
    "ok": '<path d="M20 6L9 17l-5-5"/>',
    "warn": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5"/><path d="M12 16h.01"/>',
    "err": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5"/><path d="M12 16h.01"/>',
    "muted": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5"/><path d="M12 17h.01"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
}


def icon(name: str, size: int = 16) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def initials(user: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", user) if p]
    return ((parts[0][0] + parts[1][0]) if len(parts) > 1 else user[:2]).upper()


STYLE = """:root{--bg:#F6F7F9;--card:#fff;--text:#16181D;--muted:#5B6270;--line:#E2E5EA;--field:#CDD2DA;--accent:#2453A6;
--on-accent:#fff;--ok:#1E6B45;--ok-bg:#EAF6EF;--warn:#8F4500;--warn-bg:#FFF4E5;--danger:#A3261C;--chip:#EEF0F3;--chip-ink:#4A505C}
@media (prefers-color-scheme:dark){:root{--bg:#141518;--card:#1E2024;--text:#ECEDEF;--muted:#A4AAB4;--line:#30333A;
--field:#4A4F58;--accent:#8AAEF0;--on-accent:#0E1A30;--ok:#7DD3A0;--ok-bg:#16301F;--warn:#F2B36B;--warn-bg:#35240F;
--danger:#F08A80;--chip:#2A2D33;--chip-ink:#C9CDD4}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 Inter,system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--accent)}h1,h2{margin:0;font-size:22px;line-height:1.3}p{margin:0}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}
.top{background:var(--card);border-bottom:1px solid var(--line)}
.top .wrap{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;padding-top:12px;padding-bottom:12px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:17px;color:var(--text);text-decoration:none}
.logo{width:32px;height:32px;border-radius:8px;background:var(--accent);color:var(--on-accent);display:flex;align-items:center;justify-content:center}
.me{display:flex;flex-wrap:wrap;align-items:center;gap:12px}.me .name{font-weight:600;font-size:14px;line-height:1.2}
.avatar{width:32px;height:32px;border-radius:50%;background:var(--chip);color:var(--chip-ink);font-weight:600;font-size:13px;display:inline-flex;align-items:center;justify-content:center;flex:none}
.avatar.small{width:22px;height:22px;font-size:10px}
main.wrap{padding-top:32px;padding-bottom:48px;display:flex;flex-direction:column;gap:40px}
section{display:flex;flex-direction:column;gap:16px}
.head{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:8px}
.muted{color:var(--muted)}.small{font-size:13px}.ok{color:var(--ok)}.warn{color:var(--warn)}.err{color:var(--danger)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;display:flex;flex-direction:column;gap:14px}
.row{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}.title{font-weight:600;font-size:16px}
.state{display:flex;align-items:center;gap:6px}.facts{display:flex;flex-direction:column;gap:4px;font-size:13px}
.badge{display:inline-flex;align-items:center;gap:6px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap;background:var(--chip);color:var(--chip-ink)}
.badge::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}.badge.on{background:var(--ok-bg);color:var(--ok)}
.tag{padding:1px 8px;border-radius:999px;background:var(--chip);color:var(--chip-ink);font-size:12px}
.actions{display:flex;flex-wrap:wrap;gap:8px}form{display:inline;margin:0}
form.publish{display:inline-flex;gap:8px;flex:1 1 260px;min-width:0}form.publish input{flex:1;min-width:0;min-height:40px;padding:0 12px;border:1px solid var(--field);border-radius:8px;background:var(--card);color:var(--text);font:inherit}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.btn{min-height:40px;padding:0 16px;border:1px solid var(--field);border-radius:8px;background:var(--card);color:var(--text);font:inherit;cursor:pointer;display:inline-flex;align-items:center;gap:8px;text-decoration:none}
.btn.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent);font-weight:600}
.btn.outline{border-color:var(--accent);color:var(--accent);font-weight:600}
.btn.ghost{border-color:transparent;background:transparent;color:var(--danger)}.btn.danger{border-color:var(--danger);color:var(--danger)}
.fields{display:flex;flex-direction:column;gap:6px}.fields label{font-weight:600;font-size:14px;margin-top:8px}
.fields input,.fields select,.fields textarea{width:100%;min-height:40px;padding:8px 12px;border:1px solid var(--field);border-radius:8px;background:var(--card);color:var(--text);font:inherit}
.btn:focus-visible,.chip:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tools{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
.search{flex:1 1 280px;min-width:0;max-width:100%;display:flex;gap:8px;align-items:center;position:relative}.search svg{position:absolute;left:12px;color:var(--muted)}
.search input{flex:1;min-width:0;height:40px;padding:0 12px 0 38px;border:1px solid var(--field);border-radius:8px;background:var(--card);color:var(--text);font:inherit}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{min-height:36px;padding:0 14px;border:1px solid var(--field);border-radius:999px;display:inline-flex;align-items:center;color:var(--text);text-decoration:none;font-size:14px;background:var(--card)}
.chip[aria-current]{background:var(--text);border-color:var(--text);color:var(--bg)}
.list{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.item{display:flex;flex-wrap:wrap;align-items:center;gap:16px;padding:16px 20px;border-top:1px solid var(--line)}.item:first-child{border-top:0}
.item .text{flex:999 1 360px;min-width:0;display:flex;flex-direction:column;gap:2px}.item .line{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.item .go{flex:1 0 auto;display:flex;justify-content:flex-end;text-align:right;max-width:100%}.item .go .small{max-width:260px}
.who{display:flex;align-items:center;gap:6px;margin-top:4px}.empty{padding:32px 20px;text-align:center}
.hint{margin-left:22px}.alert{border-radius:8px;padding:12px 14px;background:var(--warn-bg);color:var(--warn)}
.center{max-width:560px;margin:64px auto;padding:0 16px}.center .card{padding:28px;gap:16px}
.bar{height:6px;border-radius:999px;background:var(--chip);overflow:hidden}.bar span{display:block;width:40%;height:100%;background:var(--accent)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}"""


def page(title: str, body: str, bar: str = "", home: str = "/") -> bytes:
    """Page du hub : bandeau (marque, utilisateur) et contenu ; aucun script (CSP), styles en ligne."""
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>{STYLE}</style></head><body><header class="top"><div class="wrap">
<a class="brand" href="{html.escape(home)}"><span class="logo">{icon("logo", 18)}</span>Missions</a>{bar}</div></header>
{body}</body></html>""".encode("utf-8")


def card(title: str, text: str, actions: str = "") -> str:
    """Message seul au centre de la page (connexion, erreur, confirmation)."""
    return (f'<main class="center"><div class="card"><h1>{title}</h1>{text}'
            f'<div class="actions">{actions}</div></div></main>')


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hub: Hub

    def log_message(self, *args):
        pass

    # -- réponses -----------------------------------------------------------------------------
    def send(self, code: int, body: bytes = b"", kind: str = "text/plain; charset=utf-8", headers=(),
             referrer: str = "no-referrer") -> None:
        self.send_response(code)
        for key, value in [("Content-Type", kind), ("Content-Length", str(len(body))),
                           ("Cache-Control", "no-store"), ("Referrer-Policy", referrer),
                           ("X-Content-Type-Options", "nosniff"), *headers]:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def html(self, title: str, body: str, code: int = 200, headers=(), bar: str = "") -> None:
        self.send(code, page(title, body, bar), "text/html; charset=utf-8",
                  [("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self' "
                    + self.hub.url + " " + self.hub.session_url("*").replace("s-*.", "*.") + "; frame-ancestors 'none'"),
                   ("X-Frame-Options", "DENY"), *headers], referrer="same-origin")

    def fail(self, title: str, text: str, code: int) -> None:
        """Erreur lisible : titre, explication, retour aux missions."""
        self.html(title, card(html.escape(title), f'<p class="muted">{html.escape(text)}</p>',
                              '<a class="btn primary" href="/">Retour aux missions</a>'), code)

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
            if host in ("localhost", "127.0.0.1", "::1") and self.command == "GET":  # dev local : vers l'adresse du hub
                return self.redirect(self.hub.url + "/")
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
                return self.html("Connexion", card("Connexion impossible", f'<p class="muted">{html.escape(error)}</p>',
                                                   '<a class="btn primary" href="/connexion">Réessayer</a>'), 400)
            value = self.hub.signer.sign("hub", {"l": login}, 3600 * self.hub.hub.get("login_hours", 8))
            return self.redirect("/", [("Set-Cookie", self.hub.cookie("msk", value, 3600 * self.hub.hub.get("login_hours", 8)))])
        login_id, login = self.hub.who(self.headers.get("Cookie"))
        if login is None:
            if self.command == "GET" and (url.path in ("/", "") or url.path.startswith("/entrer/")):
                return self.html("Missions", card(
                    "Vos missions", '<p class="muted">Connectez-vous avec votre compte GitLab pour retrouver vos missions '
                    "et vos sessions. Seules les missions que GitLab vous ouvre apparaissent.</p>",
                    '<a class="btn primary" href="/connexion">Se connecter avec GitLab</a>'))
            return self.send(401, "connexion requise\n".encode())
        if self.command == "GET" and url.path == "/":
            return self.home(login_id, login, parse_qs(url.query))
        if self.command == "GET" and url.path.startswith("/entrer/"):
            return self.enter(url.path.split("/")[2], login)
        if self.command == "GET" and url.path == "/missions/nouvelle":
            return self.new_mission(login_id, login)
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
            if url.path == "/missions":
                return self.create_mission(login_id, login, form)
            parts = url.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "publier":
                return self.publish_session(parts[1], login, form.get("message", ""))
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "arreter":
                return self.stop_session(parts[1], login)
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
    def home(self, login_id: str, login: dict, query: dict) -> None:
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        search = (query.get("q") or [""])[0].strip()[:100]
        chosen = (query.get("filtre") or [""])[0]
        chosen = chosen if chosen in FILTERS else "toutes"
        missions, errors = self.hub.missions(login)
        try:
            sessions = self.hub.backend.all()
        except BACKEND_ERRORS as error:
            sessions, errors = [], [*errors, f"Sessions illisibles : {error}"]
        titles = {m["path"]: m["title"] for m in missions}
        mine = sorted((s for s in sessions if s["owner"] == login["user"]),
                      key=lambda s: -(s.get("last_used") or s["created"]))
        own = {s["mission"]: s for s in mine}
        others: dict[str, list[str]] = {}
        for s in sessions:
            if s["owner"] != login["user"] and s["mission"] in titles:
                others.setdefault(s["mission"], []).append(s["owner"])
        cards = "".join(self.session_card(s, titles.get(s["mission"]), csrf) for s in mine)
        cards = (f'<div class="cards">{cards}</div>' if cards
                 else '<p class="muted">Aucune session ouverte. Ouvrez une mission ci-dessous pour commencer.</p>')
        needle = search.lower()
        shown = [m for m in missions
                 if (not needle or needle in f'{m["path"]} {m["title"]} {m.get("description") or ""}'.lower())
                 and (chosen == "toutes" or (chosen == "miennes" and m["path"] in own)
                      or (chosen == "equipe" and m["path"] in others))]
        rows = "".join(self.mission_row(m, own.get(m["path"]), sorted(others.get(m["path"], [])), csrf) for m in shown)
        if not rows:
            rows = ('<div class="empty muted">Aucune mission ne correspond à votre recherche.</div>' if missions
                    else '<div class="empty muted">Aucune mission ne vous est ouverte dans GitLab.</div>')
        chips = "".join(
            f'<a class="chip" href="/?{html.escape(urlencode({"filtre": key, "q": search} if search else {"filtre": key}))}"'
            + (' aria-current="page"' if key == chosen else "") + f'>{label}</a>' for key, label in FILTERS.items())
        problems = "".join(f'<p class="alert">{html.escape(e)}</p>' for e in errors)
        days = self.hub.hub.get("retention_days", 21)
        new = ""
        if creation.enabled(self.hub.config) and creation.groups_for(self.hub.config, login["user"]):
            new = f'<a class="btn primary" href="/missions/nouvelle">{icon("plus")}Nouvelle mission</a>'
        bar = (f'<div class="me"><span class="avatar">{html.escape(initials(login["user"]))}</span>'
               f'<span><span class="name">{html.escape(login["name"])}</span><br><span class="muted small">'
               f'{html.escape(login["user"])} · via GitLab</span></span>'
               f'<form method="post" action="/deconnexion"><input type="hidden" name="csrf" value="{csrf}">'
               '<button class="btn">Se déconnecter</button></form></div>')
        self.html("Missions", f"""<main class="wrap">{problems}
<section aria-labelledby="reprendre"><div class="head"><h1 id="reprendre">Reprendre</h1>
<p class="muted small">Une session inutilisée pendant {days} jours est supprimée : publiez votre travail avant.</p></div>
{cards}</section>
<section aria-labelledby="toutes"><div class="head"><h2 id="toutes">Toutes vos missions</h2>{new}</div>
<div class="tools"><form class="search" method="get" action="/" role="search">{icon("search", 18)}
<label class="sr" for="q">Rechercher une mission</label>
<input id="q" type="search" name="q" value="{html.escape(search)}" placeholder="Rechercher par nom, groupe ou description">
<input type="hidden" name="filtre" value="{chosen}"><button class="btn">Rechercher</button></form>
<nav class="chips" aria-label="Filtrer les missions">{chips}</nav></div>
<div class="list">{rows}</div>
<p class="muted small">Seules les missions que GitLab vous ouvre apparaissent ici. Ouvrir une session demande le rôle Developer sur le projet.</p>
</section></main>""", bar=bar)

    def new_mission(self, login_id: str, login: dict, values: dict | None = None, problem: str = "",
                    code: int = 200) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        groups = creation.groups_for(self.hub.config, login["user"])
        if not groups:
            need = access.LEVELS.get(self.hub.config["creation"].get("level", 30))
            return self.fail("Nouvelle mission", f"Créer une mission demande le rôle {need} sur un groupe des missions dans GitLab.", 403)
        values = values or {}
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        options = "".join(f'<option value="{html.escape(g)}"{" selected" if values.get("groupe") == g else ""}>{html.escape(g)}</option>'
                          for g in groups)
        natures = "".join(f'<option value="{k}"{" selected" if values.get("nature") == k else ""}>{html.escape(v)}</option>'
                          for k, v in creation.NATURES.items())
        alert = f'<p class="alert">{html.escape(problem)}</p>' if problem else ""
        self.html("Nouvelle mission", card("Nouvelle mission", f"""{alert}<form class="fields" method="post" action="/missions" id="nouvelle">
<input type="hidden" name="csrf" value="{csrf}">
<label for="titre">Nom</label><input id="titre" name="titre" required minlength="3" maxlength="80" value="{html.escape(values.get("titre", ""))}"
 placeholder="Ex. Portail sinistres">
<label for="groupe">Groupe GitLab</label><select id="groupe" name="groupe">{options}</select>
<label for="nature">Nature</label><select id="nature" name="nature">{natures}</select>
<label for="description">Description (facultative)</label><textarea id="description" name="description" maxlength="500" rows="3">{html.escape(values.get("description", ""))}</textarea>
</form><p class="muted small">Le projet est créé privé dans GitLab, avec le squelette de la mission ; vous en êtes Maintainer. Les autres membres s’ajoutent dans GitLab.</p>""",
            '<a class="btn" href="/">Annuler</a><button class="btn primary" form="nouvelle">Créer et ouvrir</button>'), code)

    def create_mission(self, login_id: str, login: dict, form: dict) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        values = {k: form.get(k, "") for k in ("titre", "groupe", "nature", "description")}
        try:
            path = creation.create(self.hub.config, login["user"], values["groupe"], values["titre"], values["nature"],
                                   values["description"])
        except (OSError, ValueError, KeyError) as error:  # imprévu : page d'erreur plutôt que connexion coupée
            audit("creation_echec", user=login["user"], groupe=values["groupe"][:100], erreur=repr(error)[:200])
            return self.new_mission(login_id, login, values, f"Mission non créée : erreur inattendue ({type(error).__name__}). "
                                    "Réessayez ; si elle revient, transmettez-la à l’administrateur des missions.", 500)
        except creation.CreationError as error:
            audit("creation_refusee", user=login["user"], groupe=values["groupe"][:100], erreur=str(error)[:200])
            return self.new_mission(login_id, login, values, f"Mission non créée : {error}", 400)
        audit("mission_creee", user=login["user"], mission=path, nature=values["nature"])
        self.open_session(path, login, kickoff={"title": values["titre"].strip(), "nature": values["nature"],
                                                "description": values["description"].strip()[:500],
                                                "project": path, "user": login["user"]})

    def session_card(self, s: dict, title: str | None, csrf: str) -> str:
        sid, mission = s["id"], html.escape(s["mission"])
        state = self.hub.saves.get(sid)
        kind, text = save_state(state, sid in self.hub.copying)
        branch = self.hub.hub["backend"].get("branch_prefix", "session/") + s["owner"]
        todo = remedy(state, branch) if kind in ("err", "warn") or (kind == "muted" and sid not in self.hub.copying) else ""
        todo = f'<div class="hint muted small">{html.escape(todo)}</div>' if todo else ""
        badge = ""
        if "awake" in s:
            badge = '<span class="badge on">Active</span>' if s["awake"] else '<span class="badge">En veille</span>'
        stop = ""
        if s.get("awake") and hasattr(self.hub.backend, "sleep"):  # ACA : mise à zéro par la plateforme
            stop = (f'<form method="post" action="/sessions/{sid}/arreter"><input type="hidden" name="csrf" value="{csrf}">'
                    '<button class="btn" title="Publie puis arrête la session ; l’espace est gardé">Arrêter</button></form>')
        used = s.get("last_used") or s["created"]
        days = self.hub.hub.get("retention_days", 21)
        left = used + days * 86400 - time.time()
        expiry = (f'<div class="warn">Supprimée {when(used + days * 86400)} si elle reste inutilisée</div>'
                  if left < 7 * 86400 else "")
        return f"""<article class="card"><div class="row"><div><div class="title">{html.escape(title or s["mission"])}</div>
<div class="muted small">{mission}</div></div>{badge}</div>
<div class="facts"><div class="state {kind}">{icon(kind)}{html.escape(text)}</div>{todo}
<div class="muted">Utilisée {when(used)} · branche {html.escape(branch)}</div>{expiry}</div>
<div class="actions"><a class="btn primary" href="/entrer/{sid}">Entrer</a>
<form method="post" action="/sessions/{sid}/publier" class="publish"><input type="hidden" name="csrf" value="{csrf}"><label class="sr" for="m-{sid}">Message du commit</label><input id="m-{sid}" name="message" maxlength="200" placeholder="Message (facultatif)" title="Message du commit de publication, s’il y a des changements non publiés"><button class="btn">Publier</button></form>
{stop}<form method="post" action="/sessions/{sid}/supprimer"><input type="hidden" name="csrf" value="{csrf}"><button class="btn ghost">Supprimer</button></form></div>
</article>"""

    def mission_row(self, m: dict, session: dict | None, others: list[str], csrf: str) -> str:
        path = html.escape(m["path"])
        read_only = m.get("write") is False and not session
        if session:
            action = f'<a class="btn primary" href="/entrer/{session["id"]}">Reprendre</a>'
        elif read_only:
            action = '<span class="muted small">Rôle Developer requis dans GitLab pour ouvrir une session</span>'
        else:
            action = (f'<form method="post" action="/sessions"><input type="hidden" name="csrf" value="{csrf}">'
                      f'<input type="hidden" name="mission" value="{path}"><button class="btn outline">Ouvrir</button></form>')
        who = ""
        if others:
            faces = "".join(f'<span class="avatar small" title="{html.escape(o)}">{html.escape(initials(o))}</span>' for o in others[:4])
            label = ("Session ouverte par " if len(others) == 1 else "Sessions ouvertes par ") + ", ".join(others)
            who = f'<div class="who muted small">{faces}<span>{html.escape(label)}</span></div>'
        return f"""<div class="item"><div class="text"><div class="line"><span class="title">{html.escape(m["title"])}</span>
<span class="muted small">{path}</span>{'<span class="tag">Lecture seule</span>' if read_only else ""}</div>
{f'<div class="muted">{html.escape(m["description"])}</div>' if m.get("description") else ""}{who}</div>
<div class="go">{action}</div></div>"""

    def open_session(self, mission: str, login: dict, kickoff: dict | None = None) -> None:
        mission = mission.strip().strip("/")
        try:
            known = bool(mission) and self.hub.known(mission)
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.fail("Mission inconnue", "Cette mission n'existe pas ou ne vous est pas ouverte dans GitLab.", 404)
        refused = access.check(self.hub.config, mission, login["user"], write=True, action="start")
        if refused:
            audit("session_refusee", user=login["user"], mission=mission)
            return self.fail("Accès refusé", refused, 403)
        info = self.hub.config["missions"].get(mission, {})
        try:
            record = self.hub.backend.open(mission, login["user"], secrets.token_hex(16), info.get("repo", ""),
                                           info.get("base", "main"))
        except BACKEND_ERRORS as error:
            audit("session_echec", user=login["user"], mission=mission, erreur=str(error)[:200])
            return self.fail("Session non créée", str(error), 503)
        audit("session_ouverte", user=login["user"], mission=mission, session=record["id"])
        if kickoff:  # première copie : l'agent d'orientation démarre la mission avec le formulaire
            with self.hub.lock:
                self.hub.kickoffs[record["id"]] = kickoff
        self.redirect(self.hub.session_url(record["id"]) + "/_hub/entrer?ticket=" + self.hub.ticket(record["id"], login["user"]))

    def enter(self, sid: str, login: dict) -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not record or record["owner"] != login["user"]:
            audit("entree_refusee", user=login["user"], session=sid)
            return self.fail("Session introuvable", "Cette session n'existe plus ou n'est pas la vôtre.", 403)
        refused = access.check(self.hub.config, record["mission"], login["user"], write=True, action="start")
        if refused:
            audit("entree_refusee", user=login["user"], session=sid, mission=record["mission"])
            return self.fail("Accès refusé", refused, 403)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login["user"]))

    def own(self, sid: str, login: dict) -> dict | None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        return record if record and record["owner"] == login["user"] else None

    def publish_session(self, sid: str, login: dict, message: str = "") -> None:
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        state = self.hub.synchro(record, message=message)
        if not state or not state.get("published"):
            why = (state or {}).get("error") or "session sans porte ou injoignable"
            branch = self.hub.hub["backend"].get("branch_prefix", "session/") + record["owner"]
            todo = remedy(state, branch) or remedy({"published": False, "unreachable": True}, branch)
            return self.html("Missions", card("Publication impossible", f'<p class="alert">{html.escape(why)}</p>'
                                              f'<p>{html.escape(todo)}</p>',
                                              f'<a class="btn primary" href="/entrer/{record["id"]}">Entrer dans la session</a>'
                                              '<a class="btn" href="/">Retour aux missions</a>'), 503)
        self.redirect("/")

    def stop_session(self, sid: str, login: dict) -> None:
        record = self.own(sid, login)
        if not record or not hasattr(self.hub.backend, "sleep"):
            return self.send(403 if not record else 404, "session introuvable ou arrêt non pris en charge\n".encode())
        try:
            self.hub.pause(record, login["user"])
        except BACKEND_ERRORS as error:
            audit("arret_echec", user=login["user"], session=sid, erreur=str(error)[:200])
            return self.fail("Session non arrêtée", str(error), 503)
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
                branch = html.escape(self.hub.hub["backend"].get("branch_prefix", "session/") + record["owner"])
                post = f'<form method="post" action="/sessions/{sid}/supprimer"><input type="hidden" name="csrf" value="{csrf}">'
                return self.html("Missions", card(
                    f"Supprimer la session {html.escape(record['mission'])} ?",
                    f'<p class="alert">Le travail non publié sur GitLab sera perdu si vous supprimez sans publier ({why}).</p>'
                    '<p class="muted">L’espace de travail et la conversation sont effacés. Ce qui est déjà publié reste '
                    f"sur la branche {branch}.</p>",
                    '<a class="btn" href="/">Garder la session</a>'
                    f'{post}<button class="btn primary">Publier puis supprimer</button></form>'
                    f'{post}<input type="hidden" name="confirmer" value="1"><button class="btn danger">Supprimer sans publier</button></form>'),
                    409)
        try:
            self.hub.backend.stop(sid)
        except BACKEND_ERRORS as error:
            audit("suppression_echec", user=login["user"], session=sid, erreur=str(error)[:200])
            return self.fail("Session non supprimée", str(error), 503)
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
            threading.Thread(target=self.hub.prepare, args=(record,), daemon=True).start()  # copie ou publication
            return self.redirect("/", [("Set-Cookie", self.hub.cookie("msk_s", value, 60 * minutes))])
        data = self.hub.signer.read("session", self.hub.read_cookie(self.headers.get("Cookie"), "msk_s"))
        if sid in self.hub.revoked:
            return self.send(403, "session fermée : droit d'écriture retiré dans GitLab\n".encode())
        if url.path.startswith("/_gate/"):  # appels de la porte : réservés au hub, jamais relayés pour le navigateur
            return self.send(404, "inconnu\n".encode())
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
            threading.Thread(target=self.hub.refresh, args=(record,), daemon=True).start()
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
            body = page("Session", card(
                "Votre session démarre",
                '<p class="muted">Comptez une minute environ à la création ou après une mise en veille. Cette page se '
                "recharge toute seule et ouvre la mission dès qu'elle est prête.</p>"
                '<div class="bar" role="progressbar" aria-label="Démarrage de la session"><span></span></div>',
                f'<a class="btn" href="{html.escape(self.hub.url)}/">Retour aux missions</a>'),
                home=self.hub.url + "/").replace(b"<head>", b'<head><meta http-equiv="refresh" content="5">', 1)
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
    if config.get("creation"):
        if not config.get("discovery"):
            errors.append("creation : discovery attendu (la mission créée est trouvée par son topic)")
        scope = (config.get("discovery") or {}).get("group", "").strip("/")
        for group in config["creation"]["groups"]:
            if scope and group.strip("/") != scope and not group.startswith(scope + "/"):
                errors.append(f"creation/groups : « {group} » hors du groupe de discovery « {scope} »")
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
