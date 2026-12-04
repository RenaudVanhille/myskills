"""Coût LLM et budget de chaque session : une clé virtuelle LiteLLM par session (hub.backend.budget).

Facultatif, mode LiteLLM seulement (pas Foundry direct). À l'ouverture d'une session, le hub crée dans LiteLLM
(POST /key/generate, clé d'administration du hub) une clé propre à la session, dérivée de la clé du hub (rien à
stocker), avec un budget en dollars (max_usd, remis à zéro tous les `duration` si donné) et les métadonnées de
suivi. La session la reçoit dans la variable key_env à la place de la clé partagée : la porte la garde (relais
LLM), l'agent ne la voit jamais. Budget atteint : LiteLLM refuse les appels de la clé, l'agent s'arrête ; le hub
le montre. Le coût (GET /key/info) s'affiche sur la carte de la session et, sommé, sur chaque mission ; la clé
est supprimée (POST /key/delete) avec la session. Bibliothèque standard seulement.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CACHE_SECONDS = 120
_cache: dict[str, tuple[float, dict | None]] = {}
_lock = threading.Lock()


def options(backend: dict) -> dict:
    return backend.get("budget") or {}


def enabled(backend: dict) -> bool:
    return bool(options(backend).get("max_usd"))


def key_of(derive, sid: str) -> str:
    """Clé virtuelle de la session : dérivée de la clé du hub, la même à chaque calcul."""
    return "sk-myskills-" + derive("litellm-budget", sid)[:40]


def session_secret(backend: dict, sid: str, derive) -> dict:
    """{variable: clé} à donner à la session (secret), ou rien sans budget."""
    return {options(backend).get("key_env", "LITELLM_API_KEY"): key_of(derive, sid)} if enabled(backend) else {}


def limit(backend: dict, mission: dict | None = None) -> float:
    """Budget d'une session en dollars : budget_usd de la mission (configuration statique), sinon max_usd."""
    value = (mission or {}).get("budget_usd") or options(backend).get("max_usd") or 0
    return float(value)


class Client:
    def __init__(self, backend: dict):
        self.options = options(backend)
        self.api = str(self.options.get("api", "")).rstrip("/")

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        token = os.environ.get(self.options.get("admin_key_env", "LITELLM_ADMIN_KEY"), "")
        if not token:
            raise PermissionError(f"variable {self.options.get('admin_key_env', 'LITELLM_ADMIN_KEY')} vide : "
                                  "clé d'administration LiteLLM attendue pour les budgets")
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.api + path, data=data, method=method,
                                         headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read() or b"{}")
            except ValueError:
                return error.code, {}

    def create(self, key: str, sid: str, mission: str, user: str, max_usd: float) -> None:
        """Clé de la session dans LiteLLM ; déjà là (session reprise) : budget remis à la valeur demandée."""
        body = {"key": key, "key_alias": f"myskills-{sid}", "max_budget": max_usd,
                "metadata": {"service": "myskills", "mission": mission, "session": sid, "utilisateur": user},
                "tags": ["myskills", f"mission:{mission}"]}
        if self.options.get("duration"):
            body["budget_duration"] = self.options["duration"]
        if self.options.get("models"):
            body["models"] = list(self.options["models"])
        code, answer = self.call("POST", "/key/generate", body)
        if code in (200, 201):
            return
        code, answer = self.call("POST", "/key/update", {"key": key, "max_budget": max_usd})
        if code not in (200, 201):
            raise OSError(f"LiteLLM : clé de la session non créée (code {code})")

    def info(self, key: str) -> dict | None:
        """{spend, max} de la clé (gardé CACHE_SECONDS) ; None si LiteLLM ne répond pas."""
        with _lock:
            hit = _cache.get(key)
            if hit and time.time() - hit[0] < CACHE_SECONDS:
                return hit[1]
        try:
            code, answer = self.call("GET", f"/key/info?key={key}")
            info = answer.get("info") if code == 200 and isinstance(answer, dict) else None
            found = ({"spend": max(0.0, float(info.get("spend") or 0)),
                      "max": float(info["max_budget"]) if info.get("max_budget") is not None else None}
                     if isinstance(info, dict) else None)
        except (OSError, PermissionError, ValueError, TypeError):
            found = None
        with _lock:
            _cache[key] = (time.time(), found)
            if len(_cache) > 5000:
                _cache.pop(next(iter(_cache)))
        return found

    def delete(self, key: str) -> None:
        self.call("POST", "/key/delete", {"keys": [key]})
        with _lock:
            _cache.pop(key, None)


def costs(backend: dict, derive, records: list[dict]) -> dict[str, dict]:
    """{session: {spend, max}} des sessions données, lus en parallèle ; rien sans budget."""
    if not enabled(backend) or not records:
        return {}
    client = Client(backend)
    with ThreadPoolExecutor(max_workers=8) as pool:
        found = pool.map(lambda r: (r["id"], client.info(key_of(derive, r["id"]))), records[:200])
    return {sid: info for sid, info in found if info is not None}


def dollars(value: float) -> str:
    return f"{value:,.2f} $".replace(",", " ").replace(".", ",")
