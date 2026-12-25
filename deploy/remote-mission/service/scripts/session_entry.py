# /// script
# requires-python = ">=3.10"
# ///
"""Point d'entrée d'une session : espace de travail persistant, OpenCode web, porte signée, publication.

Lancé dans le conteneur de la session (un Deployment Kubernetes par session, créé par le hub).
L'espace de la session vit sur deux volumes persistants (Azure Files), gardés quand le conteneur
s'arrête : WORKSPACE (fichiers de la mission, conversation d'OpenCode, accessibles à l'agent) et
GIT_STATE (historique git, réservé à la porte). Au retour de l'utilisateur, tout est là.

1. Copie : la première fois, la mission est clonée avec le jeton de l'utilisateur que le hub
   passe dans l'appel signé POST /_gate/synchro ; la branche de la session est reprise de GitLab
   ou créée depuis MISSION_BASE. Ensuite, l'espace est repris tel quel, sans GitLab.
2. OpenCode web écoute sur 127.0.0.1 seulement, avec son mot de passe, sous le compte AGENT_USER
   quand la porte tourne en root : l'agent ne lit ni la clé de la session ni l'état git
   (crochets, configuration ignorés et coupés par la porte). Skills, agents et configuration
   d'OpenCode sont dans un dossier de la porte (OPENCODE_CONFIG_DIR), en lecture seule pour l'agent :
   il ne peut pas s'y donner d'autres droits. Sans root (AGENT_LAUNCH, pod à deux conteneurs), la porte
   tourne sous son propre compte, seule avec la clé de la session, l'état git et le jeton de l'appel en cours ;
   elle écrit le lancement d'OpenCode (commande, dossier, variables) dans ce dossier partagé, en lecture seule
   pour l'agent, et agent_entry.py le lance dans le conteneur de l'agent (même réseau du pod).
3. La porte écoute sur PORT : toute requête sans signature valide du hub (clé SESSION_KEY,
   lib/relay.py) est refusée ; sinon elle est relayée vers OpenCode web, mot de passe ajouté. Les
   fonctions qui sortiraient de la mission ou la modifieraient hors de l'agent sont refusées (403,
   lib/opencode_routes.py) : terminal, commandes shell, identifiants et appairage, écriture de
   fichiers ou de configuration, dossier ou fichier hors de l'espace, règles de permission élargies.
4. Commits locaux : dès que les fichiers ne bougent plus depuis QUIET_SECONDS (vérifiés toutes les
   WATCH_SECONDS), au plus tard AUTOSAVE_SECONDS après le premier changement, et à l'arrêt
   (SIGTERM). Une réponse de l'agent donne un commit ; rien ne part sur le réseau.
5. Publication : POST /_gate/synchro (signé, corps couvert par son empreinte, jeton de
   l'utilisateur, nom et courriel de l'auteur) valide, fusionne la branche de GitLab si elle a
   avancé (IDE local) et pousse ; en cas de conflit, le travail part sur une branche de secours
   (session/<utilisateur>-secours-<date>), rien n'est écrasé. Le jeton ne sert qu'à cet appel :
   jamais écrit, jamais dans l'environnement de l'agent. Publier depuis le hub ouvre aussi une demande
   de fusion GitLab vers la branche de base (options de push, sans autre droit que write_repository).
   Mission éphémère (MISSION_EPHEMERAL) : ni copie, ni jeton, ni publication ; la porte pose le squelette de la
   mission et note l'état téléchargé par « Projet complet », pour prévenir avant la suppression.
6. Entrée : / mène à la dernière conversation de la mission, panneau des fichiers ouvert (une fois
   par navigateur, /_myskills/entree.js). Sans conversation, la porte en ouvre une avec l'agent de
   démarrage de la couche (orientation pour myskills) : démarrage d'une mission créée depuis le hub (formulaire passé par la
   première synchro, kickoff) ou reprise d'une mission existante (mission.json). Une fois par session.
7. Fichiers : /_myskills/fichiers montre les fichiers de la mission (Markdown mis en forme, schémas
   Mermaid, images, PDF ; lecture seule) et dépose des documents dans le dossier des documents de la
   mission (fichier nouveau seulement, extensions de documents, UPLOAD_MAX_MB). Deux boutons, Aperçu
   et Déposer, sont ajoutés aux pages d'OpenCode (/_myskills/static/barre.js). « Livrables validés » donne une archive
   zip des fichiers des étapes validées, dans leur version validée, lue dans l'historique git (lib/livrables.py) ;
   « Projet complet », tous les fichiers de la mission, pour les reprendre sur le poste (lib/projet.py). Les fichiers ajoutés,
   changés ou supprimés (dépôt, scripts des skills) sont signalés au panneau des fichiers d'OpenCode
   par des événements ajoutés au flux /api/event (lib/arbre.py).
8. Photos d'étape (lib/photos.py) : commits nommés de l'historique de la porte, pris par le bouton
   « Prendre une photo » de la page des fichiers, à chaque validation d'étape (journal.py) ou à la demande
   de l'utilisateur dans la conversation (mission.py photo), demandés par l'agent dans le dossier
   MYSKILLS_PHOTO_INBOX ; « Revenir à cette photo » remet la mission dans son état par un nouveau
   commit, refusé tant que l'agent travaille.

Variables : SESSION_KEY, OPENCODE_SERVER_PASSWORD, MISSION_REPO (ou MISSION_EPHEMERAL=1 et MISSION_NAME), MISSION_BRANCH, MISSION_BASE
(défaut : main), WORKSPACE (/workspace), GIT_STATE (/var/lib/myskills-git), AGENT_USER (porte en root) ou
AGENT_LAUNCH (porte sans root, dossier partagé avec le conteneur de l'agent), PORT (8080),
OPENCODE_PORT (4096), OPENCODE_COMMAND (opencode serve --hostname 127.0.0.1 --port {port}, OpenCode 2.x),
WATCH_SECONDS (5), QUIET_SECONDS (20), AUTOSAVE_SECONDS (300), SESSION_LAYER (couche de l'image, défaut : myskills ;
layers/<id>/layer.json : skills, consignes, commandes du shell, démarrage), SKILLS_SOURCE (/opt/myskills : skills
de la couche myskills copiés pour OpenCode à chaque démarrage), KICKOFF_AGENT (agent du démarrage, défaut : celui
de la couche), SKILLS_MODELS (modèles par niveau, install.py --models),
VIEWER_LIBS (/opt/myskills-viewer : marked, DOMPurify, Mermaid), UPLOAD_MAX_MB (50), LLM_TELEMETRY
(facultative, posée par le hub : en-têtes de suivi et traces LiteLLM Lens vers LiteLLM, lib/telemetrie.py),
LENS_PLUGIN (/opt/litellm-lens-opencode), WEB_SEARCH (facultative, posée par le hub : modèle et bornes de la
recherche web validée par l'utilisateur, lib/recherche_web.py).

Ce fichier garde les routes de la porte (Gate) et le lancement ; le git de la porte est dans lib/repo.py,
les gardes (fichiers rendus à l'agent, configuration du projet neutralisée) dans lib/gardes.py.

    uv run deploy/remote-mission/service/scripts/session_entry.py serve
"""

import argparse
import base64
import hashlib
import hmac
import html
import http.client
import io
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import arbre  # noqa: E402
import commentaires  # noqa: E402
import demarrage  # noqa: E402
import couches  # noqa: E402
import creation  # noqa: E402
import ecriture  # noqa: E402
import egress  # noqa: E402
import livrables  # noqa: E402
import llm_relay  # noqa: E402
import messages  # noqa: E402
import lecture  # noqa: E402
import relay  # noqa: E402
import recherche_web  # noqa: E402
import relecteurs  # noqa: E402
import revue  # noqa: E402
import vault_graphe  # noqa: E402
import vault_nav  # noqa: E402
import vault_notes  # noqa: E402
from fichiers import Files, FilesError  # noqa: E402
import opencode_routes  # noqa: E402
import photos  # noqa: E402
import projet  # noqa: E402
import telemetrie  # noqa: E402
from gardes import (LAUNCH_ENV, PROJECT_CONFIG, chmod_nofollow, give, guard, guards_intact,  # noqa: E402,F401
                    hand_over)
from repo import Repo, log, own_state, state_unsafe  # noqa: E402

