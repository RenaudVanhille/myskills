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
Ce fichier garde les routes (ROUTES, Handler) et le cycle de vie des sessions (Hub) ; les pages sont dans lib/pages/,
un module par sujet que Handler réunit, la connexion GitLab et les valeurs signées dans lib/oauth.py, le gabarit et
les fragments HTML dans lib/hub_pages.py, les backends dans lib/backends.py. Bibliothèque standard seulement.

    uv run deploy/remote-mission/service/scripts/hub_server.py serve --config hub.json [--host H] [--port P]
    uv run deploy/remote-mission/service/scripts/hub_server.py check --config hub.json
"""

import argparse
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
from typing import NamedTuple
from urllib.parse import parse_qs, quote, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(2, str(HERE.parents[3] / "shared" / "scripts"))
import access  # noqa: E402
import avancement  # noqa: E402
import budget  # noqa: E402
import telemetrie  # noqa: E402
import backends  # noqa: E402
import administration  # noqa: E402
import bail  # noqa: E402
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
import operations  # noqa: E402
from hub_pages import card, glossary, remedy  # noqa: E402
from pages.accueil import Accueil  # noqa: E402
from pages.actions import Actions  # noqa: E402
from pages.cartes import Cartes  # noqa: E402
from pages.commun import BACKEND_ERRORS, MODES, PUBLICATION, audit  # noqa: E402
from pages.equipe import Equipe  # noqa: E402
from pages.hote import Hote  # noqa: E402
from pages.nouvelle import Nouvelle  # noqa: E402
from pages.occupation import Occupation  # noqa: E402
from pages.sorties import Sorties  # noqa: E402
from pages.suites import Suites  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

MAX_FORM = 10_000
TICKET_SECONDS = 60
MISSIONS_FRESH, MISSIONS_STALE = 20, 600  # cache des missions de l'accueil (secondes)
DRAIN_SECONDS = 45  # arrêt du hub : délai laissé aux actions en cours (terminationGracePeriodSeconds du chart : 60)
VEILLE, SUPPRESSION = "Mise en veille de la session", "Suppression de l’espace"
PROJET, ENVOI, RATTACHEMENT = "Création du projet GitLab", "Envoi du travail dans GitLab", "Redémarrage de la session"
REVEIL, CONVERSATION, COMMENTAIRE = "Démarrage de la session", "Ouverture de la conversation", "Envoi des commentaires"
SORTIES, BUDGET, CREATION = "Sorties de la session", "Budget LLM de la session", "Création de l’espace de travail"
ACTIVITY_SECONDS = 4  # activité des sessions relue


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

    def reachable(self, mission: str) -> bool:
        """known, sans exception : GitLab injoignable ou accès refusé, la mission ne s'ouvre pas."""
        try:
            return bool(mission) and self.known(mission)
        except (PermissionError, OSError, ValueError):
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


def can_write(project: dict, level: int) -> bool | None:
    """Droit d'écriture lu dans la liste des projets GitLab (permissions) ; None si GitLab ne le dit pas."""
    perms = project.get("permissions")
    if not isinstance(perms, dict):
        return None
    return max((perms.get(k) or {}).get("access_level", 0) for k in ("project_access", "group_access")) >= level


class Handler(Accueil, Cartes, Nouvelle, Occupation, Equipe, Suites, Sorties, Actions, Hote, BaseHTTPRequestHandler):
    """Une demande au hub : aiguillage et connexion ; les réponses viennent des pages (lib/pages/)."""

    protocol_version = "HTTP/1.1"
    hub: Hub

    def log_message(self, *args):
        pass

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
        for method, pattern, answer in PUBLIC:
            found = pattern.fullmatch(url.path) if method == self.command else None
            if found:
                return answer(self, url)
        login_id, login = self.hub.who(self.headers.get("Cookie"))
        if login is None:
            if self.command == "GET" and (url.path in ("/", "") or url.path.startswith("/entrer/")):
                return self.html("Missions", card(
                    "Vos missions", '<p class="muted">Connectez-vous avec votre compte GitLab pour retrouver vos missions '
                    "et vos sessions. Seules les missions que GitLab vous ouvre apparaissent.</p>",
                    '<a class="btn primary" href="/connexion">Se connecter avec GitLab</a>'))
            return self.send(401, "connexion requise\n".encode())
        form = self.form(login_id) if self.command == "POST" else {}
        if form is None:
            return self.send(403, "requête refusée (origine ou jeton du formulaire)\n".encode())
        for method, pattern, answer in ROUTES:
            found = pattern.fullmatch(url.path) if method == self.command else None
            if found:
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                return answer(self, Ask(login_id, login, found[1] if pattern.groups else "", query, form))
        return self.send(404, "inconnu\n".encode())

    def signed_in(self, url) -> None:
        """Retour de GitLab : cookie du hub, ou raison du refus."""
        query, seconds = parse_qs(url.query), 3600 * self.hub.hub.get("login_hours", 8)
        login, error = self.hub.oauth.finish(query.get("code", [""])[0], query.get("state", [""])[0])
        if not login:
            return self.html("Connexion", card("Connexion impossible", f'<p class="muted">{html.escape(error)}</p>',
                                               '<a class="btn primary" href="/connexion">Réessayer</a>'), 400)
        self.redirect("/", [("Set-Cookie", self.hub.cookie("msk", self.hub.signer.sign("hub", {"l": login}, seconds), seconds))])

    def sign_out(self, login_id: str, login: dict) -> None:
        self.hub.oauth.forget(login_id)
        audit("deconnexion", user=login["user"])
        self.redirect("/", [("Set-Cookie", self.hub.cookie("msk", "", 0))])

    def set_mode(self, mode: str) -> None:
        self.redirect("/", [("Set-Cookie", self.hub.cookie("mode", mode if mode in MODES else MODES[0], 400 * 86400))])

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

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = lambda self: self.dispatch()


