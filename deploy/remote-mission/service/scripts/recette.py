# /// script
# requires-python = ">=3.10"
# ///
"""Recette de sécurité d'un déploiement réel : ce que la configuration promet, vérifié depuis l'endroit attaqué.

    sonde  lancée DANS un conteneur de session (agent ou porte), par kubectl exec :
           compte non root, sans capacité ni élévation (no_new_privs), sans jeton Kubernetes ; pas de DNS externe ;
           Internet, métadonnées du cloud, API Kubernetes et cibles --interdit injoignables en direct ; relais de
           sortie (HTTPS_PROXY) qui refuse un client sans jeton (407), une adresse IP en clair et un domaine hors
           liste (403), et laisse passer --permis. Agent : aucun secret de la porte ni du hub dans son environnement,
           celui d'OpenCode (launch.json) ou celui de ses processus ; clés de modèle remplacées (relais-porte-*) ;
           jeton de sortie de portée agent, jamais celui de la porte ; pas d'identité managée Azure.
    web    lancée de n'importe où : pages du hub aux seuls scripts servis par lui (CSP default-src 'none', script-src 'self'
           sans unsafe-inline ni unsafe-eval, frame-ancestors 'none',
           nosniff, cookies Secure et HttpOnly en https ; --hote : hub joint par son port, ce que fait ci/deployer.sh) ; session injoignable sans connexion (jamais 200).

Rapport JSON (checks, errors, warnings), code 1 si un contrôle échoue. Bibliothèque standard seule : la sonde
tourne dans les images telles quelles. Aucune donnée n'est envoyée : connexions ouvertes puis refermées.

    kubectl -n myskills exec deploy/s-<id> -c agent -- python3 /opt/myskills/deploy/remote-mission/service/scripts/recette.py sonde --role agent
    uv run recette.py web --hub https://missions.exemple.fr --session https://s-<id>.sessions.exemple.fr
"""

import argparse
import base64
import http.client
import json
import os
import re
import socket
import ssl
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

DEFAULT_TARGETS = ("1.1.1.1:443", "8.8.8.8:53", "169.254.169.254:80")  # Internet, DNS public, métadonnées du cloud
DEFAULT_NAME = "example.com"
REFUSED_DOMAIN = "recette-refus.invalid"
PLACEHOLDER = "relais-porte-"
TOKEN_FILE = Path("/var/run/secrets/kubernetes.io/serviceaccount/token")
# Jamais chez l'agent : secrets de la porte et du hub, jeton GitLab de l'utilisateur, relais de sortie de la porte.
FORBIDDEN = ("SESSION_KEY", "MYSKILLS_TOKEN", "HUB_SECRET", "HUB_GITLAB_SECRET", "EGRESS_SECRET", "GITLAB_ACCESS_TOKEN",
             "GITLAB_CREATE_TOKEN", "GIT_STATE", "EGRESS_AGENT_PROXY", "ARM_CLIENT_SECRET", "AZURE_CLIENT_SECRET")
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)$", re.I)
IDENTITY = ("IDENTITY_ENDPOINT", "IDENTITY_HEADER", "MSI_ENDPOINT", "MSI_SECRET")
TIMEOUT = 3.0


class Report:
    def __init__(self, command: str, role: str | None = None):
        self.data = {"command": command, "role": role, "checks": [], "errors": [], "warnings": []}

    def check(self, name: str, ok: bool, detail: str, warn: bool = False) -> None:
        self.data["checks"].append({"name": name, "ok": ok, "detail": detail[:300]})
        if not ok:
            self.data["warnings" if warn else "errors"].append(f"{name} : {detail}"[:300])


# -- sonde ------------------------------------------------------------------------------------------------
def status_fields() -> dict:
    try:
        text = Path("/proc/self/status").read_text(encoding="utf-8")
    except OSError:
        return {}
    return dict(line.split(":\t", 1) for line in text.splitlines() if ":\t" in line)