BRANCH = re.compile(r"^[A-Za-z0-9][\w./-]{0,300}$")  # branche GitLab reçue du hub
REQUIRED = ("SESSION_KEY", "OPENCODE_SERVER_PASSWORD", "MISSION_REPO", "MISSION_BRANCH")
GATE_ONLY = ("SESSION_KEY", "GIT_DIR", "GIT_WORK_TREE", "GIT_STATE")  # jamais transmis à l'agent
# Pod à deux conteneurs sans root (AGENT_LAUNCH) : la porte décrit le lancement d'OpenCode dans ce dossier partagé
# (lecture seule pour l'agent), agent_entry.py le lance dans le conteneur de l'agent. Réglages propres à la porte retirés.
LAUNCH_FILE = "launch.json"
SPLIT_ONLY = ("UV_NO_CACHE", LAUNCH_ENV)
MAX_BODY = 8192
DISCARD_MAX = 200 * 1024 * 1024  # corps d'une requête refusée : lu et jeté jusque-là
STATIC = HERE.parent / "static"
LIBS = {"marked.js": "marked.umd.js", "purify.js": "purify.min.js", "mermaid.js": "mermaid.min.js"}
# Placement du graphe des notes : copies exactes de static/vendor, servies en un fichier (d3-force après ses dépendances).
D3 = ("d3-dispatch-3.0.1.min.js", "d3-timer-3.0.1.min.js", "d3-quadtree-3.0.1.min.js", "d3-force-3.0.0.min.js")
KINDS = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8"}
BAR = b'<script src="/_myskills/static/barre.js" defer></script>'
PAGE_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "media-src 'self'; frame-src 'self'; connect-src 'self'; font-src 'self' data:; base-uri 'none'; form-action 'none'")


def load_assets() -> dict:
    """Pages et scripts des fichiers de la mission, lus une fois au démarrage (root) : l'agent ne peut pas les changer.

    Bibliothèques d'aperçu (marked, DOMPurify, Mermaid) depuis VIEWER_LIBS, versions épinglées dans l'image."""
    assets = {}
    for path in STATIC.glob("*.*"):
        assets[path.name] = (path.read_bytes(), KINDS.get(path.suffix, "application/octet-stream"))
    assets["d3.js"] = (b"\n".join((STATIC / "vendor" / name).read_bytes() for name in D3), KINDS[".js"])
    libs = Path(os.environ.get("VIEWER_LIBS", "/opt/myskills-viewer"))
    for name, source in LIBS.items():
        if (libs / source).is_file():
            assets[name] = ((libs / source).read_bytes(), KINDS[".js"])
    return assets


ENTRY_JS = """(function () {
  // OpenCode 2.x : conversation à /server/<origine en base64>/session/<id>, panneau latéral ouvert sur les fichiers.
  var meta = function (name) { return document.querySelector('meta[name="' + name + '"]').content; };
  var chat = meta("myskills-chat"), dir = meta("myskills-dir");
  var b64 = function (text) { return btoa(unescape(encodeURIComponent(text))).replace(/=+$/, ""); };
  var path = "/server/" + b64(location.origin) + "/session/" + chat;
  try {
    var read = function (key, empty) { return JSON.parse(localStorage.getItem(key) || empty); };
    var tabs = read("opencode.window.browser.dat:tabs", "[]");
    if (!tabs.some(function (t) { return t.sessionId === chat; }))
      tabs.push({type: "session", server: location.origin, sessionId: chat});
    localStorage.setItem("opencode.window.browser.dat:tabs", JSON.stringify(tabs));
    var panes = read("opencode.window.browser.dat:tabs.panes", "{}"), pane = location.origin + "\\n" + path;
    var layout = read("opencode.global.dat:layout", "{}"), key = "local\\u0000" + b64(dir) + "/" + chat;
    layout.sessionTabs = layout.sessionTabs || {};
    if (!layout.sessionTabs[key]) {  // première entrée dans cette conversation : arborescence des fichiers
      panes[pane] = Object.assign({}, panes[pane], {review: true});
      layout.sessionTabs[key] = {all: ["file:open:myskills"], active: "file:open:myskills",
                                 selected: {side: "file:open:myskills"}};
    }
    localStorage.setItem("opencode.window.browser.dat:tabs.panes", JSON.stringify(panes));
    localStorage.setItem("opencode.global.dat:layout", JSON.stringify(layout));
  } catch (e) {}
  location.replace(path);
})();
"""


def current_layer() -> dict:
    """Couche de l'image (SESSION_LAYER, défaut : myskills) : skills, consignes, shell, démarrage (lib/couches.py)."""
    return couches.load(os.environ.get("SESSION_LAYER", couches.DEFAULT))


def kickoff_text(info: dict, layer: dict | None = None) -> str:
    """Premier message à l'agent : mission créée depuis le hub (formulaire) ou reprise, texte de la couche."""
    return couches.kickoff_text(layer or current_layer(), info)


def project_name() -> str:
    """Nom du projet GitLab de la mission (fin de MISSION_REPO), pour une mission sans mission.json ; mission
    éphémère : son titre."""
    return Path(urllib.parse.urlparse(os.environ.get("MISSION_REPO", "")).path).stem or os.environ.get("MISSION_NAME", "")


def ephemeral() -> bool:
    """Mission éphémère : sans projet GitLab, téléchargée en zip."""
    return os.environ.get("MISSION_EPHEMERAL") == "1"


def chat_id(value: str) -> str:
    """Identifiant d'une conversation gardé dans l'état (une adresse d'OpenCode 1.x se terminait par lui)."""
    return value.rsplit("/", 1)[-1]