class Ask(NamedTuple):
    """Demande d'un utilisateur connecté : sid, partie variable de l'adresse ; query et form, première valeur de chaque champ."""
    login_id: str
    login: dict
    sid: str
    query: dict
    form: dict


def route(method: str, path: str, answer) -> tuple:
    """Adresse du hub : SID, identifiant bien formé d'une session ; ID, un segment quelconque (contrôlé par la page)."""
    return method, re.compile(path.replace("SID", "([a-f0-9]{32})").replace("ID", "([^/]+)")), answer


# Sans connexion, puis utilisateur connecté (POST : formulaire déjà contrôlé, Handler.form).
PUBLIC = [
    route("GET", "/_static/.*", lambda h, url: h.static(url.path)),
    route("GET", "/sante", lambda h, url: h.send(200, b'{"ok":true}', "application/json")),
    route("GET", "/connexion", lambda h, url: h.redirect(h.hub.oauth.start())),
    route("GET", "/oauth/callback", lambda h, url: h.signed_in(url)),
]
ROUTES = [
    route("GET", "/", lambda h, a: h.home(a.login_id, a.login, a.query)),
    route("GET", "/accueil/activite", lambda h, a: h.activity(a.login)),
    route("GET", "/accueil/details", lambda h, a: h.home_details(a.login_id, a.login, a.query)),
    route("GET", "/aide", lambda h, a: h.html("Aide", glossary(), bar=h.bar(a.login_id, a.login))),
    route("POST", "/mode", lambda h, a: h.set_mode(a.form.get("mode", ""))),
    route("POST", "/deconnexion", lambda h, a: h.sign_out(a.login_id, a.login)),
    route("GET", "/administration", lambda h, a: h.administration(a.login_id, a.login)),
    route("POST", "/administration/pause", lambda h, a: h.admin_pause(a.form.get("session", ""), a.login)),
    route("GET", "/missions/nouvelle", lambda h, a: h.new_mission(a.login_id, a.login)),
    route("POST", "/missions", lambda h, a: h.create_mission(a.login_id, a.login, a.form)),
    route("GET", "/missions/sorties", lambda h, a: h.exits_page(a.login_id, a.login, a.query.get("mission", ""))),
    route("POST", "/missions/sorties", lambda h, a: h.save_exits(a.login_id, a.login, a.form)),
    route("GET", "/entrer/ID(?:/.*)?", lambda h, a: h.enter(a.sid, a.login, a.query.get("page", ""))),
    route("GET", "/suivre/ID(?:/.*)?", lambda h, a: h.follow(a.sid, a.login)),
    route("GET", "/operations/ID", lambda h, a: h.operation_page(a.sid, a.login, partial=False)),
    route("GET", "/operations/ID/etat", lambda h, a: h.operation_page(a.sid, a.login, partial=True)),
    route("GET", "/operations/ID/json", lambda h, a: h.operation_state(a.sid, a.login)),
    route("POST", "/passations", lambda h, a: h.take_over(a.form.get("mission", ""), a.form.get("de", ""), a.login, a.form.get("refuser") == "1")),
    route("POST", "/sessions", lambda h, a: h.open_session(a.form.get("mission", ""), a.login)),
    route("GET", "/sessions/SID/carte", lambda h, a: h.card_fragment(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/publier", lambda h, a: h.publish_session(a.sid, a.login_id, a.login, a.form.get("message", ""))),
    route("POST", "/sessions/ID/arreter", lambda h, a: h.stop_session(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/supprimer", lambda h, a: h.delete_session(a.sid, a.login_id, a.login, a.form.get("confirmer") == "1")),
    route("POST", "/sessions/ID/garder", lambda h, a: h.keep_session(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/relecteurs", lambda h, a: h.invite(a.sid, a.login, a.form.get("nom", ""), a.form.get("retirer") == "1")),
    route("GET", "/sessions/SID/commentaires", lambda h, a: h.comments_page(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/commentaires", lambda h, a: h.comment(a.sid, a.login, a.form)),
    route("GET", "/sessions/SID/passation", lambda h, a: h.pass_page(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/passation", lambda h, a: h.pass_on(a.sid, a.login_id, a.login, a.form.get("nom", ""), a.form.get("annuler") == "1")),
    route("GET", "/sessions/SID/suite", lambda h, a: h.follow_page(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/suite", lambda h, a: h.start_follow(a.sid, a.login, a.form)),
    route("GET", "/sessions/SID/gitlab", lambda h, a: h.keep_page(a.sid, a.login_id, a.login)),
    route("POST", "/sessions/ID/gitlab", lambda h, a: h.keep_mission(a.sid, a.login, a.form)),
    route("GET", "/sessions/SID/documents", lambda h, a: h.documents(a.sid, a.login_id, a.login, a.query.get("nom", ""))),
    route("PUT", "/sessions/SID/documents", lambda h, a: h.documents(a.sid, a.login_id, a.login, a.query.get("nom", ""))),
]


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
