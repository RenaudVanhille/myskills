# /// script
# requires-python = ">=3.10"
# ///
"""GitLab simulé pour le hub en dev local : connexion OAuth (PKCE), utilisateur, droits sur les missions.

Juste ce que le hub utilise, sans base ni réseau : une page de connexion qui propose les comptes de
DEV_USERS (défaut : dev,alice), le jeton OAuth, /api/v4/user, la recherche d'un utilisateur et son
rôle sur un projet (DEV_LEVEL, défaut 40 : Maintainer ; le compte « lecteur », s'il est listé, a 20).
Les dépôts des missions sont servis à part (chemins locaux dans dev/hub.json). Bibliothèque standard.

    python gitlab_simule.py --port 8929
"""

import argparse
import base64
import hashlib
import html
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

USERS = [u.strip() for u in os.environ.get("DEV_USERS", "dev,alice").split(",") if u.strip()]
LEVEL = int(os.environ.get("DEV_LEVEL", "40"))
HUB_URL = os.environ.get("HUB_URL", "http://hub.localhost:8780").rstrip("/")
SERVICE_TOKEN = os.environ.get("GITLAB_ACCESS_TOKEN", "jeton-service-dev")
CODES: dict[str, dict] = {}   # code OAuth -> utilisateur, défi PKCE
TOKENS: dict[str, str] = {}   # jeton OAuth -> utilisateur
LOCK = threading.Lock()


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
        if url.path == "/api/v4/projects":
            return self.reply(200, [])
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

    def do_POST(self):
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()).items()}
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
