"""Relais LLM de la porte : la clé du modèle (LiteLLM, Azure AI Foundry) reste dans la porte, jamais chez l'agent.

La porte réécrit la configuration d'OpenCode qu'elle génère : chaque fournisseur appelle le relais
(http://127.0.0.1:LLM_RELAY_PORT/<fournisseur>) au lieu du modèle, et les variables de ses clés ({env:NOM} dans
apiKey et headers) prennent chez l'agent une valeur de substitution (relais-porte-NOM). Le relais, dans la porte,
remplace cette valeur par la vraie clé et transmet en flux (SSE), après contrôle :

- chemins de l'API du fournisseur seulement (messages pour Anthropic ; chat/completions, models... sinon) ;
- modèle déclaré dans la configuration d'OpenCode ;
- aucun outil exécuté par le fournisseur (recherche ou lecture web, exécution de code, ordinateur...) :
  il ferait sortir la mission par le modèle ; seuls les outils de l'agent (custom, function) passent ;
- corps borné (MAX_BODY).

Télémétrie LiteLLM (en-têtes x-litellm-*, métadonnées du corps) : posée par la porte seule. Le relais retire celle
que l'agent enverrait et met celle de la configuration générée par la porte : l'agent ne peut pas se faire passer
pour une autre session ou un autre utilisateur dans les coûts.

Traces LiteLLM Lens (plugin) : leur adresse passe aussi par le relais (/v1/traces seulement).
Bibliothèque standard seulement.
"""

import json
import re
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import egress

PLACEHOLDER = "relais-porte-{name}"
ENV_REF = re.compile(r"\{env:([A-Za-z_][A-Za-z0-9_]*)\}")
ANTHROPIC_PATHS = ("/messages", "/messages/count_tokens")
OPENAI_PATHS = ("/chat/completions", "/completions", "/embeddings", "/models", "/responses")
TRACES_PATHS = ("/v1/traces",)
TELEMETRY = "x-litellm-"  # en-têtes de suivi de LiteLLM : de la porte seulement
BODY_TELEMETRY = ("metadata", "litellm_metadata", "tags")  # mêmes champs dans le corps (API compatible OpenAI)
AGENT_TOOLS = {None, "custom", "function"}  # outils exécutés par l'agent ; tout autre type l'est par le fournisseur
MAX_BODY = 32 * 1024 * 1024
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding",
       "upgrade", "host", "content-length", "accept-encoding"}


def expand(value: str, env: dict) -> str:
    return ENV_REF.sub(lambda m: env.get(m.group(1), ""), value or "")


def referenced(provider: dict) -> list[str]:
    """Variables citées par la clé et les en-têtes du fournisseur ({env:NOM})."""
    settings = provider.get("settings") or {}
    values = [settings.get("apiKey") or "", *[str(v) for v in (provider.get("headers") or {}).values()]]
    return sorted({name for value in values for name in ENV_REF.findall(str(value))})


def plan(config: dict, env: dict, port: int) -> tuple[dict, list[dict], list[str]]:
    """Configuration d'OpenCode réécrite pour le relais, routes du relais, avertissements.

    Les variables des clés sont remplacées dans env par leur valeur de substitution (env modifié sur place)."""
    copy, routes, warnings, secrets = json.loads(json.dumps(config)), [], [], {}
    for pid, provider in (copy.get("providers") or {}).items():
        settings = provider.setdefault("settings", {})
        base, names = expand(settings.get("baseURL", ""), env).rstrip("/"), referenced(provider)
        if not base.startswith(("https://", "http://")) or not names:
            warnings.append(f"fournisseur {pid} hors du relais LLM (adresse ou clé absente)")
            continue
        missing = [n for n in names if not env.get(n)]
        if missing:
            warnings.append(f"fournisseur {pid} : variables absentes {', '.join(missing)}")
        anthropic = "anthropic" in str(provider.get("package", ""))
        headers = provider.get("headers") or {}
        fixed = {k: expand(str(v), env) for k, v in headers.items() if k.lower().startswith(TELEMETRY)}
        auth = {k: expand(str(v), env) for k, v in headers.items()}  # appels de la porte elle-même (recherche_web.py)
        if settings.get("apiKey"):  # x-api-key : API Messages de Foundry et de LiteLLM (/v1/messages)
            auth["x-api-key"] = expand(settings["apiKey"], env)
        for key in fixed:  # posés par le relais : l'agent ne les voit ni ne les envoie
            headers.pop(key)
        routes.append({"prefix": f"/{pid}", "upstream": base, "paths": ANTHROPIC_PATHS if anthropic else OPENAI_PATHS,
                       "models": set((provider.get("models") or {}).keys()), "tools": "anthropic" if anthropic else "openai",
                       "secrets": {n: env.get(n, "") for n in names}, "fixed": fixed, "auth": auth})
        secrets.update({n: env.get(n, "") for n in names})
        settings["baseURL"] = f"http://127.0.0.1:{port}/{pid}"
    for plugin in copy.get("plugins") or []:  # LiteLLM Lens : ${url sans /v1}/v1/traces, clé en variable
        options = plugin.get("options") or {}
        url, key = str(options.get("url") or ""), "LITELLM_LENS_OPENCODE_API_KEY"
        if url.startswith(("https://", "http://")) and env.get(key):
            origin = re.sub(r"/v1(/traces)?/*$", "", url.rstrip("/"))
            routes.append({"prefix": "/traces", "upstream": origin, "paths": TRACES_PATHS, "models": set(), "tools": "",
                           "secrets": {key: env[key]}})
            secrets[key] = env[key]
            options["url"] = f"http://127.0.0.1:{port}/traces"
    for name in secrets:
        env[name] = PLACEHOLDER.format(name=name)
    return copy, routes, warnings


