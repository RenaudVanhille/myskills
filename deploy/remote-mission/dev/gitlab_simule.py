# /// script
# requires-python = ">=3.10"
# ///
"""GitLab simulé pour le hub en dev local : connexion OAuth (PKCE), utilisateur, droits sur les missions.

Juste ce que le hub utilise, sans base ni réseau : une page de connexion qui propose les comptes de
DEV_USERS (défaut : dev,alice), le jeton OAuth, /api/v4/user, la recherche d'un utilisateur et son
rôle sur un projet (DEV_LEVEL, défaut 40 : Maintainer ; le compte « lecteur », s'il est listé, a 20).

Avec DEV_DEPOTS (dossier de dépôts nus groupe/projet.git), il tient aussi lieu de GitLab pour les
missions, comme le hub les voit en production : projets portant le topic DEV_TOPIC (défaut
myskills-mission), listés et lus par l'API, dépôts servis en HTTP (git http-backend) avec le jeton
OAuth de l'utilisateur, adresse de clonage DEV_GIT_URL/groupe/projet.git (dev Kubernetes). Sinon
les dépôts sont servis à part (chemins locaux dans dev/hub.json). Bibliothèque standard et git.

    python gitlab_simule.py --port 8929
"""

import argparse
import base64
import hashlib
import html
import json
import os
import secrets
import subprocess
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlencode, urlparse

USERS = [u.strip() for u in os.environ.get("DEV_USERS", "dev,alice").split(",") if u.strip()]
LEVEL = int(os.environ.get("DEV_LEVEL", "40"))
HUB_URL = os.environ.get("HUB_URL", "http://hub.localhost:8780").rstrip("/")
SERVICE_TOKEN = os.environ.get("GITLAB_ACCESS_TOKEN", "jeton-service-dev")
DEPOTS = Path(os.environ["DEV_DEPOTS"]) if os.environ.get("DEV_DEPOTS") else None
GIT_URL = os.environ.get("DEV_GIT_URL", "http://gitlab.localhost:8929").rstrip("/")
TOPIC = os.environ.get("DEV_TOPIC", "myskills-mission")
CODES: dict[str, dict] = {}   # code OAuth -> utilisateur, défi PKCE
TOKENS: dict[str, str] = {}   # jeton OAuth -> utilisateur
LOCK = threading.Lock()


def level(user: str) -> int:
    return 20 if user == "lecteur" else LEVEL


def projects(user_level: int) -> list[dict]:
    """Missions : dépôts nus de DEV_DEPOTS, sous la forme que renvoie l'API GitLab."""
    if not DEPOTS:
        return []
    found = []
    for repo in sorted(DEPOTS.rglob("*.git")):
        path = repo.relative_to(DEPOTS).as_posix()[:-4]
        found.append({"id": len(found) + 1, "path_with_namespace": path, "name": path.rsplit("/", 1)[-1],
                      "description": f"Mission de démonstration {path}", "topics": [TOPIC], "archived": False,
                      "default_branch": "main", "http_url_to_repo": f"{GIT_URL}/{path}.git",
                      "web_url": f"{GIT_URL}/{path}",
                      "permissions": {"project_access": {"access_level": user_level}, "group_access": None}})
    return found


