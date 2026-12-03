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
les dépôts sont servis à part (chemins locaux dans dev/hub.json). Il accepte alors aussi la création
d'une mission par le hub avec le jeton de groupe DEV_CREATE_TOKEN, dans les groupes DEV_GROUPS
(défaut archi,avant-vente) : projet (topics gardés, dont couche-<id> : méthode de la mission), commit du
squelette, membre, suppression. Bibliothèque standard et git.

    python gitlab_simule.py --port 8929
"""

import argparse
import base64
import hashlib
import html
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import zlib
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
CREATE_TOKEN = os.environ.get("DEV_CREATE_TOKEN", "")
GROUPS = [g.strip() for g in os.environ.get("DEV_GROUPS", "archi,avant-vente").split(",") if g.strip()]
META = "myskills-projet.json"   # nom, description et membres d'un projet, dans son dépôt nu
CODES: dict[str, dict] = {}   # code OAuth -> utilisateur, défi PKCE
TOKENS: dict[str, str] = {}   # jeton OAuth -> utilisateur
LOCK = threading.Lock()


def level(user: str) -> int:
    return 20 if user == "lecteur" else LEVEL


def ident(path: str) -> int:
    return zlib.crc32(path.encode()) & 0x7FFFFFFF   # stable d'un redémarrage à l'autre


def meta(repo: Path) -> dict:
    try:
        return json.loads((repo / META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def projects(user: str | None = None) -> list[dict]:
    """Missions : dépôts nus de DEV_DEPOTS, sous la forme que renvoie l'API GitLab (droits de user)."""
    if not DEPOTS:
        return []
    found = []
    for repo in sorted(DEPOTS.rglob("*.git")):
        path, info = repo.relative_to(DEPOTS).as_posix()[:-4], meta(repo)
        user_level = member(info, user) if user else 50
        found.append({"id": ident(path), "path_with_namespace": path, "name": info.get("name") or path.rsplit("/", 1)[-1],
                      "description": info.get("description", f"Mission de démonstration {path}"),
                      "topics": info.get("topics") or [TOPIC],
                      "archived": False, "default_branch": "main", "http_url_to_repo": f"{GIT_URL}/{path}.git",
                      "web_url": f"{GIT_URL}/{path}", "_repo": repo,
                      "permissions": {"project_access": {"access_level": user_level}, "group_access": None}})
    return found


def member(info: dict, user: str) -> int:
    return max(level(user), int(info.get("members", {}).get(user, 0)))


def project(key: str, user: str | None = None) -> dict | None:
    return next((p for p in projects(user) if key in (p["path_with_namespace"], str(p["id"]))), None)


