"""Missions découvertes dans GitLab (lib/discovery.py du hub) face à une API simulée en local.

Projets portant le topic listés (archivés, hors topic, hors groupe et dépôts sur un hôte non autorisé
écartés), mission ajoutée à la configuration à l'ouverture d'une session (dépôt, branche par défaut),
projet hors périmètre refusé, jeton de service vide signalé.

Usage : python decouverte.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

SKILLS = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts" / "lib"))
import discovery  # noqa: E402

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
finally:
    server.shutdown()
print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
sys.exit(1 if errors else 0)