class GitLab(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code: int, body, kind: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if DEPOTS and ".git/" in url.path:
            return self.git(b"")
        if url.path == "/oauth/authorize":
            return self.authorize(query)
        if url.path == "/oauth/choisir":
            return self.choose(query)
        bearer = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        if url.path == "/api/v4/user" and bearer in TOKENS:
            user = TOKENS[bearer]
            return self.reply(200, {"username": user, "name": user.title(), "email": f"{user}@exemple.local",
                                    "commit_email": f"{user}@exemple.local", "state": "active"})
        if self.headers.get("PRIVATE-TOKEN") != SERVICE_TOKEN and bearer not in TOKENS:
            return self.reply(401, {"message": "401 Unauthorized"})
        if url.path == "/api/v4/users":
            name = query.get("username", "")
            return self.reply(200, [{"id": USERS.index(name) + 1, "username": name}] if name in USERS else [])
        if url.path.startswith("/api/v4/projects/") and "/members/all/" in url.path:
            uid = int(url.path.rsplit("/", 1)[1])
            user = USERS[uid - 1] if 0 < uid <= len(USERS) else ""
            return self.reply(200, {"access_level": 20 if user == "lecteur" else LEVEL}) if user else self.reply(404, {})
        user_level = level(TOKENS[bearer]) if bearer in TOKENS else 50
        if url.path == "/api/v4/projects":
            return self.reply(200, projects(user_level) if user_level >= int(query.get("min_access_level", 0)) else [])
        if url.path.startswith("/api/v4/projects/"):
            name = unquote(url.path.removeprefix("/api/v4/projects/"))
            found = [p for p in projects(user_level) if p["path_with_namespace"] == name]
            return self.reply(200, found[0]) if found else self.reply(404, {"message": "404 Project Not Found"})
        return self.reply(404, {"message": "404 Not Found"})

    def authorize(self, query: dict) -> None:
        if not query.get("redirect_uri", "").startswith(HUB_URL + "/") or query.get("code_challenge_method") != "S256":
            return self.reply(400, b"redirect_uri hors du hub ou PKCE S256 absent", "text/plain; charset=utf-8")
        links = "".join(f'<li><a href="/oauth/choisir?{html.escape(urlencode({**query, "user": u}))}">{html.escape(u)}</a></li>'
                        for u in USERS)
        self.reply(200, f"""<!doctype html><meta charset="utf-8"><title>GitLab simulé</title>
<body style="font:15px system-ui;margin:2rem"><h1>GitLab simulé (dev local)</h1>
<p>Se connecter au hub comme :</p><ul>{links}</ul></body>""".encode("utf-8"), "text/html; charset=utf-8")

    def choose(self, query: dict) -> None:
        if query.get("user") not in USERS or not query.get("redirect_uri", "").startswith(HUB_URL + "/"):
            return self.reply(400, b"demande invalide", "text/plain; charset=utf-8")
        code = secrets.token_urlsafe(16)
        with LOCK:
            CODES[code] = {"user": query["user"], "challenge": query.get("code_challenge", "")}
        self.send_response(302)
        self.send_header("Location", query["redirect_uri"] + "?" + urlencode({"code": code, "state": query.get("state", "")}))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() != "chunked":
            return self.rfile.read(int(self.headers.get("Content-Length") or 0))
        data = b""
        while True:
            size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
            if size == 0:
                self.rfile.readline()
                return data
            data += self.rfile.read(size)
            self.rfile.readline()

    def git(self, body: bytes) -> None:
        """Dépôt servi en HTTP (git http-backend), avec le jeton OAuth de l'utilisateur ; écriture : Developer."""
        url = urlparse(self.path)
        auth = self.headers.get("Authorization") or ""
        token = ""
        if auth.startswith("Basic "):
            token = base64.b64decode(auth[6:]).decode("utf-8", "replace").partition(":")[2]
        user = TOKENS.get(token)
        write = url.path.endswith("git-receive-pack") or "service=git-receive-pack" in url.query
        if not user or (write and level(user) < 30):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="GitLab simulé"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        env = {**os.environ, "GIT_PROJECT_ROOT": str(DEPOTS), "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": unquote(url.path),
               "QUERY_STRING": url.query, "REQUEST_METHOD": self.command, "REMOTE_USER": user, "REMOTE_ADDR": "127.0.0.1",
               "CONTENT_TYPE": self.headers.get("Content-Type", ""), "CONTENT_LENGTH": str(len(body)),
               "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
               "GIT_PROTOCOL": self.headers.get("Git-Protocol", "")}
        out = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True).stdout
        head, _, data = out.partition(b"\r\n\r\n") if b"\r\n\r\n" in out else out.partition(b"\n\n")
        status, headers = 200, []
        for line in head.decode("latin-1").splitlines():
            key, _, value = line.partition(":")
            if key.lower() == "status":
                status = int(value.split()[0])
            elif key:
                headers.append((key, value.strip()))
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if DEPOTS and ".git/" in urlparse(self.path).path:
            return self.git(self.body())
        form = {k: v[0] for k, v in parse_qs(self.body().decode()).items()}
        if urlparse(self.path).path != "/oauth/token" or form.get("grant_type") != "authorization_code":
            return self.reply(400, {"error": "unsupported_grant_type"})
        with LOCK:
            pending = CODES.pop(form.get("code", ""), None)
        verifier = form.get("code_verifier", "").encode()
        if not pending or base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).rstrip(b"=").decode() != pending["challenge"]:
            return self.reply(400, {"error": "invalid_grant"})
        token = "tok-" + secrets.token_urlsafe(16)
        with LOCK:
            TOKENS[token] = pending["user"]
        self.reply(200, {"access_token": token, "token_type": "Bearer", "expires_in": 7200})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8929)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), GitLab)
    print(json.dumps({"listening": args.port, "users": USERS}), flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
