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
    GET  /suivre/ID             relecteur invité : entrée en lecture seule (conversation, fichiers)
    POST /sessions/ID/publier   publie le travail de la session sur sa branche GitLab
    POST /sessions/ID/arreter   arrête la session (publiée d'abord) ; l'espace reste, elle redémarre à l'entrée
    POST /sessions/ID/supprimer supprime la session et son espace (confirmation si travail non publié)
    POST /sessions/ID/relecteurs invite (nom) ou retire (retirer=1) un relecteur en lecture seule
    GET  /sante                 état du hub (sans connexion)
    hôte d'une session (s-ID.<sessions_domain>)
    GET  /_hub/entrer?ticket=T  échange le ticket contre le cookie de la session
    POST /_hub/quitter          bouton Déconnecter de la session : publie, arrête la session si le backend
                                sait la mettre en veille, oublie le cookie de la session ; renvoie l'accueil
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
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(2, str(HERE.parents[3] / "shared" / "scripts"))
import access  # noqa: E402
import avancement  # noqa: E402
import budget  # noqa: E402
import telemetrie  # noqa: E402
import demarrage  # noqa: E402
import aca_sessions  # noqa: E402
import couches  # noqa: E402
import creation  # noqa: E402
import relay  # noqa: E402
import relecteurs  # noqa: E402
import discovery  # noqa: E402
import egress  # noqa: E402
import k8s_sessions  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

BACKEND_ERRORS = (aca_sessions.ArmError, k8s_sessions.KubeError)
SID = re.compile(r"^[a-f0-9]{32}$")
MAX_FORM = 10_000
TICKET_SECONDS = 60
MAX_STATES = 10_000  # connexions GitLab en cours (state OAuth), les plus anciennes retirées au-delà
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
    """Sessions servies par une interface déjà lancée (hub.backend.upstream, ou upstream de la couche) : poste seul,
    dev, tests.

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

    def open(self, mission: str, user: str, sid: str, repo: str = "", base: str = "", layer: dict | None = None,
             exits: dict | None = None) -> dict:
        """exits (sorties par domaine, egress.plan) : sans effet, la session est lancée à part (dev)."""
        with self.lock:
            data = self._read()
            for record in data.values():
                if record["mission"] == mission and record["owner"] == user:
                    return record
            record = {"id": sid, "mission": mission, "owner": user, "created": int(time.time())}
            if (layer or {}).get("upstream"):  # dev : une session déjà lancée par couche
                record["upstream"] = layer["upstream"]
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
        return {"url": record.get("upstream") or self.backend["upstream"],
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
        self.readers = relecteurs.Store(base / config.get("workdir", "clones") / "_hub_relecteurs.json")
        self.waking: dict[str, tuple[float, float]] = {}  # session injoignable -> (première, dernière fois vue)
        self.kickoffs: dict[str, dict] = {}   # session -> formulaire de la mission créée (démarrage par l'agent)
        self.layers = couches.configured(config)  # couches des sessions : manifeste, image, variables
        self.proxy_address: tuple[float, str] | None = None  # relais de sortie résolu (egress)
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
            now = time.time()
            # connexions jamais terminées : purgées, et plafonnées (un GET /connexion en boucle ne remplit pas la mémoire)
            self.states = {k: v for k, v in self.states.items() if v["exp"] > now}
            while len(self.states) >= MAX_STATES:
                self.states.pop(next(iter(self.states)))
            self.states[state] = {"verifier": verifier, "exp": now + 600}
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
                     "write": access.check(self.config, name, login["user"], write=True) is None,
                     "egress": egress.choices(self.config, m), "branch": m.get("base") or "main"}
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
                          "description": p.get("description") or "", "write": can_write(p, write_level),
                          "egress": egress.of_topics(self.config, p.get("topics") or p.get("tag_list") or []),
                          "branch": p.get("default_branch") or "main"}
                         for p in batch if discovery.in_scope(self.config, p)]
                if len(batch) < 100:
                    break
                page += 1
        except (OSError, ValueError) as error:
            return [], [f"GitLab : liste des missions illisible ({type(error).__name__})"]
        return sorted(rows, key=lambda r: r["path"]), []

    def progress(self, missions: list[dict], own: dict, token: str) -> dict[str, list[dict]]:
        """Avancement de chaque mission affichée : celui de la session de l'utilisateur s'il en a une (travail en
        cours, lu par sa porte), sinon la branche principale dans GitLab, lue avec son jeton (en parallèle, gardé
        avancement.CACHE_SECONDS). hub.progress: false le coupe."""
        if not self.hub.get("progress", True):
            return {}
        out: dict[str, list[dict]] = {}
        pending = []
        for m in missions:
            session = own.get(m["path"])
            seen = self.saves.get(session["id"], {}).get("progress") if session else None
            if seen is not None:
                out[m["path"]] = avancement.clean(seen)
            else:
                pending.append(m)
        project = {name: access.project_of(m) for name, m in self.config.get("missions", {}).items()}

        def fetch(m: dict) -> tuple[str, list[dict]]:
            return m["path"], avancement.from_gitlab(self.api, project.get(m["path"], m["path"]), m.get("branch") or "main", token)
        if pending:
            with ThreadPoolExecutor(max_workers=8) as pool:
                out.update(dict(pool.map(fetch, pending[:100])))
        return out

    def budget_open(self, sid: str, mission: str, user: str) -> None:
        """Clé virtuelle LiteLLM de la session, avec son budget (hub.backend.budget) ; rien sans budget."""
        backend = self.hub["backend"]
        if budget.enabled(backend):
            label = telemetrie.user_label((backend.get("telemetry") or {}).get("user", "pseudonyme"), user, self.signer.token)
            budget.Client(backend).create(budget.key_of(self.signer.token, sid), sid, mission, label or "",
                                          budget.limit(backend, self.config["missions"].get(mission)))

    def budget_close(self, sid: str) -> None:
        """Clé de la session retirée de LiteLLM (session supprimée, expirée ou pas créée) ; échec noté seulement."""
        if budget.enabled(self.hub["backend"]):
            try:
                budget.Client(self.hub["backend"]).delete(budget.key_of(self.signer.token, sid))
            except (OSError, PermissionError, ValueError) as error:
                audit("budget_cle_non_retiree", session=sid, erreur=str(error)[:200])

    def costs(self, records: list[dict]) -> dict[str, dict]:
        return budget.costs(self.hub["backend"], self.signer.token, records)

    def merge_request_url(self, mission: str, state: dict | None) -> str:
        """Lien de la demande de fusion de la session (numéro donné par la porte, revérifié) ; vide sinon."""
        number = (state or {}).get("merge_request")
        if isinstance(number, bool) or not isinstance(number, int) or not 0 < number < 10 ** 9:
            return ""
        found = self.config.get("missions", {}).get(mission)
        project = access.project_of(found) if found else mission
        return f"{self.hub['gitlab']['url'].rstrip('/')}/{quote(project, safe='/')}/-/merge_requests/{number}"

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

    def synchro(self, record: dict, publish: bool = True, message: str = "", merge_request: bool = False) -> dict | None:
        """Copie (première fois) puis publication de la session avec le jeton de son propriétaire.

        Le jeton part dans le corps de l'appel signé (empreinte du corps dans le chemin) et ne sert
        qu'à cet appel : la session ne le garde pas. Sans connexion valide du propriétaire, rien.
        message : message du commit de publication (une ligne, 200 caractères), facultatif.
        merge_request : bouton Publier ; la porte ouvre (ou reprend) la demande de fusion GitLab de la branche
        de la session, sauf hub.merge_requests: false.
        """
        login = self.login_of(record["owner"])
        if not login:
            return None
        data = {"name": login["name"], "publish": publish,
                "email": login.get("email") or f"{login['user']}@users.noreply.myskills"}
        key = self.backend.upstream(record).get("key") if record.get("sealed", True) else b""
        if key:  # jeton chiffré avec la clé de la session ; sessions créées avant (sealed False) : en clair
            data["sealed_token"] = relay.seal(key, login["token"])
        else:
            data["token"] = login["token"]
        message = " ".join(str(message or "").split())[:200]
        if message:
            data["message"] = message
        if merge_request and publish and self.hub.get("merge_requests", True):
            data["merge_request"] = True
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
                self.readers.drop(record["id"])
                self.budget_close(record["id"])
                audit("session_expiree", user=record["owner"], session=record["id"], mission=record["mission"])
                removed += 1
                continue
            try:  # mission découverte dans GitLab : absente de la configuration après un redémarrage du hub
                known = self.known(record["mission"])
            except (PermissionError, OSError, ValueError):
                continue  # GitLab injoignable : droits relus au prochain contrôle
            if record["id"] not in self.revoked and (not known or access.check(self.config, record["mission"], record["owner"],
                                                                               write=True, action="start")):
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

    def egress_address(self) -> str:
        """Adresse IP du relais de sortie, résolue par le hub (les sessions n'ont pas de DNS) ; OSError si introuvable."""
        host = urlparse(self.config["egress"]["proxy"]).hostname or ""
        if egress.is_ip(host):
            return host
        with self.lock:
            hit = self.proxy_address
        if hit and time.monotonic() - hit[0] < 60:
            return hit[1]
        try:
            found = sorted({info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)},
                           key=lambda a: (":" in a, a))
        except OSError:
            found = []
        if not found:
            raise OSError(f"relais de sortie {host} introuvable")
        with self.lock:
            self.proxy_address = (time.monotonic(), found[0])
        return found[0]

    def egress_plan(self, mission: str, sid: str) -> dict:
        """Sorties de la session (egress.plan) d'après le choix actuel de la mission ; {} sans section egress."""
        if not egress.enabled(self.config):
            return {}
        if discovery.enabled(self.config):
            discovery.refresh(self.config, mission)
        return egress.plan(self.config, mission, self.config["missions"].get(mission, {}), sid, self.egress_address())

    def apply_egress(self, record: dict, user: str) -> str:
        """Sorties de la session remises au choix actuel de la mission (jetons renouvelés, session redémarrée) quand
        il a changé depuis son démarrage. Message d'erreur, vide si tout va bien."""
        update = getattr(self.backend, "set_egress", None)
        if update is None or not egress.enabled(self.config):
            return ""
        try:
            exits = self.egress_plan(record["mission"], record["id"])
            if exits and record.get("egress") != exits["fp"]:
                update(record["id"], exits)
                audit("sorties_appliquees", user=user, session=record["id"], mission=record["mission"],
                      sorties=exits["domains"])
        except (OSError, PermissionError, ValueError, *BACKEND_ERRORS) as error:
            audit("sorties_echec", user=user, session=record["id"], erreur=str(error)[:200])
            return f"Sorties de la session non appliquées : {error}"
        return ""

    def known(self, mission: str) -> bool:
        if mission in self.config["missions"]:
            return True
        return discovery.enabled(self.config) and discovery.register(self.config, mission)

    def ticket(self, sid: str, user: str, role: str = relecteurs.OWNER) -> str:
        value = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.tickets = {k: v for k, v in self.tickets.items() if v["exp"] > now}
            self.tickets[value] = {"sid": sid, "user": user, "role": role, "exp": now + TICKET_SECONDS}
        return value

    def take_ticket(self, value: str, sid: str) -> tuple[str | None, str]:
        """(utilisateur, rôle) du ticket d'entrée, une fois ; (None, "") s'il est inconnu, expiré ou d'une autre session."""
        with self.lock:
            found = self.tickets.pop(value or "", None)
        if not found or found["exp"] < time.time() or found["sid"] != sid:
            return None, ""
        return found["user"], found.get("role", relecteurs.OWNER)

    def reader_ok(self, record: dict | None, user: str) -> bool:
        """Relecteur encore invité par le propriétaire et encore lecteur de la mission dans GitLab."""
        return bool(record) and user in self.readers.of(record["id"]) and access.check(
            self.config, record["mission"], user, write=False) is None


def picked(config: dict, form: dict) -> list[str]:
    """Entrées du catalogue de sorties cochées dans un formulaire (cases sortie-<id>)."""
    return [key for key in (config.get("egress") or {}).get("catalog", {}) if form.get(egress.TOPIC + key) == "1"]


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


def progress_lines(items: list[dict] | None) -> str:
    """Avancement des workflows d'une mission, une ligne chacun (texte échappé : il vient des fichiers de la mission)."""
    rows = "".join(f'<div class="progress{" wait" if i["status"] in ("en-revue", "a-reprendre") else ""}">'
                   f'{icon("flag", 14)}<span>{html.escape(avancement.line(i))}</span></div>' for i in items or [])
    return f'<div class="steps">{rows}</div>' if rows else ""


def cost_line(total: float | None) -> str:
    """Coût LLM d'une mission : somme des clés de ses sessions ouvertes (budgets LiteLLM)."""
    return (f'<div class="muted small">{icon("coin", 14)} Coût LLM des sessions ouvertes : {budget.dollars(total)}</div>'
            if total is not None else "")


def budget_line(cost: dict | None) -> str:
    """Coût et budget LLM d'une session ; budget atteint : l'agent ne peut plus appeler le modèle."""
    if not cost:
        return ""
    spent, top = cost["spend"], cost.get("max")
    if top is not None and spent >= top:
        return (f'<div class="status err">{icon("err")}<div><div>Budget LLM atteint : {budget.dollars(spent)} sur '
                f'{budget.dollars(top)}</div><div class="hint">L’agent ne peut plus appeler le modèle. Publiez votre travail '
                "et demandez à l’administrateur des missions de relever le budget.</div></div></div>")
    share = f" sur {budget.dollars(top)}" if top else ""
    return f'<div class="muted small">{icon("coin", 14)} Coût LLM : {budget.dollars(spent)}{share}</div>'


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
    "arrow": '<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>',
    "upload": '<path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M5 20h14"/>',
    "more": '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
    "pause": '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
    "trash": '<path d="M4 7h16"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M6 7l1 13h10l1-13"/><path d="M9 7V4h6v3"/>',
    "branch": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10"/><path d="M18 9c0 5-6 4-11 8"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "flag": '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
    "chevron": '<path d="M6 9l6 6 6-6"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "coin": '<circle cx="12" cy="12" r="9"/><path d="M14.5 9a2.5 2 0 0 0-5 0c0 3 5 2 5 5a2.5 2 0 0 1-5 0"/><path d="M12 6v2"/><path d="M12 16v2"/>',
    "merge": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/><path d="M6 7v10"/><path d="M6 7c0 6 6 6 12 10"/>',
}


