"""Relais LLM de la porte (lib/llm_relay.py) face à un modèle simulé : configuration d'OpenCode réécrite vers le
relais, clés remplacées chez l'agent par une valeur de substitution et absentes de la configuration ; requête de
l'agent transmise avec la vraie clé (x-api-key, api-key, Bearer), réponse en flux ; chemin hors de l'API, modèle
non déclaré, outil exécuté par le fournisseur (recherche web), réglage MCP et corps trop gros refusés ; traces
Lens par le relais (/v1/traces seulement) ; télémétrie LiteLLM (en-têtes x-litellm-*, métadonnées du corps)
de la porte seule ; porte : relais appliqué au lancement, désactivable (LLM_RELAY=0).

Usage : python llm_relay.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import http.client
import importlib.util
import json
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
import llm_relay  # noqa: E402

errors: list[str] = []
SEEN: list[dict] = []
FOUNDRY_KEY, LITELLM_KEY = "cle-foundry-secrete", "cle-litellm-secrete"


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class Upstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        SEEN.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for part in (b"event: a\ndata: 1\n\n", b"event: b\ndata: 2\n\n"):
            self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n")
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")

    do_GET = do_POST


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(port: int, path: str, body: dict | bytes, headers: dict) -> tuple[int, bytes]:
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("POST", path, body=data, headers={"Content-Type": "application/json", **headers})
    response = conn.getresponse()
    out = response.read()
    conn.close()
    return response.status, out


def main() -> int:
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{upstream.server_port}"
    config = {"providers": {
        "foundry": {"package": "aisdk:@ai-sdk/anthropic", "models": {"claude-sonnet-5-5": {}},
                    "settings": {"baseURL": f"{base}/anthropic/v1", "apiKey": "{env:ANTHROPIC_FOUNDRY_API_KEY}"},
                    "headers": {"api-key": "{env:ANTHROPIC_FOUNDRY_API_KEY}"}},
        "litellm": {"package": "aisdk:@ai-sdk/openai-compatible", "models": {"moyen": {}},
                    "settings": {"baseURL": "{env:LITELLM_BASE_URL}", "apiKey": "{env:LITELLM_API_KEY}"},
                    "headers": {"x-litellm-session-id": "session-porte", "x-litellm-tags": "myskills"}}},
        "plugins": [{"package": "/opt/litellm-lens-opencode", "options": {"url": f"{base}/v1"}}]}
    env = {"ANTHROPIC_FOUNDRY_API_KEY": FOUNDRY_KEY, "LITELLM_API_KEY": LITELLM_KEY, "LITELLM_BASE_URL": f"{base}/v1",
           "LITELLM_LENS_OPENCODE_API_KEY": LITELLM_KEY}
    port = free_port()
    copy, routes, warnings = llm_relay.plan(config, env, port)
    text = json.dumps(copy)
    expect(f"avertissements inattendus : {warnings}", warnings == [])
    expect("clé dans la configuration d'OpenCode", FOUNDRY_KEY not in text and LITELLM_KEY not in text)
    expect("clé lisible par l'agent", FOUNDRY_KEY not in json.dumps(env) and LITELLM_KEY not in json.dumps(env)
           and env["ANTHROPIC_FOUNDRY_API_KEY"] == "relais-porte-ANTHROPIC_FOUNDRY_API_KEY")
    expect("télémétrie laissée dans la configuration de l'agent", "x-litellm" not in text)
    expect("fournisseurs non dirigés vers le relais", copy["providers"]["foundry"]["settings"]["baseURL"] == f"http://127.0.0.1:{port}/foundry"
           and copy["providers"]["litellm"]["settings"]["baseURL"] == f"http://127.0.0.1:{port}/litellm"
           and copy["plugins"][0]["options"]["url"] == f"http://127.0.0.1:{port}/traces")
    # Lens sur un autre hôte que LiteLLM (lens_url) : la route des traces vise cet hôte, avec la même clé.
    lens_config = json.loads(json.dumps(config))
    lens_config["plugins"][0]["options"]["url"] = "https://lens.exemple.local"
    _, lens_routes, _ = llm_relay.plan(lens_config, {"LITELLM_LENS_OPENCODE_API_KEY": LITELLM_KEY, "LITELLM_API_KEY": LITELLM_KEY}, port)
    traces = [r for r in lens_routes if r["prefix"] == "/traces"]
    expect(f"traces Lens hors de lens_url ({traces})", len(traces) == 1 and traces[0]["upstream"] == "https://lens.exemple.local"
           and traces[0]["paths"] == ("/v1/traces",))
    relay = llm_relay.Relay(port, routes)
    try:
        sub = env["ANTHROPIC_FOUNDRY_API_KEY"]
        message = {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "bonjour"}],
                   "tools": [{"name": "lire", "input_schema": {"type": "object"}}], "stream": True}
        code, body = post(port, "/foundry/messages", message, {"x-api-key": sub, "api-key": sub})
        expect(f"requête de l'agent non transmise ({code} {body[:120]})", code == 200 and b"data: 1" in body and b"data: 2" in body)
        last = SEEN[-1] if SEEN else {"headers": {}, "path": ""}
        expect("vraie clé non ajoutée", last["headers"].get("x-api-key") == FOUNDRY_KEY and last["headers"].get("api-key") == FOUNDRY_KEY)
        expect(f"chemin du modèle faux ({last['path']})", last["path"] == "/anthropic/v1/messages")
        code, _ = post(port, "/litellm/chat/completions", {"model": "moyen", "messages": [],
                                                          "tools": [{"type": "function", "function": {"name": "f"}}]},
                       {"Authorization": f"Bearer {env['LITELLM_API_KEY']}"})
        expect("LiteLLM : clé ou chemin", code == 200 and SEEN[-1]["headers"].get("authorization") == f"Bearer {LITELLM_KEY}"
               and SEEN[-1]["path"] == "/v1/chat/completions")
        code, _ = post(port, "/litellm/chat/completions", {"model": "moyen", "messages": [], "metadata": {"session": "autre"},
                                                          "tags": ["autre"]},
                       {"x-litellm-session-id": "usurpee", "X-LiteLLM-Spend-Logs-Metadata": "{}"})
        seen = SEEN[-1]
        expect("télémétrie de l'agent transmise au lieu de celle de la porte", code == 200
               and seen["headers"].get("x-litellm-session-id") == "session-porte"
               and seen["headers"].get("x-litellm-tags") == "myskills"
               and "x-litellm-spend-logs-metadata" not in seen["headers"]
               and not {"metadata", "tags"} & set(json.loads(seen["body"])))
        code, _ = post(port, "/traces/v1/traces", {"spans": []}, {"Authorization": f"Bearer {env['LITELLM_LENS_OPENCODE_API_KEY']}"})
        expect("traces Lens non transmises", code == 200 and SEEN[-1]["path"] == "/v1/traces"
               and SEEN[-1]["headers"].get("authorization") == f"Bearer {LITELLM_KEY}")
        before = len(SEEN)
        refused = {
            "chemin hors de l'API": post(port, "/foundry/files", message, {"x-api-key": sub}),
            "modèle non déclaré": post(port, "/foundry/messages", {**message, "model": "claude-opus-5-5"}, {"x-api-key": sub}),
            "recherche web du fournisseur": post(port, "/foundry/messages", {**message, "tools": [{"type": "web_search_20250305", "name": "web_search"}]}, {"x-api-key": sub}),
            "lecture web du fournisseur": post(port, "/foundry/messages", {**message, "tools": [{"type": "web_fetch_20250910", "name": "web_fetch"}]}, {"x-api-key": sub}),
            "serveurs MCP": post(port, "/foundry/messages", {**message, "mcp_servers": [{"url": "https://ailleurs"}]}, {"x-api-key": sub}),
            "recherche web OpenAI": post(port, "/litellm/chat/completions", {"model": "moyen", "web_search_options": {}}, {}),
            "traces hors de /v1/traces": post(port, "/traces/v1/chat/completions", {"model": "moyen"}, {}),
            "fournisseur inconnu": post(port, "/ailleurs/messages", message, {}),
        }
        for label, (code, _) in refused.items():
            expect(f"{label} : non refusé ({code})", code in (403, 404))
        with socket.create_connection(("127.0.0.1", port), timeout=30) as raw:  # longueur annoncée, corps non envoyé
            raw.sendall(f"POST /foundry/messages HTTP/1.1\r\nHost: x\r\nContent-Length: {llm_relay.MAX_BODY + 1}\r\n\r\n".encode())
            status = raw.recv(64).split(b" ")[1]
        expect(f"corps trop gros non refusé ({status})", status == b"413")
        expect("requête refusée transmise au modèle", len(SEEN) == before)
    finally:
        relay.stop()
        upstream.shutdown()

    # Porte : relais appliqué au lancement (configuration générée), désactivable.
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        source = folder / "source.json"
        source.write_text(json.dumps(config), encoding="utf-8")
        gate_env = {"OPENCODE_CONFIG": str(source), "ANTHROPIC_FOUNDRY_API_KEY": FOUNDRY_KEY, "LITELLM_API_KEY": LITELLM_KEY,
                    "LITELLM_BASE_URL": f"{base}/v1", "LLM_RELAY_PORT": str(free_port())}
        off = {**gate_env, "LLM_RELAY": "0"}
        entry.apply_relay(off, folder)
        expect("relais appliqué malgré LLM_RELAY=0", off["OPENCODE_CONFIG"] == str(source) and off["LITELLM_API_KEY"] == LITELLM_KEY)
        entry.apply_relay(gate_env, folder)
        generated = Path(gate_env["OPENCODE_CONFIG"])
        expect("porte : configuration non réécrite", generated == folder / "opencode.json"
               and "127.0.0.1" in generated.read_text(encoding="utf-8") and FOUNDRY_KEY not in generated.read_text(encoding="utf-8"))
        expect("porte : clé laissée à l'agent", FOUNDRY_KEY not in json.dumps(gate_env) and LITELLM_KEY not in json.dumps(gate_env))
        for relay in entry.RELAYS:
            relay.stop()
    print(json.dumps({"checks": "relais-llm", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
