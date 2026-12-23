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
    POST /missions              (ephemere=1 : aucun projet GitLab, session éphémère, creation.ephemeral)
                                crée le projet GitLab, le squelette, l'utilisateur Maintainer, puis ouvre la session
    POST /sessions              mission=groupe/projet : reprend la session (entrée directe) ou la crée (suivi sur
                                /operations/ID, puis entrée)
    GET  /entrer/ID             ticket à usage unique vers la session (droits GitLab revérifiés)
    GET  /suivre/ID             relecteur invité : entrée en lecture seule (conversation, fichiers)
    POST /sessions/ID/publier   publie le travail de la session sur sa branche GitLab
    POST /sessions/ID/arreter   arrête la session (publiée d'abord) ; l'espace reste, elle redémarre à l'entrée
    POST /sessions/ID/supprimer supprime la session et son espace (confirmation si travail non publié)
    POST /sessions/ID/relecteurs invite (nom) ou retire (retirer=1) un relecteur en lecture seule
    GET  /administration         occupation, sessions et coûts (hub.admins) ; POST /administration/pause : mise en pause
    GET  /sessions/ID/passation   passer la main à un collègue ; POST /passations : reprendre ou refuser
    GET  /sessions/ID/commentaires remarques des relecteurs ; POST : ajouter (relecteur), transmettre ou écarter (propriétaire)
    GET  /sessions/ID/suite     suite d'une mission (évolution, restitution) ; POST : nouvelle conversation avec l'agent
    GET  /sessions/ID/gitlab    mission éphémère à enregistrer dans GitLab (nom, groupe) ; POST : projet créé, travail
                                envoyé, session rattachée au projet (suivi sur /operations/ID)
    POST /sessions/ID/garder    abandonne une suppression à confirmer
    GET  /sessions/ID/carte     carte de la session (htmx) : relue pendant une action, résultat notifié à la fin
    GET  /operations/ID[/etat]  suivi d'une action (ouverture, Déconnecter) : étapes, puis session ou accueil
    GET  /operations/ID/json    ouverture suivie par la page de création quand des documents sont joints
    GET  /sessions/ID/documents session prête à recevoir ces documents ; PUT ?nom= : document relayé vers sa porte
    GET  /accueil/activite      sessions dont l'agent travaille (notifications du navigateur)
    GET  /accueil/details       avancement et coûts arrivés après la page (htmx, hx-swap-oob)
    GET  /_static/EMPREINTE/NOM htmx, Driver.js, hub.js (adresse versionnée, gardée un an)
    GET  /sante                 état du hub (sans connexion)
    hôte d'une session (s-ID.<sessions_domain>)
    GET  /_hub/entrer?ticket=T  échange le ticket contre le cookie de la session
    GET  /_hub/activite         travail en cours de l'agent (notifications), sans compter comme un usage
    POST /_hub/quitter          bouton Déconnecter de la session : oublie le cookie de la session et renvoie la
                                page de suivi (au hub) de la publication, puis de l'arrêt si le backend sait la
                                mettre en veille
    *    /...                   relayé vers la session si le cookie est valide

Sessions : un backend de lib/backends.py, static (une interface déjà lancée) ou kubernetes (un
Deployment par session, AKS privé ou autre cluster), derrière la même interface. Chaque requête relayée est signée avec la clé de la session, que sa
porte vérifie (session_entry.py). Droits d'écriture revérifiés toutes les hub.sweep_minutes ;
session inutilisée depuis hub.retention_days (21) supprimée avec son espace.

Aucun secret dans la configuration : clé de signature (hub.secret_env), secret OAuth
(hub.gitlab.client_secret_env), clé de la porte ou mot de passe de l'interface (backend.key_env,
backend.password_env) lus dans l'environnement. Une session ne publie que sur appel du hub, l'utilisateur
présent, avec son jeton GitLab (OAuth read_api write_repository) passé dans l'appel signé, jamais gardé.
Les actions lourdes (ouvrir, publier, arrêter, supprimer, Déconnecter) tournent en tâche de fond
(lib/operations.py) : la page répond tout de suite et suit leurs étapes avec htmx (CSP script-src 'self').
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
from concurrent.futures import TimeoutError as FutureTimeout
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
import administration  # noqa: E402
import bail  # noqa: E402
import commentaires  # noqa: E402
import couches  # noqa: E402
import oauth  # noqa: E402
import creation  # noqa: E402
import relay  # noqa: E402
import recherche_web  # noqa: E402
import memoire  # noqa: E402
import mesures  # noqa: E402
import passations  # noqa: E402
import relecteurs  # noqa: E402
import discovery  # noqa: E402
import egress  # noqa: E402
import fichiers  # noqa: E402
import operations  # noqa: E402
from hub_pages import (ago, asset, budget_line, card, cost_line, ephemeral_state, glossary, icon, initials, operation_steps,  # noqa: E402
                       page, plain, progress_lines, readers_pop, remedy, save_state, skeleton, tile, tip, when)
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

BACKEND_ERRORS = (backends.BackendError,)
SID = re.compile(r"^[a-f0-9]{32}$")
MAX_FORM = 10_000
TICKET_SECONDS = 60
MISSIONS_FRESH, MISSIONS_STALE = 20, 600  # cache des missions de l'accueil (secondes)
ENTRY_PAGES = {"fichiers": "/_myskills/fichiers"}  # /entrer/ID?page= : page de la session ouverte à l'entrée
DRAIN_SECONDS = 45  # arrêt du hub : délai laissé aux actions en cours (terminationGracePeriodSeconds du chart : 60)
PUBLICATION, VEILLE, SUPPRESSION = "Publication sur GitLab", "Mise en veille de la session", "Suppression de l’espace"
PROJET, ENVOI, RATTACHEMENT = "Création du projet GitLab", "Envoi du travail dans GitLab", "Redémarrage de la session"
REVEIL, CONVERSATION, COMMENTAIRE = "Démarrage de la session", "Ouverture de la conversation", "Envoi des commentaires"
SORTIES, BUDGET, CREATION = "Sorties de la session", "Budget LLM de la session", "Création de l’espace de travail"
DOCUMENTS_MAX = 20  # documents joints à la création d'une mission
ACTIVITY_SECONDS, WATCHED_SECONDS = 4, 150  # activité des sessions relue ; onglet de session tenu pour ouvert
HOME_WAIT = 1.0  # attente de l'avancement et des coûts avant d'afficher l'accueil (le reste arrive ensuite)
MODES = ("simple", "expert")  # mode simple par défaut : l'essentiel, des mots de tous les jours
FILTERS = {"toutes": "Toutes", "miennes": "Avec ma session", "equipe": "Où d’autres travaillent"}