def readers_pop(names: list[str], sid: str, token: str) -> str:
    """Relecteurs de la session : liste, retrait et invitation (utilisateur GitLab qui voit la mission)."""
    rows = "".join(f'<li><span>{html.escape(n)}</span><form method="post" action="/sessions/{sid}/relecteurs">{token}'
                   f'<input type="hidden" name="nom" value="{html.escape(n)}"><input type="hidden" name="retirer" value="1">'
                   f'<button class="btn small">Retirer</button></form></li>' for n in names)
    listing = f'<ul class="readers">{rows}</ul>' if rows else '<p class="muted small">Aucun relecteur invité.</p>'
    count = f' <span class="count">{len(names)}</span>' if names else ""
    return f"""<details class="pop"><summary class="btn">{icon("eye")}Relecteurs{count}{icon("chevron", 14)}</summary>
<div class="panel">{listing}<form method="post" action="/sessions/{sid}/relecteurs">{token}
<label for="r-{sid}">Inviter un relecteur</label>
<input id="r-{sid}" name="nom" maxlength="255" required placeholder="Nom d’utilisateur GitLab">
<span class="muted small">Il suit la conversation et les fichiers en lecture seule, sans écrire à l’agent ; il doit pouvoir voir la mission dans GitLab.</span>
<button class="btn primary">Inviter</button></form></div></details>"""


