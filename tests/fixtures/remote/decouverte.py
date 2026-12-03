"""Missions découvertes dans GitLab (lib/discovery.py du hub) face à une API simulée en local.

Projets portant le topic listés (archivés, hors topic, hors groupe et dépôts sur un hôte non autorisé
écartés), mission ajoutée à la configuration à l'ouverture d'une session (dépôt, branche par défaut),
projet hors périmètre refusé, jeton de service vide signalé. Après un redémarrage du hub (missions
découvertes oubliées), reprendre une session ou la contrôler retrouve sa mission au lieu d'échouer.

Usage : python decouverte.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

SKILLS = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts" / "lib"))
import access  # noqa: E402
import discovery  # noqa: E402
sys.path.insert(0, str(SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"))
import hub_server  # noqa: E402

errors: list[str] = []


def project(path: str, topics: list[str], **extra) -> dict:
    return {"path_with_namespace": path, "name": path.split("/")[-1], "description": f"Mission {path}",
            "http_url_to_repo": f"https://gitlab.exemple.local/{path}.git", "web_url": f"https://gitlab.exemple.local/{path}",
            "default_branch": "main", "topics": topics, **extra}


PROJECTS = {"archi/portail": project("archi/portail", ["myskills-mission"]),
            "archi/secret": project("archi/secret", ["myskills-mission"]),
            "archi/autre": project("archi/autre", []),
            "archi/vieux": project("archi/vieux", ["myskills-mission"], archived=True),
            "ailleurs/projet": project("ailleurs/projet", ["myskills-mission"]),
            "archi/github": project("archi/github", ["myskills-mission"], http_url_to_repo="https://github.com/x/y.git")}


class GitLab(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        path = unquote(url.path)
        if self.headers.get("PRIVATE-TOKEN") != "jeton-lecture":
            body, code = {"message": "401"}, 401
        elif path == "/api/v4/groups/archi/projects" and "topic=myskills-mission" in url.query:
            body, code = [p for k, p in PROJECTS.items() if "myskills-mission" in p["topics"] and k.startswith("archi/")], 200
        elif path.startswith("/api/v4/projects/") and "/members/all/" in path:
            project_path = path.split("/api/v4/projects/")[1].split("/members/all/")[0]
            body, code = ({"access_level": 30}, 200) if project_path == "archi/portail" else ({}, 404)
        elif path.startswith("/api/v4/projects/") and path.split("/api/v4/projects/")[1] in PROJECTS:
            body, code = PROJECTS[path.split("/api/v4/projects/")[1]], 200
        elif path == "/api/v4/users":
            body, code = [{"id": 7, "public_email": "dev@exemple.local"}], 200
        else:
            body, code = {"message": "404"}, 404
        data = json.dumps(body).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(data)


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def check_restart(config: dict) -> None:
    """Session d'une mission découverte, hub redémarré : la mission n'est plus dans la configuration."""
    try:
        access.level({**config, "missions": {}}, "archi/portail", "dev")
        expect("droits d'une mission absente lus sans erreur claire", False)
    except ValueError as error:
        expect(f"mission absente mal signalée ({error})", "absente de la configuration" in str(error))
    os.environ["HUB_SECRET"] = "secret-de-test"
    with tempfile.TemporaryDirectory(prefix="myskills-decouverte-") as temp:
        hub_config = {**config, "missions": {}, "hub": {
            "url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secret_env": "HUB_SECRET",
            "gitlab": {"url": "https://gitlab.exemple.local", "client_id": "x", "client_secret_env": "HUB_SECRET"},
            "backend": {"kind": "static", "upstream": "http://127.0.0.1:9"}}}
        hub = hub_server.Hub(hub_config, Path(temp))
        record = hub.backend.open("archi/portail", "dev", "a" * 32)
        assert "archi/portail" not in hub.config["missions"]

        class Fake:
            pass
        fake = Fake()
        fake.hub, answer = hub, {}
        fake.fail = lambda title, text, code: answer.update(code=code, title=title)
        fake.redirect = lambda url: answer.update(code=302, url=url)
        try:
            hub_server.Handler.enter(fake, record["id"], {"user": "dev"})
        except KeyError as error:
            answer.update(code=500, title=f"KeyError {error}")
        expect(f"reprise d'une session après redémarrage du hub ({answer})", answer.get("code") == 302
               and "archi/portail" in hub.config["missions"])
        hub.config["missions"].clear()
        try:
            hub.sweep()
        except KeyError as error:
            expect(f"contrôle des sessions après redémarrage : KeyError {error}", False)
        expect("session d'une mission découverte révoquée au contrôle", record["id"] not in hub.revoked)
        gone = hub.backend.open("archi/autre", "dev", "b" * 32)
        hub.sweep()
        expect("session d'une mission sortie du topic gardée", gone["id"] in hub.revoked)


server = ThreadingHTTPServer(("127.0.0.1", 0), GitLab)
threading.Thread(target=server.serve_forever, daemon=True).start()
config = {"missions": {}, "allowed_hosts": ["gitlab.exemple.local", "127.0.0.1"],
          "access": {"provider": "gitlab", "api": f"http://127.0.0.1:{server.server_address[1]}/api/v4"},
          "discovery": {"topic": "myskills-mission", "group": "archi", "cache_seconds": 0}}
try:
    os.environ["GITLAB_ACCESS_TOKEN"] = ""
    try:
        discovery.projects(config)
        expect("jeton vide accepté", False)
    except PermissionError as error:
        expect("jeton vide mal signalé", "GITLAB_ACCESS_TOKEN" in str(error))
    os.environ["GITLAB_ACCESS_TOKEN"] = "jeton-lecture"
    found = sorted(p["path_with_namespace"] for p in discovery.projects(config))
    expect(f"missions listées : {found}", found == ["archi/portail", "archi/secret"])
    expect("hors groupe accepté", not discovery.in_scope(config, PROJECTS["ailleurs/projet"]))
    expect("hôte non autorisé accepté", not discovery.in_scope(config, PROJECTS["archi/github"]))
    expect("mission non ajoutée", discovery.register(config, "archi/portail")
           and config["missions"]["archi/portail"]["repo"] == "https://gitlab.exemple.local/archi/portail.git"
           and config["missions"]["archi/portail"]["base"] == "main")
    expect("projet hors topic accepté", not discovery.register(config, "archi/autre") and "archi/autre" not in config["missions"])
    expect("projet archivé accepté", not discovery.register(config, "archi/vieux"))
    check_restart(config)
finally:
    server.shutdown()
print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
sys.exit(1 if errors else 0)