def audit(event: str, **fields) -> None:
    """Journal du hub : qui, quoi, quelle session ; jamais le contenu."""
    mesures.count(event)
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
        self.active: dict[str, tuple[float, dict]] = {}  # session -> activité de l'agent (notifications)
        self.watched: dict[str, float] = {}   # session -> onglet ouvert, qui prévient lui-même
        self.seen: dict[str, float] = {}      # session -> dernière requête relayée (mise en veille)
        self.copying: set[str] = set()        # sessions dont la copie est en cours (prepare)
        self.readers = relecteurs.Store(base / config.get("workdir", "clones") / "_hub_relecteurs.json")
        self.passations = passations.Store(base / config.get("workdir", "clones") / "_hub_passations.json")
        self.memory = memoire.Memory(base / config.get("workdir", "clones") / "_hub_etat", self.signer.token("etat-hub", ""), audit)
        self.waking: dict[str, tuple[float, float]] = {}  # session injoignable -> (première, dernière fois vue)
        self.closed: dict[str, float] = {}    # connexion fermée -> fin du dernier cookie de session qui la cite
        self.flows: dict = {}                 # requête relayée en cours -> (connexion, session)
        self.renewals: dict[str, float] = {}  # session et utilisateur -> dernier essai de renouvellement du cookie
        self.kickoffs: dict[str, dict] = {}   # session -> formulaire de la mission créée (démarrage par l'agent)
        self.layers = couches.configured(config)  # couches des sessions : manifeste, image, variables
        self.proxy_address: tuple[float, str] | None = None  # relais de sortie résolu (egress)
        self.started = self.swept = time.time()  # démarrage, dernier contrôle périodique réussi
        self.active_hub = True  # faux : exemplaire en attente (hub.lease)
        self.lock = threading.Lock()
        self.operations = operations.Operations(audit=audit)  # actions lourdes en tâche de fond
        self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="accueil")  # avancement, coûts, rafraîchissements
        self.mission_cache: dict[str, tuple[float, list[dict], list[str]]] = {}  # utilisateur -> missions vues (cache)
        self.refreshing: set[str] = set()  # rafraîchissements en arrière-plan en cours (un seul par clé)
        self.api = config["access"]["api"].rstrip("/")
        self.gitlab = self.hub["gitlab"]["url"].rstrip("/")
        self.oauth = oauth.GitLabLogin(self.hub, self.url, self.api, audit)  # connexions et jetons OAuth des utilisateurs
        self.oauth.closed = self.close_login

    # -- URL et cookies -------------------------------------------------------------------------
    def snapshot(self) -> dict:
        """État à garder (lib/memoire.py) ; keep_logins à false : ni connexion, ni ticket."""
        now = time.time()
        with self.lock:
            kept = {"closed": {k: t for k, t in self.closed.items() if t > now}, "kickoffs": dict(self.kickoffs), "revoked": sorted(self.revoked),
                    "seen": {k: int(t // 60 * 60) for k, t in self.seen.items()}}  # à la minute : peu d'écritures
            tickets = {k: v for k, v in self.tickets.items() if v["exp"] > now}
        return {**kept, "tickets": tickets, **self.oauth.kept()} if self.hub.get("keep_logins", True) else kept

    def keep(self) -> None:
        self.memory.write(self.snapshot())

    def recall(self) -> None:
        """État du hub précédent repris au démarrage ; illisible ou absent : état vide."""
        data = self.memory.read()
        if not data:
            return
        now = time.time()
        try:
            kept = ({str(k): dict(v) for k, v in (data.get("kickoffs") or {}).items()}, set(data.get("revoked") or []),
                    {str(k): float(v) for k, v in (data.get("seen") or {}).items()},
                    {k: v for k, v in (data.get("tickets") or {}).items() if v["exp"] > now},
                    {str(k): float(t) for k, t in (data.get("closed") or {}).items()})
            if self.hub.get("keep_logins", True):
                self.oauth.restore(data)
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            return audit("etat_illisible", erreur=type(error).__name__)
        with self.lock:
            self.kickoffs, self.revoked, self.seen, self.tickets, self.closed = kept
        audit("etat_repris", connexions=len(self.oauth.logins))

    def keeper(self, stop: threading.Event) -> None:
        while not stop.wait(memoire.EVERY_SECONDS):
            self.keep()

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
    def later(self, key: str, work) -> None:
        """Rafraîchissement en arrière-plan, un seul à la fois par clé ; échec sans effet (cache gardé)."""
        with self.lock:
            if key in self.refreshing:
                return
            self.refreshing.add(key)

        def run() -> None:
            try:
                work()
            except Exception as error:  # cache gardé : la page suivante réessaiera
                audit("rafraichissement_echec", cle=key.split(":")[0], erreur=repr(error)[:200])
            finally:
                with self.lock:
                    self.refreshing.discard(key)
        self.pool.submit(run)

    def missions(self, login: dict) -> tuple[list[dict], list[str]]:
        """Missions de l'utilisateur, depuis le cache : fraîches (MISSIONS_FRESH) telles quelles, plus anciennes
        (MISSIONS_STALE) rendues tout de suite et relues en arrière-plan, sinon relues dans GitLab."""
        user = login["user"]
        with self.lock:
            hit = self.mission_cache.get(user)
        age = time.monotonic() - hit[0] if hit else None
        if hit and age < MISSIONS_FRESH:
            return hit[1], hit[2]
        if hit and age < MISSIONS_STALE:
            self.later("missions:" + user, lambda: self.load_missions(login))
            return hit[1], hit[2]
        return self.load_missions(login)

    def load_missions(self, login: dict) -> tuple[list[dict], list[str]]:
        rows, errors = self.fetch_missions(login)
        with self.lock:
            if errors:
                self.mission_cache.pop(login["user"], None)
            else:
                self.mission_cache[login["user"]] = (time.monotonic(), rows, errors)
        return rows, errors

    def forget_missions(self, user: str | None = None) -> None:
        """Cache des missions oublié (mission créée, sorties changées) : l'accueil suivant relit GitLab."""
        with self.lock:
            if user is None:
                self.mission_cache.clear()
            else:
                self.mission_cache.pop(user, None)

    def fetch_missions(self, login: dict) -> tuple[list[dict], list[str]]:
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
                          "local": couches.LOCAL_TOPIC in (p.get("topics") or p.get("tag_list") or []),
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
        ephemeral = record.get("ephemeral")
        data = {"name": login["name"], "publish": publish and not ephemeral,
                "email": login.get("email") or f"{login['user']}@users.noreply.myskills"}
        key = self.backend.upstream(record).get("key") if record.get("sealed", True) else b""
        if ephemeral:  # aucun jeton GitLab ; la porte pose le squelette au premier appel (kickoff)
            message, merge_request = "", False
            data["kickoff"] = {"title": ephemeral["title"], "nature": ephemeral["nature"], "user": record["owner"], "ephemeral": True}
        elif key:  # jeton chiffré avec la clé de la session ; sessions créées avant (sealed False) : en clair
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
        passed = None if ephemeral else self.passations.accepted(record["mission"], record["owner"])
        if passed:  # la première copie part de la branche du collègue qui passe la main
            data["passation"] = {"branch": passed["branch"], "name": passed["name"] or passed["owner"]}
        body = json.dumps(data).encode()
        state = self.gate(record, "POST", "/_gate/synchro?h=" + hashlib.sha256(body).hexdigest(), 150, body)
        if state and state.get("ready"):  # copie faite : démarrage lancé ou sans objet
            with self.lock:
                self.kickoffs.pop(record["id"], None)
            if passed:
                try:
                    self.passations.drop(record["mission"], to=record["owner"])
                except relecteurs.StoreError as error:
                    audit("passation_echec", session=record["id"], erreur=str(error)[:200])
        if state and not ephemeral:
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

    def days(self, record: dict) -> float:
        """Jours sans usage avant la suppression de la session."""
        return creation.ephemeral_days(self.config) if record.get("ephemeral") else float(self.hub.get("retention_days", 21))

    def sweep(self) -> int:
        """Droits retirés : entrée coupée tout de suite. Sessions inutilisées depuis retention_days : supprimées.

        L'espace d'une session (fichiers, historique, conversation) est gardé entre deux visites ; il
        disparaît quand l'utilisateur supprime la session ou après retention_days (21) sans usage,
        travail non publié compris.
        """
        removed = 0
        for record in self.backend.all():
            if time.time() - record.get("last_used", record["created"]) > self.days(record) * 86400:
                self.backend.stop(record["id"])
                self.readers.drop(record["id"])
                self.budget_close(record["id"])
                audit("session_expiree", user=record["owner"], session=record["id"], mission=record["mission"])
                removed += 1
                continue
            try:  # mission découverte dans GitLab : absente de la configuration après un redémarrage du hub
                refused = self.group_problem(record["ephemeral"], record["owner"]) if record.get("ephemeral") else ""
                known = bool(record.get("ephemeral")) or self.known(record["mission"])
            except (PermissionError, OSError, ValueError):
                continue  # GitLab injoignable : droits relus au prochain contrôle
            if not record.get("ephemeral") and known:
                refused = access.check(self.config, record["mission"], record["owner"], write=True, action="start")
            if record["id"] in self.revoked and known and not refused:  # rôle rendu dans GitLab : entrée rouverte
                self.restore(record)
            if record["id"] not in self.revoked and (refused or not known):
                with self.lock:
                    self.revoked.add(record["id"])
                self.cut(sid=record["id"])
                audit("session_revoquee", user=record["owner"], session=record["id"], mission=record["mission"])
        idle = 60 * float(self.hub["backend"].get("idle_minutes", 60))
        for record in self.backend.all() if self.backend.can_sleep else []:  # plateforme sans mise à zéro seule
            quiet = time.time() - self.seen.get(record["id"], self.started)
            if record.get("awake") and quiet > idle:
                if quiet < idle + 3600 * float(self.hub["backend"].get("agent_hours", 8)) and self.agent_works(record):
                    continue  # l'agent travaille, page fermée : la session reste éveillée jusqu'à la fin de sa réponse
                self.backend.sleep(record["id"])
                audit("session_en_veille", user=record["owner"], session=record["id"])
        return removed

    def activity(self, record: dict) -> dict:
        """Pour les notifications : l'agent travaille (busy), une étape attend une validation (review) ; relu au plus toutes
        les ACTIVITY_SECONDS par session."""
        with self.lock:
            stamp, known = self.active.get(record["id"], (0.0, {}))
        if time.monotonic() - stamp > ACTIVITY_SECONDS:
            state = self.gate(record, "GET", "/_gate/etat", 5) or {}
            known = {"busy": state.get("busy") is True,
                     "review": any(i["status"] == "en-revue" for i in avancement.clean(state.get("progress")) or [])}
            with self.lock:
                self.active[record["id"]] = (time.monotonic(), known)
        return known

    def agent_works(self, record: dict) -> bool:
        """L'agent de la session répond en ce moment, dit par sa porte ; porte muette ou plus ancienne : non."""
        state = self.gate(record, "GET", "/_gate/etat", 15)
        return bool(state and state.get("busy") is True)

    def restore(self, record: dict) -> None:
        """Session révoquée dont le propriétaire a retrouvé son droit d'écriture : entrée rouverte."""
        with self.lock:
            if record["id"] not in self.revoked:
                return
            self.revoked.discard(record["id"])
        audit("session_retablie", user=record["owner"], session=record["id"], mission=record["mission"])

    def pause(self, record: dict, user: str, op: operations.Operation | None = None) -> dict | None:
        """Arrêt demandé par l'utilisateur : publication tentée, puis réplique à 0 (backends qui savent
        mettre en veille). L'espace reste sur ses volumes ; la session redémarre à la prochaine entrée."""
        if not record.get("ephemeral"):
            state = self.synchro(record)
        else:  # rien à publier ; état relu (travail pas encore téléchargé), sans réveiller une session endormie
            state = self.gate(record, "GET", "/_gate/etat", 10) if record.get("awake", True) else self.saves.get(record["id"])
        if op:
            op.goto(VEILLE)
        self.backend.sleep(record["id"])
        self.seen.pop(record["id"], None)
        audit("session_arretee", user=user, session=record["id"],
              **({} if record.get("ephemeral") else {"publiee": bool(state and state.get("published"))}))
        return state

    # -- actions en tâche de fond (lib/operations.py) ----------------------------------------------
    def remedy_for(self, record: dict, state: dict | None) -> str:
        branch = self.hub["backend"].get("branch_prefix", "session/") + record["owner"]
        return remedy(state, branch) or remedy({"published": False, "unreachable": True}, branch)

    def run(self, record: dict, kind: str, user: str, steps: list[str], work) -> tuple[operations.Operation, bool]:
        """Action sur une session, une à la fois : un second clic rejoint celle en cours."""
        return self.operations.start("session:" + record["id"], kind, user, steps, work, sid=record["id"],
                                     mission=record["mission"])

    def publish_later(self, record: dict, message: str = "") -> tuple[operations.Operation, bool]:
        def work(op: operations.Operation) -> None:
            state = self.synchro(record, message=message, merge_request=True)
            if not state or not state.get("published"):
                return op.fail((state or {}).get("error") or "session sans porte ou injoignable", self.remedy_for(record, state))
            op.notice = "Travail publié sur GitLab" + (f" (demande de fusion !{state['merge_request']})"
                                                       if self.merge_request_url(record["mission"], state) else "")
        return self.run(record, "publier", record["owner"], [PUBLICATION], work)

    def stop_later(self, record: dict, user: str, leaving: bool = False) -> tuple[operations.Operation, bool]:
        """Arrêter (bouton de l'accueil) ou Déconnecter (barre de la session) : publication puis mise en veille ;
        backend sans veille (Déconnecter seulement) : publication seule."""
        sleeps = self.backend.can_sleep

        def work(op: operations.Operation) -> None:
            try:
                if sleeps:
                    state = self.pause(record, user, op)
                else:
                    state = self.synchro(record)
                    audit("session_quittee", user=user, session=record["id"], publiee=bool(state and state.get("published")))
            except BACKEND_ERRORS as error:
                audit("arret_echec", user=user, session=record["id"], erreur=str(error)[:200])
                return op.fail(f"Session non arrêtée : {error}")
            if record.get("ephemeral"):
                op.notice = "Session arrêtée" + ("" if (state or {}).get("published") else " : pensez à télécharger le projet, "
                                                 f"supprimé après {self.days(record):g} jours sans visite")
                return
            if not state or not state.get("published"):
                why = (state or {}).get("error") or "publication impossible (connexion GitLab expirée ?)"
                done = "Session arrêtée" if sleeps else "Session quittée"
                return op.fail(f"{done}, mais travail non publié : {why}", self.remedy_for(record, state))
            op.notice = "Travail publié, session arrêtée : l’espace est gardé" if sleeps else "Travail publié sur GitLab"
        steps = [VEILLE] if record.get("ephemeral") else [PUBLICATION, VEILLE] if sleeps else [PUBLICATION]
        return self.run(record, "quitter" if leaving else "arreter", user, steps, work)

    def delete_later(self, record: dict, user: str, confirmed: bool) -> tuple[operations.Operation, bool]:
        """Supprime la session et son espace ; publie d'abord et demande confirmation si du travail serait perdu."""
        def work(op: operations.Operation) -> None:
            if not confirmed and record.get("ephemeral"):  # endormie : état peut-être ancien, on demande toujours
                state = self.gate(record, "GET", "/_gate/etat", 10) if record.get("awake", True) else None
                if not state or not state.get("published"):
                    audit("suppression_a_confirmer", user=user, session=record["id"])
                    return op.confirm("projet pas encore téléchargé" if state and state.get("ready")
                                      else "session arrêtée ou injoignable : téléchargement non vérifié")
            elif not confirmed:
                state = self.synchro(record)
                if state is not None and not state.get("published"):
                    audit("suppression_a_confirmer", user=user, session=record["id"])
                    return op.confirm(state.get("error") or "publication incomplète")
            op.goto(SUPPRESSION)
            try:
                self.backend.stop(record["id"])
            except BACKEND_ERRORS as error:
                audit("suppression_echec", user=user, session=record["id"], erreur=str(error)[:200])
                return op.fail(f"Session non supprimée : {error}")
            self.readers.drop(record["id"])
            self.budget_close(record["id"])
            with self.lock:
                self.saves.pop(record["id"], None)
            audit("session_supprimee", user=user, session=record["id"], mission=record["mission"], confirmee=confirmed)
            op.notice = "Session supprimée"
        return self.run(record, "supprimer", user, [SUPPRESSION] if confirmed or record.get("ephemeral")
                        else [PUBLICATION, SUPPRESSION], work)

    def open_later(self, mission: str, user: str, layer: dict, kickoff: dict | None,
                   ephemeral: dict | None = None) -> tuple[operations.Operation, bool]:
        """Création de la session : sorties, clé LiteLLM, ressources de la plateforme ; puis entrée (ticket).
        ephemeral : mission éphémère (creation.ephemeral_mission), un second clic sur le même titre rejoint l'ouverture."""
        info = {} if ephemeral else self.config["missions"].get(mission, {})
        shown = ephemeral["title"] if ephemeral else mission
        steps = ([SORTIES] if egress.enabled(self.config) else []) + ([BUDGET] if budget.enabled(self.hub["backend"]) else [])

        def work(op: operations.Operation) -> None:
            sid = secrets.token_hex(16)
            try:
                exits = self.egress_plan(mission, sid, ephemeral)
            except (OSError, PermissionError, ValueError) as error:
                audit("session_echec", user=user, mission=mission, erreur=f"sorties : {error}"[:200])
                return op.fail(f"Relais de sortie injoignable : {error}")
            op.goto(BUDGET)
            try:
                self.budget_open(sid, mission, user)
            except (OSError, PermissionError, ValueError) as error:
                audit("session_echec", user=user, mission=mission, erreur=f"budget LLM : {error}"[:200])
                return op.fail(f"Budget LLM non créé dans LiteLLM : {error}")
            op.goto(CREATION)
            try:
                record = self.backend.open(mission, user, sid, info.get("repo", ""), info.get("base", "main"), layer, exits=exits,
                                           **({"ephemeral": ephemeral} if ephemeral else {}))
            except BACKEND_ERRORS as error:
                self.budget_close(sid)
                audit("session_echec", user=user, mission=mission, erreur=str(error)[:200])
                return op.fail(str(error))
            if record["id"] != sid:  # session existante : sa clé est la sienne, celle préparée pour sid ne sert pas
                self.budget_close(sid)
            audit("session_ouverte", user=user, mission=mission, session=record["id"], couche=layer["id"],
                  **({"sorties": exits["domains"]} if exits else {}))
            if record["id"] != sid:  # session existante : ses sorties suivent le choix actuel de la mission
                self.apply_egress(record, user)
            if kickoff:  # première copie : l'agent d'orientation démarre la mission avec le formulaire
                with self.lock:
                    self.kickoffs[record["id"]] = kickoff
            op.result["sid"] = record["id"]
        key = f"ouvrir:{user}:{'ephemere:' if ephemeral else ''}{shown}"
        return self.operations.start(key, "ouvrir", user, [*steps, CREATION], work, mission=shown, ephemeral=bool(ephemeral))

    def adopt(self, record: dict, mission: str) -> dict:
        """Travail d'une session éphémère envoyé dans le projet GitLab mission par sa porte, avec le jeton du propriétaire."""
        login, info = self.login_of(record["owner"]), self.config["missions"].get(mission, {})
        key = self.backend.upstream(record).get("key")
        if not login or not key:
            return {"adopt_error": "connexion GitLab expirée : reconnectez-vous au hub"}
        body = json.dumps({"name": login["name"], "email": login.get("email") or f"{login['user']}@users.noreply.myskills",
                           "publish": False, "sealed_token": relay.seal(key, login["token"]),
                           "adopt": {"repo": info.get("repo", ""), "base": info.get("base", "main")}}).encode()
        return self.gate(record, "POST", "/_gate/synchro?h=" + hashlib.sha256(body).hexdigest(), 600, body) or {}

    def adopt_later(self, record: dict, group: str, title: str, description: str) -> tuple[operations.Operation, bool]:
        """Mission éphémère gardée : projet GitLab créé, travail envoyé, session rattachée au projet (conversation comprise).
        Envoi en échec : projet supprimé, la mission reste éphémère."""
        user = record["owner"]

        def work(op: operations.Operation) -> None:
            state = self.prepare(record)
            if not state or not state.get("ready"):
                return op.fail((state or {}).get("error") or "session encore en démarrage", "Réessayez dans une minute.")
            if self.agent_works(record):  # le rattachement redémarre la session
                return op.fail("l’agent est en train de travailler", "Attendez la fin de sa réponse, puis recommencez.")
            op.goto(PROJET)
            try:
                mission = creation.register_ephemeral(self.config, user, record["ephemeral"], group, title, description)
            except creation.CreationError as error:
                audit("enregistrement_refuse", user=user, session=record["id"], erreur=str(error)[:200])
                return op.fail(str(error))
            self.forget_missions(user)
            op.goto(ENVOI)
            try:
                state = self.adopt(record, mission) if self.known(mission) else {"adopt_error": "projet créé mais illisible"}
            except (PermissionError, OSError, ValueError) as error:
                state = {"adopt_error": f"projet créé mais illisible ({type(error).__name__})"}
            if not state.get("adopted"):
                why = state.get("adopt_error") or state.get("error") or "réponse de la session illisible"
                audit("enregistrement_echec", user=user, session=record["id"], mission=mission, erreur=str(why)[:200])
                self.config["missions"].pop(mission, None)
                try:
                    creation.discard(self.config, mission)
                    hint = "Aucun projet n’a été gardé et votre travail est toujours dans la session."
                except (creation.CreationError, OSError):
                    hint = f"Votre travail est toujours dans la session. Le projet {mission}, incomplet, est à supprimer dans GitLab."
                return op.fail(f"travail non envoyé : {why}", hint)
            op.goto(RATTACHEMENT)
            try:
                self.backend.attach(record["id"], mission, self.config["missions"][mission]["repo"],
                                    self.config["missions"][mission].get("base", "main"))
            except BACKEND_ERRORS as error:
                audit("rattachement_echec", user=user, session=record["id"], mission=mission, erreur=str(error)[:200])
                return op.fail(f"session non rattachée : {error}", f"Votre travail est dans GitLab ({mission}) : ouvrez cette "
                               "mission depuis l’accueil pour continuer. La session éphémère sera supprimée à sa date.")
            with self.lock:
                self.saves.pop(record["id"], None)
            audit("mission_enregistree", user=user, session=record["id"], mission=mission)
            op.notice = f"Mission enregistrée dans GitLab : {mission}"
        return self.run(record, "enregistrer", user, [PROJET, ENVOI, RATTACHEMENT], work)

    def layer_of(self, record: dict) -> dict:
        """Couche (manifeste) de la mission d'une session ; {} si elle n'est plus sur le hub."""
        info = record.get("ephemeral") or self.config["missions"].get(record["mission"], {})
        return self.layers.get(info.get("layer") or couches.default(self.config), {})

    def comments_of(self, record: dict) -> list[dict] | None:
        """Commentaires des relecteurs, lus dans la session sans la réveiller ni les garder ici ; None si elle dort."""
        state = self.gate(record, "GET", "/_gate/commentaires", 10) if record.get("awake", True) else None
        listed = state.pop("listed", None) if state else None
        return [c for c in listed if isinstance(c, dict)] if isinstance(listed, list) else None

    def comment_later(self, record: dict, by: str, action: str, notice: str, **fields) -> tuple[operations.Operation, bool]:
        """Action sur les commentaires (ajouter, transmettre, ecarter), session réveillée s'il le faut."""
        def work(op: operations.Operation) -> None:
            end = time.monotonic() + 300
            while not (self.gate(record, "GET", "/_gate/etat", 10) or {}).get("ready"):
                if time.monotonic() > end:
                    return op.fail("session encore en démarrage", "Réessayez dans quelques minutes.")
                time.sleep(3)
            op.goto(COMMENTAIRE)
            body = json.dumps({"action": action, **fields}).encode()
            state = self.gate(record, "POST", "/_gate/commentaires?h=" + hashlib.sha256(body).hexdigest(), 60, body)
            if not state or not state.get("done"):
                return op.fail((state or {}).get("problem") or (state or {}).get("error") or "session d’une version plus ancienne",
                               "" if state else "Son propriétaire doit l’arrêter puis y entrer à nouveau.")
            audit("commentaires", user=by, session=record["id"], action=action)
            op.notice = notice
        return self.operations.start(f"commentaire:{record['id']}:{by}", "commentaire", by, [REVEIL, COMMENTAIRE], work,
                                     sid=record["id"], mission=record["mission"])

    def pass_later(self, record: dict, name: str, to: str) -> tuple[operations.Operation, bool]:
        """Passer la main : travail publié, passation notée pour le collègue, session mise en pause."""
        def work(op: operations.Operation) -> None:
            if self.agent_works(record):
                return op.fail("l’agent travaille", "Attendez la fin de sa réponse, ou arrêtez-la, puis recommencez.")
            state = self.synchro(record)
            if not state or not state.get("published"):
                return op.fail((state or {}).get("error") or "session injoignable", self.remedy_for(record, state))
            try:
                self.passations.give(record["mission"], record["owner"], name, to, str(state.get("branch") or ""))
            except relecteurs.StoreError as error:
                return op.fail(str(error), "Réessayez plus tard ; si cela persiste, prévenez l’administrateur.")
            audit("main_passee", user=record["owner"], session=record["id"], mission=record["mission"], a=to)
            op.goto(VEILLE)
            op.notice = f"Main passée à {to} : la mission l’attend sur son accueil"
            if self.backend.can_sleep:
                try:
                    self.backend.sleep(record["id"])
                except BACKEND_ERRORS as error:
                    audit("arret_echec", user=record["owner"], session=record["id"], erreur=str(error)[:200])
        return self.run(record, "passer", record["owner"], [PUBLICATION, VEILLE], work)

    def follow_later(self, record: dict, key: str, title: str, request: str) -> tuple[operations.Operation, bool]:
        """Suite d'une mission (évolution, restitution...) : conversation neuve où l'agent reçoit la demande."""
        layer = self.layer_of(record)
        label = layer["follow_ups"][key]["label"]

        def work(op: operations.Operation) -> None:
            state = self.prepare(record) or self.gate(record, "GET", "/_gate/etat", 10)
            if not state or not state.get("ready"):
                return op.fail((state or {}).get("error") or "session encore en démarrage", "Réessayez dans une minute.")
            op.goto(CONVERSATION)
            body = json.dumps({"title": f"{label} : {title}"[:80], "text": couches.follow_text(layer, key, title, request)}).encode()
            state = self.gate(record, "POST", "/_gate/conversation?h=" + hashlib.sha256(body).hexdigest(), 150, body)
            if not state or not state.get("started"):
                audit("suite_echec", user=record["owner"], session=record["id"], suite=key)
                return op.fail((state or {}).get("problem") or (state or {}).get("error") or "session d’une version plus ancienne",
                               "" if state else "Arrêtez la session puis entrez à nouveau : elle prendra la version actuelle.")
            audit("suite_lancee", user=record["owner"], session=record["id"], mission=record["mission"], suite=key)
            op.result["sid"] = record["id"]
        return self.run(record, "suite", record["owner"], [REVEIL, CONVERSATION], work)

    def sweeper(self, stop: threading.Event) -> None:
        every = 60 * float(self.hub.get("sweep_minutes", 10))
        while not stop.wait(every):
            try:
                self.sweep()
                self.swept = time.time()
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

    def egress_plan(self, mission: str, sid: str, ephemeral: dict | None = None) -> dict:
        """Sorties de la session (egress.plan) d'après le choix actuel de la mission (mission éphémère : celui de sa
        création) ; {} sans section egress."""
        if not egress.enabled(self.config):
            return {}
        if ephemeral:
            return egress.plan(self.config, mission, {"egress": ephemeral.get("exits") or []}, sid, self.egress_address())
        if discovery.enabled(self.config):
            discovery.refresh(self.config, mission)
        return egress.plan(self.config, mission, self.config["missions"].get(mission, {}), sid, self.egress_address())

    def apply_egress(self, record: dict, user: str) -> str:
        """Sorties de la session remises au choix actuel de la mission (jetons renouvelés, session redémarrée) quand
        il a changé depuis son démarrage. Message d'erreur, vide si tout va bien."""
        if not self.backend.can_set_egress or not egress.enabled(self.config):
            return ""
        try:
            exits = self.egress_plan(record["mission"], record["id"], record.get("ephemeral"))
            if exits and record.get("egress") != exits["fp"]:
                self.backend.set_egress(record["id"], exits)
                audit("sorties_appliquees", user=user, session=record["id"], mission=record["mission"],
                      sorties=exits["domains"])
        except (OSError, PermissionError, ValueError, *BACKEND_ERRORS) as error:
            audit("sorties_echec", user=user, session=record["id"], erreur=str(error)[:200])
            return f"Sorties de la session non appliquées : {error}"
        return ""

    def group_problem(self, info: dict, user: str) -> str:
        """Mission éphémère : rôle de l'utilisateur sur son groupe, qui donne le droit de l'ouvrir (vide : admis).
        PermissionError, OSError ou ValueError si GitLab ne répond pas."""
        need = (self.config.get("creation") or {}).get("level", 30)
        if info.get("group") and access.group_level(self.config["access"], info["group"], user) >= need:
            return ""
        return f"rôle {access.LEVELS.get(need, need)} requis sur le groupe {info.get('group') or 'de la mission'}"

    def web_opened(self, mission: str) -> bool:
        """Recherche web ouverte par l'administrateur et par un mainteneur de la mission ; GitLab muet : non."""
        try:
            if not self.config["hub"]["backend"].get("web_search") or not self.known(mission):
                return False
            if discovery.enabled(self.config):
                discovery.refresh(self.config, mission)
            return recherche_web.opened(self.config, mission)
        except (OSError, PermissionError, ValueError):
            return False

    def known(self, mission: str) -> bool:
        if mission in self.config["missions"]:
            return True
        if mission.startswith(creation.EPHEMERAL):
            return False  # jamais dans GitLab
        return discovery.enabled(self.config) and discovery.register(self.config, mission)

    def ticket(self, sid: str, login: dict, role: str = relecteurs.OWNER) -> str:
        value = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.tickets = {k: v for k, v in self.tickets.items() if v["exp"] > now}
            self.tickets[value] = {"sid": sid, "user": login["user"], "login": login.get("id", ""), "role": role,
                                   "exp": now + TICKET_SECONDS}
        return value

    def take_ticket(self, value: str, sid: str) -> tuple[str | None, str, str]:
        """(utilisateur, rôle, connexion) du ticket d'entrée, une fois ; (None, "", "") s'il est inconnu, expiré ou d'une
        autre session."""
        with self.lock:
            found = self.tickets.pop(value or "", None)
        if not found or found["exp"] < time.time() or found["sid"] != sid:
            return None, "", ""
        return found["user"], found.get("role", relecteurs.OWNER), found.get("login", "")

    def close_login(self, login_id: str) -> None:
        """Connexion fermée : ses cookies de session ne valent plus, ses tickets non plus, ses pages ouvertes sont coupées."""
        if not login_id:
            return
        now = time.time()
        with self.lock:
            self.closed = {k: t for k, t in self.closed.items() if t > now}
            self.closed[login_id] = now + 60 * self.hub.get("session_cookie_minutes", 60)
            self.tickets = {k: v for k, v in self.tickets.items() if v.get("login") != login_id}
        self.cut(login=login_id)

    def cut(self, login: str = "", sid: str = "") -> None:
        """Requêtes relayées en cours (flux de la conversation compris) coupées, pour une connexion ou une session."""
        with self.lock:
            found = [h for h, (l, s) in self.flows.items() if (login and l == login) or (sid and s == sid)]
        for handler in found:
            try:
                handler.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # déjà fermée

    def session_cookie(self, sid: str, user: str, login_id: str, reader: bool) -> tuple[str, str]:
        """En-tête Set-Cookie de la session : signé, propre à son hôte, lié à l'utilisateur et à sa connexion au hub."""
        seconds = 60 * self.hub.get("session_cookie_minutes", 60)
        value = self.signer.sign("session", {"s": sid, "u": user, "l": login_id, **({"r": relecteurs.READER} if reader else {})}, seconds)
        return "Set-Cookie", self.cookie("msk_s", value, seconds)

    def renewed_cookie(self, record: dict, data: dict) -> list[tuple[str, str]]:
        """Cookie de session renouvelé pendant l'usage, passé la moitié de sa durée : la page ouverte ne perd pas l'accès.
        Seulement si la connexion au hub court encore et si GitLab donne toujours le droit ; un essai par minute."""
        now, half = time.time(), 30 * self.hub.get("session_cookie_minutes", 60)
        key = f'{record["id"]}:{data["u"]}'
        with self.lock:
            if data.get("exp", 0) - now > half or not data.get("l") or now - self.renewals.get(key, 0) < 60:
                return []
            self.renewals = {k: t for k, t in self.renewals.items() if now - t < 60}
            self.renewals[key] = now
        login = self.oauth.get(data["l"])
        if not login or login["user"] != data["u"]:
            return []
        reader = data.get("r") == relecteurs.READER
        if not reader and self.refusal(record, data["u"]):  # relecteur : droit déjà revu à chaque requête
            return []
        return [self.session_cookie(record["id"], data["u"], data["l"], reader)]

    def refusal(self, record: dict, user: str) -> str:
        """Raison qui ferme la session à son propriétaire (rôle GitLab sur la mission, ou sur le groupe d'une mission
        éphémère) ; vide s'il peut y entrer."""
        if record.get("ephemeral"):
            try:
                return self.group_problem(record["ephemeral"], user)
            except (PermissionError, OSError, ValueError) as error:
                return f"droits illisibles : {error}"
        try:  # mission découverte dans GitLab : absente de la configuration après un redémarrage du hub
            known = self.known(record["mission"])
        except (PermissionError, OSError, ValueError):
            known = False
        return (access.check(self.config, record["mission"], user, write=True, action="start") or "") if known else "mission inconnue"

    def reader_ok(self, record: dict | None, user: str) -> bool:
        """Relecteur encore invité par le propriétaire et encore lecteur de la mission dans GitLab."""
        return bool(record) and user in self.readers.of(record["id"]) and access.check(
            self.config, record["mission"], user, write=False) is None


def picked(config: dict, form: dict) -> list[str]:
    """Entrées du catalogue de sorties cochées dans un formulaire (cases sortie-<id>)."""
    return [key for key in (config.get("egress") or {}).get("catalog", {}) if form.get(egress.TOPIC + key) == "1"]


def joined(form: dict) -> int:
    """Nombre de documents joints à la création, envoyés ensuite un à un."""
    value = form.get("documents", "")
    return min(int(value), DOCUMENTS_MAX) if value.isascii() and value.isdigit() else 0


def can_write(project: dict, level: int) -> bool | None:
    """Droit d'écriture lu dans la liste des projets GitLab (permissions) ; None si GitLab ne le dit pas."""
    perms = project.get("permissions")
    if not isinstance(perms, dict):
        return None
    return max((perms.get(k) or {}).get("access_level", 0) for k in ("project_access", "group_access")) >= level


def slot(prefix: str, mission: str) -> str:
    """Identifiant HTML stable d'un emplacement de l'accueil pour une mission (avancement, coût)."""
    return f"{prefix}-{hashlib.sha256(mission.encode('utf-8')).hexdigest()[:12]}"


VERBS = {"publier": "Publication", "arreter": "Arrêt", "supprimer": "Suppression", "quitter": "Déconnexion",
         "ouvrir": "Ouverture", "enregistrer": "Enregistrement dans GitLab", "suite": "Lancement", "commentaire": "Envoi",
         "passer": "Passation"}

RETRY = {"enregistrer": "gitlab", "suite": "suite", "commentaire": "commentaires", "passer": "passation"}  # page à reprendre après un échec


def notice_of(op: operations.Operation) -> dict | None:
    """Notification du résultat d'une action finie ({message, kind}) ; None s'il n'y a rien à dire."""
    if op.status == operations.DONE and op.notice:
        return {"message": op.notice, "kind": "ok"}
    if op.status == operations.FAILED:
        return {"message": f"{VERBS.get(op.kind, 'Action')} impossible : {op.error}", "kind": "err"}
    if op.status == operations.CONFIRM:
        return {"message": "Du travail n’est pas publié : confirmez la suppression sur la carte de la session.", "kind": "warn"}
    return None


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

    def csp(self) -> str:
        """Scripts et styles du hub seulement (aucun script en ligne, aucun eval), requêtes htmx vers le hub seul."""
        return ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                "form-action 'self' " + self.hub.url + " " + self.hub.session_url("*").replace("s-*.", "*.")
                + "; frame-ancestors 'none'; base-uri 'none'")

    def html(self, title: str, body: str, code: int = 200, headers=(), bar: str = "", tour: dict | None = None,
             notices: list[dict] | None = None, more: tuple[str, ...] = ()) -> None:
        self.send(code, page(title, body, bar, tour=tour, notices=notices, more=more), "text/html; charset=utf-8",
                  [("Content-Security-Policy", self.csp()), ("X-Frame-Options", "DENY"), *headers], referrer="same-origin")

    def fragment(self, body: str, code: int = 200, headers=()) -> None:
        """Morceau de page pour htmx (carte, étapes, données lentes de l'accueil)."""
        self.send(code, body.encode("utf-8"), "text/html; charset=utf-8",
                  [("Content-Security-Policy", self.csp()), ("Vary", "HX-Request"), *headers], referrer="same-origin")

    def htmx(self) -> bool:
        return self.headers.get("HX-Request") == "true"

    def static(self, path: str) -> None:
        """Fichiers du hub (htmx, Driver.js, hub.js) : adresse versionnée par empreinte, gardés un an."""
        parts = path.split("/")
        found = asset(parts[3]) if len(parts) == 4 else None
        if not found or found[0] != path:
            return self.send(404, "inconnu\n".encode())
        self.send_response(200)
        for key, value in [("Content-Type", found[2]), ("Content-Length", str(len(found[1]))),
                           ("Cache-Control", "public, max-age=31536000, immutable"), ("X-Content-Type-Options", "nosniff"),
                           ("Cross-Origin-Resource-Policy", "same-origin")]:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(found[1])

    def fail(self, title: str, text: str, code: int) -> None:
        """Erreur lisible : titre, explication, retour aux missions."""
        if self.scripted():
            return self.json(code, {"error": text})
        self.html(title, card(html.escape(title), f'<p class="muted">{html.escape(text)}</p>',
                              '<a class="btn primary" href="/">Retour aux missions</a>'), code)

    def scripted(self) -> bool:
        """Création lancée par documents.js : réponses en JSON (adresse ou erreur) au lieu de pages."""
        return self.headers.get("X-Myskills-Creation") == "1"

    def json(self, code: int, data: dict) -> None:
        self.send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def redirect(self, location: str, headers=()) -> None:
        if self.scripted():
            return self.json(200, {"location": location})
        self.send(303, b"", headers=[("Location", location), *headers])

    def host(self) -> str:
        return (self.headers.get("Host") or "").split(":")[0].lower()

    # -- aiguillage ---------------------------------------------------------------------------
    def dispatch(self) -> None:
        host = self.host()
        match = self.hub.session_host.match(host)
        if match and self.hub.active_hub:
            return self.session(match.group(1))
        if host != self.hub.host:
            if host in ("localhost", "127.0.0.1", "::1") and self.command == "GET":  # dev local : vers l'adresse du hub
                return self.redirect(self.hub.url + "/")
            return self.send(404, "hôte inconnu\n".encode())
        url = urlparse(self.path)
        if not self.hub.active_hub and url.path != "/sante":  # exemplaire en attente (hub.lease) : le Service vise l'autre
            return self.send(503, "exemplaire du hub en attente\n".encode())
        if self.command == "GET" and url.path.startswith("/_static/"):
            return self.static(url.path)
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
            return self.enter(url.path.split("/")[2], login, (parse_qs(url.query).get("page") or [""])[0])
        if self.command == "GET" and url.path.startswith("/suivre/"):
            return self.follow(url.path.split("/")[2], login)
        if self.command == "GET" and url.path == "/missions/nouvelle":
            return self.new_mission(login_id, login)
        if self.command == "GET" and url.path == "/aide":
            return self.html("Aide", glossary(), bar=self.bar(login_id, login))
        if url.path == "/administration" and self.command == "GET" and administration.allowed(self.hub.hub, login["user"]):
            return self.administration(login_id, login)
        if self.command == "GET" and url.path == "/accueil/activite":
            return self.activity(login)
        if self.command == "GET" and url.path == "/accueil/details":
            return self.home_details(login_id, login, parse_qs(url.query))
        if self.command == "GET" and url.path.startswith("/operations/"):
            parts = url.path.strip("/").split("/")
            if len(parts) == 3 and parts[2] == "json":
                return self.operation_state(parts[1], login)
            return self.operation_page(parts[1], login, partial=len(parts) == 3 and parts[2] == "etat")
        if self.command == "GET" and re.fullmatch(r"/sessions/[a-f0-9]{32}/carte", url.path):
            return self.card_fragment(url.path.split("/")[2], login_id, login)
        if self.command in ("GET", "PUT") and re.fullmatch(r"/sessions/[a-f0-9]{32}/documents", url.path):
            return self.documents(url.path.split("/")[2], login_id, login, (parse_qs(url.query).get("nom") or [""])[0])
        if self.command == "GET" and re.fullmatch(r"/sessions/[a-f0-9]{32}/gitlab", url.path):
            return self.keep_page(url.path.split("/")[2], login_id, login)
        if self.command == "GET" and re.fullmatch(r"/sessions/[a-f0-9]{32}/commentaires", url.path):
            return self.comments_page(url.path.split("/")[2], login_id, login)
        if self.command == "GET" and re.fullmatch(r"/sessions/[a-f0-9]{32}/passation", url.path):
            return self.pass_page(url.path.split("/")[2], login_id, login)
        if self.command == "GET" and re.fullmatch(r"/sessions/[a-f0-9]{32}/suite", url.path):
            return self.follow_page(url.path.split("/")[2], login_id, login)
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
            if url.path == "/mode":
                chosen = form.get("mode") if form.get("mode") in MODES else MODES[0]
                return self.redirect("/", [("Set-Cookie", self.hub.cookie("mode", chosen, 400 * 86400))])
            if url.path == "/administration/pause" and administration.allowed(self.hub.hub, login["user"]):
                return self.admin_pause(form.get("session", ""), login)
            if url.path == "/sessions":
                return self.open_session(form.get("mission", ""), login)
            if url.path == "/missions":
                return self.create_mission(login_id, login, form)
            if url.path == "/missions/sorties":
                return self.save_exits(login_id, login, form)
            parts = url.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "publier":
                return self.publish_session(parts[1], login_id, login, form.get("message", ""))
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "arreter":
                return self.stop_session(parts[1], login_id, login)
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "supprimer":
                return self.delete_session(parts[1], login_id, login, form.get("confirmer") == "1")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "commentaires":
                return self.comment(parts[1], login, form)
            if url.path == "/passations":
                return self.take_over(form.get("mission", ""), form.get("de", ""), login, form.get("refuser") == "1")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "passation":
                return self.pass_on(parts[1], login_id, login, form.get("nom", ""), form.get("annuler") == "1")
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "suite":
                return self.start_follow(parts[1], login, form)
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "gitlab":
                return self.keep_mission(parts[1], login, form)
            if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "garder":
                return self.keep_session(parts[1], login_id, login)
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
    def home_data(self, login: dict, query: dict) -> dict:
        """Missions, sessions et filtres de l'accueil (sans l'avancement ni les coûts, plus lents)."""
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
        titles.update({s["mission"]: s["ephemeral"]["title"] for s in mine if s.get("ephemeral")})
        others: dict[str, list[str]] = {}
        for s in sessions:
            if s["owner"] != login["user"] and s["mission"] in titles:
                others.setdefault(s["mission"], []).append(s["owner"])
        needle = search.lower()
        shown = [m for m in missions
                 if (not needle or needle in f'{m["path"]} {m["title"]} {m.get("description") or ""}'.lower())
                 and (chosen == "toutes" or (chosen == "miennes" and m["path"] in own)
                      or (chosen == "equipe" and m["path"] in others))]
        return {"search": search, "chosen": chosen, "missions": missions, "errors": errors, "sessions": sessions,
                "titles": titles, "mine": mine, "own": own, "others": others, "shown": shown,
                "costed": [s for s in sessions if s["mission"] in titles]}

    def slow_data(self, data: dict, token: str, wait: float | None) -> tuple[dict | None, dict | None]:
        """(avancement, coûts) lus en parallèle ; wait : attente maximale, None pour ce qui n'est pas arrivé à temps
        (l'accueil met alors un emplacement animé, rempli par /accueil/details)."""
        progress = self.hub.pool.submit(self.hub.progress, data["shown"], data["own"], token)
        costs = self.hub.pool.submit(self.hub.costs, data["costed"])
        end = time.monotonic() + (wait if wait is not None else 120)
        found = []
        for future in (progress, costs):
            try:
                found.append(future.result(timeout=max(0.0, end - time.monotonic())))
            except FutureTimeout:
                found.append(None)
        return found[0], found[1]

    @staticmethod
    def totals(sessions: list[dict], spent: dict) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in sessions:
            if s["id"] in spent:
                out[s["mission"]] = out.get(s["mission"], 0.0) + spent[s["id"]]["spend"]
        return out

    def notices(self, user: str) -> list[dict]:
        """Résultats d'actions finies depuis la dernière page (publication, arrêt, suppression), une fois chacun."""
        return [n for n in (notice_of(op) for op in self.hub.operations.unannounced(user)) if n]

    def simple(self) -> bool:
        """Mode simple (par défaut) ou expert, choisi par l'utilisateur dans le bandeau (cookie, rien de secret)."""
        return self.hub.read_cookie(self.headers.get("Cookie"), "mode") != "expert"

    def bar(self, login_id: str, login: dict, home: bool = False) -> str:
        """Bandeau : mode simple ou expert, aide, visite guidée (accueil), utilisateur, déconnexion."""
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        simple = self.simple()
        modes = "".join(f'<button name="mode" value="{key}" aria-pressed="{"true" if (key == "simple") == simple else "false"}">'
                        f'{key.capitalize()}</button>' for key in MODES)
        visit = (f'<button class="btn quiet" type="button" id="visite" title="Revoir la visite guidée">'
                 f'{icon("flag")}<span class="who-text">Visite guidée</span></button>' if home else "")
        admin = (f'<a class="btn quiet" href="/administration">{icon("server")}<span class="who-text">Administration</span></a>'
                 if home and administration.allowed(self.hub.hub, login["user"]) else "")
        alerts = (f'<button class="btn quiet" type="button" id="alertes" aria-pressed="false" hidden>{icon("bell")}'
                  '<span class="who-text">Me prévenir</span></button>' if home else "")
        return (f'<div class="me"><form class="mode" method="post" action="/mode" data-tour="mode" '
                f'aria-label="Affichage"><input type="hidden" name="csrf" value="{csrf}">{modes}</form>'
                f'<a class="btn quiet" href="/aide">{icon("help")}<span class="who-text">Aide</span></a>{admin}{alerts}{visit}'
                f'<span class="avatar">{html.escape(initials(login["user"]))}</span>'
                f'<span class="who-text"><span class="name">{html.escape(login["name"])}</span><br><span class="muted small">'
                f'{html.escape(login["user"])} · via GitLab</span></span>'
                f'<form method="post" action="/deconnexion"><input type="hidden" name="csrf" value="{csrf}">'
                '<button class="btn">Se déconnecter</button></form></div>')

    def todo(self, mine: list[dict], titles: dict) -> str:
        """« À faire par vous » : étapes de vos sessions qui attendent votre validation ou une reprise."""
        items = []
        for s in mine:
            for item in avancement.clean((self.hub.saves.get(s["id"]) or {}).get("progress")):
                if item["status"] not in ("en-revue", "a-reprendre"):
                    continue
                verb = "Valider" if item["status"] == "en-revue" else "Reprendre"
                items.append(f'<div class="it">{tile(s["mission"])}<div class="t"><b>{verb} : {html.escape(item["stage"] or item["workflow"])}</b>'
                             f'<span class="muted small">{html.escape(titles.get(s["mission"]) or s["mission"])} · '
                             f'{html.escape(item["workflow"])}, étape {item["position"]} sur {item["total"]}</span></div>'
                             f'<span class="pill">{"En revue" if item["status"] == "en-revue" else "À reprendre"}</span>'
                             f'<a class="btn primary" href="/entrer/{s["id"]}">{"Relire" if item["status"] == "en-revue" else "Reprendre"}{icon("arrow")}</a></div>')
        if not items:
            return ""
        return (f'<section class="todo" aria-labelledby="afaire" data-tour="afaire"><h2 id="afaire">{icon("flag")}À faire par vous '
                f'<span class="count">{len(items)}</span>{tip("L’agent a fini une étape et attend votre avis avant de continuer. Entrez dans la session pour relire et valider.")}</h2>'
                f'{"".join(items[:8])}</section>')

    def hero(self, login: dict, can_create: bool) -> str:
        """Premiers pas : aucune session ni invitation, on explique en trois temps et on propose de commencer."""
        first = html.escape(login["name"].split()[0] if login["name"].split() else login["user"])
        create = (f'<a class="btn primary" href="/missions/nouvelle">{icon("plus")}Créer ma première mission</a>'
                  if can_create else "")
        steps = [("Choisissez une mission", "Celles que GitLab vous ouvre, listées ci-dessous, ou une nouvelle en quelques questions."),
                 ("Ouvrez votre espace de travail", "Une minute de démarrage : vos documents et l’agent vous attendent."),
                 ("Discutez, validez, envoyez", "L’agent avance étape par étape ; vous relisez, validez, puis envoyez votre travail dans GitLab.")]
        rows = "".join(f'<li class="s3"><span class="num">{i}</span><div><b>{t}</b><div class="muted small">{d}</div></div></li>'
                       for i, (t, d) in enumerate(steps, 1))
        return (f'<section class="hero" aria-labelledby="bienvenue"><div class="intro"><span class="tag">Premiers pas</span>'
                f'<h1 id="bienvenue">Bienvenue, {first}</h1><p class="muted lead">Ici, chaque mission a son espace de travail en '
                'ligne. Un agent lit vos documents, rédige avec vous et prépare les livrables. Vous validez à chaque étape.</p>'
                f'<div class="actions">{create}<button class="btn" type="button" data-visite>{icon("flag")}Faire la visite guidée</button></div>'
                f'<p class="muted small">Ou choisissez une mission existante ci-dessous. Les mots du hub sont expliqués dans '
                f'<a href="/aide">l’aide</a>.</p></div><ol class="steps3">{rows}</ol></section>')

    def home(self, login_id: str, login: dict, query: dict) -> None:
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        data = self.home_data(login, query)
        search, chosen, missions, errors, sessions = (data[k] for k in ("search", "chosen", "missions", "errors", "sessions"))
        titles, mine, own, others, shown = (data[k] for k in ("titles", "mine", "own", "others", "shown"))
        progress, spent = self.slow_data(data, login["token"], HOME_WAIT)
        later = progress is None or spent is None
        totals = self.totals(sessions, spent) if spent is not None else None
        cards = "".join(self.session_card(s, titles.get(s["mission"]), csrf, (spent or {}).get(s["id"]), pending=spent is None)
                        for s in mine)
        simple = self.simple()
        cards = (f'<div class="cards">{cards}</div>' if cards
                 else f'<p class="muted">Aucun{" espace de travail ouvert" if simple else "e session ouverte"}. '
                      'Ouvrez une mission ci-dessous pour commencer.</p>')
        invited = set(self.hub.readers.sessions_for(login["user"]))
        follow = "".join(self.reader_card(s, titles.get(s["mission"])) for s in sessions
                         if s["id"] in invited and s["owner"] != login["user"] and s["mission"] in titles)
        follow = (f'<section aria-labelledby="relire"><div class="head"><h2 id="relire">À relire</h2>'
                  '<p class="muted small">Sessions où vous êtes invité à suivre le travail, en lecture seule.</p></div>'
                  f'<div class="cards">{follow}</div></section>' if follow else "")
        passed = "".join(passations.card(p, titles[p["mission"]] or p["mission"], csrf) for p in self.hub.passations.received(login["user"])
                         if p["mission"] in titles)
        if passed:
            follow = ('<section aria-labelledby="passees"><div class="head"><h2 id="passees">On vous passe la main</h2></div>'
                      f'<div class="cards">{passed}</div></section>') + follow
        rows = "".join(self.mission_row(m, own.get(m["path"]), sorted(others.get(m["path"], [])), csrf,
                                        (progress or {}).get(m["path"]), (totals or {}).get(m["path"]),
                                        pending=(progress is None, totals is None)) for m in shown)
        if not rows:
            rows = ('<div class="empty muted">Aucune mission ne correspond à votre recherche.</div>' if missions
                    else '<div class="empty muted">Aucune mission ne vous est ouverte dans GitLab.</div>')
        details = ""
        if later:  # avancement ou coûts trop lents : la page s'affiche, htmx les remplit dès qu'ils arrivent
            filters = urlencode({k: v for k, v in (("q", search), ("filtre", chosen)) if v})
            details = (f'<div hx-get="/accueil/details{"?" + html.escape(filters) if filters else ""}" hx-trigger="load" '
                       'hx-swap="none" aria-hidden="true"></div>')
        chips = "".join(
            f'<a class="chip" href="/?{html.escape(urlencode({"filtre": key, "q": search} if search else {"filtre": key}))}"'
            + (' aria-current="page"' if key == chosen else "") + f'>{label}</a>' for key, label in FILTERS.items())
        problems = "".join(f'<p class="alert">{html.escape(e)}</p>' for e in errors)
        days = self.hub.hub.get("retention_days", 21)
        new = ""
        can_create = creation.enabled(self.hub.config) and bool(creation.groups_for(self.hub.config, login["user"]))
        if can_create:
            new = f'<a class="btn primary" href="/missions/nouvelle" data-tour="nouvelle">{icon("plus")}Nouvelle mission</a>'
        welcome = self.hero(login, can_create) if not mine and not follow else ""
        hello = "" if welcome else f"""<div class="hello"><div><h1>Bonjour {html.escape(login["name"].split()[0] if login["name"].split() else login["user"])}</h1>
<p class="muted">{len(mine)} session{"s" if len(mine) > 1 else ""} ouverte{"s" if len(mine) > 1 else ""} · {len(missions)} mission{"s" if len(missions) > 1 else ""} accessible{"s" if len(missions) > 1 else ""}</p></div>{new}</div>"""
        temporary = (f" Mission éphémère : {creation.ephemeral_days(self.hub.config):g} jours."
                     if any(s.get("ephemeral") for s in mine) else "")
        resume = "" if welcome else f"""<section aria-labelledby="reprendre"><div class="head"><h2 id="reprendre">{"Mes espaces de travail" if simple else "Reprendre"}</h2>
<p class="muted small">{f"Votre espace est supprimé après {days} jours sans visite : envoyez votre travail avant." if simple else f"Une session inutilisée pendant {days} jours est supprimée : publiez votre travail avant."}{temporary}</p></div>
{cards}</section>"""
        self.html("Missions", f"""<main class="wrap">{problems}{welcome}{hello}{self.todo(mine, titles)}{resume}{follow}
<section aria-labelledby="toutes"><div class="head"><h2 id="toutes">Toutes vos missions <span class="count">{len(shown)}</span></h2></div>
<div class="tools" data-tour="recherche"><form class="search" method="get" action="/" role="search">{icon("search", 18)}
<label class="sr" for="q">Rechercher une mission</label>
<input id="q" type="search" name="q" value="{html.escape(search)}" placeholder="Rechercher par nom, groupe ou description">
<input type="hidden" name="filtre" value="{chosen}"><button class="btn">Rechercher</button></form>
<nav class="chips" aria-label="Filtrer les missions">{chips}</nav></div>
<div class="list">{rows}</div>
<p class="muted small">Seules les missions que GitLab vous ouvre apparaissent ici. Ouvrir une session demande le rôle Developer sur le projet.</p>
</section>{details}</main>""", bar=self.bar(login_id, login, home=True), tour={"days": days},
                  notices=self.notices(login["user"]), more=("alertes.js",))

    def activity(self, login: dict) -> None:
        """Sessions actives de l'utilisateur et travail en cours de leur agent (alertes.js). Ne compte pas comme un usage :
        une page du hub ouverte n'empêche ni la mise en veille, ni la suppression."""
        try:
            mine = [s for s in self.hub.backend.all() if s["owner"] == login["user"] and s.get("awake", True)]
        except BACKEND_ERRORS:
            mine = []
        found = []
        for record in mine:
            now = self.hub.activity(record)
            found.append({"id": record["id"], "title": self.title_of(record, login) or record["mission"], **now,
                          "watched": time.time() - self.hub.watched.get(record["id"], 0) < WATCHED_SECONDS})
        self.json(200, {"sessions": found})

    def home_details(self, login_id: str, login: dict, query: dict) -> None:
        """Avancement et coûts de l'accueil, arrivés après la page : remplacent leurs emplacements (hx-swap-oob)."""
        data = self.home_data(login, query)
        progress, spent = self.slow_data(data, login["token"], None)
        totals = self.totals(data["sessions"], spent or {})
        parts = [f'<div id="{slot("av", m["path"])}" hx-swap-oob="true">{progress_lines((progress or {}).get(m["path"]))}</div>'
                 f'<div id="{slot("cm", m["path"])}" hx-swap-oob="true">{cost_line(totals.get(m["path"]))}</div>'
                 for m in data["shown"]]
        parts += [f'<div id="cs-{s["id"]}" hx-swap-oob="true">{budget_line((spent or {}).get(s["id"]))}</div>' for s in data["mine"]]
        self.fragment("".join(parts))

    def new_mission(self, login_id: str, login: dict, values: dict | None = None, problem: str = "",
                    code: int = 200) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        groups = creation.groups_for(self.hub.config, login["user"])
        if not groups:
            need = access.LEVELS.get(self.hub.config["creation"].get("level", 30))
            return self.fail("Nouvelle mission", f"Créer une mission demande le rôle {need} sur un groupe des missions dans GitLab.", 403)
        if problem and self.scripted():
            return self.json(code, {"error": problem})
        values = values or {}
        csrf = html.escape(self.hub.signer.token("csrf", login_id))
        options = "".join(f'<option value="{html.escape(g)}"{" selected" if values.get("groupe") == g else ""}>{html.escape(g)}</option>'
                          for g in groups)
        groups_of = creation.choices(self.hub.config)
        natures, chosen = self.catalogue(groups_of, values.get("nature"))
        exits = self.exit_fields(values.get("exits") or [], bare=True)
        keep = ""
        if creation.ephemeral_enabled(self.hub.config) and self.hub.backend.can_ephemeral:
            days = f"{creation.ephemeral_days(self.hub.config):g}"
            rows = (("0", "Dans GitLab", "Un projet privé est créé. Votre travail y est envoyé et l’équipe peut le suivre."),
                    ("1", "Mission éphémère", "Rien ne va dans GitLab. Vous téléchargez le projet en zip ; sans visite pendant "
                     f"{days} jours, il est supprimé définitivement. Sans relecteur ni travail à plusieurs."))
            boxes = "".join(f'<label class="check"><input type="radio" name="ephemere" value="{value}"'
                            f'{" checked" if (value == "1") == bool(values.get("ephemere")) else ""}><span><b>{label}</b><br>'
                            f'<span class="muted small">{text}</span></span></label>' for value, label, text in rows)
            keep = f'<div class="exits keep" role="radiogroup" aria-labelledby="garder"><b id="garder">Où garder le travail ?</b>{boxes}</div>'
        documents = f"""<div class="documents" data-documents-zone data-keep="espace" hidden><input type="hidden" name="documents" value="0">
<label for="documents">Documents de départ (facultatif)</label><input type="file" id="documents" multiple data-documents data-max="{DOCUMENTS_MAX}" accept="{",".join(sorted(fichiers.UPLOADS))}">
<span class="muted small">Cahier des charges, comptes rendus, schémas... Ils sont déposés dans votre espace, et l’agent commence par eux.</span>
<ul data-documents-list></ul></div>"""
        labels = ["Type de mission", "Nom et description"] + (["Sorties"] if exits else []) + ["Récapitulatif"]
        stepper = '<span class="bar2"></span>'.join(f'<span class="st" data-st="{i}"><b>{i}</b>{t}</span>'
                                                    for i, t in enumerate(labels, 1))
        alert = f'<p class="alert" role="alert">{html.escape(problem)}</p>' if problem else ""
        exits_step = f'<fieldset class="fields" data-step="3"><legend>Sorties autorisées</legend>{exits}</fieldset>' if exits else ""
        self.html("Nouvelle mission", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Nouvelle mission</h1></div>{alert}
<nav class="stepper" aria-label="Étapes de la création">{stepper}</nav>
<form method="post" action="/missions" id="nouvelle" class="wizard-form" data-wizard>
<input type="hidden" name="csrf" value="{csrf}">
<fieldset class="fields" data-step="1"><legend>Que voulez-vous faire ?</legend>{natures}</fieldset>
<fieldset class="fields" data-step="2"><legend>Nom et description</legend>
<label for="titre">Nom de la mission</label><input id="titre" name="titre" required minlength="3" maxlength="80" value="{html.escape(values.get("titre", ""))}"
 placeholder="Ex. Portail sinistres">
<label for="groupe">Groupe GitLab {tip("Le groupe où le projet de la mission est créé. Ses membres pourront voir la mission ; vous en serez mainteneur.")}</label>
<select id="groupe" name="groupe">{options}</select>
<label for="description">Description (facultative)</label><textarea id="description" name="description" maxlength="500" rows="3"
 placeholder="En une phrase : le client, le besoin, l’échéance">{html.escape(values.get("description", ""))}</textarea>{documents}{keep}</fieldset>
{exits_step}
<fieldset class="fields" data-step="{len(labels)}"><legend>Récapitulatif</legend>
<dl class="recap" data-recap><dt>Type</dt><dd data-of="nature">—</dd><dt>Nom</dt><dd data-of="titre">—</dd><dt>Groupe</dt><dd data-of="groupe">—</dd>{'<dt>Travail gardé</dt><dd data-of="ephemere">—</dd>' if keep else ""}<dt data-keep="espace">Documents</dt><dd data-keep="espace" data-documents-recap>Aucun</dd></dl>
{'<p class="muted small" data-keep="ephemere">Aucun projet n’est créé dans GitLab. Votre espace de travail s’ouvre en une minute environ.</p>' if keep else ""}
<p class="muted small" data-keep="gitlab">Le projet est créé privé dans GitLab, avec le squelette de la mission ; vous en êtes Maintainer. Les autres membres s’ajoutent dans GitLab.
<span data-where="hub">Votre espace de travail s’ouvre ensuite, en une minute environ.</span>
<span data-where="local">Ce parcours lit du code : la mission se mène ensuite sur votre poste, le hub n’ouvre pas d’espace de travail.</span></p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary" data-label-local="Créer le projet pour mon poste">Créer et ouvrir</button></div></fieldset>
<div class="nav"><button class="btn" type="button" data-prev>Retour</button><button class="btn primary" type="button" data-next>Continuer{icon("arrow")}</button></div>
</form></main>""", code, more=("documents.js",))

    def created_for_local(self, path: str, title: str) -> None:
        """Projet d'une mission à mener en local : lien GitLab, commande de clonage et marche à suivre."""
        web = f"{self.hub.gitlab}/{path}"
        steps = "".join(f"<li>{t}</li>" for t in (
            f"Récupérez le projet : <code>git clone {html.escape(web)}.git</code>",
            "Mettez le code à étudier dans son dossier <code>code/</code> (ou <code>infra/</code> pour l’infrastructure).",
            "Ouvrez le dossier avec votre agent (Claude Code, Copilot, OpenCode...) et demandez-lui de démarrer la mission.",
            "Poussez votre travail sur une branche : l’équipe le relit dans GitLab."))
        self.html("Projet créé", card(f"{html.escape(title)} : projet créé",
                                      '<p class="muted">Ce parcours lit du code : il se mène sur votre poste, pas dans un espace de '
                                      f'travail du hub.</p><ol class="small">{steps}</ol>',
                                      f'<a class="btn" href="/">Retour aux missions</a><a class="btn primary" href="{html.escape(web)}" '
                                      f'target="_blank" rel="noopener noreferrer">Ouvrir dans GitLab{icon("arrow")}</a>'))

    def where(self, value: str) -> str:
        """Où se mène une nature (« couche/nature ») : hub (session) ou local (le hub crée seulement le projet)."""
        layer, _, key = value.rpartition("/")
        return couches.where(self.hub.layers.get(layer or couches.default(self.hub.config), {}), key)

    def catalogue(self, groups_of: list, wanted: str | None) -> tuple[str, str]:
        """Catalogue des natures de toutes les couches : cartes à lancer dans le hub (recherche et filtres par famille),
        cartes à mener sur son poste (elles lisent du code), suites d'une mission existante (information seule)."""
        default = couches.default(self.hub.config)
        here, away, families = [], [], []
        values = [v for _, _, items in groups_of for v, _ in items]
        chosen = wanted if wanted in values else next((v for v in values if self.where(v) == "hub"), values[0])
        for name, title, items in groups_of:
            cards = self.hub.layers.get(name, {}).get("nature_cards") or {}
            for value, label in items:
                info = cards.get(value.rpartition("/")[2], {})
                family = info.get("family") or title
                if family not in families and info.get("where") != "local":
                    families.append(family)
                badge = (f'<span class="bmad">{html.escape(title)}</span>' if name != default
                         else f'<span class="fam">{html.escape(family)}</span>')
                local = info.get("where") == "local"
                if local:
                    badge = f'<span class="lockt">{icon("lock", 12)}Demande le code</span>'
                chips = "".join(f'<span class="chip2">{html.escape(info[k])}</span>' for k in ("steps", "deliverables") if info.get(k))
                text = f'<span class="muted small">{html.escape(info["description"])}</span>' if info.get("description") else ""
                how = ('<details class="why"><summary>Comment le mener en local ?</summary><span class="muted">Ce parcours lit le '
                       'code du projet ; un espace de travail du hub ne voit que le dépôt de la mission.</span><ol>'
                       '<li>Choisissez-le ici : le hub crée le projet dans GitLab, prêt à l’emploi.</li>'
                       '<li>Récupérez le projet sur votre poste avec votre code, puis ouvrez-le avec votre agent '
                       '(Claude Code, Copilot, OpenCode...).</li><li>Demandez à l’agent de démarrer : il suit les mêmes étapes.</li>'
                       '</ol></details>') if local else ""
                search = html.escape(f"{label} {family} {info.get('description', '')} {info.get('deliverables', '')}".lower())
                card = (f'<label class="nat{" off" if local else ""}" data-family="{html.escape(family)}" data-text="{search}">'
                        f'<input type="radio" name="nature" value="{html.escape(value)}" required data-where="{"local" if local else "hub"}"'
                        f'{" checked" if value == chosen else ""}><span class="top2"><span class="ico">{icon(info.get("icon", "layers"), 22)}</span>'
                        f'{badge}</span><b>{html.escape(label)}</b>{text}{f"<span class=meta2>{chips}</span>" if chips else ""}{how}</label>')
                (away if local else here).append(card)
        chips = "".join(f'<button type="button" class="chip" data-filter="{html.escape(f)}" aria-pressed="false">{html.escape(f)}</button>'
                        for f in families)
        tools = (f'<div class="bar3" data-catalog-tools><div class="find">{icon("search", 18)}<label class="sr" for="cherche">'
                 'Rechercher un parcours</label><input id="cherche" type="search" placeholder="Rechercher : appel d’offres, cloud, RGPD..."'
                 ' data-catalog-search></div><div class="chips" role="group" aria-label="Familles">'
                 f'<button type="button" class="chip" data-filter="" aria-pressed="true">Toutes</button>{chips}</div></div>'
                 if len(here) > 4 else "")
        out = (f'<p class="muted">{len(here)} parcours se lancent ici. L’agent suit leurs étapes, et vous pourrez en sauter.</p>'
               f'{tools}<div class="natures" data-catalog>{"".join(here)}</div>'
               '<p class="muted small" data-catalog-empty hidden>Aucun parcours ne correspond à votre recherche.</p>')
        if away:
            out += (f'<section class="local" aria-labelledby="poste"><h3 id="poste">{icon("laptop")} À mener sur votre poste '
                    f'<span class="count">{len(away)}</span></h3><p class="muted small">Ces parcours lisent le code d’une application. '
                    'Le hub crée leur projet ; le travail se fait ensuite en local.</p>'
                    f'<div class="natures">{"".join(away)}</div></section>')
        follow = {k: v for name in self.hub.layers for k, v in (self.hub.layers[name].get("follow_ups") or {}).items()}
        if follow:
            rows = "".join(f'<div class="it"><span class="ico">{icon(v.get("icon", "layers"), 20)}</span><div><b>{html.escape(v["label"])}</b>'
                           f'<div class="muted small">{html.escape(v["description"])}</div></div></div>' for v in follow.values())
            out += ('<section class="suites" aria-labelledby="suites"><h3 id="suites">Suites d’une mission existante</h3>'
                    '<p class="muted small">Elles reprennent une mission aux étapes validées : lancez-les depuis le menu '
                    f'« … » de sa carte.</p><div class="suite">{rows}</div></section>')
        return out, chosen

    def create_mission(self, login_id: str, login: dict, form: dict) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        values = {k: form.get(k, "") for k in ("titre", "groupe", "nature", "description")}
        values["exits"] = picked(self.hub.config, form)
        values["ephemere"] = form.get("ephemere") == "1"
        values["documents"] = joined(form) if self.scripted() else 0
        if values["ephemere"]:
            return self.create_ephemeral(login_id, login, values)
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
        self.hub.forget_missions(login["user"])
        if self.where(values["nature"]) == "local":  # parcours qui lit du code : projet créé, mission menée sur le poste
            return self.created_for_local(path, values["titre"].strip())
        self.open_session(path, login, kickoff={"title": values["titre"].strip(), "nature": values["nature"].rpartition("/")[2],
                                                "description": values["description"].strip()[:500],
                                                "project": path, "user": login["user"], "documents": values["documents"]})

    def create_ephemeral(self, login_id: str, login: dict, values: dict) -> None:
        """Mission éphémère : aucun projet GitLab ; la session s'ouvre sur un squelette neuf, à télécharger en zip."""
        try:
            if not (creation.ephemeral_enabled(self.hub.config) and self.hub.backend.can_ephemeral):
                raise creation.CreationError("missions éphémères non ouvertes sur ce hub")
            mission, layer, info = creation.ephemeral_mission(self.hub.config, login["user"], values["groupe"], values["titre"],
                                                              values["nature"], values["exits"])
        except creation.CreationError as error:
            audit("creation_refusee", user=login["user"], groupe=values["groupe"][:100], erreur=str(error)[:200], ephemere=True)
            return self.new_mission(login_id, login, values, f"Mission non créée : {error}", 400)
        op, _ = self.hub.open_later(mission, login["user"], layer, {
            "title": info["title"], "nature": info["nature"], "description": values["description"].strip()[:500],
            "user": login["user"], "ephemeral": True, "documents": values["documents"]}, ephemeral=info)
        audit("mission_ephemere", user=login["user"], mission=mission, groupe=info["group"], nature=info["nature"])
        self.redirect(f"/operations/{op.id}")

    def administration(self, login_id: str, login: dict) -> None:
        """Occupation du service (hub.admins) : toutes les sessions, sans leur contenu."""
        hub, records = self.hub, self.hub.backend.all()
        ops = {r["id"]: hub.operations.of_key("session:" + r["id"]) for r in records}
        token = f'<input type="hidden" name="csrf" value="{html.escape(hub.signer.token("csrf", login_id))}">'
        audit("administration", user=login["user"])
        self.html("Administration", administration.page(
            records, hub.costs(records), hub.backend.free(), token, hub.backend.can_sleep,
            {sid: op.label() + "…" for sid, op in ops.items() if op and not op.done}, set(hub.revoked), hub.days),
            bar=self.bar(login_id, login),
            notices=[n for n in (notice_of(op) for op in hub.operations.unannounced(login["user"], ("arreter",))) if n])

    def admin_pause(self, sid: str, login: dict) -> None:
        record = self.hub.backend.get(sid) if SID.match(sid) else None
        if not record or not self.hub.backend.can_sleep:
            return self.send(404, "session introuvable ou arrêt non pris en charge\n".encode())
        audit("pause_administrateur", user=login["user"], session=sid, owner=record["owner"])
        self.hub.stop_later(record, login["user"])
        self.redirect("/administration")

    def comments_page(self, sid: str, login_id: str, login: dict) -> None:
        """Commentaires d'une session : un relecteur en ajoute, le propriétaire les transmet à l'agent ou les écarte."""
        record = self.hub.backend.get(sid)
        owner = bool(record) and record["owner"] == login["user"]
        if not record or record.get("ephemeral") or not (owner and not self.hub.refusal(record, login["user"])
                                                        or self.hub.reader_ok(record, login["user"])):
            return self.fail("Session introuvable", "Cette session n'existe plus, ou vous n'y êtes pas invité.", 404)
        token = f'<input type="hidden" name="csrf" value="{html.escape(self.hub.signer.token("csrf", login_id))}">'
        act = lambda action, ids, label, kind="": (  # noqa: E731
            f'<form method="post" action="/sessions/{sid}/commentaires">{token}<input type="hidden" name="action" value="{action}">'
            f'<input type="hidden" name="ids" value="{html.escape(ids)}"><button class="btn small{kind}">{label}</button></form>')
        listed = self.hub.comments_of(record)
        marks = {commentaires.NEW: "", commentaires.SENT: "Transmis à l’agent", commentaires.DROPPED: "Écarté"}
        rows = []
        for c in reversed(listed or []):
            ident = str(c.get("id") or "")
            state = str(c.get("status") or "")
            todo = (f'<div class="actions">{act("transmettre", ident, "Transmettre à l’agent", " primary")}{act("ecarter", ident, "Écarter")}</div>'
                    if owner and state == commentaires.NEW else f'<div class="muted small">{marks.get(state, "")}</div>')
            stamp = c.get("time") if isinstance(c.get("time"), int) else 0
            rows.append(f'<article class="card"><div class="muted small">{html.escape(str(c.get("user") or "?"))} · {when(stamp)}</div>'
                        f'<p class="comment">{html.escape(str(c.get("text") or ""))}</p>{todo}</article>')
        new = [str(c.get("id")) for c in listed or [] if c.get("status") == commentaires.NEW]
        whole = act("transmettre", ",".join(new), f"Transmettre les {len(new)} nouveaux", " primary") if owner and len(new) > 1 else ""
        empty = ("La session est en pause ou démarre : ses commentaires s’affichent quand elle est active." if listed is None
                 else "Aucun commentaire pour l’instant.")
        write = "" if owner else (f"""<form method="post" action="/sessions/{sid}/commentaires" class="wizard-form">{token}
<input type="hidden" name="action" value="ajouter"><fieldset class="fields"><legend>Votre commentaire</legend>
<label for="texte" class="sr">Commentaire</label><textarea id="texte" name="texte" required maxlength="{commentaires.MAX_TEXT}" rows="4"
 placeholder="Ex. La reprise des données n’est pas chiffrée dans le lot 2"></textarea>
<span class="muted small">{html.escape(record["owner"])} le relit et décide de le transmettre à l’agent. Les autres relecteurs le voient aussi.</span></fieldset>
<div class="end"><button class="btn primary">Envoyer</button></div></form>""")
        self.html("Commentaires", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Commentaires des relecteurs</h1><p class="muted">{html.escape(self.title_of(record, login) or record["mission"])}</p></div>
{write}{whole}{"".join(rows) or f'<p class="muted">{empty}</p>'}</main>""", bar=self.bar(login_id, login),
                  notices=[n for n in (notice_of(op) for op in self.hub.operations.unannounced(login["user"], ("commentaire",))) if n])

    def comment(self, sid: str, login: dict, form: dict) -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        action, user = form.get("action", ""), login["user"]
        owner = bool(record) and record["owner"] == user
        if not record or record.get("ephemeral") or not (
                action == "ajouter" and self.hub.reader_ok(record, user)
                or action in ("transmettre", "ecarter") and owner and not self.hub.refusal(record, user)):
            audit("commentaire_refuse", user=user, session=sid)
            return self.send(403, "session introuvable ou action réservée\n".encode())
        ids = [i for i in form.get("ids", "").split(",") if i][:commentaires.MAX_COMMENTS]
        fields = {"user": user, "text": form.get("texte", "")} if action == "ajouter" else {"ids": ids}
        notice = {"ajouter": "Commentaire envoyé", "transmettre": "Transmis à l’agent", "ecarter": "Commentaire écarté"}[action]
        op, _ = self.hub.comment_later(record, user, action, notice, **fields)
        self.redirect(f"/operations/{op.id}")

    def pass_record(self, sid: str, login: dict) -> dict | None:
        record = self.own(sid, login)
        return record if record and not record.get("ephemeral") and not self.hub.refusal(record, login["user"]) else None

    def pass_page(self, sid: str, login_id: str, login: dict) -> None:
        record = self.pass_record(sid, login)
        if not record:
            return self.fail("Session introuvable", "Cette session n'existe plus, n'est pas la vôtre, ou n'est pas dans GitLab.", 404)
        self.html("Passer la main", passations.page(self.title_of(record, login) or record["mission"], sid,
                                                    html.escape(self.hub.signer.token("csrf", login_id)),
                                                    self.hub.passations.given(record["mission"], login["user"])), bar=self.bar(login_id, login))

    def pass_on(self, sid: str, login_id: str, login: dict, name: str, cancel: bool) -> None:
        """Le propriétaire passe la main à un collègue qui peut ouvrir une session sur la mission, ou annule."""
        record, name = self.pass_record(sid, login), name.strip().lstrip("@").lower()
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if cancel:
            try:
                self.hub.passations.drop(record["mission"], owner=login["user"])
            except relecteurs.StoreError as error:
                return self.fail("Passation non annulée", str(error), 503)
            return self.redirect(f"/sessions/{sid}/passation")
        if not relecteurs.USER.match(name) or name == login["user"].lower():
            return self.fail("Passation refusée", "Donnez le nom d'utilisateur GitLab d'une autre personne.", 400)
        refused = access.check(self.hub.config, record["mission"], name, write=True, action="start")
        if refused:
            return self.fail("Passation refusée", f"{name} ne peut pas travailler sur cette mission : {refused}", 403)
        if any(r["mission"] == record["mission"] and r["owner"].lower() == name for r in self.hub.backend.all()):
            return self.fail("Passation refusée", f"{name} a déjà une session sur cette mission. Son travail et le vôtre se rejoignent "
                             "dans GitLab, par vos demandes de fusion.", 409)
        op, _ = self.hub.pass_later(record, login["name"], name)
        self.redirect(f"/operations/{op.id}")

    def take_over(self, mission: str, owner: str, login: dict, refuse: bool) -> None:
        """Le collègue accepte la passation : sa session s'ouvre sur le travail publié ; ou il la refuse."""
        found = next((p for p in self.hub.passations.received(login["user"]) if (p["mission"], p["owner"]) == (mission, owner)), None)
        if not found:
            return self.fail("Passation introuvable", "Elle a été annulée ou a expiré.", 404)
        if any(r["mission"] == mission and r["owner"] == login["user"] for r in self.hub.backend.all()) and not refuse:
            return self.fail("Session déjà ouverte", "Vous avez déjà une session sur cette mission. Publiez son travail et supprimez-la, "
                             "puis reprenez la mission.", 409)
        try:
            if refuse:
                self.hub.passations.drop(mission, owner=owner, to=login["user"])
            else:
                self.hub.passations.accept(mission, owner, login["user"])
        except relecteurs.StoreError as error:
            return self.fail("Passation impossible", str(error), 503)
        audit("passation_refusee" if refuse else "passation_acceptee", user=login["user"], mission=mission, de=owner)
        return self.redirect("/") if refuse else self.open_session(mission, login)

    def follow_page(self, sid: str, login_id: str, login: dict) -> None:
        """Suites d'une mission : le choix et la demande ; l'agent vérifie ensuite que les étapes de départ sont validées."""
        record = self.own(sid, login)
        if record and self.hub.refusal(record, login["user"]):
            record = None
        follow = self.hub.layer_of(record).get("follow_ups") if record else None
        if not follow:
            return self.fail("Aucune suite", "Cette session n'existe plus, n'est pas la vôtre, ou sa méthode n'a pas de suite.", 404)
        title = self.title_of(record, login) or record["mission"]
        choices = "".join(f'<label class="check"><input type="radio" name="suite" value="{html.escape(k)}" required{" checked" if not i else ""}>'
                          f'<span><b>{html.escape(v["label"])}</b><br><span class="muted small">{html.escape(v["description"])}</span></span></label>'
                          for i, (k, v) in enumerate(follow.items()))
        steps = avancement.clean((self.hub.saves.get(sid) or {}).get("progress"))
        warn = ("" if any(i["done"] for i in steps) or not steps else '<p class="alert">Aucune étape de cette mission n’est encore '
                "validée : l’agent vous dira ce qui manque avant de commencer.</p>")
        self.html("Lancer une suite", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Lancer une suite</h1><p class="muted">{html.escape(title)}</p></div>{warn}
<form method="post" action="/sessions/{sid}/suite" class="wizard-form">
<input type="hidden" name="csrf" value="{html.escape(self.hub.signer.token("csrf", login_id))}">
<fieldset class="fields"><legend>Que voulez-vous faire ?</legend>{choices}
<label for="demande">Votre demande (facultative)</label><textarea id="demande" name="demande" maxlength="2000" rows="4"
 placeholder="Ex. Ajouter le paiement en trois fois, ou : présenter la solution au comité du 12"></textarea></fieldset>
<p class="muted small">Une nouvelle conversation s’ouvre dans votre espace. Le travail déjà fait ne change pas.</p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary">Lancer</button></div>
</form></main>""", bar=self.bar(login_id, login))

    def start_follow(self, sid: str, login: dict, form: dict) -> None:
        record = self.own(sid, login)
        if not record or form.get("suite") not in (self.hub.layer_of(record).get("follow_ups") or {}) or self.hub.refusal(record, login["user"]):
            return self.send(403, "session ou suite introuvable\n".encode())
        op, _ = self.hub.follow_later(record, form["suite"], self.title_of(record, login) or record["mission"], form.get("demande", ""))
        self.redirect(f"/operations/{op.id}")

    def ephemeral_record(self, sid: str, login: dict) -> dict | None:
        """Session éphémère de l'utilisateur, tant que le hub peut créer des missions ; None sinon."""
        record = self.own(sid, login)
        return record if record and record.get("ephemeral") and creation.enabled(self.hub.config) else None

    def keep_page(self, sid: str, login_id: str, login: dict) -> None:
        """Mission éphémère à enregistrer dans GitLab : nom, groupe et description du projet."""
        record = self.ephemeral_record(sid, login)
        if not record:
            return self.fail("Session introuvable", "Cette session n'existe plus, n'est pas la vôtre ou est déjà dans GitLab.", 404)
        info = record["ephemeral"]
        options = "".join(f'<option value="{html.escape(g)}"{" selected" if g == info["group"] else ""}>{html.escape(g)}</option>'
                          for g in creation.groups_for(self.hub.config, login["user"]))
        self.html("Enregistrer dans GitLab", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Enregistrer dans GitLab</h1></div>
<form method="post" action="/sessions/{sid}/gitlab" class="wizard-form">
<input type="hidden" name="csrf" value="{html.escape(self.hub.signer.token("csrf", login_id))}">
<p>Un projet privé est créé et votre travail y est envoyé, avec son historique. La mission n’est plus éphémère : elle n’est
plus supprimée après quelques jours, et l’équipe du groupe peut la voir.</p>
<fieldset class="fields"><legend>Projet GitLab</legend>
<label for="titre">Nom de la mission</label><input id="titre" name="titre" required minlength="3" maxlength="80" value="{html.escape(info["title"])}">
<label for="groupe">Groupe GitLab</label><select id="groupe" name="groupe">{options}</select>
<label for="description">Description (facultative)</label><textarea id="description" name="description" maxlength="500" rows="3"></textarea></fieldset>
<p class="muted small">La session redémarre à la fin, en une minute environ. La conversation et les fichiers sont gardés.</p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary">Enregistrer dans GitLab</button></div>
</form></main>""", bar=self.bar(login_id, login))

    def keep_mission(self, sid: str, login: dict, form: dict) -> None:
        record = self.ephemeral_record(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        op, _ = self.hub.adopt_later(record, form.get("groupe", ""), form.get("titre", ""), form.get("description", ""))
        self.redirect(f"/operations/{op.id}")

    def session_card(self, s: dict, title: str | None, csrf: str, cost: dict | None = None, pending: bool = False) -> str:
        """Carte d'une session de l'utilisateur ; action en cours : étape affichée, carte relue toutes les 2 s (htmx)."""
        sid, mission = s["id"], html.escape(s["mission"])
        state = self.hub.saves.get(sid)
        op = self.hub.operations.of_key("session:" + sid)
        running = bool(op and not op.done)
        simple = self.simple()
        temporary = bool(s.get("ephemeral"))
        kind, text = (ephemeral_state if temporary else save_state)(state, sid in self.hub.copying, simple)
        branch = self.hub.hub["backend"].get("branch_prefix", "session/") + s["owner"]
        todo = "" if temporary else remedy(state, branch, simple) if kind in ("err", "warn") or (kind == "muted" and sid not in self.hub.copying) else ""
        if running:
            kind, text, todo = "run", f"{op.label()}…", "L’action continue même si vous quittez la page."
        elif op and op.status == operations.FAILED and time.time() - op.finished < 600:
            kind, text, todo = "err", f"{VERBS.get(op.kind, 'Action')} impossible : {op.error}", plain(op.hint) if simple else op.hint
        todo = f'<div class="hint">{html.escape(todo)}</div>' if todo else ""
        mark = '<span class="spinner" aria-hidden="true"></span>' if kind == "run" else icon(kind)
        badge = ""
        if "awake" in s:
            badge = (f'<span class="badge on">{"Actif" if simple else "Active"}</span>' if s["awake"]
                     else f'<span class="badge">{"En pause" if simple else "En veille"}</span>')
        token = f'<input type="hidden" name="csrf" value="{csrf}">'
        act = f'hx-target="#s-{sid}" hx-swap="outerHTML" hx-disabled-elt="find button"'
        stop = ""
        if s.get("awake") and self.hub.backend.can_sleep:  # sinon mise à zéro par la plateforme
            stop = (f'<form method="post" action="/sessions/{sid}/arreter" hx-post="/sessions/{sid}/arreter" {act}>{token}'
                    f'<button>{icon("pause")}<span>{"Mettre en pause" if simple else "Arrêter"}<small>'
                    f'{"Reprise à la prochaine entrée" if temporary else "Envoie puis met en pause" if simple else "Publie puis arrête"} ; l’espace est gardé</small></span></button></form>')
        follow = (f'<a href="/sessions/{sid}/suite">{icon("refresh")}<span>Lancer une suite<small>Évolution, restitution... dans une nouvelle '
                  'conversation</small></span></a>' if self.hub.layer_of(s).get("follow_ups") else "")
        if not temporary:
            follow += (f'<a href="/sessions/{sid}/passation">{icon("arrow")}<span>Passer la main<small>Un collègue reprend la mission, avec un '
                       'résumé de l’agent</small></span></a>')
        comments = (state or {}).get("comments")
        comments = comments if isinstance(comments, int) and not isinstance(comments, bool) and comments > 0 else 0
        remarks = (f'<div class="status warn">{icon("comment")}<div><a href="/sessions/{sid}/commentaires">{comments} commentaire'
                   f'{"s" if comments > 1 else ""} de relecteur à lire</a></div></div>' if comments else "")
        if self.hub.readers.of(sid):
            follow += (f'<a href="/sessions/{sid}/commentaires">{icon("comment")}<span>Commentaires<small>Remarques des relecteurs, à '
                       'transmettre à l’agent</small></span></a>')
        link = self.hub.merge_request_url(s["mission"], state)
        review = (f'<a href="{html.escape(link)}" target="_blank" rel="noopener noreferrer">{icon("merge", 14)}'
                  f'Demande de fusion !{int(state["merge_request"])}</a>' if link else "")
        used = s.get("last_used") or s["created"]
        days = self.hub.days(s)
        left = used + days * 86400 - time.time()
        expiry = (f'<div class="expire">{icon("clock", 14)}Supprimée {when(used + days * 86400)} si elle reste inutilisée</div>'
                  if temporary or left < 7 * 86400 else "")
        confirm = ""
        if op and op.status == operations.CONFIRM:
            post = f'<form method="post" action="/sessions/{sid}/supprimer" hx-post="/sessions/{sid}/supprimer" {act}>{token}'
            confirm = (f'<div class="confirm" role="alert"><div><b>Supprimer cette session ?</b></div>'
                       f'<p class="small">Le travail non publié sur GitLab sera perdu si vous supprimez sans publier '
                       f'({html.escape(op.error)}). Ce qui est déjà publié reste sur la branche {html.escape(branch)}.</p>'
                       f'<div class="actions"><form method="post" action="/sessions/{sid}/garder" hx-post="/sessions/{sid}/garder" {act}>'
                       f'{token}<button class="btn small">Garder la session</button></form>'
                       f'{post}<button class="btn small">Publier puis supprimer</button></form>'
                       f'{post}<input type="hidden" name="confirmer" value="1"><button class="btn small danger">Supprimer sans publier'
                       '</button></form></div></div>')
            if temporary:
                confirm = (f'<div class="confirm" role="alert"><div><b>Supprimer cette mission éphémère ?</b></div>'
                           f'<p class="small">Elle n’est pas dans GitLab : ce que vous n’avez pas téléchargé sera perdu '
                           f'({html.escape(op.error)}).</p>'
                           f'<div class="actions"><form method="post" action="/sessions/{sid}/garder" hx-post="/sessions/{sid}/garder" {act}>'
                           f'{token}<button class="btn small">Garder la session</button></form>'
                           f'<a class="btn small" href="/entrer/{sid}?page=fichiers">Télécharger d’abord</a>'
                           f'{post}<input type="hidden" name="confirmer" value="1"><button class="btn small danger">Supprimer définitivement'
                           '</button></form></div></div>')
        poll = f' hx-get="/sessions/{sid}/carte" hx-trigger="every 2s" hx-swap="outerHTML"' if running else ""
        costs = skeleton(f"cs-{sid}") if pending else f'<div id="cs-{sid}">{budget_line(cost)}</div>'
        disabled = " disabled" if running else ""
        meta = (f'<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span>'
                f'<span>{icon("branch", 14)}{html.escape(branch)}</span>{review}</div>')
        about = ""
        if simple:  # branche, demande de fusion et coût repliés : l'essentiel reste visible
            about = (f'<details class="tech"><summary>Détails techniques</summary>{costs}{meta}</details>')
            costs, meta = "", f'<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span></div>'
            if kind in ("ok", "warn"):
                text_tip = tip("<b>Envoyer</b> : vos changements partent dans GitLab, sur votre copie de la mission, et une "
                               "demande de validation est ouverte pour l’équipe. Rien n’est perdu en attendant.", "Qu’est-ce qu’envoyer ?")
            else:
                text_tip = ""
        else:
            text_tip = ""
        if temporary:
            text_tip = ""
            costs = costs or (skeleton(f"cs-{sid}") if pending else f'<div id="cs-{sid}">{budget_line(cost)}</div>')
            about, meta = "", f'<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span></div>'
        mr = " ; une demande de fusion GitLab est ouverte ou mise à jour" if self.hub.hub.get("merge_requests", True) else ""
        send = (("Envoyer", "Envoyer dans GitLab", "Note pour l’équipe",
                 f"Vos changements partent dans GitLab{' et une demande de validation est ouverte pour l’équipe' if mr else ''}.")
                if simple else ("Publier", "Publier sur GitLab", "Message du commit",
                                f"Utilisé s’il y a des changements à publier sur {html.escape(branch)}{mr}."))
        save = (f'''<a class="btn" href="/entrer/{sid}?page=fichiers" title="Page des fichiers, bouton Projet complet">{icon("download")}Télécharger</a>'''
                + (f'<a class="btn" href="/sessions/{sid}/gitlab">{icon("upload")}Enregistrer dans GitLab</a>'
                   if creation.enabled(self.hub.config) else "")
                if temporary else f"""<details class="pop" data-tour="publier"><summary class="btn">{icon("upload")}{send[0]}{icon("chevron", 14)}</summary>
<div class="panel"><form method="post" action="/sessions/{sid}/publier" hx-post="/sessions/{sid}/publier" {act}>{token}
<label for="m-{sid}">{send[2]} <span class="muted">(facultatif)</span></label>
<input id="m-{sid}" name="message" maxlength="200" placeholder="Ex. Revue du lot 2 terminée">
<span class="muted small">{send[3]}</span>
<button class="btn primary"{disabled}>{send[1]}</button></form></div></details>
{readers_pop(self.hub.readers.of(sid), sid, token)}""")
        mission = "Mission éphémère · sans GitLab" if temporary else mission
        return f"""<article class="card session{" busy" if running else ""}" id="s-{sid}"{poll} aria-busy="{"true" if running else "false"}"><div class="row"><div class="ident">{tile(title or s["mission"]) if temporary else tile(s["mission"])}<div>
<div class="title">{html.escape(title or s["mission"])}</div><div class="muted small">{mission}</div></div></div>{badge}</div>
{progress_lines(avancement.clean((state or {}).get("progress")))}
<div class="status {kind}" role="status">{mark}<div><div>{html.escape(text)}{text_tip}</div>{todo}</div></div>{remarks}{confirm}
{costs}{meta}{expiry}
<div class="actions"><a class="btn primary" href="/entrer/{sid}" data-tour="entrer">{"Continuer" if simple else "Entrer"}{icon("arrow")}</a>
{save}
<details class="pop" data-tour="plus"><summary class="btn icon" aria-label="Autres actions" title="Autres actions">{icon("more")}</summary>
<div class="panel menu">{follow}{stop}<form method="post" action="/sessions/{sid}/supprimer" hx-post="/sessions/{sid}/supprimer" {act}>{token}<button class="danger-item"{disabled}>{icon("trash")}
<span>Supprimer<small>Supprime la session et son espace</small></span></button></form></div></details></div>
{about}</article>"""

    def reader_card(self, s: dict, title: str | None) -> str:
        """Session d'un autre où l'utilisateur est relecteur invité."""
        return f"""<article class="card session"><div class="row"><div class="ident">{tile(s["mission"])}<div>
<div class="title">{html.escape(title or s["mission"])}</div><div class="muted small">{html.escape(s["mission"])} · session de {html.escape(s["owner"])}</div></div></div>
<span class="tag">Lecture seule</span></div>
<div class="actions"><a class="btn primary" href="/suivre/{s["id"]}">{icon("eye")}Suivre{icon("arrow")}</a>
<a class="btn" href="/sessions/{s["id"]}/commentaires">{icon("comment")}Commenter</a></div></article>"""

    def mission_row(self, m: dict, session: dict | None, others: list[str], csrf: str, progress: list[dict] | None = None,
                    cost: float | None = None, pending: tuple[bool, bool] = (False, False)) -> str:
        path = html.escape(m["path"])
        read_only = m.get("write") is False and not session
        if m.get("local") and not session:  # menée sur le poste : le projet GitLab, pas de session
            action = (f'<a class="btn outline" href="{html.escape(self.hub.gitlab)}/{path}" target="_blank" rel="noopener noreferrer">'
                      f'Ouvrir dans GitLab{icon("arrow")}</a>')
        elif session:
            action = f'<a class="btn primary" href="/entrer/{session["id"]}">{"Continuer" if self.simple() else "Reprendre"}{icon("arrow")}</a>'
        elif read_only:
            action = '<span class="muted small">Rôle Developer requis dans GitLab pour ouvrir une session</span>'
        else:
            action = (f'<form method="post" action="/sessions"><input type="hidden" name="csrf" value="{csrf}">'
                      f'<input type="hidden" name="mission" value="{path}"><button class="btn outline" data-tour="ouvrir">Ouvrir</button></form>')
        who = ""
        if others:
            faces = "".join(f'<span class="avatar small" title="{html.escape(o)}">{html.escape(initials(o))}</span>' for o in others[:4])
            label = ("Session ouverte par " if len(others) == 1 else "Sessions ouvertes par ") + ", ".join(others)
            who = f'<div class="who muted small"><span class="faces">{faces}</span><span>{html.escape(label)}</span></div>'
        steps = skeleton(slot("av", m["path"])) if pending[0] else f'<div id="{slot("av", m["path"])}">{progress_lines(progress)}</div>'
        costs = skeleton(slot("cm", m["path"])) if pending[1] else f'<div id="{slot("cm", m["path"])}">{cost_line(cost)}</div>'
        return f"""<div class="item"><div class="text">{tile(m["path"])}<div class="body"><div class="line"><span class="title">{html.escape(m["title"])}</span>
<span class="muted small">{path}</span>{'<span class="tag">Lecture seule</span>' if read_only else ""}{'<span class="tag">Sur votre poste</span>' if m.get("local") else ""}</div>
{f'<div class="muted">{html.escape(m["description"])}</div>' if m.get("description") else ""}{steps}{who}{self.exits_line(m)}{costs}</div></div>
<div class="go">{action}</div></div>"""

    # -- sorties par domaine (egress) --------------------------------------------------------------
    def exit_fields(self, chosen: list[str], bare: bool = False) -> str:
        """Cases des entrées du catalogue de sorties (formulaire de création, page des sorties) ; bare : sans le cadre
        ni sa légende (étape de l'assistant de création, qui a les siens)."""
        catalog = (self.hub.config.get("egress") or {}).get("catalog", {})
        if not catalog:
            return ""
        boxes = "".join(
            f'<label class="check"><input type="checkbox" name="sortie-{html.escape(key)}" value="1"'
            f'{" checked" if key in chosen else ""}><span><b>{html.escape(e["label"])}</b>'
            f'{" · porte seule" if e.get("scope") == "porte" else ""}<br><span class="muted small">'
            f'{html.escape(", ".join(e["domains"]))}{(" · " + html.escape(e["description"])) if e.get("description") else ""}'
            f'</span></span></label>' for key, e in catalog.items())
        intro = ('<p class="muted small">Domaines que les sessions de la mission peuvent joindre, en plus de GitLab et des '
                 f'modèles. Aucune par défaut.</p>{boxes}')
        return intro if bare else f'<fieldset class="exits"><legend>Sorties autorisées</legend>{intro}</fieldset>'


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
        self.hub.forget_missions()  # choix de sorties affiché sur la ligne de la mission, pour tous
        self.redirect("/")

    def open_session(self, mission: str, login: dict, kickoff: dict | None = None) -> None:
        mission = mission.strip().strip("/")
        try:
            known = bool(mission) and self.hub.known(mission)
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.fail("Mission inconnue", "Cette mission n'existe pas ou ne vous est pas ouverte dans GitLab.", 404)
        row = next((m for m in self.hub.missions(login)[0] if m["path"] == mission), {})
        if row.get("local"):  # mission qui lit du code : menée sur le poste, jamais dans une session du hub
            audit("session_refusee", user=login["user"], mission=mission, raison="mission-locale")
            return self.fail("Mission à mener sur votre poste", "Cette mission lit du code : récupérez son projet GitLab "
                             "sur votre poste et ouvrez-le avec votre agent.", 409)
        refused = access.check(self.hub.config, mission, login["user"], write=True, action="start")
        if refused:
            audit("session_refusee", user=login["user"], mission=mission)
            return self.fail("Accès refusé", refused, 403)
        info = self.hub.config["missions"].get(mission, {})
        layer = self.hub.layers.get(info.get("layer") or couches.default(self.hub.config))
        if layer is None:
            return self.fail("Méthode inconnue", f"La couche « {info.get('layer')} » de cette mission n'est pas installée sur le hub.", 503)
        try:
            existing = next((r for r in self.hub.backend.all() if r["mission"] == mission and r["owner"] == login["user"]), None)
        except BACKEND_ERRORS:
            existing = None
        if existing:  # session déjà là : entrée directe (sorties remises au choix actuel de la mission)
            audit("session_ouverte", user=login["user"], mission=mission, session=existing["id"], couche=layer["id"])
            self.hub.restore(existing)
            self.hub.apply_egress(existing, login["user"])
            if kickoff:
                with self.hub.lock:
                    self.hub.kickoffs[existing["id"]] = kickoff
            return self.redirect(self.hub.session_url(existing["id"]) + "/_hub/entrer?ticket="
                                 + self.hub.ticket(existing["id"], login))
        op, _ = self.hub.open_later(mission, login["user"], layer, kickoff)  # création : suivie sur /operations/<id>
        self.redirect(f"/operations/{op.id}")

    def enter(self, sid: str, login: dict, page: str = "") -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not record or record["owner"] != login["user"]:
            audit("entree_refusee", user=login["user"], session=sid)
            return self.fail("Session introuvable", "Cette session n'existe plus ou n'est pas la vôtre.", 403)
        try:  # mission découverte dans GitLab : absente de la configuration après un redémarrage du hub
            known = bool(record.get("ephemeral")) or self.hub.known(record["mission"])
        except (PermissionError, OSError, ValueError):
            known = False
        if not known:
            return self.fail("Mission inconnue", "Cette mission n'existe plus ou ne vous est pas ouverte dans GitLab.", 404)
        refused = self.hub.refusal(record, login["user"])
        if refused:
            audit("entree_refusee", user=login["user"], session=sid, mission=record["mission"])
            return self.fail("Accès refusé", refused, 403)
        self.hub.restore(record)
        problem = self.hub.apply_egress(record, login["user"])
        if problem:
            return self.fail("Session non ouverte", problem, 503)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login)
                      + (f"&page={page}" if page in ENTRY_PAGES else ""))

    def follow(self, sid: str, login: dict) -> None:
        """Relecteur invité : entrée en lecture seule (conversation et fichiers), jamais l'interface d'OpenCode."""
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not self.hub.reader_ok(record, login["user"]):
            audit("relecture_refusee", user=login["user"], session=sid)
            return self.fail("Lecture impossible", "Vous n'êtes pas (ou plus) invité à relire cette session, ou GitLab "
                             "ne vous ouvre plus la mission.", 403)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login, relecteurs.READER))

    def invite(self, sid: str, login: dict, name: str, remove: bool) -> None:
        """Le propriétaire invite (ou retire) un relecteur : utilisateur GitLab qui peut voir la mission."""
        record = self.own(sid, login)
        name = name.strip().lstrip("@").lower()
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if record.get("ephemeral"):
            return self.fail("Relecteur refusé", "Une mission éphémère n'a pas de relecteur : elle n'est pas dans GitLab.", 400)
        if not relecteurs.USER.match(name) or name == login["user"]:
            return self.fail("Relecteur refusé", "Donnez le nom d'utilisateur GitLab d'une autre personne.", 400)
        if remove:
            try:
                self.hub.readers.remove(sid, name)
            except relecteurs.StoreError as error:
                audit("relecteur_echec", user=login["user"], session=sid, erreur=str(error)[:200])
                return self.fail("Relecteur non retiré", "Le hub n'a pas pu enregistrer le retrait. Réessayez plus tard ; "
                                 "si cela persiste, prévenez l'administrateur.", 503)
            audit("relecteur_retire", user=login["user"], session=sid, relecteur=name)
            return self.redirect("/")
        refused = access.check(self.hub.config, record["mission"], name, write=False)
        if refused:
            return self.fail("Relecteur refusé", f"{name} ne peut pas voir cette mission dans GitLab : {refused}", 403)
        try:
            self.hub.readers.add(sid, name)
        except ValueError as error:
            return self.fail("Relecteur refusé", str(error), 400)
        except relecteurs.StoreError as error:
            audit("relecteur_echec", user=login["user"], session=sid, erreur=str(error)[:200])
            return self.fail("Relecteur non invité", "Le hub n'a pas pu enregistrer l'invitation. Réessayez plus tard ; "
                             "si cela persiste, prévenez l'administrateur.", 503)
        audit("relecteur_invite", user=login["user"], session=sid, relecteur=name, mission=record["mission"])
        self.redirect("/")

    def own(self, sid: str, login: dict) -> dict | None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        return record if record and record["owner"] == login["user"] else None

    def after_action(self, record: dict, op: operations.Operation, created: bool, login_id: str, login: dict) -> None:
        """Réponse d'une action lancée : carte de la session (htmx, suivie en direct), sinon retour à l'accueil."""
        if not self.htmx():
            return self.redirect("/")
        headers = [] if created else [("HX-Trigger", json.dumps({"toast": {
            "message": f"Une action est déjà en cours sur cette session : {op.label().lower()}.", "kind": "warn"}}))]  # en-tête : ASCII
        self.fragment(self.session_card(record, self.title_of(record, login), html.escape(self.hub.signer.token("csrf", login_id))),
                      headers=headers)

    def title_of(self, record: dict, login: dict) -> str | None:
        if record.get("ephemeral"):
            return record["ephemeral"]["title"]
        rows, _ = self.hub.missions(login)
        return next((m["title"] for m in rows if m["path"] == record["mission"]), None)

    def publish_session(self, sid: str, login_id: str, login: dict, message: str = "") -> None:
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if record.get("ephemeral"):
            return self.fail("Rien à publier", "Une mission éphémère n'est pas dans GitLab : enregistrez-la dans GitLab depuis "
                             "sa carte, ou téléchargez le projet complet.", 400)
        op, created = self.hub.publish_later(record, message)
        self.after_action(record, op, created, login_id, login)

    def stop_session(self, sid: str, login_id: str, login: dict) -> None:
        record = self.own(sid, login)
        if not record or not self.hub.backend.can_sleep:
            return self.send(403 if not record else 404, "session introuvable ou arrêt non pris en charge\n".encode())
        op, created = self.hub.stop_later(record, login["user"])
        self.after_action(record, op, created, login_id, login)

    def delete_session(self, sid: str, login_id: str, login: dict, confirmed: bool) -> None:
        """Supprime la session et son espace ; publie d'abord, et demande confirmation si du travail serait perdu."""
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        op, created = self.hub.delete_later(record, login["user"], confirmed)
        self.after_action(record, op, created, login_id, login)

    def keep_session(self, sid: str, login_id: str, login: dict) -> None:
        """Garder la session (suppression à confirmer abandonnée)."""
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        self.hub.operations.dismiss("session:" + sid)
        if not self.htmx():
            return self.redirect("/")
        self.fragment(self.session_card(record, self.title_of(record, login), html.escape(self.hub.signer.token("csrf", login_id))))

    def card_fragment(self, sid: str, login_id: str, login: dict) -> None:
        """Carte relue par htmx pendant une action ; à la fin, notification du résultat (une fois)."""
        op = self.hub.operations.of_key("session:" + sid)
        record = self.own(sid, login)
        headers = []
        if op and op.done and op.owner == login["user"] and not op.announced:
            op.announced = True
            notice = notice_of(op)
            if notice:
                headers.append(("HX-Trigger", json.dumps({"toast": notice})))
        if not record:  # session supprimée : la page est relue (compteurs, listes)
            return self.fragment("", headers=[*headers, ("HX-Refresh", "true")] if op else headers)
        self.fragment(self.session_card(record, self.title_of(record, login), html.escape(self.hub.signer.token("csrf", login_id))),
                      headers=headers)

    def operation_state(self, op_id: str, login: dict) -> None:
        """Ouverture d'une session suivie par documents.js : identifiant de la session, ou erreur."""
        op = self.hub.operations.get(op_id, login["user"])
        if not op or op.kind != "ouvrir":
            return self.json(404, {"error": "action introuvable"})
        if op.status == operations.FAILED:
            op.announced = True
            return self.json(200, {"error": op.error})
        return self.json(200, {"sid": op.result.get("sid", "") if op.done else "", "step": op.label()})

    def documents(self, sid: str, login_id: str, login: dict, name: str) -> None:
        """Documents joints à la création : session prête à les recevoir (GET), puis un document relayé en flux vers sa
        porte (PUT), sans copie dans le hub. Mêmes contrôles de nom, de type et de taille que le dépôt dans la session."""
        record = self.own(sid, login)
        put = self.command == "PUT"
        origin = self.headers.get("Origin")
        if put and (origin and origin.rstrip("/") != self.hub.url or not hmac.compare_digest(
                self.headers.get("X-Myskills-Csrf") or "", self.hub.signer.token("csrf", login_id))):
            record = None
        if not record or sid in self.hub.revoked or self.hub.refusal(record, login["user"]):
            self.close_connection = True  # corps non lu
            return self.json(403, {"error": "session introuvable ou fermée"})
        if not put:
            state = self.hub.gate(record, "GET", "/_gate/etat", 10) or {}
            if not state.get("ready") and sid not in self.hub.copying:
                threading.Thread(target=self.hub.prepare, args=(record,), daemon=True).start()
            problem = "" if state.get("ready") else state.get("error") if state.get("stage") else demarrage.TROUBLES.get(
                self.hub.backend.trouble(sid), ("", ""))[1]
            return self.json(200, {"ready": bool(state.get("ready")), "problem": problem or ""})
        self.record = record
        self.hub.seen[sid] = time.time()
        target = self.hub.backend.upstream(record)
        self.path = "/_myskills/api/depot?nom=" + quote(name[:300], safe="")
        audit("depot_creation", user=login["user"], session=sid)
        relay.forward(self, target["url"], {
            relay.HEADER: relay.sign(target["key"], "PUT", (urlparse(target["url"]).path.rstrip("/") + self.path) or "/"),
            relecteurs.ROLE_HEADER: relecteurs.OWNER, "X-Forwarded-Host": urlparse(self.hub.url).netloc, "X-Myskills-Depot": "1"},
            keep_cookie=lambda cookie: False, keep_set_cookie=lambda value: False)

    def operation_page(self, op_id: str, login: dict, partial: bool) -> None:
        """Suivi d'une action (ouverture d'une session, Déconnecter) : étapes relues par htmx toutes les secondes ;
        à la fin, vers la session (ouverture) ou l'accueil ; échec affiché avec la marche à suivre."""
        op = self.hub.operations.get(op_id, login["user"])
        if not op:
            if partial:
                return self.fragment("", headers=[("HX-Redirect", "/")])
            return self.fail("Action introuvable", "Cette action est terminée depuis longtemps ou n'est pas la vôtre.", 404)
        if op.status == operations.DONE or op.status == operations.CONFIRM:
            target = f"/sessions/{op.sid}/commentaires" if op.kind == "commentaire" else "/"
            if op.kind in ("ouvrir", "suite") and op.result.get("sid"):
                sid = op.result["sid"]
                target = self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login)
            if partial:
                return self.fragment("", headers=[("HX-Redirect", target)])
            return self.redirect(target)
        if op.status == operations.FAILED and partial:
            return self.fragment("", headers=[("HX-Refresh", "true")])
        titles = {"ouvrir": f"Ouverture de la session {op.mission}",
                  "quitter": "Publication et arrêt de la session" if PUBLICATION in op.steps else "Arrêt de la session",
                  "arreter": "Arrêt de la session", "publier": "Publication", "supprimer": "Suppression de la session",
                  "enregistrer": "Enregistrement dans GitLab", "suite": "Lancement de la suite", "commentaire": "Envoi des commentaires",
                  "passer": "Passation"}
        if op.status == operations.FAILED:
            op.announced = True
            retry = (f'<form method="post" action="/sessions"><input type="hidden" name="csrf" value="'
                     f'{html.escape(self.hub.signer.token("csrf", self.hub.who(self.headers.get("Cookie"))[0] or ""))}">'
                     f'<input type="hidden" name="mission" value="{html.escape(op.mission)}"><button class="btn primary">Réessayer</button></form>'
                     if op.kind == "ouvrir" and not op.ephemeral else
                     '<a class="btn primary" href="/missions/nouvelle">Recommencer</a>' if op.kind == "ouvrir" else
                     f'<a class="btn primary" href="/sessions/{op.sid}/{RETRY[op.kind]}">Recommencer</a>'
                     if op.kind in RETRY else
                     (f'<a class="btn primary" href="/entrer/{op.sid}">Entrer dans la session</a>' if op.kind != "supprimer" else ""))
            return self.html("Missions", card(html.escape(f"{VERBS.get(op.kind, 'Action')} impossible"),
                                              f'<p class="alert">{html.escape(op.error)}</p>'
                                              + (f'<p>{html.escape(op.hint)}</p>' if op.hint else "")
                                              + operation_steps(op.steps, op.index, False),
                                              f'{retry}<a class="btn" href="/">Retour aux missions</a>'), 503)
        steps = (f'<div id="etapes" hx-get="/operations/{op.id}/etat" hx-trigger="every 1s" hx-swap="outerHTML">'
                 f'{operation_steps(op.steps, op.index, False)}</div>')
        if partial:
            return self.fragment(steps)
        usual = (" Comptez quelques secondes, puis une minute environ pour le démarrage de la session." if op.kind == "ouvrir"
                 else " Vous pouvez quitter cette page : l’action continue.")
        self.html("Missions", f"""<main class="op"><div class="card" aria-live="polite"><div class="lead"><span class="spinner" aria-hidden="true"></span>
<h1>{html.escape(titles.get(op.kind, "Action en cours"))}</h1></div>
<p class="muted">{html.escape(usual.strip())}</p>{steps}
<div class="actions"><a class="btn" href="/">Retour aux missions</a></div></div></main>""")

    # -- hôte d'une session -------------------------------------------------------------------
    def session(self, sid: str) -> None:
        url = urlparse(self.path)
        if url.path == "/sw.js":  # avant le cookie : la mise à jour d'un service worker déjà installé doit l'atteindre
            return self.send(200, SW_KILL, "text/javascript; charset=utf-8",
                             [("Content-Security-Policy", "default-src 'none'"), ("Service-Worker-Allowed", "/")])
        record = self.hub.backend.get(sid)
        if url.path == "/_hub/entrer":
            user, role, login_id = self.hub.take_ticket(parse_qs(url.query).get("ticket", [""])[0], sid)
            reader = role == relecteurs.READER
            if not user or not record or (not self.hub.reader_ok(record, user) if reader else record["owner"] != user):
                audit("ticket_refuse", session=sid)
                return self.send(403, "ticket invalide ou expiré\n".encode())
            cookie = self.hub.session_cookie(sid, user, login_id, reader)
            audit("entree_relecteur" if reader else "entree", user=user, session=sid, mission=record["mission"])
            if reader:  # lecture de la conversation, jamais l'interface d'OpenCode
                return self.redirect("/_myskills/lecture", [cookie])
            threading.Thread(target=self.hub.prepare, args=(record,), daemon=True).start()  # copie ou publication
            target = ENTRY_PAGES.get((parse_qs(url.query).get("page") or [""])[0], "/")
            return self.redirect(target, [cookie])
        data = self.hub.signer.read("session", self.hub.read_cookie(self.headers.get("Cookie"), "msk_s"))
        if data and data.get("l") in self.hub.closed:  # déconnecté du hub : la session aussi
            data = None
        if sid in self.hub.revoked:
            return self.send(403, "session fermée : droit d'écriture retiré dans GitLab\n".encode())
        if url.path.startswith("/_gate/"):  # appels de la porte : réservés au hub, jamais relayés pour le navigateur
            return self.send(404, "inconnu\n".encode())
        if data and data.get("r") == relecteurs.READER and data.get("s") == sid:
            return self.read_only(record, data, url.path)
        if not data or data.get("s") != sid or not record or record["owner"] != data.get("u"):
            if self.command == "GET" and "text/html" in (self.headers.get("Accept") or "") and record:
                return self.redirect(f"{self.hub.url}/entrer/{sid}")
            return self.send(401, "session : connexion requise\n".encode())
        if url.path == "/_hub/quitter":
            return self.leave(record)
        if url.path == "/_hub/activite" and self.command == "GET":  # onglet de la session : pas un usage, voir activity
            self.hub.watched[sid] = time.time()
            return self.send(200, json.dumps(self.hub.activity(record) if record.get("awake", True) else {"busy": False, "review": False}).encode(),
                             "application/json", self.hub.renewed_cookie(record, data))
        self.relay(record, data)

    def read_only(self, record: dict | None, data: dict, path: str) -> None:
        """Relecteur : invitation et droit de lecture revus à chaque requête, lectures de la liste fermée seulement."""
        user = data.get("u", "")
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
        self.relay(record, data, reader=True)

    def leave(self, record: dict) -> None:
        """Déconnecter (bouton ajouté par la porte) : requête du script de la page, même origine, en-tête propre.

        Répond tout de suite avec la page de suivi de l'action, au hub : publication, puis mise en veille (backend
        qui sait l'endormir : kubernetes). L'espace reste sur ses volumes ; la session redémarre à la prochaine entrée."""
        origin = self.headers.get("Origin")
        if (self.command != "POST" or self.headers.get("X-Myskills-Quitter") != "1"
                or (origin and urlparse(origin).netloc != self.headers.get("Host", ""))):
            return self.send(403, "déconnexion refusée : bouton de la session attendu\n".encode())
        op, _ = self.hub.stop_later(record, record["owner"], leaving=True)  # suivie sur la page de l'action, au hub
        self.send(200, json.dumps({"next": f"{self.hub.url}/operations/{op.id}"}, ensure_ascii=False).encode(),
                  "application/json; charset=utf-8", [("Set-Cookie", self.hub.cookie("msk_s", "", 0))])

    def relay(self, record: dict, data: dict, reader: bool = False) -> None:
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
        # Recherche web : choix de la mission relu maintenant (un topic retiré la coupe). L'en-tête part toujours, à 0
        # ailleurs : celui du navigateur ne passe jamais, quelle que soit l'écriture du chemin.
        opened = self.path.startswith(recherche_web.API) and not reader and self.hub.web_opened(record["mission"])
        headers[recherche_web.HEADER] = "1" if opened else "0"
        if target.get("password"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"opencode:{target['password']}".encode()).decode()
        if target.get("key"):
            path = (urlparse(target["url"]).path.rstrip("/") + self.path) or "/"
            headers[relay.HEADER] = relay.sign(target["key"], self.command, path)
        ours = self.hub.prefix + "msk"
        with self.hub.lock:
            self.hub.flows[self] = (data.get("l", ""), record["id"])
        try:
            if data.get("l") in self.hub.closed or record["id"] in self.hub.revoked:  # fermée depuis le contrôle du cookie
                self.close_connection = True
                return self.send(401, "session : connexion requise\n".encode())
            relay.forward(self, target["url"], headers, keep_cookie=lambda name: not name.startswith(ours),
                          keep_set_cookie=lambda value: not value.lstrip().startswith(ours),
                          extra=self.hub.renewed_cookie(record, data))
        finally:
            with self.hub.lock:
                self.hub.flows.pop(self, None)

    def unreachable(self, error: OSError) -> None:
        """Session injoignable (création ou démarrage à froid) : page qui se recharge pour le navigateur."""
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            sid, now = getattr(self, "record", {}).get("id", ""), time.time()
            first, last = self.hub.waking.get(sid, (now, now))
            if now - last > 60:  # attente précédente finie : nouveau démarrage
                first = now
            self.hub.waking[sid] = (first, now)
            blocked = self.hub.backend.trouble(sid) if now - first >= 10 else ""  # démarrage normal : rien à demander
            body = page("Session", card(
                "Votre session démarre",
                f'<p class="muted">{html.escape(demarrage.elapsed(now - first))}. {html.escape(demarrage.USUAL)} '
                "Cette page se recharge toute seule et ouvre la mission dès qu'elle est prête.</p>"
                + demarrage.trouble(blocked)
                + demarrage.steps("conteneur", ephemeral=bool(getattr(self, "record", {}).get("ephemeral"))),
                f'<a class="btn" href="{html.escape(self.hub.url)}/">Retour aux missions</a>'),
                home=self.hub.url + "/", scripts=False).replace(b"<head>", b'<head><meta http-equiv="refresh" content="5">', 1)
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
    if (config.get("creation") or {}).get("ephemeral") and not backends.backend_class(hub["backend"]["kind"]).can_ephemeral:
        errors.append(f"creation/ephemeral : backend {hub['backend']['kind']} sans missions éphémères (kubernetes attendu)")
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
    if hub.get("lease") and hub["backend"]["kind"] != "kubernetes":
        errors.append("hub/lease : deux exemplaires du hub seulement avec le backend kubernetes")
    errors += administration.problems(hub) + egress.problems(config)[0] + recherche_web.problems(config)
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
    parser.add_argument("--metrics-port", type=int, default=0, help="port des mesures Prometheus, /metrics (défaut : aucun)")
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
    problem = hub.readers.writable()
    if problem:  # invitations impossibles : refusé au démarrage plutôt qu'en erreur au premier clic
        print(json.dumps(report("serve", errors=[problem]), ensure_ascii=False))
        return 1
    handler = type("BoundHandler", (Handler,), {"hub": hub})
    server = ThreadingHTTPServer((args.host or "127.0.0.1", args.port), handler)
    server.daemon_threads = True
    stop = threading.Event()
    lease = hub.backend.lease(config["hub"]["lease"]) if config["hub"].get("lease") else None

    def begin() -> None:
        """Hub actif : état repris, puis contrôles périodiques ; avec un bail, attendu d'abord et renouvelé ensuite."""
        if lease and not lease.wait(stop):
            return
        hub.recall()
        hub.oauth.changed = hub.keep
        hub.swept = time.time()
        hub.active_hub = True
        for loop in (hub.sweeper, hub.keeper):
            threading.Thread(target=loop, args=(stop,), daemon=True).start()
        if lease:  # bail perdu : arrêt net, sans rien écrire, l'autre exemplaire a peut-être déjà le relais
            lease.keep(stop, lambda: os._exit(1))
    hub.active_hub = lease is None
    if args.metrics_port:
        mesures.serve(hub, args.host or "127.0.0.1", args.metrics_port)
    holding = threading.Thread(target=begin, daemon=True)
    holding.start()
    if not lease:
        holding.join()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    print(json.dumps({"listening": f"http://{args.host or '127.0.0.1'}:{server.server_port}"}), file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    if hub.active_hub:
        left = hub.operations.drain(DRAIN_SECONDS)
        hub.keep()
        audit("hub_arrete", actions_coupees=left)
    stop.set()
    if lease:
        holding.join(2 * bail.CALL_SECONDS + 1)
        lease.release()
    print(json.dumps(report("serve", url=config["hub"]["url"], sessions=len(hub.backend.all())), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