def public(found: dict) -> dict:
    return {k: v for k, v in found.items() if not k.startswith("_")}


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
        if CREATE_TOKEN and DEPOTS and self.headers.get("PRIVATE-TOKEN") == CREATE_TOKEN:
            return self.create("GET", url.path, {})
        if url.path == "/api/v4/user" and bearer in TOKENS:
            user = TOKENS[bearer]
            return self.reply(200, {"username": user, "name": user.title(), "email": f"{user}@exemple.local",
                                    "commit_email": f"{user}@exemple.local", "state": "active"})
        if self.headers.get("PRIVATE-TOKEN") != SERVICE_TOKEN and bearer not in TOKENS:
            return self.reply(401, {"message": "401 Unauthorized"})
        if url.path == "/api/v4/users":
            name = query.get("username", "")
            return self.reply(200, [{"id": USERS.index(name) + 1, "username": name}] if name in USERS else [])
        if "/members/all/" in url.path:   # projet ou groupe, rôle hérité compris
            uid = int(url.path.rsplit("/", 1)[1])
            user = USERS[uid - 1] if 0 < uid <= len(USERS) else ""
            if not user:
                return self.reply(404, {})
            found = project(unquote(url.path.split("/")[4])) if url.path.startswith("/api/v4/projects/") else None
            return self.reply(200, {"access_level": member(meta(found["_repo"]), user) if found else level(user)})
        user = TOKENS.get(bearer)
        if url.path == "/api/v4/projects":
            least = int(query.get("min_access_level", 0))
            return self.reply(200, [public(p) for p in projects(user)
                                    if p["permissions"]["project_access"]["access_level"] >= least])
        if url.path.startswith("/api/v4/projects/"):
            found = project(unquote(url.path.removeprefix("/api/v4/projects/")), user)
            return self.reply(200, public(found)) if found else self.reply(404, {"message": "404 Project Not Found"})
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

    def create(self, method: str, path: str, body: dict) -> None:
        """Création d'une mission par le hub, avec le seul jeton de groupe (DEV_CREATE_TOKEN)."""
        if method == "GET" and path.startswith("/api/v4/groups/"):
            group = unquote(path.removeprefix("/api/v4/groups/"))
            return self.reply(200, {"id": ident(group), "full_path": group}) if group in GROUPS else self.reply(404, {})
        if method == "POST" and path == "/api/v4/projects":
            group = next((g for g in GROUPS if ident(g) == body.get("namespace_id")), None)
            name = str(body.get("path", ""))
            if not group or not name or "/" in name or name.startswith("."):
                return self.reply(400, {"message": "groupe ou chemin invalide"})
            repo = DEPOTS / group / f"{name}.git"
            if repo.exists():
                return self.reply(400, {"message": {"path": ["has already been taken"]}})
            repo.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", str(repo)], check=True)
            (repo / META).write_text(json.dumps({"name": body.get("name"), "description": body.get("description", ""),
                                                 "topics": [str(t) for t in body.get("topics") or []] or [TOPIC],
                                                 "members": {}}), encoding="utf-8")
            return self.reply(201, public(project(f"{group}/{name}")))
        found = project(unquote(path.split("/")[4])) if path.startswith("/api/v4/projects/") else None
        if not found:
            return self.reply(404, {"message": "404 Project Not Found"})
        repo = found["_repo"]
        if method == "POST" and path.endswith("/repository/commits"):
            return self.commit(repo, body)
        if method == "POST" and path.endswith("/members"):
            info = meta(repo)
            uid = int(body.get("user_id", 0))
            if not 0 < uid <= len(USERS):
                return self.reply(404, {"message": "404 User Not Found"})
            info.setdefault("members", {})[USERS[uid - 1]] = int(body.get("access_level", 30))
            (repo / META).write_text(json.dumps(info), encoding="utf-8")
            return self.reply(201, {"id": uid, "access_level": body.get("access_level")})
        if method == "GET" and "/members/all/" in path:
            uid = int(path.rsplit("/", 1)[1])
            return self.reply(200, {"access_level": member(meta(repo), USERS[uid - 1])}) if 0 < uid <= len(USERS) else self.reply(404, {})
        if method == "DELETE" and path.count("/") == 4:
            shutil.rmtree(repo)
            return self.reply(202, {"message": "202 Accepted"})
        return self.reply(404, {"message": "404 Not Found"})

    def commit(self, repo: Path, body: dict) -> None:
        """Commit des fichiers (actions create, base64) sur la branche, sans copie de travail."""
        env = {**os.environ, "GIT_DIR": str(repo), "GIT_AUTHOR_NAME": "Hub des missions", "GIT_AUTHOR_EMAIL": "hub@exemple.local",
               "GIT_COMMITTER_NAME": "Hub des missions", "GIT_COMMITTER_EMAIL": "hub@exemple.local"}
        with tempfile.TemporaryDirectory() as tmp:
            env["GIT_INDEX_FILE"] = str(Path(tmp) / "index")
            for action in body.get("actions", []):
                name = str(action.get("file_path", ""))
                if action.get("action") != "create" or not name or name.startswith("/") or ".." in name.split("/"):
                    return self.reply(400, {"message": f"action refusée : {name}"})
                data = base64.b64decode(action["content"]) if action.get("encoding") == "base64" else action["content"].encode()
                blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=data, env=env,
                                      capture_output=True, check=True).stdout.decode().strip()
                subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}"], env=env, check=True)
            tree = subprocess.run(["git", "write-tree"], env=env, capture_output=True, check=True, text=True).stdout.strip()
            sha = subprocess.run(["git", "commit-tree", tree, "-m", body.get("commit_message", "commit")], env=env,
                                 capture_output=True, check=True, text=True).stdout.strip()
            subprocess.run(["git", "update-ref", f"refs/heads/{body.get('branch', 'main')}", sha], env=env, check=True)
        self.reply(201, {"id": sha})

    def do_DELETE(self):
        if CREATE_TOKEN and DEPOTS and self.headers.get("PRIVATE-TOKEN") == CREATE_TOKEN:
            return self.create("DELETE", urlparse(self.path).path, {})
        self.reply(401, {"message": "401 Unauthorized"})

    def do_POST(self):
        if DEPOTS and ".git/" in urlparse(self.path).path:
            return self.git(self.body())
        if urlparse(self.path).path.startswith("/api/v4/"):
            if not (CREATE_TOKEN and DEPOTS and self.headers.get("PRIVATE-TOKEN") == CREATE_TOKEN):
                return self.reply(401, {"message": "401 Unauthorized"})
            try:
                body = json.loads(self.body() or b"{}")
            except ValueError:
                return self.reply(400, {"message": "JSON attendu"})
            return self.create("POST", urlparse(self.path).path, body)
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