def opencode_call(port: int, auth: str, method: str, path: str, body: dict | None, timeout: float = 90) -> tuple[int, object]:
    """Appel à l'API d'OpenCode ; la première requête attend la fin de son initialisation (une minute au plus)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers={
            "Authorization": auth, "Content-Type": "application/json", "Accept": "application/json"})
        response = conn.getresponse()
        data = response.read()
        return response.status, json.loads(data) if data.strip() else {}
    finally:
        conn.close()


class Gate(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    key: bytes = b""
    upstream = ""
    auth = ""
    repo: "Repo | None" = None
    start = None  # copie puis lancement d'OpenCode, au premier jeton reçu
    chat = None  # conversation neuve avec l'agent d'orientation : (titre, premier message) -> identifiant ou vide
    kickoff = None  # conversation de démarrage ou de reprise avec l'agent d'orientation
    assets: dict = {}
    upload_max = 50 * 1024 * 1024
    zipping = threading.Lock()  # une archive du projet à la fois : son fichier temporaire occupe /tmp
    web: "recherche_web.Search | None" = None  # recherche web validée par l'utilisateur (lib/recherche_web.py)
    bus: "arbre.Bus | None" = None  # événements de fichiers ajoutés au flux /api/event (panneau des fichiers)

    def log_message(self, *args):
        pass

    def handle_any(self) -> None:
        if self.path == "/_gate/sante" and self.command == "GET":
            return self.json(200, {"ok": True})
        if not relay.verify(self.key, self.headers.get(relay.HEADER), self.command, self.path):
            log("refus", path=self.path.split("?")[0][:80])
            return self.json(401, {"error": "signature du hub absente ou invalide"})
        if self.path == "/_gate/etat" and self.command == "GET":
            state = self.repo.status()  # busy : l'agent répond ; le hub n'endort pas la session en plein travail
            return self.json(200, {**state, "busy": bool(state["ready"]) and self.agent_busy(unknown=False)})
        if self.path.startswith("/_gate/synchro?h=") and self.command == "POST":
            return self.synchro()
        if self.path == "/_gate/commentaires" and self.command == "GET":
            return self.json(200, {**self.repo.status(), "listed": commentaires.listing(self.repo.state)})
        if self.path.startswith("/_gate/commentaires?h=") and self.command == "POST":
            return self.comments()
        if self.path.startswith("/_gate/conversation?h=") and self.command == "POST":
            return self.new_chat()
        if self.path.startswith("/_gate/"):
            return self.json(404, {"error": "inconnu"})
        if self.reader() and not relecteurs.allowed(self.command, self.path):  # rôle posé par le hub, signé avec lui
            log("refus_relecteur", path=self.path.split("?")[0][:80])
            return self.json(403, {"error": "lecture seule : action réservée au propriétaire de la session"})
        if not self.repo.ready.is_set():
            return self.waiting()
        if self.command == "GET" and self.path == "/_myskills/entree.js":
            return self.raw(200, ENTRY_JS.encode(), "text/javascript; charset=utf-8")
        if self.path.startswith("/_myskills/"):
            return self.mission_files()
        if not self.allowed():
            return None
        if self.command == "GET" and self.path == "/" and "text/html" in (self.headers.get("Accept") or ""):
            chat = self.last_chat()
            if chat:  # entrée : dernière conversation, fichiers visibles
                page = ('<!doctype html><html lang="fr"><head><meta charset="utf-8">'
                        f'<meta name="myskills-chat" content="{html.escape(chat)}">'
                        f'<meta name="myskills-dir" content="{html.escape(str(self.repo.work))}"><title>Mission</title>'
                        '<script src="/_myskills/entree.js"></script></head><body></body></html>')
                return self.raw(200, page.encode(), "text/html; charset=utf-8",
                                [("Content-Security-Policy", "default-src 'none'; script-src 'self'"),
                                 ("Cache-Control", "no-store")])
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            return self.opencode_page()
        if self.command == "GET" and self.bus is not None and arbre.EVENTS.match(self.path):
            return arbre.stream(self, self.upstream, {"Authorization": self.auth}, self.bus)
        relay.forward(self, self.upstream, {"Authorization": self.auth})
        self.rfile = self.stream

    def reader(self) -> bool:
        """Requête d'un relecteur invité (en-tête de rôle posé par le hub, celui du navigateur retiré)."""
        return self.headers.get(relecteurs.ROLE_HEADER) == relecteurs.READER

    def reading(self, args: dict) -> None:
        """Page de lecture : conversations de la mission et messages de celle choisie, en texte, sans script."""
        port, work = int(self.upstream.rsplit(":", 1)[1]), str(self.repo.work)
        try:
            code, answer = opencode_call(port, self.auth, "GET", "/api/session?directory=" + urllib.parse.quote(work), None, 30)
            listed = lecture.chats(answer if code == 200 else None, work)
            wanted = args.get("c", "")
            current = wanted if any(c["id"] == wanted for c in listed) else (listed[0]["id"] if listed else "")
            read = []
            if current:
                code, answer = opencode_call(port, self.auth, "GET", f"/api/session/{current}/message?limit=200&order=desc",
                                             None, 30)
                read = lecture.messages(answer if code == 200 else None)
        except (OSError, ValueError):
            return self.json(502, {"error": "conversations illisibles : OpenCode injoignable"})
        body = lecture.page(self.mission_name(), "", listed, current, read).encode("utf-8")
        return self.raw(200, body, "text/html; charset=utf-8",
                        [("Content-Security-Policy", lecture.CSP), ("Cache-Control", "no-store")])

    def transcript(self) -> str:
        """Conversations de la mission en Markdown ; vide si OpenCode ne répond pas ou s'il n'y en a aucune."""
        port, work = int(self.upstream.rsplit(":", 1)[1]), str(self.repo.work)

        def fetch(path: str) -> object:
            code, answer = opencode_call(port, self.auth, "GET", path, None, 30)
            if code != 200:
                raise OSError(f"code {code}")
            return answer
        try:
            listed = lecture.chats(fetch("/api/session?directory=" + urllib.parse.quote(work)), work)
            read = [(chat, lecture.all_messages(lambda query, chat=chat: fetch(f"/api/session/{chat['id']}/message?{query}")))
                    for chat in reversed(listed)]
        except (OSError, ValueError) as error:
            log("conversation_echec", erreur=str(error)[:200])
            return ""
        return lecture.markdown(self.mission_name() or project_name(), read, time.strftime("%d/%m/%Y à %H:%M")) if listed else ""

    def conversation(self) -> None:
        text = self.transcript()
        if not text:
            return self.json(404, {"error": "aucune conversation à exporter, ou agent injoignable"})
        log("conversation_exportee", taille=len(text))
        name = projet.stem(self.mission_name() or project_name()) + "-conversation.md"
        return self.raw(200, text.encode("utf-8"), "text/markdown; charset=utf-8", [
            ("Content-Disposition", f'attachment; filename="{name}"'), ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")])

    def allowed(self) -> bool:
        """Requête vers OpenCode admise (opencode_routes) ; le corps lu est rejoué pour le relais."""
        self.stream = self.rfile
        if self.headers.get("Transfer-Encoding"):
            self.json(411, {"error": "taille du corps attendue"})
            return False
        length = int(self.headers.get("Content-Length") or 0)
        if length > opencode_routes.MAX_BODY:
            self.discard(relay.Body(self.rfile, length))
            self.json(413, {"error": "corps trop gros"})
            return False
        body = self.rfile.read(length) if length else None
        if body is not None:
            self.rfile = io.BytesIO(body)
        reason = opencode_routes.refused(self.command, self.path, self.headers, body, str(self.repo.work))
        if reason:
            self.rfile = self.stream
            log("refus_opencode", path=self.path.split("?")[0][:80], raison=reason)
            self.json(403, {"error": reason})
            return False
        return True

    def mission_files(self) -> None:
        """Fichiers de la mission : page, scripts, arborescence, contenu (lecture seule) et dépôt de documents."""
        path, _, query = self.path.partition("?")
        files = Files(self.repo.work, self.repo.agent)
        args = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        try:
            if self.command == "GET" and path == "/_myskills/lecture":
                return self.reading(args)
            if path == recherche_web.API:
                return self.web_search(args)
            if self.command == "GET" and path in ("/_myskills/fichiers", "/_myskills/recherche"):
                body, kind = self.assets[path.rsplit("/", 1)[1] + ".html"]
                return self.raw(200, body, kind, [("Content-Security-Policy", PAGE_CSP), ("Cache-Control", "no-store")])
            if self.command == "GET" and path.startswith("/_myskills/static/") and path[18:] in self.assets:
                body, kind = self.assets[path[18:]]
                return self.raw(200, body, kind, [("Cache-Control", "private, max-age=300")])
            if self.command == "GET" and path == "/_myskills/api/arbre":
                return self.json(200, {"files": files.tree(), "documents": files.documents(), "mission": self.mission_name(),
                                       "max_mb": self.upload_max // (1024 * 1024),
                                       "preview": all(name in self.assets for name in LIBS), "lecture": self.reader(),
                                       "ephemere": self.repo.ephemeral})
            if self.command == "GET" and path == "/_myskills/api/fichier":
                body, kind, headers = files.read(args.get("f", ""))
                return self.raw(200, body, kind, [*headers, ("Cache-Control", "no-store")])
            if self.command == "GET" and path == "/_myskills/api/retroliens":  # vault : notes qui lient celle-ci
                target = args.get("f", "")
                files.resolve(target)
                return self.json(200, {"links": vault_nav.backlinks(files, target)})
            if self.command == "GET" and path == "/_myskills/api/tableau":  # vault : tableaux d'un fichier .base
                if not args.get("f", "").endswith(".base"):
                    raise FilesError(400, "fichier .base attendu")
                try:
                    return self.json(200, vault_nav.table(files, args["f"]))
                except vault_nav.Unsupported as error:
                    return self.json(422, {"error": f"tableau non pris en charge par l'aperçu ({error})"})
            if self.command == "GET" and path in ("/_myskills/api/notes", "/_myskills/api/cherche"):  # par type, dans le texte
                labels = vault_notes.labels(self.ontology())
                return self.json(200, vault_notes.listing(files, labels) if path.endswith("notes")
                                 else vault_notes.search(files, args.get("q", ""), labels))
            if self.command == "GET" and path == "/_myskills/api/graphe":  # liens autour d'une note
                files.resolve(args.get("f", ""))
                return self.json(200, vault_graphe.around(files, args["f"], self.ontology()))
            if self.command == "GET" and path == "/_myskills/api/reseau":  # vue graphe : toutes les notes
                return self.json(200, vault_graphe.network(files, self.ontology()))
            if self.command == "GET" and path == "/_myskills/api/carte":  # carte Obsidian
                if not args.get("f", "").endswith(".canvas"):
                    raise FilesError(400, "fichier .canvas attendu")
                try:
                    return self.json(200, vault_graphe.canvas(files, args["f"], self.ontology()))
                except vault_graphe.Unreadable as error:
                    return self.json(422, {"error": f"carte illisible ({error})"})
            if self.command == "PUT" and path == "/_myskills/api/depot":
                return self.upload(files, args)
            if self.command == "GET" and path == "/_myskills/api/livrables":  # archive des livrables validés
                return self.deliverables()
            if self.command == "GET" and path == "/_myskills/api/conversation":  # conversations en Markdown
                return self.conversation()
            if self.command == "GET" and path == "/_myskills/api/projet":  # archive de tous les fichiers
                return self.project()
            if self.command == "GET" and path == "/_myskills/api/photos":
                return self.json(200, {"photos": photos.listing(self.repo), "busy": self.agent_busy()})
            if self.command == "POST" and path in ("/_myskills/api/photo", "/_myskills/api/retour"):
                return self.photo(path.rsplit("/", 1)[1], args)
            if path == "/_myskills/api/revue" and self.command in ("GET", "POST"):  # étape à relire, avis transmis à l'agent
                return self.review(files)
            if self.command == "POST" and path == "/_myskills/api/message":  # bouton « Prévenir l'agent »
                return self.message(files)
        except FilesError as error:
            return self.json(error.code, {"error": str(error)})
        except OSError as error:
            log("fichiers_echec", erreur=type(error).__name__)
            return self.json(500, {"error": f"lecture ou écriture impossible ({type(error).__name__})"})
        return self.json(404, {"error": "inconnu"})

    @staticmethod
    def ontology() -> dict:
        """Ontologie du vault, dans la copie des skills de l'image (couche myskills)."""
        return vault_notes.ontology(Path(os.environ.get("SKILLS_SOURCE", "/opt/myskills")))

    def deliverables(self) -> None:
        """Archive zip des livrables validés, lue dans l'historique de la porte (lecture seule, rien n'est écrit)."""
        try:
            body, counts = livrables.archive(livrables.Git(self.repo.run), self.mission_name())
        except (RuntimeError, subprocess.SubprocessError) as error:
            log("livrables_echec", erreur=str(error)[:200])
            return self.json(500, {"error": "historique de la mission indisponible"})
        log("livrables", fichiers=counts["files"], ecartes=counts["skipped"], relecteur=self.reader())
        name = livrables.filename(self.mission_name())
        return self.raw(200, body, "application/zip", [("Content-Disposition", f'attachment; filename="{name}"'),
                                                       ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")])

    def project(self) -> None:
        """Archive zip de tous les fichiers de la mission : travail en cours enregistré, puis archive envoyée en flux."""
        if not self.zipping.acquire(timeout=2):  # l'archive d'avant, déjà reçue, finit d'être rangée
            return self.json(409, {"error": "un téléchargement du projet est déjà en cours : réessayez quand il sera fini"})
        try:
            with tempfile.TemporaryDirectory(prefix="myskills-projet-") as temp:
                target = Path(temp) / "projet.zip"
                try:
                    self.repo.commit("téléchargement du projet")
                    done = projet.archive(self.repo, self.mission_name() or project_name(), target,
                                          conversation=self.transcript())
                except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                    log("projet_echec", erreur=str(error)[:200])
                    return self.json(500, {"error": "archive du projet impossible"})
                name = projet.filename(self.mission_name() or project_name())
                self.send_response(200)
                for key, value in (("Content-Type", "application/zip"), ("Content-Disposition", f'attachment; filename="{name}"'),
                                   ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store"),
                                   ("Content-Length", str(target.stat().st_size))):
                    self.send_header(key, value)
                self.end_headers()
                try:
                    with target.open("rb") as source:
                        shutil.copyfileobj(source, self.wfile, 65536)
                    self.wfile.flush()
                except OSError:  # téléchargement abandonné
                    self.close_connection = True
                    return log("projet_abandonne")
                log("projet", fichiers=done["files"], ecartes=done["skipped"])
                if self.repo.ephemeral and done["full"]:
                    try:
                        self.repo.downloaded(done["commit"])
                    except RuntimeError as error:  # au pire, le hub demandera une confirmation de trop
                        log("projet_non_note", erreur=str(error)[:200])
        finally:
            self.zipping.release()

    def upload(self, files: Files, args: dict) -> None:
        """Dépôt d'un document : requête du script de la page (en-tête propre, même origine), corps de taille connue."""
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return self.json(411, {"error": "taille du fichier attendue"})
        length = int(self.headers.get("Content-Length") or 0)
        body = relay.Body(self.rfile, length)
        if not self.page_request("X-Myskills-Depot"):
            self.discard(body)
            return self.json(403, {"error": "dépôt refusé : envoyez les fichiers depuis la page de la mission"})
        try:
            path = files.store(args.get("nom", ""), args.get("dossier", ""), body, length, self.upload_max)
        except (FilesError, OSError):
            self.discard(body)
            raise
        log("depot", taille=length)
        if self.bus is not None:  # le document apparaît tout de suite dans le panneau des fichiers d'OpenCode
            self.bus.publish(arbre.payloads([(path, "add")], self.repo.work))
        return self.json(201, {"path": path})

    def discard(self, body: relay.Body) -> None:
        """Corps d'une requête refusée, lu et jeté avant la réponse : fermer la connexion pendant l'envoi le ferait
        échouer sans que l'appelant lise le motif. Au-delà de DISCARD_MAX, la connexion est fermée après la réponse."""
        left = DISCARD_MAX
        while left > 0 and (chunk := body.read(min(65536, left))):
            left -= len(chunk)
        if body.left:
            self.close_connection = True

    def page_request(self, header: str) -> bool:
        """Requête du script de la page (en-tête propre, même origine) : pas d'une autre page du navigateur."""
        origin = self.headers.get("Origin")
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        return self.headers.get(header) == "1" and not (origin and urllib.parse.urlparse(origin).netloc != host)

    def agent_busy(self, unknown: bool = True) -> bool:
        """L'agent travaille (une conversation de la session est en cours) ; OpenCode injoignable : unknown (oui par
        défaut, par prudence)."""
        try:
            code, answer = opencode_call(int(self.upstream.rsplit(":", 1)[1]), self.auth, "GET", "/api/session/active", None, 10)
        except (OSError, ValueError):
            return unknown
        return bool(answer.get("data")) if code == 200 and isinstance(answer, dict) else unknown

    def photo(self, action: str, args: dict) -> None:
        """Prendre une photo (nom) ou revenir à une photo (id), depuis la page des fichiers."""
        if not self.page_request("X-Myskills-Photo"):
            return self.json(403, {"error": "refusé : utilisez la page des fichiers de la mission"})
        try:
            if action == "photo":
                name = photos.clean(args.get("nom", "")) or time.strftime("%d/%m/%Y %H:%M", time.localtime())
                photo_id = photos.take(self.repo, f"photo : {name}", "photo")
                log("photo", type="photo", source="utilisateur")
                return self.json(201, {"id": photo_id})
            if self.agent_busy():
                return self.json(409, {"error": "l'agent travaille : attendez la fin de sa réponse, puis revenez à la photo"})
            photo, changed = photos.restore(self.repo, args.get("id", ""))
        except ValueError as error:
            return self.json(404, {"error": str(error)})
        except RuntimeError as error:
            log("photo_echec", erreur=str(error)[:200])
            return self.json(500, {"error": "historique de la mission indisponible"})
        hand_over(self.repo)
        if self.bus is not None and changed:
            self.bus.publish(arbre.payloads(changed, self.repo.work))
        log("retour_photo", fichiers=len(changed))
        return self.json(200, {"label": photo["label"], "changed": len(changed)})

    def page_body(self, header: str) -> bytes | None:
        """Corps d'une demande du script de la page ; None une fois le refus envoyé."""
        length = int(self.headers.get("Content-Length") or 0)
        if not self.page_request(header) or not 0 < length <= messages.MAX_BODY:
            self.discard(relay.Body(self.rfile, length))
            self.json(403, {"error": "refusé : utilisez la page des fichiers de la mission"})
            return None
        return self.rfile.read(length)

    def message(self, files: Files) -> None:
        """Message à l'agent demandé par un bouton de la page des fichiers : la porte en écrit le texte."""
        body = self.page_body(messages.HEADER)
        if body is None:
            return None
        found = str(self.web.status().get("phrase") or "") if self.web is not None else ""
        try:
            data = messages.read(body)
            text = messages.text(data, files, photos.listing(self.repo), found)
        except ValueError as error:
            return self.json(400, {"error": f"message refusé : {error}"})
        return self.sent(self.tell(text), str(data["type"]))

    def review(self, files: Files) -> None:
        """Étapes en revue (GET) ; « Valider » ou « Demander une correction » (POST), dit à l'agent au nom de l'utilisateur."""
        if self.command == "GET":
            return self.json(200, {"reviews": revue.pending(files), "busy": self.agent_busy()})
        body = self.page_body(revue.HEADER)
        if body is None:
            return None
        try:
            text, decision = revue.message(body, revue.pending(files))
        except revue.Stale as error:
            return self.json(409, {"error": str(error), "stale": True})
        except ValueError as error:
            return self.json(400, {"error": str(error)})
        return self.sent(self.tell(text), f"revue_{decision}")

    def sent(self, problem: str, kind: str) -> None:
        if problem:
            return self.json(409, {"error": problem})
        log("message_agent", type=kind)
        return self.json(200, {"sent": True})

    def tell(self, text: str) -> str:
        """Message de l'utilisateur à l'agent, dans la dernière conversation ; problème, vide si tout va bien."""
        chat = self.last_chat()
        if not chat or self.agent_busy():
            return "l’agent travaille : attendez la fin de sa réponse" if chat else "aucune conversation avec l’agent"
        try:
            code, _ = opencode_call(int(self.upstream.rsplit(":", 1)[1]), self.auth, "POST", f"/api/session/{chat}/prompt",
                                    {"text": text})
        except (OSError, ValueError):
            code = 0
        return "" if code == 200 else "message refusé par l’agent"

    def web_search(self, args: dict) -> None:
        """Recherche web : état (etat=1), fiche à relire (GET), envoi de la fiche affichée (POST h=empreinte)."""
        opened = self.web is not None and self.headers.get(recherche_web.HEADER) == "1" and not self.reader()
        if self.command == "GET" and args.get("etat"):
            return self.json(200, {"ouverte": opened, **(self.web.status() if opened else {})})
        if not opened:
            return self.json(403, {"error": "recherche web non ouverte pour cette mission"})
        if not self.page_request(recherche_web.PAGE_HEADER):
            return self.json(403, {"error": "refusé : utilisez la page de recherche de la mission"})
        try:
            if self.command == "GET":
                return self.json(200, {**self.web.preview(), "restantes": self.web.left()})
            if self.command != "POST":
                return self.json(405, {"error": "méthode refusée"})
            # reprise par l'agent dans la conversation ; s'il travaille déjà, l'utilisateur le préviendra par le bouton
            self.web.start(args.get("h", ""), args.get("mots") == "1", lambda text: not self.tell(text))
            return self.json(202, self.web.status())
        except recherche_web.Refused as error:
            return self.json(error.code, {"error": str(error)})
        except RuntimeError as error:  # état git de la porte : sans réponse, la page n'aurait qu'une connexion coupée
            log("recherche_web_echec", erreur=str(error)[:200])
            return self.json(500, {"error": "recherche non lancée : réessayez dans un instant"})

    def mission_name(self) -> str:
        try:
            mission = json.loads((self.repo.work / "mission.json").read_text(encoding="utf-8"))
            return str(mission.get("name") or "")[:120] if isinstance(mission, dict) else ""
        except (OSError, ValueError):
            return ""

    def opencode_page(self) -> None:
        """Page d'OpenCode chargée par le navigateur : relayée, boutons de myskills ajoutés avant </head>."""
        sent = {k: v for k, v in self.headers.items() if k.lower() not in relay.HOP | {"accept-encoding", "host"}}
        sent["Authorization"] = self.auth
        target = urllib.parse.urlparse(self.upstream)
        conn = http.client.HTTPConnection(target.hostname, target.port, timeout=120)
        try:
            conn.request("GET", self.path, headers=sent)
            response = conn.getresponse()
            body = response.read()
        except OSError as error:
            conn.close()
            return self.json(502, {"error": f"OpenCode injoignable : {type(error).__name__}"})
        conn.close()
        if response.status == 200 and (response.getheader("Content-Type") or "").startswith("text/html"):
            body = body.replace(b"</head>", BAR + b"</head>", 1)
        headers = [(k, v) for k, v in response.getheaders()
                   if k.lower() not in relay.HOP | {"content-length", "content-encoding", "content-type",
                                                    "content-security-policy"}]
        headers.append(("Content-Security-Policy", opencode_routes.page_csp(response.getheader("Content-Security-Policy"))))
        self.raw(response.status, body, response.getheader("Content-Type") or "application/octet-stream", headers)

    def signed_body(self) -> bytes | None:
        """Corps d'un appel du hub, conforme à l'empreinte signée avec le chemin ; None une fois le refus envoyé."""
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            self.json(400, {"error": "corps attendu"})
            return None
        body = self.rfile.read(length)
        if not hmac.compare_digest(hashlib.sha256(body).hexdigest(), self.path.split("?h=", 1)[1]):
            log("refus", path=self.path.split("?")[0])
            self.json(400, {"error": "empreinte du corps invalide"})
            return None
        return body

    def comments(self) -> None:
        """Commentaires des relecteurs : ajoutés pour l'un d'eux, transmis à l'agent ou écartés pour le propriétaire (le
        hub a vérifié qui demande)."""
        body = self.signed_body()
        if body is None:
            return None
        state, problem = self.repo.state, ""
        try:
            data = json.loads(body)
            action = data["action"]
            if not self.repo.ready.is_set():
                problem = "session pas encore prête"
            elif action == "ajouter":
                commentaires.add(state, str(data["user"]), str(data["text"]))
                log("commentaire", relecteur=str(data["user"])[:80])
            elif action == "ecarter":
                commentaires.close(state, [c["id"] for c in commentaires.chosen(state, data.get("ids"))], commentaires.DROPPED)
            elif action == "transmettre":
                problem = self.pass_on(commentaires.chosen(state, data.get("ids")))
            else:
                return self.json(400, {"error": "action inconnue"})
        except ValueError as error:
            problem = str(error)[:200]
        except (KeyError, TypeError, OSError) as error:
            problem = f"commentaires illisibles ({type(error).__name__})"
        return self.json(503 if problem else 200, {**self.repo.status(), "done": not problem, "problem": problem or None})

    def pass_on(self, items: list[dict]) -> str:
        """Commentaires envoyés à l'agent dans la dernière conversation ; problème, vide si tout va bien."""
        if not items:
            return "aucun commentaire à transmettre"
        problem = self.tell(commentaires.message(items))
        if problem:
            return problem
        commentaires.close(self.repo.state, [c["id"] for c in items], commentaires.SENT)
        log("commentaires_transmis", nombre=len(items))
        return ""

    def new_chat(self) -> None:
        """Conversation neuve demandée par le propriétaire depuis le hub (suite d'une mission) : titre et premier message."""
        body = self.signed_body()
        if body is None:
            return None
        try:
            data = json.loads(body)
            title, text = str(data["title"])[:80], str(data["text"])[:5000]
        except (ValueError, KeyError, TypeError):
            return self.json(400, {"error": "corps illisible"})
        problem = ("session pas encore prête" if not self.repo.ready.is_set() else
                   "l’agent travaille : attendez la fin de sa réponse" if self.agent_busy() else
                   "" if self.chat(title, text) else "conversation non créée par OpenCode")
        return self.json(503 if problem else 200, {**self.repo.status(), "started": not problem, "problem": problem or None})

    def synchro(self) -> None:
        """Jeton de l'utilisateur pour cet appel : copie la première fois, sinon publication."""
        body = self.signed_body()
        if body is None:
            return None
        try:
            data = json.loads(body)
            # Jeton chiffré par le hub avec la clé de la session (relay.seal) ; en clair : hub d'avant ce chiffrement.
            adopt = data.get("adopt") if self.repo.ephemeral and isinstance(data.get("adopt"), dict) else None
            token = ("" if self.repo.ephemeral and not adopt else  # mission éphémère : jeton pour l'enregistrer seulement
                     relay.unseal(self.key, data["sealed_token"]) if "sealed_token" in data else str(data["token"]))
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            return self.json(400, {"error": "corps illisible"})
        if data.get("name") and data.get("email"):
            self.repo.author = (str(data["name"]), str(data["email"]))
        try:
            if not self.repo.ready.is_set():
                kickoff = data.get("kickoff")
                passed = data.get("passation") if isinstance(data.get("passation"), dict) else {}
                self.start(token, kickoff if isinstance(kickoff, dict) else None, passed)
            if data.get("publish", True) and not self.repo.ephemeral:
                self.repo.publish(token, " ".join(str(data.get("message") or "").split())[:200],
                                  data.get("merge_request") is True)
        except RuntimeError as error:
            log("synchro_echec", erreur=str(error)[:200])
        if adopt:  # mission éphémère enregistrée dans un projet GitLab créé par le hub
            return self.adopt(str(adopt.get("repo") or ""), str(adopt.get("base") or "main"), token)
        state = self.repo.status()
        state["kickoff"] = bool(state["ready"] and self.repo.setting("kickoff-chat"))
        return self.json(200 if state["ready"] and (state["published"] or not data.get("publish", True)) else 503, state)

    def adopt(self, url: str, base: str, token: str) -> None:
        problem = "" if self.repo.ready.is_set() else "session pas encore prête"
        if not problem:
            try:
                self.repo.adopt(url, base, token)
            except RuntimeError as error:
                problem = str(error)[:300]
                log("enregistrement_echec", erreur=problem[:200])
        return self.json(503 if problem else 200, {**self.repo.status(), "adopted": not problem, "adopt_error": problem or None})

    def last_chat(self) -> str:
        """Identifiant de la dernière conversation d'OpenCode de la mission ; sans conversation, une est ouverte."""
        port = int(self.upstream.rsplit(":", 1)[1])
        work = str(self.repo.work)
        try:
            code, answer = opencode_call(port, self.auth, "GET", "/api/session?directory=" + urllib.parse.quote(work), None, 30)
        except (OSError, ValueError):
            return ""
        chats = answer.get("data") if code == 200 and isinstance(answer, dict) else None
        mine = [c for c in chats if isinstance(c, dict) and not c.get("parentID")
                and (c.get("location") or {}).get("directory") == work] if isinstance(chats, list) else []
        if mine:
            return max(mine, key=lambda c: (c.get("time") or {}).get("updated", 0))["id"]
        if self.kickoff and not self.repo.setting("kickoff-chat"):  # mission existante, nouvelle session : reprise
            try:
                mission = json.loads((self.repo.work / "mission.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                mission = {}
            if isinstance(mission, dict):
                self.kickoff({"resume": True, "title": mission.get("name") or project_name() or self.repo.work.name,
                              "nature": mission.get("nature") or "", "passed_by": self.repo.setting("passed-by")})
        return chat_id(self.repo.setting("kickoff-chat") or "")

    def raw(self, code: int, body: bytes, kind: str, headers=()) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def waiting(self) -> None:
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            repo = self.repo
            resumed = repo.resumed if repo.resumed is not None else repo.prepared()
            body = demarrage.gate_page(repo.stage, resumed, time.time() - repo.started, repo.ephemeral)
            kind = "text/html; charset=utf-8"
        else:
            body, kind = "session en préparation\n".encode("utf-8"), "text/plain; charset=utf-8"
        self.send_response(503)
        self.send_header("Content-Type", kind)
        self.send_header("Retry-After", "3")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = handle_any


def settings() -> tuple[dict, list[str], list[str]]:
    """Variables lues et contrôlées : (valeurs, erreurs, avertissements)."""
    errors = [f"variable absente : {name}" for name in REQUIRED
              if not os.environ.get(name) and not (name == "MISSION_REPO" and ephemeral())]
    if os.environ.get("SESSION_KEY") and len(os.environ["SESSION_KEY"]) < 32:
        errors.append("variable SESSION_KEY : 32 caractères au moins")
    agent, warnings = os.environ.get("AGENT_USER", ""), []
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    launch = os.environ.get(LAUNCH_ENV, "")
    if launch and agent:
        errors.append(f"{LAUNCH_ENV} et AGENT_USER s'excluent : l'agent a son propre conteneur ou la porte change de compte")
    elif launch and root:
        warnings.append(f"{LAUNCH_ENV} avec une porte en root : inutile, l'agent a déjà son propre conteneur")
    elif agent and not root:
        errors.append("AGENT_USER demande une porte lancée en root (changement de compte de l'agent)")
    elif not agent and not launch:
        warnings.append("AGENT_USER absent : l'agent tourne sous le compte de la porte (poste seul, tests)")
    if os.environ.get("MISSION_BRANCH", "").strip("/") in ("", os.environ.get("MISSION_BASE", "main")):
        errors.append("MISSION_BRANCH : branche propre à la session attendue, distincte de MISSION_BASE")
    workspace = Path(os.environ.get("WORKSPACE", "/workspace"))
    return {"workspace": workspace, "state": Path(os.environ.get("GIT_STATE", "/var/lib/myskills-git")),
            "branch": os.environ.get("MISSION_BRANCH", ""), "agent": agent,
            "launch": Path(launch) if launch else None}, errors, warnings


def listening(port: int, process: subprocess.Popen | None, seconds: float = 60) -> bool:
    """Attend qu'OpenCode écoute (sinon les premières requêtes relayées échoueraient) ; process None : OpenCode
    lancé dans le conteneur de l'agent (même réseau du pod)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and (process is None or process.poll() is None):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.2)
    log("opencode_injoignable", port=port, code=process.poll() if process else None)
    return False


def write_launch(folder: Path, command: list[str], cwd: Path, env: dict) -> None:
    """Lancement d'OpenCode décrit pour le conteneur de l'agent (agent_entry.py), écrit d'un coup : commande,
    dossier et variables, jamais la clé de la session ni l'état git (GATE_ONLY)."""
    spec = {"command": command, "cwd": str(cwd), "env": {k: v for k, v in env.items() if k not in SPLIT_ONLY},
            "generation": time.time_ns()}
    ecriture.write_json(folder / LAUNCH_FILE, spec, 0o644)


def read_config(env: dict, refused: str) -> dict | None:
    """Configuration d'OpenCode en vigueur (OPENCODE_CONFIG) ; None, signalé avec ce que cela empêche, si elle manque."""
    source = env.get("OPENCODE_CONFIG", "")
    try:
        config = json.loads(Path(source).read_text(encoding="utf-8")) if source else None
    except (OSError, ValueError) as error:
        log("avertissement", message=f"{refused}, OPENCODE_CONFIG illisible : {error}"[:200])
        return None
    if isinstance(config, dict):
        return config
    log("avertissement", message=f"{refused} : OPENCODE_CONFIG absent")
    return None


def use_config(env: dict, folder: Path, config: dict) -> None:
    """Configuration générée hors de l'espace, en lecture seule pour l'agent, à la place de celle en vigueur."""
    target = folder / "opencode.json"
    target.write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")
    target.chmod(0o644)
    env["OPENCODE_CONFIG"] = str(target)


def apply_telemetry(env: dict, folder: Path) -> None:
    """Télémétrie LiteLLM facultative (LLM_TELEMETRY, posée par le hub) : copie de la configuration d'OpenCode
    avec les en-têtes de suivi et le plugin Lens (LENS_PLUGIN), hors de l'espace et en lecture seule pour l'agent.
    Sans la variable, rien ne change."""
    raw = env.pop(telemetrie.VARIABLE, "")
    if not raw:
        return
    config = read_config(env, "télémétrie désactivée")
    if config is None:
        return
    plugin = env.get("LENS_PLUGIN", "/opt/litellm-lens-opencode")
    plugin = plugin if plugin and Path(plugin, "index.js").is_file() else ""
    copy, warnings = telemetrie.opencode_config(config, raw, plugin, env.get("LITELLM_BASE_URL", ""))
    for warning in warnings:
        log("avertissement", message=warning)
    if copy is None:
        return
    if copy.get("plugins") != config.get("plugins"):  # traces Lens : clé des sessions, jamais écrite dans le fichier
        env["LITELLM_LENS_OPENCODE_API_KEY"] = env.get("LITELLM_API_KEY", "")
    use_config(env, folder, copy)
    log("telemetrie", fournisseur=telemetrie.PROVIDER, entetes=sorted(copy["providers"][telemetrie.PROVIDER].get("headers") or {}),
        lens=bool(env.get("LITELLM_LENS_OPENCODE_API_KEY")))


RELAYS: list = []  # relais LLM de la porte, lancé une fois


def apply_relay(env: dict, folder: Path) -> None:
    """Relais LLM (lib/llm_relay.py) : la configuration d'OpenCode générée appelle la porte, qui garde la clé du
    modèle ; l'agent n'en reçoit qu'une valeur de substitution. LLM_RELAY=0 : désactivé (clé chez l'agent)."""
    if env.get("LLM_RELAY", "1") == "0":
        log("avertissement", message="relais LLM désactivé (LLM_RELAY=0) : la clé du modèle est lisible par l'agent")
        return
    config = read_config(env, "relais LLM non appliqué")
    if config is None:
        return
    port = int(env.get("LLM_RELAY_PORT", "8081"))
    copy, routes, warnings = llm_relay.plan(config, env, port)
    for warning in warnings:
        log("avertissement", message=warning)
    if not routes:
        return
    if not RELAYS:
        RELAYS.append(llm_relay.Relay(port, routes, log))
    else:
        RELAYS[0].routes = routes
    use_config(env, folder, copy)
    log("relais_llm", port=port, fournisseurs=[r["prefix"][1:] for r in routes])


def install_skills(env: dict, folder: Path, layer: dict | None = None) -> None:
    """Skills et agents de la couche copiés pour OpenCode (à chaque démarrage) dans un dossier de configuration de
    la porte (folder), lisible et non modifiable par l'agent : OPENCODE_CONFIG_DIR le désigne à OpenCode à la place
    de ~/.config/opencode, qui est dans le HOME de l'agent. Un agent ne peut donc ni écrire une configuration ou un
    agent aux règles élargies (shell), ni changer ceux de la couche : OpenCode recharge à chaud ce qu'il trouve dans
    son dossier de configuration. Couche myskills : install.py sync depuis SKILLS_SOURCE ; couche copy : dossiers
    de skills de l'image copiés tels quels. Consignes de la couche dans AGENTS.md."""
    layer = layer or current_layer()
    home = folder / "config"
    home.mkdir(mode=0o755, exist_ok=True)
    config = home / ".config" / "opencode"
    if layer["skills"]["mode"] == "myskills":
        install_myskills(env, home)
    elif layer["skills"]["mode"] == "project":
        pass  # skills et commandes du dépôt de la mission : un skill global passerait devant celui du projet
    else:
        source = Path(layer["skills"]["path"])
        skipped = set(layer["skills"].get("exclude", []))
        found = sorted(p for p in source.iterdir() if (p / "SKILL.md").is_file() and p.name not in skipped) \
            if source.is_dir() else []
        if not found:
            log("skills_echec", erreur=f"aucun skill dans {source}")
        for skill in found:
            target = config / "skills" / skill.name
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(skill, target, symlinks=False, ignore=shutil.ignore_patterns("__pycache__"))
    config.mkdir(parents=True, exist_ok=True)
    extra = Path(layer["_folder"]) / recherche_web.RULES if env.get(recherche_web.VARIABLE) else None
    (config / "AGENTS.md").write_text(couches.rules(layer) + (extra.read_text(encoding="utf-8") if extra and extra.is_file() else ""),
                                      encoding="utf-8")
    for item in [home, *home.rglob("*")]:  # sans suivre les liens : un environnement de uv (cache sous HOME
        # quand UV_CACHE_DIR manque) pointe vers l'interpréteur partagé, qui perdrait son droit d'exécution
        chmod_nofollow(item, 0o755 if item.is_dir() and not item.is_symlink() else 0o644)
    env["OPENCODE_CONFIG_DIR"] = str(config)


def install_myskills(env: dict, home: Path) -> None:
    source = Path(os.environ.get("SKILLS_SOURCE", "/opt/myskills"))
    script = source / "scripts" / "install.py"
    if not script.is_file():
        log("skills_echec", erreur=f"{script} absent")
        return
    command = ["uv", "run", "--quiet", str(script), "sync", "--source", str(source), "--global", "--tools", "opencode",
               "--no-web"]  # les règles d'un agent passent après celles de la session : le sien rouvrirait le web
    if os.environ.get("SKILLS_MODELS"):
        command += ["--models", os.environ["SKILLS_MODELS"]]
    try:  # sous le compte de la porte (root en production) : fichiers en lecture seule pour l'agent
        done = subprocess.run(command, env={**env, "HOME": str(home)}, capture_output=True, text=True, timeout=300)
        if done.returncode:
            log("skills_echec", erreur=(done.stdout + done.stderr)[-300:])
    except (OSError, subprocess.SubprocessError) as error:
        log("skills_echec", erreur=str(error)[:300])


def seed_project(repo: "Repo", layer: dict) -> bool:
    """Couche project : une mission sans le marqueur de la méthode (_bmad pour BMAD) reçoit le projet type de l'image
    (fichiers déjà là gardés ; {project} des fichiers de fill remplacé par le nom du projet GitLab), commité aussitôt ; une mission qui l'a garde sa version. True si la méthode est posée."""
    skills = layer["skills"]
    if skills["mode"] != "project" or (repo.work / skills["marker"]).exists():
        return False
    seed = Path(skills["seed"])
    if not seed.is_dir():
        log("methode_absente", couche=layer["id"], projet=str(seed))
        return False
    copied = set()
    # Copie à la main plutôt que copytree : un lien de l'agent (dossier ou fichier, même cassé) n'est jamais suivi,
    # sinon la porte (root) écrirait le projet type hors de la mission.
    for folder, dirs, files in os.walk(seed, followlinks=False):
        rel = Path(folder).relative_to(seed)
        target_dir = repo.work / rel
        if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
            log("methode_lien_ignore", chemin=rel.as_posix()[:200])
            dirs[:] = []
            continue
        target_dir.mkdir(exist_ok=True)
        for name in files:
            source, dst = Path(folder) / name, target_dir / name
            if source.is_symlink() or os.path.lexists(dst):
                continue
            with source.open("rb") as src, open(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644),
                                                "wb") as out:
                shutil.copyfileobj(src, out)
            copied.add(dst)
    name = re.sub(r"[^A-Za-z0-9_.-]", "-", project_name()) or "mission"
    for path in skills.get("fill", []):
        target = repo.work / path
        if target in copied and not target.is_symlink() and target.is_file():
            target.write_text(target.read_text(encoding="utf-8").replace("{project}", name), encoding="utf-8")
    hand_over(repo)
    name, email = repo.author
    repo.run("add", "-A")
    repo.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "-m",
             f"session : méthode {layer['label']} {layer['source']['version']} installée", check=False)
    log("methode_installee", couche=layer["id"], version=layer["source"]["version"])
    return True


def apply_layer(env: dict, folder: Path, layer: dict) -> None:
    """Règles shell de la couche dans une copie de la configuration d'OpenCode (OPENCODE_CONFIG), hors de l'espace
    et en lecture seule pour l'agent : seules les commandes de la couche passent, quelle que soit la configuration
    montée. Sans configuration lisible, rien ne change (signalé)."""
    config = read_config(env, "règles shell de la couche non appliquées")
    if config is None:
        return
    use_config(env, folder, couches.with_shell(config, layer))
    log("couche", couche=layer["id"], shell=len(layer["shell"]))


class Session:
    """Vie d'une session, du premier appel du hub à l'arrêt : mission copiée ou reprise, OpenCode configuré et lancé,
    conversation de démarrage, commits automatiques. La porte (Gate) appelle launch, kickoff et new_chat."""

    def __init__(self, values: dict, layer: dict):
        self.layer, self.agent, self.split = layer, values["agent"], values["launch"]
        self.workspace, self.branch = values["workspace"], values["branch"]
        self.repo = Repo(self.workspace / "mission", values["state"], self.branch, self.agent)
        self.repo.ephemeral = ephemeral()
        if self.split:
            self.repo.owner = os.geteuid()
        self.port = int(os.environ.get("OPENCODE_PORT", "4096"))
        self.auth = "Basic " + base64.b64encode(f"opencode:{os.environ['OPENCODE_SERVER_PASSWORD']}".encode()).decode()
        self.inbox = self.workspace / "home" / ".myskills-photos"  # demandes de photo des scripts de l'agent
        self.generated = self.config_folder()
        self.bus = arbre.Bus()
        self.stopping = threading.Event()
        self.starting, self.opening = threading.Lock(), threading.Lock()
        self.commits = 0
        self.opencode: list[subprocess.Popen] = []
        self.awaited: dict | None = None  # démarrage retenu : documents joints à la création, pas encore tous déposés
        self.gate = type("BoundGate", (Gate,), {
            "key": os.environ["SESSION_KEY"].encode(), "repo": self.repo, "upstream": f"http://127.0.0.1:{self.port}",
            "auth": self.auth, "start": staticmethod(self.launch), "kickoff": staticmethod(self.kickoff),
            "chat": staticmethod(self.new_chat), "assets": load_assets(), "bus": self.bus,
            "upload_max": int(float(os.environ.get("UPLOAD_MAX_MB", "50")) * 1024 * 1024)})

    def config_folder(self) -> Path:
        """Dossier de la configuration d'OpenCode générée, refait à chaque démarrage."""
        if self.split:  # lue par le conteneur de l'agent (dossier partagé, en lecture seule pour lui)
            folder = self.split / "opencode"
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir()
        else:  # supprimée à l'arrêt
            folder = Path(tempfile.mkdtemp(prefix="myskills-opencode-"))
        folder.chmod(0o755)
        return folder

    # -- démarrage ----------------------------------------------------------------------------
    def launch(self, token: str = "", start_info: dict | None = None, passed: dict | None = None) -> None:
        """Espace prêt (copie la première fois, avec le jeton de l'appel), puis OpenCode et les commits automatiques."""
        repo = self.repo
        with self.starting:
            if repo.ready.is_set() or not self.open_mission(token, start_info, passed):
                return
            repo.last_error = ""
            repo.stage = "outils"
            seed_project(repo, self.layer)
            env, options = self.agent_env()
            self.configure(env)
            repo.stage = "opencode"
            self.start_opencode(env, options)
            repo.stage = "conversation"
            if start_info and start_info.get("documents"):
                self.awaited = {**start_info, "known": Files(repo.work, self.agent).deposits()}
            elif start_info:
                self.kickoff(start_info)
            repo.ready.set()
            threading.Thread(target=self.autocommit, daemon=True).start()

    def open_mission(self, token: str, start_info: dict | None, passed: dict | None) -> bool:
        """Mission dans l'espace : reprise, créée (éphémère) ou copiée de GitLab ; False tant qu'il manque l'appel du
        hub qui apporte le jeton de l'utilisateur, ou le titre et la nature de la mission éphémère."""
        repo = self.repo
        if repo.prepared():
            if not repo.ephemeral:
                repo.run("remote", "set-url", "origin", os.environ["MISSION_REPO"])  # dépôt du hub, quoi que dise l'état
            repo.resumed = True
            log("reprise", branch=repo.target)
            return True
        if not (start_info if repo.ephemeral else token):
            return False
        if repo.ephemeral:
            self.create_mission(start_info)
        else:
            self.copy_mission(token, passed)
        repo.resumed = False
        return True

    def create_mission(self, start_info: dict) -> None:
        try:
            self.repo.create(lambda folder: creation.write_skeleton(folder, self.layer, start_info))
        except (creation.CreationError, RuntimeError, OSError) as error:
            self.repo.last_error = f"création de la mission : {error}"[:300]
            raise RuntimeError(self.repo.last_error) from error
        log("mission_ephemere_creee")

    def copy_mission(self, token: str, passed: dict | None) -> None:
        """Copie de la branche de la mission, ou de celle d'un collègue qui passe la main (passed)."""
        repo = self.repo
        try:
            start = str((passed or {}).get("branch") or "")
            how = repo.prepare(os.environ["MISSION_REPO"], os.environ.get("MISSION_BASE", "main"), token,
                               start if BRANCH.match(start) else "")
            if passed:
                repo.setting("passed-by", " ".join(str(passed.get("name") or "").split())[:100])
        except RuntimeError as error:
            repo.last_error = f"copie de la mission : {error}"[:300]
            raise
        repo.setting("base-commit", repo.head())
        log("copie", branch=self.branch, etat=how)

    def agent_env(self) -> tuple[dict, dict]:
        """Variables et options de lancement d'OpenCode : rien de ce qui appartient à la porte ; espace remis à l'agent."""
        env = {k: v for k, v in os.environ.items() if k not in GATE_ONLY}
        egress.agent_env(env)  # jamais le relais de sortie de la porte : celui de l'agent, s'il en a un
        # Seule la configuration d'OpenCode de la session compte : celle du projet est neutralisée par les gardes
        # (guard) ; la variable reste pour les versions d'OpenCode qui la respectent.
        env["OPENCODE_DISABLE_PROJECT_CONFIG"] = "true"
        self.inbox.mkdir(parents=True, exist_ok=True)
        env[photos.INBOX_ENV] = str(self.inbox)
        if self.agent or self.split:
            home = self.workspace / "home"
            home.mkdir(parents=True, exist_ok=True)
            env["HOME"] = str(home)
        if self.agent:
            give(self.workspace, self.agent)
            env.update(USER=self.agent, LOGNAME=self.agent)
            return env, {"user": self.agent, "group": self.agent, "extra_groups": []}
        if self.split:
            for item in (self.workspace, home):
                chmod_nofollow(item, 0o2775)
        return env, {}

    def configure(self, env: dict) -> None:
        """Gardes du projet, puis skills, règles, télémétrie, relais LLM et recherche web de la session."""
        guard(self.repo)
        install_skills(env, self.generated, self.layer)
        apply_layer(env, self.generated, self.layer)
        apply_telemetry(env, self.generated)
        apply_relay(env, self.generated)
        self.gate.web = recherche_web.build(
            env.pop(recherche_web.VARIABLE, ""), RELAYS[0].routes if RELAYS else [],
            Path(os.environ.get("SKILLS_SOURCE", "/opt/myskills")), self.repo, log,
            [urllib.parse.urlparse(os.environ.get("MISSION_REPO", "")).path.removesuffix(".git"),
             *filter(None, [os.environ.get("MISSION_NAME")])])

    def start_opencode(self, env: dict, options: dict) -> None:
        """OpenCode lancé et prêt à répondre."""
        command = shlex.split(os.environ.get("OPENCODE_COMMAND",
                                             "opencode serve --hostname 127.0.0.1 --port {port}").format(port=self.port))
        if self.split:  # lancé par le conteneur de l'agent (agent_entry.py), qui peut démarrer après la porte
            write_launch(self.split, command, self.repo.work, env)
            log("lancement_ecrit", dossier=str(self.split))
            listening(self.port, None, 300)
        else:
            self.opencode.append(subprocess.Popen(command, cwd=self.repo.work, env=env, **options))
            listening(self.port, self.opencode[-1])
        try:  # première requête : OpenCode finit de s'initialiser (jusqu'à une minute), avant l'entrée de l'utilisateur
            opencode_call(self.port, self.auth, "GET", "/api/session", None, 120)
        except (OSError, ValueError) as error:
            log("opencode_lent", erreur=str(error)[:200])

    # -- conversations --------------------------------------------------------------------------
    def kickoff(self, info: dict) -> None:
        """Conversation de démarrage (ou de reprise) avec l'agent d'orientation, une seule fois par session."""
        with self.opening:
            if self.repo.setting("kickoff-chat"):
                return
            if self.awaited:  # documents joints à la création : démarrage retenu jusqu'à l'entrée de l'utilisateur
                known = set(self.awaited["known"])
                info = {**self.awaited, "deposited": [p for p in Files(self.repo.work, self.agent).deposits() if p not in known]}
            found = self.new_chat(f"{'Reprise' if info.get('resume') else 'Démarrage'} : {str(info.get('title') or '')[:80]}",
                                  kickoff_text(info, self.layer))
            if found:
                self.repo.setting("kickoff-chat", found)
                log("reprise_agent" if info.get("resume") else "demarrage", conversation=found)

    def new_chat(self, title: str, text: str) -> str:
        """Conversation avec l'agent de la couche et son premier message ; vide en cas d'échec (journal)."""
        agent_name = os.environ.get("KICKOFF_AGENT") or self.layer["kickoff"].get("agent", "")
        body = {"title": title}
        if agent_name:  # sinon : agent par défaut d'OpenCode
            body["agent"] = agent_name
        try:
            code, answer = opencode_call(self.port, self.auth, "POST", "/api/session", body)
            chat = answer.get("data") if isinstance(answer, dict) else None
            if code != 200 or not isinstance(chat, dict) or not str(chat.get("id", "")).startswith("ses"):
                raise OSError(f"session OpenCode non créée (code {code})")
            code, _ = opencode_call(self.port, self.auth, "POST", f"/api/session/{chat['id']}/prompt", {"text": text})
            if code != 200:
                raise OSError(f"message de démarrage refusé (code {code})")
        except (OSError, ValueError) as error:
            log("demarrage_echec", erreur=str(error)[:200])
            return ""
        return chat["id"]

    # -- pendant la session ---------------------------------------------------------------------
    def autocommit(self) -> None:
        """Commit local quand les fichiers ne bougent plus (fin d'une réponse de l'agent), au plus tard après every."""
        repo = self.repo
        watch = float(os.environ.get("WATCH_SECONDS", "5"))
        quiet = float(os.environ.get("QUIET_SECONDS", "20"))
        every = float(os.environ.get("AUTOSAVE_SECONDS", "300"))
        last, moved, dirty, seen = (), 0.0, 0.0, ()
        while not self.stopping.wait(watch):
            self.take_photos()
            self.restore_guards()
            now, mark = time.monotonic(), repo.changes()
            if mark != seen:  # fichiers ajoutés, changés ou supprimés : panneau des fichiers d'OpenCode à jour
                self.bus.publish(arbre.payloads(arbre.changed(seen, mark, repo.work), repo.work))
                seen = mark
            if not mark:
                last = ()
                continue
            if mark != last:
                last, moved, dirty = mark, now, dirty if last else now
            if now - moved < quiet and now - dirty < every:
                continue
            try:
                self.commits += repo.commit("sauvegarde automatique")
                last = ()
            except RuntimeError as error:
                log("commit_echec", erreur=str(error)[:200])

    def take_photos(self) -> None:
        """Validation d'étape, ou photo demandée dans la conversation."""
        for kind, message in photos.requests(self.inbox):
            try:
                photos.take(self.repo, message, kind)
                log("photo", type=kind, source="agent")
            except RuntimeError as error:
                log("photo_echec", erreur=str(error)[:200])

    def restore_guards(self) -> None:
        """Gardes remises si l'agent les a changées (OpenCode n'en tient plus compte)."""
        if not self.split or not self.repo.work.is_dir() or guards_intact(self.repo.work):
            return
        log("configuration_projet_modifiee")
        try:
            guard(self.repo)
        except (OSError, RuntimeError) as error:
            log("garde_echec", erreur=str(error)[:200])

    # -- porte ouverte, puis arrêt ----------------------------------------------------------------
    def run(self) -> None:
        """Porte ouverte jusqu'au signal d'arrêt."""
        server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), self.gate)
        server.daemon_threads = True

        def shutdown(*_):
            self.stopping.set()
            threading.Thread(target=server.shutdown).start()

        signal.signal(signal.SIGTERM, shutdown)
        self.launch()  # espace déjà copié : reprise immédiate, sans GitLab
        log("prete", port=server.server_port, espace="repris" if self.repo.ready.is_set() else "en attente du hub")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            self.stopping.set()

    def close(self) -> list[str]:
        """OpenCode arrêté, configuration générée retirée, dernier commit ; renvoie les erreurs."""
        for process in self.opencode:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
        if self.split:
            (self.split / LAUNCH_FILE).unlink(missing_ok=True)
        else:
            shutil.rmtree(self.generated, ignore_errors=True)
        try:
            self.commits += self.repo.commit("arrêt de la session")
        except RuntimeError as error:
            return [f"commit à l'arrêt : {error}"]
        return []


def protect_state(values: dict) -> str:
    """Droits du dossier de lancement partagé et de l'état git de la porte ; raison du refus, vide si tout va bien."""
    split = values["launch"]
    if split:  # fichiers de la porte au groupe de la session : l'agent les modifie, la porte lit les siens
        os.umask(0o002)
        split.mkdir(mode=0o755, parents=True, exist_ok=True)
        unsafe = state_unsafe(split, os.geteuid())
        if unsafe:  # dossier posé par l'agent (volume partagé inscriptible par les deux)
            return f"{LAUNCH_ENV} refusé : {unsafe}"
        (split / LAUNCH_FILE).unlink(missing_ok=True)  # lancement d'une porte précédente : OpenCode arrêté
    if values["agent"] or split:  # état git à la porte seule, quel que soit le volume (PVC Kubernetes, disque local)
        values["state"].mkdir(parents=True, exist_ok=True)
        own_state(values["state"])
    return ""


def serve() -> int:
    values, errors, warnings = settings()

    def finish(commits: int = 0) -> int:
        print(json.dumps({"command": "serve", "commits": commits, "errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 1 if errors else 0

    try:
        layer = current_layer()
    except couches.LayerError as error:
        errors.append(f"SESSION_LAYER : {error}")
    if errors:
        return finish()
    for warning in warnings:
        log("avertissement", message=warning)
    unsafe = protect_state(values)
    if unsafe:
        errors.append(unsafe)
        return finish()
    session = Session(values, layer)
    session.run()
    errors += session.close()
    return finish(session.commits)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["serve"])
    parser.parse_args()
    return serve()


if __name__ == "__main__":
    sys.exit(main())