def refusal(route: dict, path: str, method: str, body: bytes) -> str:
    """Raison du refus d'une requête de l'agent (vide : transmise)."""
    if path not in route["paths"]:
        return f"chemin {path} hors de l'API du modèle"
    if method == "GET":
        return "" if path.endswith("/models") else "méthode GET refusée"
    if method != "POST":
        return f"méthode {method} refusée"
    if route["prefix"] == "/traces":
        return ""
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        return "corps JSON attendu"
    if not isinstance(data, dict):
        return "corps JSON attendu"
    if route["models"] and data.get("model") not in route["models"]:
        return f"modèle {str(data.get('model'))[:80]} non déclaré"
    tools = data.get("tools") or []
    if not isinstance(tools, list):
        return "outils illisibles"
    for tool in tools:
        kind = tool.get("type") if isinstance(tool, dict) else "?"
        if kind not in AGENT_TOOLS:
            return f"outil {str(kind)[:60]} exécuté par le fournisseur refusé"
    for key in ("web_search_options", "mcp_servers", "container"):
        if key in data:
            return f"réglage {key} refusé"
    return ""


class Relay:
    """Serveur du relais (fil de la porte), sur 127.0.0.1 : le conteneur de l'agent partage le réseau du pod."""

    def __init__(self, port: int, routes: list[dict], log=lambda event, **fields: None, timeout: float = 900):
        self.routes, self.log, self.timeout = routes, log, timeout
        relay = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                relay.handle(self)

            def do_POST(self):
                relay.handle(self)

            do_PUT = do_DELETE = do_PATCH = do_POST

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()

    def answer(self, handler, code: int, text: str) -> None:
        body = json.dumps({"error": {"type": "relais_porte", "message": text}}, ensure_ascii=False).encode()
        handler.send_response(code)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    def handle(self, handler) -> None:
        target = urlparse(handler.path)
        route = next((r for r in self.routes if target.path.startswith(r["prefix"] + "/")), None)
        if route is None:
            return self.answer(handler, 404, "fournisseur inconnu")
        if handler.headers.get("Transfer-Encoding"):
            handler.close_connection = True
            return self.answer(handler, 411, "corps à longueur connue attendu")
        length = int(handler.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            handler.close_connection = True
            return self.answer(handler, 413, f"corps de plus de {MAX_BODY // (1024 * 1024)} Mo")
        body = handler.rfile.read(length) if length else b""
        path = target.path[len(route["prefix"]):]
        reason = refusal(route, path, handler.command, body)
        if reason:
            self.log("llm_refuse", fournisseur=route["prefix"][1:], raison=reason)
            return self.answer(handler, 403, f"relais de la porte : {reason}")
        headers = {}
        for key, value in handler.headers.items():
            if key.lower() in HOP or key.lower().startswith(TELEMETRY):  # télémétrie : celle de la porte seule
                continue
            for name, secret in route["secrets"].items():
                value = value.replace(PLACEHOLDER.format(name=name), secret)
            headers[key] = value
        headers.update(route.get("fixed") or {})
        if route["tools"] == "openai" and body:  # métadonnées de suivi de LiteLLM dans le corps : retirées
            data = json.loads(body)
            if any(key in data for key in BODY_TELEMETRY):
                body = json.dumps({k: v for k, v in data.items() if k not in BODY_TELEMETRY}).encode()
        upstream = urlparse(route["upstream"])
        if body:
            headers["Content-Length"] = str(len(body))
        # par le relais de sortie quand la porte en a un (HTTPS_PROXY, hors NO_PROXY), directement sinon
        conn = egress.connection(route["upstream"], self.timeout,
                                 ssl.create_default_context() if upstream.scheme == "https" else None)
        try:
            conn.request(handler.command, upstream.path.rstrip("/") + path + (f"?{target.query}" if target.query else ""),
                         body=body or None, headers=headers)
            response = conn.getresponse()
        except OSError as error:
            conn.close()
            self.log("llm_injoignable", fournisseur=route["prefix"][1:], erreur=type(error).__name__)
            return self.answer(handler, 502, f"modèle injoignable : {type(error).__name__}")
        handler.send_response(response.status)
        for key, value in response.getheaders():
            if key.lower() not in HOP:
                handler.send_header(key, value)
        handler.send_header("Connection", "close")
        handler.close_connection = True
        handler.end_headers()
        try:
            while chunk := response.read1(65536):  # flux SSE transmis au fil de l'eau
                handler.wfile.write(chunk)
                handler.wfile.flush()
        except OSError:
            pass
        conn.close()
