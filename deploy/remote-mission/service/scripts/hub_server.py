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

Sessions : un backend de lib/backends.py, static (une interface déjà lancée) ou kubernetes (un
Deployment par session, AKS privé ou autre cluster), derrière la même interface. Chaque requête relayée est signée avec la clé de la session, que sa
porte vérifie (session_entry.py). Droits d'écriture revérifiés toutes les hub.sweep_minutes ;
session inutilisée depuis hub.retention_days (21) supprimée avec son espace.

Aucun secret dans la configuration : clé de signature (hub.secret_env), secret OAuth
(hub.gitlab.client_secret_env), clé de la porte ou mot de passe de l'interface (backend.key_env,
backend.password_env) lus dans l'environnement. Une session ne publie que sur appel du hub, l'utilisateur
présent, avec son jeton GitLab (OAuth read_api write_repository) passé dans l'appel signé, jamais gardé.
Ce fichier garde les routes (Handler) et le cycle de vie des sessions (Hub) ; la connexion GitLab et les
valeurs signées sont dans lib/oauth.py, le gabarit et les fragments HTML dans lib/hub_pages.py, les
backends dans lib/backends.py. Bibliothèque standard seulement.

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
import backends  # noqa: E402
import couches  # noqa: E402
import oauth  # noqa: E402
import creation  # noqa: E402
import relay  # noqa: E402
import relecteurs  # noqa: E402
import discovery  # noqa: E402
import egress  # noqa: E402
from hub_pages import (ago, budget_line, card, cost_line, icon, initials, page, progress_lines,  # noqa: E402
                       readers_pop, remedy, save_state, tile, when)
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

BACKEND_ERRORS = (backends.BackendError,)
SID = re.compile(r"^[a-f0-9]{32}$")
MAX_FORM = 10_000
TICKET_SECONDS = 60
FILTERS = {"toutes": "Toutes", "miennes": "Avec ma session", "equipe": "Où d’autres travaillent"}


def audit(event: str, **fields) -> None:
    """Journal du hub : qui, quoi, quelle session ; jamais le contenu."""
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


# Service worker d'OpenCode 2.x (Workbox, /sw.js) : il sert sa page en cache à toute navigation de l'adresse de la
# session, sauf /api et /_assets. L'entrée par ticket (/_hub/entrer), la page d'attente du réveil, la connexion
# après expiration du cookie et les pages /_myskills/ n'atteindraient plus le hub. Le hub ne relaie donc jamais
# /sw.js : il sert ce script, qui vide les caches et se désinscrit (et remplace, à sa mise à jour, celui déjà
# installé). Pas de rechargement des onglets : l'interface le réinscrit à chaque chargement, une boucle naîtrait.
SW_KILL = b"""self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil((async () => {
  for (const key of await caches.keys()) await caches.delete(key);
  await self.registration.unregister();
})()));
"""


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
        self.signer = oauth.Signer(key.encode())
        self.backend = backends.make(config, base, self.signer.token, audit)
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
        self.oauth = oauth.GitLabLogin(self.hub, self.url, self.api, audit)  # connexions et jetons OAuth des utilisateurs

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

    # -- connexion GitLab (lib/oauth.py) ----------------------------------------------------------
    def login_of(self, user: str) -> dict | None:
        """Connexion valide la plus récente de l'utilisateur (son jeton GitLab sert à publier)."""
        return self.oauth.of_user(user)

    def gitlab_get(self, path: str, token: str):
        return self.oauth.gitlab_get(path, token)

    def who(self, cookie_header: str | None) -> tuple[str | None, dict | None]:
        data = self.signer.read("hub", self.read_cookie(cookie_header, "msk"))
        if not data:
            return None, None
        login = self.oauth.get(data["l"])
        return (data["l"], login) if login else (None, None)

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
        idle = 60 * float(self.hub["backend"].get("idle_minutes", 60))
        for record in self.backend.all() if self.backend.can_sleep else []:  # plateforme sans mise à zéro seule
            if record.get("awake") and time.time() - self.seen.get(record["id"], self.started) > idle:
                self.backend.sleep(record["id"])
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
        if not self.backend.can_set_egress or not egress.enabled(self.config):
            return ""
        try:
            exits = self.egress_plan(record["mission"], record["id"])
            if exits and record.get("egress") != exits["fp"]:
                self.backend.set_egress(record["id"], exits)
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
            return self.redirect(self.hub.oauth.start())
        if self.command == "GET" and url.path == "/oauth/callback":
            query = parse_qs(url.query)
            login, error = self.hub.oauth.finish(query.get("code", [""])[0], query.get("state", [""])[0])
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
                self.hub.oauth.forget(login_id)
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
        if s.get("awake") and self.hub.backend.can_sleep:  # sinon mise à zéro par la plateforme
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
        if not record or not self.hub.backend.can_sleep:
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
        if url.path == "/sw.js":  # avant le cookie : la mise à jour d'un service worker déjà installé doit l'atteindre
            return self.send(200, SW_KILL, "text/javascript; charset=utf-8",
                             [("Content-Security-Policy", "default-src 'none'"), ("Service-Worker-Allowed", "/")])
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

        Publie, puis met la session en veille (backend qui sait l'endormir : kubernetes). L'espace reste sur ses volumes ; la session redémarre à la prochaine entrée."""
        origin = self.headers.get("Origin")
        if (self.command != "POST" or self.headers.get("X-Myskills-Quitter") != "1"
                or (origin and urlparse(origin).netloc != self.headers.get("Host", ""))):
            return self.send(403, "déconnexion refusée : bouton de la session attendu\n".encode())
        try:
            if self.hub.backend.can_sleep:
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
    errors += backends.backend_class(hub["backend"]["kind"]).problems(config, local)
    for name in config.get("layers") or {}:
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
