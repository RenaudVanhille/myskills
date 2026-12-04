"""Coût LLM et budget par session (lib/budget.py, hub_server.py, k8s_sessions.py, aca_sessions.py).

Face à un LiteLLM simulé : clé virtuelle de la session dérivée de la clé du hub (la même à chaque calcul), créée
avec le budget de la mission (budget_usd) ou celui du hub, métadonnées sans identifiant (pseudonyme), clé
d'administration seulement ; session reprise : budget mis à jour ; coût et budget lus (cache), budget atteint
signalé sur la carte, coût de la mission ; clé retirée avec la session ; sans clé d'administration : session
refusée ; budget absent : rien. Backends : clé de la session dans son Secret (Kubernetes, chargé en dernier
pour l'emporter sur la clé partagée) ou dans ses secrets (ACA, à la place de la clé partagée).

Usage : python budget_llm.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SCRIPTS))
os.environ.setdefault("HUB_SECRET", "h" * 40)
import budget  # noqa: E402

errors: list[str] = []
KEYS: dict[str, dict] = {}
CALLS: list[tuple[str, str, dict, str]] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class LiteLLM(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, code: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        key = parse_qs(url.query).get("key", [""])[0]
        CALLS.append(("GET", url.path, {}, self.headers.get("Authorization", "")))
        if key not in KEYS:
            return self.answer(404, {"error": "inconnue"})
        return self.answer(200, {"key": key, "info": {"spend": KEYS[key]["spend"], "max_budget": KEYS[key]["max_budget"]}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        CALLS.append(("POST", self.path, body, self.headers.get("Authorization", "")))
        if self.headers.get("Authorization") != "Bearer admin-litellm":
            return self.answer(401, {"error": "clé"})
        if self.path == "/key/generate":
            if body["key"] in KEYS:
                return self.answer(400, {"error": "existe déjà"})
            KEYS[body["key"]] = {**body, "spend": 0.0}
            return self.answer(200, {"key": body["key"]})
        if self.path == "/key/update":
            KEYS[body["key"]]["max_budget"] = body["max_budget"]
            return self.answer(200, {})
        if self.path == "/key/delete":
            for key in body["keys"]:
                KEYS.pop(key, None)
            return self.answer(200, {})
        return self.answer(404, {})


def check_hub(temp: Path, api: str) -> None:
    import hub_server
    config = {"missions": {"archi/portail": {"repo": "https://gitlab.example/archi/portail.git", "title": "Portail", "budget_usd": 5}},
              "access": {"provider": "gitlab", "api": "https://gitlab.example/api/v4"},
              "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                      "gitlab": {"url": "https://gitlab.example", "client_id": "hub"},
                      "backend": {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K",
                                  "budget": {"api": api, "max_usd": 20, "duration": "30d"}}}}
    hub = hub_server.Hub(config, temp)
    key = budget.key_of(hub.signer.token, "s" * 32)
    expect("clé dérivée, stable", key.startswith("sk-myskills-") and key == budget.key_of(hub.signer.token, "s" * 32)
           and key != budget.key_of(hub.signer.token, "t" * 32))
    os.environ.pop("LITELLM_ADMIN_KEY", None)
    try:
        hub.budget_open("s" * 32, "archi/portail", "alice")
        errors.append("sans clé d'administration : session acceptée")
    except PermissionError:
        pass
    os.environ["LITELLM_ADMIN_KEY"] = "admin-litellm"
    hub.budget_open("s" * 32, "archi/portail", "alice")
    made = KEYS.get(key, {})
    expect(f"clé créée avec le budget de la mission ({made.get('max_budget')})",
           made.get("max_budget") == 5 and made.get("budget_duration") == "30d" and made.get("key_alias") == "myskills-" + "s" * 32)
    expect("métadonnées sans identifiant", made.get("metadata", {}).get("utilisateur", "").startswith("u-")
           and "alice" not in json.dumps(made))
    expect("clé d'administration seule", all(c[3] == "Bearer admin-litellm" for c in CALLS))
    config["missions"]["archi/portail"].pop("budget_usd")
    hub.budget_open("s" * 32, "archi/portail", "alice")
    expect("session reprise : budget mis à jour", KEYS[key]["max_budget"] == 20)

    KEYS[key]["spend"] = 3.5
    records = [{"id": "s" * 32, "mission": "archi/portail", "owner": "alice"}]
    seen = hub.costs(records)
    expect(f"coût et budget lus ({seen})", seen == {"s" * 32: {"spend": 3.5, "max": 20.0}})
    KEYS[key]["spend"] = 25.0
    expect("coût gardé en cache", hub.costs(records)["s" * 32]["spend"] == 3.5)
    budget._cache.clear()
    over = hub.costs(records)["s" * 32]
    expect("carte : budget atteint", "Budget LLM atteint" in hub_server.budget_line(over))
    expect("carte : coût sur budget", "3,50 $ sur 20,00 $" in hub_server.budget_line({"spend": 3.5, "max": 20.0}))
    expect("mission : coût des sessions", "12,25 $" in hub_server.cost_line(12.25) and hub_server.cost_line(None) == "")
    hub.budget_close("s" * 32)
    expect("clé retirée avec la session", key not in KEYS)

    config["hub"]["backend"].pop("budget")
    before = len(CALLS)
    hub.budget_open("u" * 32, "archi/portail", "alice")
    expect("sans budget : rien", len(CALLS) == before and hub.costs(records) == {})


def check_backends() -> None:
    import aca_sessions
    import k8s_sessions
    derive = lambda purpose, value: "k" * 40  # noqa: E731
    plan = {"api": "https://litellm.exemple", "max_usd": 10}
    kcfg = {"hub": {"backend": {"kind": "kubernetes", "image": "img", "namespace": "ns", "api": "https://127.0.0.1:1",
                                "session_secret": "llm-partage", "budget": plan}}}
    items = dict(k8s_sessions.KubeBackend(kcfg, derive, lambda *a, **k: None).resources("m", "u", "c" * 32, "r", "main", 1))
    secret = items["secrets"]["stringData"]
    sources = items["deployments"]["spec"]["template"]["spec"]["containers"][0]["envFrom"]
    expect("k8s : clé de la session dans son Secret", secret.get("LITELLM_API_KEY") == budget.key_of(derive, "c" * 32))
    expect(f"k8s : Secret de la session chargé en dernier ({sources})",
           sources[0]["secretRef"]["name"] == "llm-partage" and sources[-1]["secretRef"]["name"] == items["secrets"]["metadata"]["name"])
    kcfg["hub"]["backend"].pop("budget")
    items = dict(k8s_sessions.KubeBackend(kcfg, derive, lambda *a, **k: None).resources("m", "u", "c" * 32, "r", "main", 1))
    expect("k8s : sans budget, clé partagée", "LITELLM_API_KEY" not in items["secrets"]["stringData"])

    os.environ["CLE_PARTAGEE"] = "partagee"
    acfg = {"hub": {"backend": {"kind": "aca", "image": "img", "subscription": "s", "resource_group": "g", "environment": "e",
                                "storage_account": "a", "session_secrets": {"LITELLM_API_KEY": "CLE_PARTAGEE"}, "budget": plan}}}
    body = aca_sessions.AcaBackend(acfg, derive, lambda *a, **k: None).app_body("s-x", {"mission": "m"}, "u", "d" * 32, "r", "main")
    secrets = {s["name"]: s["value"] for s in body["properties"]["configuration"]["secrets"]}
    env = [e for e in body["properties"]["template"]["containers"][0]["env"] if e["name"] == "LITELLM_API_KEY"]
    expect(f"aca : clé de la session à la place de la clé partagée ({env})",
           env == [{"name": "LITELLM_API_KEY", "secretRef": "llm-budget-key"}]
           and secrets.get("llm-budget-key") == budget.key_of(derive, "d" * 32))


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), LiteLLM)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(prefix="myskills-budget-") as temp:
            check_hub(Path(temp), f"http://127.0.0.1:{server.server_port}")
        check_backends()
    finally:
        server.shutdown()
    print(json.dumps({"checks": "budget-llm", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