def icon(name: str, size: int = 16) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def ago(stamp: float) -> str:
    """Il y a combien de temps, en clair (au-delà d'une semaine : la date)."""
    delta = max(0, time.time() - stamp)
    if delta < 60:
        return "à l’instant"
    if delta < 3600:
        return f"il y a {int(delta // 60)} min"
    if delta < 86400:
        return f"il y a {int(delta // 3600)} h"
    if delta < 7 * 86400:
        days = int(delta // 86400)
        return "hier" if days == 1 else f"il y a {days} jours"
    return when(stamp)


def tile(name: str) -> str:
    """Pastille de couleur stable (d'après le nom) avec les initiales d'une mission."""
    hue = zlib.crc32(name.encode("utf-8")) % 8
    words = [w for w in re.split(r"[^\w]+", name.split("/")[-1]) if w]
    letters = ((words[0][0] + words[1][0]) if len(words) > 1 else name.split("/")[-1][:2]).upper()
    return f'<span class="tile h{hue}" aria-hidden="true">{html.escape(letters)}</span>'


def initials(user: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", user) if p]
    return ((parts[0][0] + parts[1][0]) if len(parts) > 1 else user[:2]).upper()


STYLE = """:root{--bg:#F4F5F9;--card:#fff;--text:#111827;--muted:#5F6676;--line:#E6E8EF;--field:#D5D9E2;
--accent:#4F46E5;--accent2:#7C3AED;--on-accent:#fff;--accent-soft:#EEF0FE;--ok:#15803D;--ok-bg:#E9F8EF;--warn:#A1520A;
--warn-bg:#FFF5E6;--danger:#B42318;--danger-bg:#FDECEA;--chip:#EFF1F5;--chip-ink:#475067;
--shadow:0 1px 2px rgba(16,24,40,.05),0 8px 24px -12px rgba(16,24,40,.12);--pop:0 12px 32px -8px rgba(16,24,40,.25)}
@media (prefers-color-scheme:dark){:root{--bg:#0E1016;--card:#171A22;--text:#ECEEF3;--muted:#A0A7B6;--line:#262A35;
--field:#363B48;--accent:#8B93FF;--accent2:#B28CFF;--on-accent:#0D0F1A;--accent-soft:#20233A;--ok:#6EE7A0;--ok-bg:#12291C;
--warn:#F5B76B;--warn-bg:#2E2111;--danger:#F7877C;--danger-bg:#331614;--chip:#222632;--chip-ink:#C5CAD6;
--shadow:0 1px 2px rgba(0,0,0,.4);--pop:0 12px 32px -8px rgba(0,0,0,.6)}}
*{box-sizing:border-box}html{background:var(--bg)}
body{margin:0;min-height:100vh;color:var(--text);font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
background:radial-gradient(1200px 400px at 10% -10%,var(--accent-soft),transparent 70%),var(--bg);-webkit-font-smoothing:antialiased}
a{color:var(--accent)}h1,h2{margin:0;line-height:1.25;letter-spacing:-.01em}h1{font-size:28px}h2{font-size:18px}p{margin:0}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}
.top{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--card) 80%,transparent);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.top .wrap{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;padding-top:10px;padding-bottom:10px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:16px;color:var(--text);text-decoration:none}
.logo{width:32px;height:32px;border-radius:10px;background:linear-gradient(135deg,var(--accent),var(--accent2));color:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 12px -4px var(--accent)}
.me{display:flex;align-items:center;gap:10px}.me .name{font-weight:600;font-size:14px;line-height:1.2}
.avatar{width:32px;height:32px;border-radius:50%;background:linear-gradient(135deg,var(--accent-soft),var(--chip));color:var(--accent);font-weight:700;font-size:12px;display:inline-flex;align-items:center;justify-content:center;flex:none}
.avatar.small{width:24px;height:24px;font-size:10px;border:2px solid var(--card);margin-left:-6px}.avatar.small:first-child{margin-left:0}
main.wrap{padding-top:36px;padding-bottom:56px;display:flex;flex-direction:column;gap:40px}
section{display:flex;flex-direction:column;gap:16px}
.hello{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:16px}
.hello p{margin-top:6px}
.head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px}
.head h2{display:flex;align-items:center;gap:8px}.count{font-size:12px;font-weight:600;padding:1px 8px;border-radius:999px;background:var(--chip);color:var(--chip-ink)}
.muted{color:var(--muted)}.small{font-size:13px}.ok{color:var(--ok)}.warn{color:var(--warn)}.err{color:var(--danger)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;display:flex;flex-direction:column;gap:16px;box-shadow:var(--shadow)}
.session{transition:border-color .15s,box-shadow .15s}.session:hover{border-color:color-mix(in srgb,var(--accent) 35%,var(--line))}
.row{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}.ident{display:flex;gap:12px;min-width:0}
.ident>div{min-width:0}.title{font-weight:600;font-size:16px;overflow-wrap:anywhere}
.tile{width:40px;height:40px;border-radius:12px;flex:none;display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;color:#fff}
.h0{background:linear-gradient(135deg,#6366F1,#8B5CF6)}.h1{background:linear-gradient(135deg,#0EA5E9,#6366F1)}.h2{background:linear-gradient(135deg,#10B981,#0EA5E9)}
.h3{background:linear-gradient(135deg,#F59E0B,#EF4444)}.h4{background:linear-gradient(135deg,#EC4899,#8B5CF6)}.h5{background:linear-gradient(135deg,#14B8A6,#22C55E)}
.h6{background:linear-gradient(135deg,#F97316,#EC4899)}.h7{background:linear-gradient(135deg,#64748B,#334155)}
.status{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:12px;font-size:14px;background:var(--chip);color:var(--chip-ink)}
.status svg{flex:none;margin-top:3px}.status.ok{background:var(--ok-bg);color:var(--ok)}.status.warn{background:var(--warn-bg);color:var(--warn)}
.status.err{background:var(--danger-bg);color:var(--danger)}.status .hint{color:var(--text);opacity:.8;font-size:13px;margin-top:2px}
.meta{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;color:var(--muted)}.meta span,.meta a{display:inline-flex;align-items:center;gap:6px}
.expire{font-size:13px;color:var(--warn);display:flex;gap:6px;align-items:center}
.steps{display:flex;flex-direction:column;gap:2px;margin-top:6px}.progress{font-size:13px;color:var(--muted);display:flex;gap:6px;align-items:flex-start}
.progress svg{flex:none;margin-top:2px}.progress.wait{color:var(--warn)}
.badge{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap;background:var(--chip);color:var(--chip-ink)}
.badge::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.badge.on{background:var(--ok-bg);color:var(--ok)}.badge.on::before{box-shadow:0 0 0 3px color-mix(in srgb,var(--ok) 25%,transparent)}
.readers{list-style:none;margin:0 0 8px;padding:0}.readers li{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:4px 0}
.tag{padding:2px 8px;border-radius:999px;background:var(--chip);color:var(--chip-ink);font-size:12px;font-weight:500}
.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}form{display:inline;margin:0}
.session .actions{margin-top:auto;padding-top:16px;border-top:1px solid var(--line)}.session .actions .primary{flex:1;justify-content:center}
.btn{min-height:40px;padding:0 16px;border:1px solid var(--field);border-radius:10px;background:var(--card);color:var(--text);font:inherit;font-weight:500;cursor:pointer;display:inline-flex;align-items:center;gap:8px;text-decoration:none;transition:background .15s,border-color .15s,transform .05s}
.btn:hover{background:var(--chip)}.btn:active{transform:translateY(1px)}
.btn.primary{background:linear-gradient(135deg,var(--accent),var(--accent2));border-color:transparent;color:var(--on-accent);font-weight:600;box-shadow:0 6px 16px -8px var(--accent)}
.btn.primary:hover{filter:brightness(1.07)}
.btn.outline{border-color:color-mix(in srgb,var(--accent) 45%,var(--field));color:var(--accent);font-weight:600}.btn.outline:hover{background:var(--accent-soft)}
.btn.ghost{border-color:transparent;background:transparent;color:var(--danger)}.btn.danger{border-color:var(--danger);color:var(--danger)}
.btn.icon{width:40px;padding:0;justify-content:center}
details.pop{position:relative}details.pop>summary{list-style:none}details.pop>summary::-webkit-details-marker{display:none}
details.pop[open]>summary{background:var(--chip)}
.panel{position:absolute;right:0;top:calc(100% + 8px);z-index:4;width:min(320px,calc(100vw - 32px));background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--pop);padding:14px;display:flex;flex-direction:column;gap:10px}
.panel label{font-weight:600;font-size:13px}.panel input{width:100%;min-height:40px;padding:0 12px;border:1px solid var(--field);border-radius:10px;background:var(--card);color:var(--text);font:inherit}
.panel form{display:flex;flex-direction:column;gap:10px}.panel .btn{justify-content:center}
.menu{padding:6px;gap:2px;width:min(260px,calc(100vw - 32px))}.menu form{display:block}
.menu button{width:100%;min-height:40px;border:0;background:none;border-radius:8px;padding:6px 10px;font:inherit;color:var(--text);cursor:pointer;display:flex;gap:10px;align-items:flex-start;text-align:left}
.menu button:hover{background:var(--chip)}.menu button svg{margin-top:3px;flex:none}.menu button small{display:block;color:var(--muted);font-size:12px}
.menu button.danger-item{color:var(--danger)}
.fields{display:flex;flex-direction:column;gap:6px}.fields label{font-weight:600;font-size:14px;margin-top:8px}
.fields input,.fields select,.fields textarea{width:100%;min-height:42px;padding:8px 12px;border:1px solid var(--field);border-radius:10px;background:var(--card);color:var(--text);font:inherit}
.exits{border:1px solid var(--field);border-radius:10px;padding:8px 12px 12px;margin:12px 0 0}.exits legend{font-weight:600;font-size:14px;padding:0 4px}
.fields .check{display:flex;gap:10px;align-items:flex-start;font-weight:400}.fields .check input{width:auto;min-height:0;margin-top:4px}
.btn:focus-visible,.chip:focus-visible,summary:focus-visible,.menu button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tools{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
.search{flex:1 1 280px;min-width:0;max-width:100%;display:flex;gap:8px;align-items:center;position:relative}.search svg{position:absolute;left:14px;color:var(--muted)}
.search input{flex:1;min-width:0;height:44px;padding:0 14px 0 42px;border:1px solid var(--field);border-radius:12px;background:var(--card);color:var(--text);font:inherit;box-shadow:var(--shadow)}
.chips{display:flex;gap:4px;max-width:100%;overflow-x:auto;scrollbar-width:none;padding:4px;border-radius:12px;background:var(--chip)}
.chip{min-height:36px;padding:0 14px;white-space:nowrap;flex:none;border-radius:9px;display:inline-flex;align-items:center;color:var(--chip-ink);text-decoration:none;font-size:14px;font-weight:500}
.chip:hover{color:var(--text)}.chip[aria-current]{background:var(--card);color:var(--text);box-shadow:var(--shadow)}
.list{background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:hidden;box-shadow:var(--shadow)}
.item{display:flex;flex-wrap:wrap;align-items:center;gap:16px;padding:16px 20px;border-top:1px solid var(--line);transition:background .15s}
.item:first-child{border-top:0}.item:hover{background:color-mix(in srgb,var(--chip) 50%,transparent)}
.item .text{flex:999 1 360px;min-width:0;display:flex;gap:14px}.item .body{min-width:0;display:flex;flex-direction:column;gap:2px}
.item .line{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.item .go{flex:1 0 auto;display:flex;justify-content:flex-end;text-align:right;max-width:100%}.item .go .small{max-width:260px}
.who{display:flex;align-items:center;gap:8px;margin-top:6px}.faces{display:inline-flex}.empty{padding:40px 20px;text-align:center}
.alert{border-radius:12px;padding:12px 14px;background:var(--warn-bg);color:var(--warn)}
.center{max-width:560px;margin:64px auto;padding:0 16px}.center .card{padding:28px;gap:16px}
.bar{height:6px;border-radius:999px;background:var(--chip);overflow:hidden}.bar span{display:block;width:40%;height:100%;background:linear-gradient(90deg,var(--accent),var(--accent2))}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (max-width:560px){h1{font-size:24px}.me .who-text{display:none}}""" + demarrage.CSS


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
        if self.command == "GET" and url.path.startswith("/suivre/"):
            return self.follow(url.path.split("/")[2], login)
        if self.command == "GET" and url.path == "/missions/nouvelle":
            return self.new_mission(login_id, login)
        if self.command == "GET" and url.path == "/missions/sorties":
            return self.exits_page(login_id, login, (parse_qs(url.query).get("mission") or [""])[0])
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
            if url.path == "/missions/sorties":
                return self.save_exits(login_id, login, form)
            parts = url.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "publier":
                return self.publish_session(parts[1], login, form.get("message", ""))
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "arreter":
                return self.stop_session(parts[1], login)
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "supprimer":
                return self.delete_session(parts[1], login, form.get("confirmer") == "1")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "relecteurs":
                return self.invite(parts[1], login, form.get("nom", ""), form.get("retirer") == "1")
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
        spent = self.hub.costs([s for s in sessions if s["mission"] in titles])
        totals: dict[str, float] = {}
        for s in sessions:
            if s["id"] in spent:
                totals[s["mission"]] = totals.get(s["mission"], 0.0) + spent[s["id"]]["spend"]
        cards = "".join(self.session_card(s, titles.get(s["mission"]), csrf, spent.get(s["id"])) for s in mine)
        cards = (f'<div class="cards">{cards}</div>' if cards
                 else '<p class="muted">Aucune session ouverte. Ouvrez une mission ci-dessous pour commencer.</p>')
        invited = set(self.hub.readers.sessions_for(login["user"]))
        follow = "".join(self.reader_card(s, titles.get(s["mission"])) for s in sessions
                         if s["id"] in invited and s["owner"] != login["user"] and s["mission"] in titles)
        follow = (f'<section aria-labelledby="relire"><div class="head"><h2 id="relire">À relire</h2>'
                  '<p class="muted small">Sessions où vous êtes invité à suivre le travail, en lecture seule.</p></div>'
                  f'<div class="cards">{follow}</div></section>' if follow else "")
        needle = search.lower()
        shown = [m for m in missions
                 if (not needle or needle in f'{m["path"]} {m["title"]} {m.get("description") or ""}'.lower())
                 and (chosen == "toutes" or (chosen == "miennes" and m["path"] in own)
                      or (chosen == "equipe" and m["path"] in others))]
        progress = self.hub.progress(shown, own, login["token"])
        rows = "".join(self.mission_row(m, own.get(m["path"]), sorted(others.get(m["path"], [])), csrf, progress.get(m["path"]),
                                        totals.get(m["path"]))
                       for m in shown)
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
               f'<span class="who-text"><span class="name">{html.escape(login["name"])}</span><br><span class="muted small">'
               f'{html.escape(login["user"])} · via GitLab</span></span>'
               f'<form method="post" action="/deconnexion"><input type="hidden" name="csrf" value="{csrf}">'
               '<button class="btn">Se déconnecter</button></form></div>')
        self.html("Missions", f"""<main class="wrap">{problems}
<div class="hello"><div><h1>Bonjour {html.escape(login["name"].split()[0] if login["name"].split() else login["user"])}</h1>
<p class="muted">{len(mine)} session{"s" if len(mine) > 1 else ""} ouverte{"s" if len(mine) > 1 else ""} · {len(missions)} mission{"s" if len(missions) > 1 else ""} accessible{"s" if len(missions) > 1 else ""}</p></div>{new}</div>
<section aria-labelledby="reprendre"><div class="head"><h2 id="reprendre">Reprendre</h2>
<p class="muted small">Une session inutilisée pendant {days} jours est supprimée : publiez votre travail avant.</p></div>
{cards}</section>{follow}
<section aria-labelledby="toutes"><div class="head"><h2 id="toutes">Toutes vos missions <span class="count">{len(shown)}</span></h2></div>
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
        groups_of = creation.choices(self.hub.config)
        chosen = values.get("nature") or groups_of[0][2][0][0]

        def option(value: str, label: str) -> str:
            return f'<option value="{html.escape(value)}"{" selected" if value == chosen else ""}>{html.escape(label)}</option>'
        if len(groups_of) == 1:  # une seule couche : ses natures seules, comme avant les couches
            natures = "".join(option(v, label) for v, label in groups_of[0][2])
        else:
            natures = "".join(f'<optgroup label="{html.escape(title)}">' + "".join(option(v, label) for v, label in items)
                              + "</optgroup>" for _, title, items in groups_of)
        alert = f'<p class="alert">{html.escape(problem)}</p>' if problem else ""
        self.html("Nouvelle mission", card("Nouvelle mission", f"""{alert}<form class="fields" method="post" action="/missions" id="nouvelle">
<input type="hidden" name="csrf" value="{csrf}">
<label for="titre">Nom</label><input id="titre" name="titre" required minlength="3" maxlength="80" value="{html.escape(values.get("titre", ""))}"
 placeholder="Ex. Portail sinistres">
<label for="groupe">Groupe GitLab</label><select id="groupe" name="groupe">{options}</select>
<label for="nature">{"Nature" if len(groups_of) == 1 else "Méthode et nature"}</label><select id="nature" name="nature">{natures}</select>
<label for="description">Description (facultative)</label><textarea id="description" name="description" maxlength="500" rows="3">{html.escape(values.get("description", ""))}</textarea>
{self.exit_fields(values.get("exits") or [])}</form><p class="muted small">Le projet est créé privé dans GitLab, avec le squelette de la mission ; vous en êtes Maintainer. Les autres membres s’ajoutent dans GitLab.</p>""",
            '<a class="btn" href="/">Annuler</a><button class="btn primary" form="nouvelle">Créer et ouvrir</button>'), code)

    def create_mission(self, login_id: str, login: dict, form: dict) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        values = {k: form.get(k, "") for k in ("titre", "groupe", "nature", "description")}
        values["exits"] = picked(self.hub.config, form)
        try:
            path = creation.create(self.hub.config, login["user"], values["groupe"], values["titre"], values["nature"],
                                   values["description"], values["exits"])
        except (OSError, ValueError, KeyError) as error:  # imprévu : page d'erreur plutôt que connexion coupée
            audit("creation_echec", user=login["user"], groupe=values["groupe"][:100], erreur=repr(error)[:200])
            return self.new_mission(login_id, login, values, f"Mission non créée : erreur inattendue ({type(error).__name__}). "
                                    "Réessayez ; si elle revient, transmettez-la à l’administrateur des missions.", 500)
        except creation.CreationError as error:
            audit("creation_refusee", user=login["user"], groupe=values["groupe"][:100], erreur=str(error)[:200])
            return self.new_mission(login_id, login, values, f"Mission non créée : {error}", 400)
        audit("mission_creee", user=login["user"], mission=path, nature=values["nature"], sorties=values["exits"])
        self.open_session(path, login, kickoff={"title": values["titre"].strip(), "nature": values["nature"].rpartition("/")[2],
                                                "description": values["description"].strip()[:500],
                                                "project": path, "user": login["user"]})

    def session_card(self, s: dict, title: str | None, csrf: str, cost: dict | None = None) -> str:
        sid, mission = s["id"], html.escape(s["mission"])
        state = self.hub.saves.get(sid)
        kind, text = save_state(state, sid in self.hub.copying)
        branch = self.hub.hub["backend"].get("branch_prefix", "session/") + s["owner"]
        todo = remedy(state, branch) if kind in ("err", "warn") or (kind == "muted" and sid not in self.hub.copying) else ""
        todo = f'<div class="hint">{html.escape(todo)}</div>' if todo else ""
        badge = ""
        if "awake" in s:
            badge = '<span class="badge on">Active</span>' if s["awake"] else '<span class="badge">En veille</span>'
        token = f'<input type="hidden" name="csrf" value="{csrf}">'
        stop = ""
        if s.get("awake") and hasattr(self.hub.backend, "sleep"):  # ACA : mise à zéro par la plateforme
            stop = (f'<form method="post" action="/sessions/{sid}/arreter">{token}<button>{icon("pause")}'
                    '<span>Arrêter<small>Publie puis arrête ; l’espace est gardé</small></span></button></form>')
        link = self.hub.merge_request_url(s["mission"], state)
        review = (f'<a href="{html.escape(link)}" target="_blank" rel="noopener noreferrer">{icon("merge", 14)}'
                  f'Demande de fusion !{int(state["merge_request"])}</a>' if link else "")
        used = s.get("last_used") or s["created"]
        days = self.hub.hub.get("retention_days", 21)
        left = used + days * 86400 - time.time()
        expiry = (f'<div class="expire">{icon("clock", 14)}Supprimée {when(used + days * 86400)} si elle reste inutilisée</div>'
                  if left < 7 * 86400 else "")
        return f"""<article class="card session"><div class="row"><div class="ident">{tile(s["mission"])}<div>
<div class="title">{html.escape(title or s["mission"])}</div><div class="muted small">{mission}</div></div></div>{badge}</div>
<div class="status {kind}">{icon(kind)}<div><div>{html.escape(text)}</div>{todo}</div></div>
{budget_line(cost)}{progress_lines(avancement.clean((state or {}).get("progress")))}<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span><span>{icon("branch", 14)}{html.escape(branch)}</span>{review}</div>{expiry}
<div class="actions"><a class="btn primary" href="/entrer/{sid}">Entrer{icon("arrow")}</a>
<details class="pop"><summary class="btn">{icon("upload")}Publier{icon("chevron", 14)}</summary>
<div class="panel"><form method="post" action="/sessions/{sid}/publier">{token}
<label for="m-{sid}">Message du commit <span class="muted">(facultatif)</span></label>
<input id="m-{sid}" name="message" maxlength="200" placeholder="Ex. Revue du lot 2 terminée">
<span class="muted small">Utilisé s’il y a des changements à publier sur {html.escape(branch)}{" ; une demande de fusion GitLab est ouverte ou mise à jour" if self.hub.hub.get("merge_requests", True) else ""}.</span>
<button class="btn primary">Publier sur GitLab</button></form></div></details>
{readers_pop(self.hub.readers.of(sid), sid, token)}
<details class="pop"><summary class="btn icon" aria-label="Autres actions" title="Autres actions">{icon("more")}</summary>
<div class="panel menu">{stop}<form method="post" action="/sessions/{sid}/supprimer">{token}<button class="danger-item">{icon("trash")}
<span>Supprimer<small>Supprime la session et son espace</small></span></button></form></div></details></div>
</article>"""

    def reader_card(self, s: dict, title: str | None) -> str:
        """Session d'un autre où l'utilisateur est relecteur invité."""
        return f"""<article class="card session"><div class="row"><div class="ident">{tile(s["mission"])}<div>
<div class="title">{html.escape(title or s["mission"])}</div><div class="muted small">{html.escape(s["mission"])} · session de {html.escape(s["owner"])}</div></div></div>
<span class="tag">Lecture seule</span></div>
<div class="actions"><a class="btn primary" href="/suivre/{s["id"]}">{icon("eye")}Suivre{icon("arrow")}</a></div></article>"""

    def mission_row(self, m: dict, session: dict | None, others: list[str], csrf: str, progress: list[dict] | None = None,
                    cost: float | None = None) -> str:
        path = html.escape(m["path"])
        read_only = m.get("write") is False and not session
        if session:
            action = f'<a class="btn primary" href="/entrer/{session["id"]}">Reprendre{icon("arrow")}</a>'
        elif read_only:
            action = '<span class="muted small">Rôle Developer requis dans GitLab pour ouvrir une session</span>'
        else:
            action = (f'<form method="post" action="/sessions"><input type="hidden" name="csrf" value="{csrf}">'
                      f'<input type="hidden" name="mission" value="{path}"><button class="btn outline">Ouvrir</button></form>')
        who = ""
        if others:
            faces = "".join(f'<span class="avatar small" title="{html.escape(o)}">{html.escape(initials(o))}</span>' for o in others[:4])
            label = ("Session ouverte par " if len(others) == 1 else "Sessions ouvertes par ") + ", ".join(others)
            who = f'<div class="who muted small"><span class="faces">{faces}</span><span>{html.escape(label)}</span></div>'
        return f"""<div class="item"><div class="text">{tile(m["path"])}<div class="body"><div class="line"><span class="title">{html.escape(m["title"])}</span>
<span class="muted small">{path}</span>{'<span class="tag">Lecture seule</span>' if read_only else ""}</div>
{f'<div class="muted">{html.escape(m["description"])}</div>' if m.get("description") else ""}{progress_lines(progress)}{who}{self.exits_line(m)}{cost_line(cost)}</div></div>
<div class="go">{action}</div></div>"""

    # -- sorties par domaine (egress) --------------------------------------------------------------
    def exit_fields(self, chosen: list[str]) -> str:
        """Cases des entrées du catalogue de sorties (formulaire de création, page des sorties)."""
        catalog = (self.hub.config.get("egress") or {}).get("catalog", {})
        if not catalog:
            return ""
        boxes = "".join(
            f'<label class="check"><input type="checkbox" name="sortie-{html.escape(key)}" value="1"'
            f'{" checked" if key in chosen else ""}><span><b>{html.escape(e["label"])}</b>'
            f'{" · porte seule" if e.get("scope") == "porte" else ""}<br><span class="muted small">'
            f'{html.escape(", ".join(e["domains"]))}{(" · " + html.escape(e["description"])) if e.get("description") else ""}'
            f'</span></span></label>' for key, e in catalog.items())
        return (f'<fieldset class="exits"><legend>Sorties autorisées</legend><p class="muted small">Domaines que les sessions '
                f'de la mission peuvent joindre, en plus de GitLab et des modèles. Aucune par défaut.</p>{boxes}</fieldset>')

    def exits_line(self, m: dict) -> str:
        if not egress.enabled(self.hub.config):
            return ""
        catalog = self.hub.config["egress"].get("catalog", {})
        names = ", ".join(catalog[k]["label"] for k in m.get("egress") or [] if k in catalog) or "aucune"
        edit = (f' · <a href="/missions/sorties?{html.escape(urlencode({"mission": m["path"]}))}">Modifier</a>'
                if catalog and creation.enabled(self.hub.config) else "")
        return f'<div class="muted small">Sorties : {html.escape(names)}{edit}</div>'

    def exits_page(self, login_id: str, login: dict, mission: str, problem: str = "", code: int = 200,
                   chosen: list[str] | None = None) -> None:
        if not (egress.enabled(self.hub.config) and creation.enabled(self.hub.config)):
            return self.send(404, "inconnu\n".encode())
        mission = mission.strip().strip("/")
        try:
            known = bool(mission) and self.hub.known(mission)
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.fail("Mission inconnue", "Cette mission n'existe pas ou ne vous est pas ouverte dans GitLab.", 404)
        try:
            if access.level(self.hub.config, mission, login["user"]) < creation.MAINTAINER:
                return self.fail("Sorties", "Choisir les sorties d’une mission demande le rôle Maintainer sur son projet GitLab.", 403)
        except (PermissionError, OSError, ValueError) as error:
            return self.fail("Sorties", f"Droits illisibles : {error}", 403)
        if chosen is None:
            discovery.refresh(self.hub.config, mission)
            chosen = egress.choices(self.hub.config, self.hub.config["missions"].get(mission, {}))
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        alert = f'<p class="alert">{html.escape(problem)}</p>' if problem else ""
        self.html("Sorties", card(f"Sorties de {mission}", f"""{alert}<form class="fields" method="post" action="/missions/sorties" id="sorties">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="mission" value="{html.escape(mission)}">
{self.exit_fields(chosen)}</form><p class="muted small">Chaque domaine ouvert peut faire sortir des extraits de la mission :
n’ouvrez que ce dont elle a besoin. Le changement vaut à la prochaine entrée dans chaque session, qui redémarre.</p>""",
            '<a class="btn" href="/">Annuler</a><button class="btn primary" form="sorties">Enregistrer</button>'), code)

    def save_exits(self, login_id: str, login: dict, form: dict) -> None:
        if not (egress.enabled(self.hub.config) and creation.enabled(self.hub.config)):
            return self.send(404, "inconnu\n".encode())
        mission, exits = form.get("mission", "").strip().strip("/"), picked(self.hub.config, form)
        try:
            known = bool(mission) and self.hub.known(mission)
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.fail("Mission inconnue", "Cette mission n'existe pas ou ne vous est pas ouverte dans GitLab.", 404)
        try:
            saved = creation.set_exits(self.hub.config, mission, login["user"], exits)
        except (creation.CreationError, OSError, ValueError) as error:
            audit("sorties_refusees", user=login["user"], mission=mission, erreur=str(error)[:200])
            return self.exits_page(login_id, login, mission, f"Sorties non enregistrées : {error}", 400, exits)
        audit("sorties_choisies", user=login["user"], mission=mission, sorties=saved,
              domaines=egress.domains(self.hub.config, saved))
        self.redirect("/")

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
        layer = self.hub.layers.get(info.get("layer") or couches.default(self.hub.config))
        if layer is None:
            return self.fail("Méthode inconnue", f"La couche « {info.get('layer')} » de cette mission n'est pas installée sur le hub.", 503)
        sid = secrets.token_hex(16)
        try:
            exits = self.hub.egress_plan(mission, sid)
        except (OSError, PermissionError, ValueError) as error:
            audit("session_echec", user=login["user"], mission=mission, erreur=f"sorties : {error}"[:200])
            return self.fail("Session non créée", f"Relais de sortie injoignable : {error}", 503)
        try:
            self.hub.budget_open(sid, mission, login["user"])
        except (OSError, PermissionError, ValueError) as error:
            audit("session_echec", user=login["user"], mission=mission, erreur=f"budget LLM : {error}"[:200])
            return self.fail("Session non créée", f"Budget LLM non créé dans LiteLLM : {error}", 503)
        try:
            record = self.hub.backend.open(mission, login["user"], sid, info.get("repo", ""),
                                           info.get("base", "main"), layer, exits=exits)
        except BACKEND_ERRORS as error:
            self.hub.budget_close(sid)
            audit("session_echec", user=login["user"], mission=mission, erreur=str(error)[:200])
            return self.fail("Session non créée", str(error), 503)
        if record["id"] != sid:  # session existante : sa clé est la sienne, celle préparée pour sid ne sert pas
            self.hub.budget_close(sid)
        audit("session_ouverte", user=login["user"], mission=mission, session=record["id"], couche=layer["id"],
              **({"sorties": exits["domains"]} if exits else {}))
        if record["id"] != sid:  # session existante : ses sorties suivent le choix actuel de la mission
            self.hub.apply_egress(record, login["user"])
        if kickoff:  # première copie : l'agent d'orientation démarre la mission avec le formulaire
            with self.hub.lock:
                self.hub.kickoffs[record["id"]] = kickoff
        self.redirect(self.hub.session_url(record["id"]) + "/_hub/entrer?ticket=" + self.hub.ticket(record["id"], login["user"]))

    def enter(self, sid: str, login: dict) -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not record or record["owner"] != login["user"]:
            audit("entree_refusee", user=login["user"], session=sid)
            return self.fail("Session introuvable", "Cette session n'existe plus ou n'est pas la vôtre.", 403)
        try:  # mission découverte dans GitLab : absente de la configuration après un redémarrage du hub
            known = self.hub.known(record["mission"])
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.fail("Mission inconnue", "Cette mission n'existe plus ou ne vous est pas ouverte dans GitLab.", 404)
        refused = access.check(self.hub.config, record["mission"], login["user"], write=True, action="start")
        if refused:
            audit("entree_refusee", user=login["user"], session=sid, mission=record["mission"])
            return self.fail("Accès refusé", refused, 403)
        problem = self.hub.apply_egress(record, login["user"])
        if problem:
            return self.fail("Session non ouverte", problem, 503)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login["user"]))

    def follow(self, sid: str, login: dict) -> None:
        """Relecteur invité : entrée en lecture seule (conversation et fichiers), jamais l'interface d'OpenCode."""
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not self.hub.reader_ok(record, login["user"]):
            audit("relecture_refusee", user=login["user"], session=sid)
            return self.fail("Lecture impossible", "Vous n'êtes pas (ou plus) invité à relire cette session, ou GitLab "
                             "ne vous ouvre plus la mission.", 403)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login["user"], relecteurs.READER))

    def invite(self, sid: str, login: dict, name: str, remove: bool) -> None:
        """Le propriétaire invite (ou retire) un relecteur : utilisateur GitLab qui peut voir la mission."""
        record = self.own(sid, login)
        name = name.strip().lstrip("@").lower()
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if not relecteurs.USER.match(name) or name == login["user"]:
            return self.fail("Relecteur refusé", "Donnez le nom d'utilisateur GitLab d'une autre personne.", 400)
        if remove:
            self.hub.readers.remove(sid, name)
            audit("relecteur_retire", user=login["user"], session=sid, relecteur=name)
            return self.redirect("/")
        refused = access.check(self.hub.config, record["mission"], name, write=False)
        if refused:
            return self.fail("Relecteur refusé", f"{name} ne peut pas voir cette mission dans GitLab : {refused}", 403)
        try:
            self.hub.readers.add(sid, name)
        except ValueError as error:
            return self.fail("Relecteur refusé", str(error), 400)
        audit("relecteur_invite", user=login["user"], session=sid, relecteur=name, mission=record["mission"])
        self.redirect("/")

    def own(self, sid: str, login: dict) -> dict | None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        return record if record and record["owner"] == login["user"] else None

    def publish_session(self, sid: str, login: dict, message: str = "") -> None:
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        state = self.hub.synchro(record, message=message, merge_request=True)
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
        self.hub.readers.drop(sid)
        self.hub.budget_close(sid)
        with self.hub.lock:
            self.hub.saves.pop(sid, None)
        audit("session_supprimee", user=login["user"], session=sid, mission=record["mission"], confirmee=confirmed)
        self.redirect("/")

    # -- hôte d'une session -------------------------------------------------------------------
    def session(self, sid: str) -> None:
        url = urlparse(self.path)
        record = self.hub.backend.get(sid)
        if url.path == "/_hub/entrer":
            user, role = self.hub.take_ticket(parse_qs(url.query).get("ticket", [""])[0], sid)
            reader = role == relecteurs.READER
            if not user or not record or (not self.hub.reader_ok(record, user) if reader else record["owner"] != user):
                audit("ticket_refuse", session=sid)
                return self.send(403, "ticket invalide ou expiré\n".encode())
            minutes = self.hub.hub.get("session_cookie_minutes", 60)
            value = self.hub.signer.sign("session", {"s": sid, "u": user, **({"r": role} if reader else {})}, 60 * minutes)
            audit("entree_relecteur" if reader else "entree", user=user, session=sid, mission=record["mission"])
            if reader:  # lecture de la conversation, jamais l'interface d'OpenCode
                return self.redirect("/_myskills/lecture", [("Set-Cookie", self.hub.cookie("msk_s", value, 60 * minutes))])
            threading.Thread(target=self.hub.prepare, args=(record,), daemon=True).start()  # copie ou publication
            return self.redirect("/", [("Set-Cookie", self.hub.cookie("msk_s", value, 60 * minutes))])
        data = self.hub.signer.read("session", self.hub.read_cookie(self.headers.get("Cookie"), "msk_s"))
        if sid in self.hub.revoked:
            return self.send(403, "session fermée : droit d'écriture retiré dans GitLab\n".encode())
        if url.path.startswith("/_gate/"):  # appels de la porte : réservés au hub, jamais relayés pour le navigateur
            return self.send(404, "inconnu\n".encode())
        if data and data.get("r") == relecteurs.READER and data.get("s") == sid:
            return self.read_only(record, data.get("u", ""), url.path)
        if not data or data.get("s") != sid or not record or record["owner"] != data.get("u"):
            if self.command == "GET" and "text/html" in (self.headers.get("Accept") or "") and record:
                return self.redirect(f"{self.hub.url}/entrer/{sid}")
            return self.send(401, "session : connexion requise\n".encode())
        if url.path == "/_hub/quitter":
            return self.leave(record)
        self.relay(record)

    def read_only(self, record: dict | None, user: str, path: str) -> None:
        """Relecteur : invitation et droit de lecture revus à chaque requête, lectures de la liste fermée seulement."""
        if path == "/_hub/quitter":
            return self.send(200, json.dumps({"next": self.hub.url + "/"}).encode(), "application/json",
                             [("Set-Cookie", self.hub.cookie("msk_s", "", 0))])
        if not self.hub.reader_ok(record, user):
            return self.send(403, "lecture fermée : invitation retirée ou droit de lecture perdu dans GitLab\n".encode())
        if path in ("/", ""):
            return self.redirect("/_myskills/lecture")
        if not relecteurs.allowed(self.command, path):
            audit("relecteur_refuse", user=user, session=record["id"], methode=self.command, chemin=path[:80])
            return self.send(403, "lecture seule : action réservée au propriétaire de la session\n".encode())
        self.relay(record, reader=True)

    def leave(self, record: dict) -> None:
        """Déconnecter (bouton ajouté par la porte) : requête du script de la page, même origine, en-tête propre.

        Publie, puis met la session en veille (kubernetes ; sur Container Apps, la plateforme la met à zéro
        sans requête). L'espace reste sur ses volumes ; la session redémarre à la prochaine entrée."""
        origin = self.headers.get("Origin")
        if (self.command != "POST" or self.headers.get("X-Myskills-Quitter") != "1"
                or (origin and urlparse(origin).netloc != self.headers.get("Host", ""))):
            return self.send(403, "déconnexion refusée : bouton de la session attendu\n".encode())
        try:
            if hasattr(self.hub.backend, "sleep"):
                state = self.hub.pause(record, record["owner"])
            else:
                state = self.hub.synchro(record)
                audit("session_quittee", user=record["owner"], session=record["id"],
                      publiee=bool(state and state.get("published")))
        except BACKEND_ERRORS as error:
            audit("arret_echec", user=record["owner"], session=record["id"], erreur=str(error)[:200])
            return self.send(503, json.dumps({"error": f"session non arrêtée : {error}"[:300]}).encode(), "application/json")
        answer = {"next": self.hub.url + "/", "published": bool(state and state.get("published")),
                  "error": (state or {}).get("error") or (None if state else "publication impossible (connexion GitLab expirée ?)")}
        self.send(200, json.dumps(answer, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                  [("Set-Cookie", self.hub.cookie("msk_s", "", 0))])

    def relay(self, record: dict, reader: bool = False) -> None:
        self.record = record  # page d'attente (unreachable) : étapes et durée du démarrage de cette session
        if not reader:  # dernière requête du propriétaire : mise en veille après inactivité (un relecteur ne la retarde pas)
            self.hub.seen[record["id"]] = time.time()
        if not reader and time.time() - self.hub.used.get(record["id"], 0) > 3600:  # dernier usage, pour la durée de conservation
            self.hub.used[record["id"]] = time.time()
            threading.Thread(target=self.hub.touch, args=(record,), daemon=True).start()
        known = self.hub.saves.get(record["id"], {})
        if time.time() - known.get("checked", 0) > 60:  # session éveillée : état de sauvegarde rafraîchi
            with self.hub.lock:
                self.hub.saves.setdefault(record["id"], {})["checked"] = int(time.time())
            threading.Thread(target=self.hub.refresh, args=(record,), daemon=True).start()
        target = self.hub.backend.upstream(record)
        headers = {"X-Forwarded-Proto": urlparse(self.hub.url).scheme, "X-Forwarded-Host": self.headers.get("Host", ""),
                   # rôle posé par le hub seul (celui du navigateur est retiré par relay.forward), vérifié par la porte
                   relecteurs.ROLE_HEADER: relecteurs.READER if reader else relecteurs.OWNER}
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
            sid, now = getattr(self, "record", {}).get("id", ""), time.time()
            first, last = self.hub.waking.get(sid, (now, now))
            if now - last > 60:  # attente précédente finie : nouveau démarrage
                first = now
            self.hub.waking[sid] = (first, now)
            body = page("Session", card(
                "Votre session démarre",
                f'<p class="muted">{html.escape(demarrage.elapsed(now - first))}. {html.escape(demarrage.USUAL)} '
                "Cette page se recharge toute seule et ouvre la mission dès qu'elle est prête.</p>"
                + demarrage.steps("conteneur"),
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
    if config.get("discovery") and not config["discovery"].get("group", "").strip("/") and not local:
        errors.append("discovery/group : groupe GitLab des missions attendu hors de la machine ; sans lui, tout compte "
                      "GitLab qui pose le topic sur un projet à lui crée une mission et consomme sessions et budget LLM")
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
    for name, spec in (config.get("layers") or {}).items():
        if backend["kind"] == "aca" and backend.get("gate_image") and spec.get("image") and not spec.get("gate_image"):
            errors.append(f"layers/{name}/gate_image : image de la porte de la couche attendue avec son image "
                          "(sinon la porte n'a ni ses manifestes ni son projet type)")
        try:
            couches.load(name)
        except couches.LayerError as error:
            errors.append(f"layers/{name} : {error}")
    for name, mission in config["missions"].items():
        if mission.get("layer") and mission["layer"] not in (config.get("layers") or {couches.DEFAULT: {}}):
            errors.append(f"missions/{name}/layer : couche « {mission['layer']} » absente de layers")
    if config.get("default_layer") and config["default_layer"] not in (config.get("layers") or {couches.DEFAULT: {}}):
        errors.append(f"default_layer : couche « {config['default_layer']} » absente de layers")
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
    errors += egress.problems(config)[0]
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
    if args.command == "serve" and egress.enabled(config) and (len(egress.secret_of(config)) < 32
                                                               or egress.secret_of(config) == secret.encode()):
        errors.append(f"variable {config['egress'].get('secret_env', egress.SECRET_ENV)} : clé des jetons de sortie de "
                      "32 caractères au moins attendue, distincte de la clé du hub (le relais ne doit pas la connaître)")
    if errors:
        print(json.dumps(report(args.command, errors=errors), ensure_ascii=False))
        return 1
    if args.command == "check":
        print(json.dumps(report("check", url=config["hub"]["url"], warnings=egress.problems(config)[1]), ensure_ascii=False))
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