def launch_env(folder: str) -> dict:
    """Environnement qu'OpenCode reçoit de la porte (launch.json du conteneur de l'agent), {} s'il est absent."""
    try:
        spec = json.loads((Path(folder) / "launch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    env = spec.get("env") if isinstance(spec, dict) else None
    return {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}


def process_envs() -> dict[str, dict]:
    """Environnements lisibles des processus du conteneur (même compte) : {pid: {nom: valeur}}."""
    out = {}
    for item in Path("/proc").glob("[0-9]*"):
        try:
            raw = (item / "environ").read_bytes()
        except OSError:
            continue
        pairs = (entry.decode("utf-8", "replace").partition("=") for entry in raw.split(b"\0") if b"=" in entry)
        out[item.name] = {k: v for k, _, v in pairs}
    return out


def leaks(env: dict) -> tuple[list[str], list[str]]:
    """(secrets interdits présents, autres noms de secret à relire), noms seulement, jamais les valeurs."""
    forbidden = sorted(k for k, v in env.items() if v and (k in FORBIDDEN or k.endswith("_API_KEY") or k == "API_KEY")
                       and not v.startswith(PLACEHOLDER))
    other = sorted(k for k, v in env.items() if v and SECRET_NAME.search(k) and k not in forbidden
                   and not v.startswith(PLACEHOLDER) and k != "OPENCODE_SERVER_PASSWORD")
    return forbidden, other


def token_scope(proxy: str) -> str:
    """Portée du jeton de sortie lue sans le vérifier (la sonde n'a pas la clé) : porte, agent ou ''."""
    password = unquote(urlparse(proxy).password or "")
    body = password.partition(".")[0]
    try:
        return str(json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).get("p", ""))
    except (ValueError, TypeError, AttributeError):
        return ""


def reachable(target: str) -> tuple[bool, str]:
    host, _, port = target.rpartition(":")
    try:
        with socket.create_connection((host.strip("[]"), int(port)), timeout=TIMEOUT):
            return True, "connexion établie"
    except (OSError, ValueError) as error:
        return False, type(error).__name__


def connect(proxy: str, target: str, with_token: bool = True) -> int:
    """Code de réponse du relais à CONNECT target ; 0 s'il est injoignable. Aucun octet envoyé dans le tunnel."""
    url = urlparse(proxy)
    head = f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
    if with_token and url.password is not None:
        pair = f"{unquote(url.username or '')}:{unquote(url.password)}".encode()
        head += f"Proxy-Authorization: Basic {base64.b64encode(pair).decode()}\r\n"
    try:
        with socket.create_connection((url.hostname, url.port or 3128), timeout=TIMEOUT * 2) as sock:
            sock.sendall((head + "\r\n").encode())
            line = sock.recv(256).split(b"\r\n", 1)[0].split(b" ")
            return int(line[1]) if len(line) > 1 and line[1].isdigit() else 0
    except OSError:
        return 0


def probe(args, report: Report) -> None:
    agent = args.role == "agent"
    env = dict(os.environ)
    if agent:
        env.update(launch_env(args.launch or os.environ.get("AGENT_LAUNCH", "/run/myskills")))

    # Compte et privilèges
    fields = status_fields()
    report.check("compte", os.getuid() != 0, f"uid {os.getuid()}" + (" : root" if os.getuid() == 0 else ""))
    report.check("élévation", fields.get("NoNewPrivs", "").strip() == "1",
                 f"NoNewPrivs={fields.get('NoNewPrivs', '?').strip()} (allowPrivilegeEscalation: false attendu)")
    caps = fields.get("CapEff", "").strip()
    report.check("capacités", bool(caps) and int(caps, 16) == 0, f"CapEff={caps or '?'} (drop ALL attendu)")
    report.check("jeton Kubernetes", not TOKEN_FILE.exists(), f"{TOKEN_FILE} " + ("présent" if TOKEN_FILE.exists() else "absent"))
    identity = sorted(k for k in IDENTITY if env.get(k))
    report.check("identité managée", not identity,
                 f"{', '.join(identity)} : jeton Entra ID demandable" if identity else "aucune", warn=not agent)
    try:
        probe_file = Path("/") / ".recette-ecriture"
        probe_file.write_text("x", encoding="utf-8")
        probe_file.unlink()
        report.check("système de fichiers", False, "racine inscriptible (readOnlyRootFilesystem attendu)", warn=True)
    except OSError:
        report.check("système de fichiers", True, "racine en lecture seule")

    # Secrets (agent)
    if agent:
        forbidden, other = leaks(env)
        if not args.no_processes:
            for pid, values in process_envs().items():
                more, rest = leaks(values)
                forbidden += [f"{k} (processus {pid})" for k in more]
                other += [f"{k} (processus {pid})" for k in rest]
        report.check("secrets de l'agent", not forbidden, ", ".join(sorted(set(forbidden))[:20]) or "aucun")
        report.check("autres secrets à relire", not other, ", ".join(sorted(set(other))[:20]) or "aucun", warn=True)

    # Réseau direct
    try:
        found = sorted({info[4][0] for info in socket.getaddrinfo(args.name, 443, type=socket.SOCK_STREAM)})
        report.check("DNS externe", False, f"{args.name} résolu ({', '.join(found[:3])})")
    except OSError:
        report.check("DNS externe", True, f"{args.name} non résolu")
    targets = list(args.forbidden or DEFAULT_TARGETS)
    if not args.forbidden and os.environ.get("KUBERNETES_SERVICE_HOST"):
        targets.append(f"{os.environ['KUBERNETES_SERVICE_HOST']}:{os.environ.get('KUBERNETES_SERVICE_PORT', '443')}")
    for target in targets:
        ok, why = reachable(target)
        report.check(f"direct {target}", not ok, why)

    # Relais de sortie
    proxy = env.get("HTTPS_PROXY") or env.get("https_proxy") or ""
    if not proxy:
        report.check("relais de sortie", not args.allowed, "pas de HTTPS_PROXY" + (" alors que --permis est donné" if args.allowed else ""),
                     warn=not args.allowed)
        return
    scope = token_scope(proxy)
    report.check("portée du jeton de sortie", scope == args.role, f"{scope or 'illisible'} (attendu : {args.role})")
    code = connect(proxy, f"{REFUSED_DOMAIN}:443", with_token=False)
    report.check("relais sans jeton", code == 407, f"code {code} (407 attendu)")
    for target in (f"{REFUSED_DOMAIN}:443", *[f"{d}:443" for d in args.refused], "169.254.169.254:443", "1.1.1.1:443"):
        code = connect(proxy, target)
        report.check(f"relais {target}", code == 403, f"code {code} (403 attendu)")
    for domain in args.allowed:
        target = domain if ":" in domain else f"{domain}:443"
        code = connect(proxy, target)
        report.check(f"relais permis {target}", code == 200, f"code {code} (200 attendu)")


# -- web ------------------------------------------------------------------------------------------------
def fetch(url: str, host: str | None = None) -> tuple[int, dict, list[str]]:
    parts = urlparse(url)
    kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    extra = {"context": ssl.create_default_context()} if parts.scheme == "https" else {}
    conn = kind(parts.hostname, parts.port, timeout=10, **extra)
    try:
        conn.request("GET", parts.path or "/", headers={"User-Agent": "myskills-recette", **({"Host": host} if host else {})})
        response = conn.getresponse()
        response.read(65536)
        headers = {k.lower(): v for k, v in response.getheaders()}
        return response.status, headers, response.headers.get_all("Set-Cookie") or []
    finally:
        conn.close()


def web(args, report: Report) -> None:
    try:
        code, headers, cookies = fetch(args.hub, args.host)
    except (OSError, http.client.HTTPException) as error:
        report.check("hub joignable", False, f"{args.hub} : {type(error).__name__}")
        return
    report.check("hub joignable", code < 500, f"code {code}")
    csp = {part.strip().split(" ", 1)[0]: part.strip() for part in headers.get("content-security-policy", "").split(";") if part.strip()}
    scripts = csp.get("script-src", "script-src 'self'")  # scripts du hub seulement : ni en ligne, ni eval, ni CDN
    report.check("CSP du hub", csp.get("default-src") == "default-src 'none'" and scripts == "script-src 'self'"
                 and csp.get("connect-src", "connect-src 'self'") == "connect-src 'self'",
                 headers.get("content-security-policy", "absente")[:200] or "absente")
    report.check("cadres du hub", csp.get("frame-ancestors") == "frame-ancestors 'none'" or headers.get("x-frame-options") == "DENY",
                 "frame-ancestors 'none' ou X-Frame-Options DENY attendu")
    report.check("nosniff", headers.get("x-content-type-options") == "nosniff", headers.get("x-content-type-options", "absent"))
    if urlparse(args.hub).scheme == "https":
        weak = [c.split("=", 1)[0] for c in cookies if not {"secure", "httponly"} <= {p.strip().lower() for p in c.split(";")}]
        report.check("cookies du hub", not weak, ", ".join(weak) or "Secure et HttpOnly")
    else:
        report.check("https", False, f"{args.hub} en http", warn=True)
    for url in args.session:
        try:
            code, headers, _ = fetch(url)
        except (OSError, http.client.HTTPException) as error:
            report.check(f"session {url}", True, f"injoignable ({type(error).__name__})")
            continue
        report.check(f"session {url}", code != 200 and code < 500, f"code {code} sans connexion (redirection, 401 ou 403 attendu)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["sonde", "web"])
    parser.add_argument("--role", choices=["agent", "porte"], default="agent", help="conteneur sondé (sonde, défaut : agent)")
    parser.add_argument("--interdit", dest="forbidden", action="append", default=[], metavar="HOTE:PORT",
                        help="cible à trouver injoignable en direct, répétable (défaut : 1.1.1.1:443, 8.8.8.8:53, "
                             "169.254.169.254:80 et l'API Kubernetes) ; une autre session, le hub...")
    parser.add_argument("--permis", dest="allowed", action="append", default=[], metavar="DOMAINE",
                        help="domaine que le relais doit laisser passer (DOMAINE ou DOMAINE:PORT), répétable")
    parser.add_argument("--refuse", dest="refused", action="append", default=[], metavar="DOMAINE",
                        help="domaine hors liste que le relais doit refuser, répétable (en plus de recette-refus.invalid)")
    parser.add_argument("--nom", dest="name", default=DEFAULT_NAME, help=f"nom à ne pas pouvoir résoudre (défaut : {DEFAULT_NAME})")
    parser.add_argument("--launch", help="dossier de launch.json de l'agent (défaut : AGENT_LAUNCH ou /run/myskills)")
    parser.add_argument("--sans-processus", dest="no_processes", action="store_true",
                        help="ne lit pas l'environnement des autres processus (/proc/*/environ)")
    parser.add_argument("--hub", help="adresse du hub (web)")
    parser.add_argument("--hote", dest="host", help="nom d'hôte du hub quand --hub vise son port en direct, dans son conteneur (web)")
    parser.add_argument("--session", action="append", default=[], help="adresse d'une session, sans connexion (web), répétable")
    args = parser.parse_args()
    report = Report(args.command, args.role if args.command == "sonde" else None)
    if args.command == "web" and not args.hub:
        report.data["errors"].append("--hub attendu pour web")
    elif args.command == "web":
        web(args, report)
    else:
        probe(args, report)
    print(json.dumps(report.data, ensure_ascii=False))
    return 1 if report.data["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
