"""Connexion GitLab du hub (OAuth 2, PKCE) et valeurs signées de ses cookies.

GitLabLogin garde en mémoire les connexions en cours (state OAuth et verifier PKCE, purgés et plafonnés)
et les connexions établies (utilisateur, jeton OAuth read_api write_repository, échéance) : rien sur
disque, un redémarrage du hub demande de se reconnecter. Le jeton ne quitte le hub que dans un appel
signé à la porte d'une session (publication), jamais gardé par elle. Signer : HMAC-SHA256 avec échéance
(cookies du hub et des sessions, jetons CSRF, secrets dérivés de la clé du hub).
Bibliothèque standard seulement.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

MAX_STATES = 10_000  # connexions GitLab en cours (state OAuth), les plus anciennes retirées au-delà
STATE_SECONDS = 600
SCOPE = "read_api write_repository"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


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
        """Secret dérivé de la clé pour un usage (csrf, session-key...) : stable, rien à stocker."""
        return b64(hmac.new(self.key, f"{purpose}:{value}".encode(), hashlib.sha256).digest())


class GitLabLogin:
    """Connexions GitLab des utilisateurs du hub. hub : section hub de la configuration (gitlab, login_hours) ;
    url : adresse du hub (retour OAuth) ; api : API GitLab (/api/v4) ; audit(event, **champs) : journal."""

    def __init__(self, hub: dict, url: str, api: str, audit):
        self.hub, self.url, self.api, self.audit = hub, url, api, audit
        self.gitlab = hub["gitlab"]["url"].rstrip("/")
        self.logins: dict[str, dict] = {}   # identifiant de connexion -> utilisateur, jeton OAuth
        self.states: dict[str, dict] = {}   # state OAuth -> verifier PKCE
        self.lock = threading.Lock()

    def start(self) -> str:
        """Adresse d'autorisation GitLab (state et PKCE S256) vers laquelle renvoyer le navigateur."""
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        with self.lock:
            now = time.time()
            # connexions jamais terminées : purgées, et plafonnées (un GET /connexion en boucle ne remplit pas la mémoire)
            for key in [k for k, v in self.states.items() if v["exp"] <= now]:
                del self.states[key]
            while len(self.states) >= MAX_STATES:
                self.states.pop(next(iter(self.states)))
            self.states[state] = {"verifier": verifier, "exp": now + STATE_SECONDS}
        challenge = b64(hashlib.sha256(verifier.encode()).digest())
        return f"{self.gitlab}/oauth/authorize?" + urlencode({
            "client_id": self.hub["gitlab"]["client_id"], "redirect_uri": self.url + "/oauth/callback",
            "response_type": "code", "scope": SCOPE, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"})

    def finish(self, code: str, state: str) -> tuple[str | None, str]:
        """Retour de GitLab : (identifiant de connexion, message d'erreur). state à usage unique."""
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
            self.audit("connexion_echec", etape=step, code=error.code, detail=detail[:200])
            return None, f"GitLab a refusé la connexion ({step}, code {error.code}) : recommencez"
        except (OSError, ValueError) as error:
            self.audit("connexion_echec", etape=step, erreur=type(error).__name__)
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
        self.audit("connexion", user=user["username"].lower())
        return login, ""

    def get(self, login_id: str) -> dict | None:
        """Connexion encore valide, ou None."""
        with self.lock:
            login = self.logins.get(login_id)
        return login if login and login["exp"] >= time.time() else None

    def of_user(self, user: str) -> dict | None:
        """Connexion valide la plus récente de l'utilisateur (son jeton GitLab sert à publier)."""
        with self.lock:
            found = [l for l in self.logins.values() if l["user"] == user and l["exp"] > time.time()]
        return max(found, key=lambda l: l["exp"]) if found else None

    def forget(self, login_id: str) -> None:
        """Déconnexion : la connexion et son jeton oubliés."""
        with self.lock:
            self.logins.pop(login_id, None)

    def gitlab_get(self, path: str, token: str):
        request = urllib.request.Request(self.api + path, headers={"Authorization": f"Bearer {token}",
                                                                   "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read() or b"null")
