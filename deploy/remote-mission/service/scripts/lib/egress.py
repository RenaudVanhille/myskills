"""Sorties des sessions par nom de domaine : liste blanche explicite, réglée par mission.

Sans Private Link, un service public (GitLab SaaS, un modèle, un registre) change d'adresse derrière son CDN : une
NetworkPolicy ou un NSG, qui ne filtrent que par adresse, ne suffisent plus. Les sessions sortent alors par le
relais de sortie (egress_proxy.py), seul composant qui résout les noms et joint Internet ; elles restent sans DNS.

    egress.gate      domaines de la porte, pour toutes les missions (GitLab, modèles)
    egress.catalog   domaines admissibles, par entrée : libellé, domaines, portée porte ou agent
    choix            entrées du catalogue retenues par une mission : topics GitLab sortie-<id> (posés par un
                     mainteneur, dans le hub ou dans GitLab), ou missions.<nom>.egress ; jamais un fichier du
                     dépôt de la mission, où l'agent écrit
    egress.direct    hôtes joints sans le relais (NO_PROXY : Private Link, adresses fixes de la NetworkPolicy)
    egress.hosts     adresses fixées par l'administrateur (nom -> IP), admises même privées

Le hub remet à chaque session deux jetons signés (EGRESS_SECRET, distinct de la clé du hub) : celui de la porte
(egress.gate et tout le choix de la mission) et celui de l'agent (seules les entrées de portée agent ; aucune par
défaut). Le relais vérifie la signature et applique la liste du jeton, sans état. Un changement vaut à l'entrée
suivante dans la session (le hub la redémarre avec ses nouveaux jetons). Bibliothèque standard seulement.
"""

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import urllib.request
from urllib.parse import quote, unquote, urlparse

TOPIC = "sortie-"
SCOPES = ("porte", "agent")
SECRET_ENV = "EGRESS_SECRET"
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")
NO_PROXY_VARS = ("NO_PROXY", "no_proxy")
AGENT_VAR = "EGRESS_AGENT_PROXY"  # jeton de l'agent, remis par la porte à OpenCode (jamais le sien)
LOCAL = ("127.0.0.1", "localhost", "::1")
DOMAIN = re.compile(r"^(\*\.)?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
ENTRY = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
# Services où chacun peut écrire : un domaine autorisé de cette liste est un canal de sortie (signalé par check).
WRITABLE = ("github.com", "githubusercontent.com", "gitlab.com", "bitbucket.org", "pastebin.com", "gist.github.com",
            "drive.google.com", "docs.google.com", "storage.googleapis.com", "dropbox.com", "box.com", "onedrive.live.com",
            "sharepoint.com", "blob.core.windows.net", "s3.amazonaws.com", "amazonaws.com", "huggingface.co",
            "webhook.site", "ngrok.io", "ngrok-free.app", "requestbin.com", "pipedream.net", "notion.so", "slack.com",
            "discord.com", "telegram.org", "transfer.sh", "file.io", "wetransfer.com")


def enabled(config: dict) -> bool:
    return bool(config.get("egress"))


def matches(host: str, patterns: list[str]) -> bool:
    """Nom exact, ou sous-domaine d'un joker *.domaine (pas le domaine lui-même)."""
    host = host.lower().rstrip(".")
    return any(host == p or (p.startswith("*.") and host.endswith(p[1:])) for p in patterns)


def is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text.strip("[]"))
        return True
    except ValueError:
        return False


def problems(config: dict) -> tuple[list[str], list[str]]:
    """Contrôles hors schéma de la section egress : (erreurs, avertissements)."""
    errors, warnings = [], []
    rules = config.get("egress")
    if not rules:
        for name, mission in config.get("missions", {}).items():
            if mission.get("egress"):
                errors.append(f"missions/{name}/egress : section egress absente de la configuration du hub")
        return errors, warnings
    proxy = urlparse(rules["proxy"])
    if proxy.scheme != "http" or not proxy.hostname or proxy.username or proxy.password or proxy.path not in ("", "/"):
        errors.append("egress/proxy : http://hôte:port attendu, sans identifiant ni chemin (le jeton est ajouté par le hub)")
    places = [("egress/gate", rules.get("gate", [])), ("egress/direct", rules.get("direct", [])),
              ("egress/hosts", list(rules.get("hosts", {})))]
    places += [(f"egress/catalog/{key}/domains", entry["domains"]) for key, entry in rules.get("catalog", {}).items()]
    for where, domains in places:
        for domain in domains:
            text = domain.lower()
            if text != domain:
                errors.append(f"{where} : « {domain} » en minuscules attendu")
            elif is_ip(text):
                errors.append(f"{where} : « {domain} » est une adresse ; un nom de domaine est attendu")
            elif not DOMAIN.match(text):
                errors.append(f"{where} : « {domain} » n'est pas un nom de domaine (ex. pypi.org, *.exemple.com)")
            elif text.startswith("*.") and text.count(".") < 2:
                errors.append(f"{where} : joker « {domain} » trop large (un domaine de premier niveau entier)")
            elif any(text == w or text.endswith("." + w) or (text.startswith("*.") and ("." + w).endswith(text[1:]))
                     for w in WRITABLE):
                warnings.append(f"{where} : « {domain} » permet d'écrire chez un tiers, c'est un canal de sortie : "
                                "à ne garder que si la mission en a besoin")
    for name, address in rules.get("hosts", {}).items():
        if not is_ip(address):
            errors.append(f"egress/hosts/{name} : adresse IP attendue, reçu « {address} »")
    for key in rules.get("catalog", {}):
        if not ENTRY.match(key):
            errors.append(f"egress/catalog/{key} : identifiant en minuscules, chiffres et tirets attendu (topic sortie-<id>)")
    catalog = rules.get("catalog", {})
    for name, mission in config.get("missions", {}).items():
        for key in mission.get("egress", []):
            if key not in catalog:
                errors.append(f"missions/{name}/egress : « {key} » absent de egress/catalog ({', '.join(catalog) or 'vide'})")
    return errors, warnings


def of_topics(config: dict, topics: list) -> list[str]:
    """Entrées du catalogue choisies par une mission découverte : ses topics sortie-<id>, hors catalogue ignorés."""
    catalog = (config.get("egress") or {}).get("catalog", {})
    return sorted({t[len(TOPIC):] for t in topics or [] if isinstance(t, str) and t.startswith(TOPIC)
                   and t[len(TOPIC):] in catalog})


def choices(config: dict, mission: dict) -> list[str]:
    """Entrées du catalogue retenues par la mission (configuration ou topics), dans l'ordre du catalogue."""
    catalog = (config.get("egress") or {}).get("catalog", {})
    chosen = set(mission.get("egress") or [])
    return [key for key in catalog if key in chosen]


def domains(config: dict, chosen: list[str]) -> dict[str, list[str]]:
    """Domaines de chaque portée : la porte a egress.gate et tout le choix, l'agent ses seules entrées agent."""
    rules = config.get("egress") or {}
    catalog = rules.get("catalog", {})
    gate, agent = list(rules.get("gate", [])), []
    for key in chosen:
        entry = catalog.get(key)
        if not entry:
            continue
        gate += entry["domains"]
        if entry.get("scope", "agent") == "agent":
            agent += entry["domains"]
    return {"porte": sorted(set(gate)), "agent": sorted(set(agent))}


# -- jetons ---------------------------------------------------------------------------------------------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(secret: bytes, sid: str, mission: str, scope: str, allowed: list[str]) -> str:
    """Jeton de sortie : session, mission, portée et domaines, signés (HMAC-SHA256 de EGRESS_SECRET)."""
    body = _b64(json.dumps({"s": sid, "m": mission, "p": scope, "d": allowed}, separators=(",", ":")).encode())
    return body + "." + _b64(hmac.new(secret, b"egress." + body.encode(), hashlib.sha256).digest())


def read(secret: bytes, token: str) -> dict | None:
    """Contenu d'un jeton signé, None s'il est faux ou mal formé."""
    body, _, tag = (token or "").partition(".")
    try:
        if not body or not hmac.compare_digest(_unb64(tag), hmac.new(secret, b"egress." + body.encode(), hashlib.sha256).digest()):
            return None
        data = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or data.get("p") not in SCOPES or not isinstance(data.get("d"), list):
        return None
    return data


def secret_of(config: dict) -> bytes:
    return os.environ.get((config.get("egress") or {}).get("secret_env", SECRET_ENV), "").encode()


def proxy_url(base: str, token: str, address: str = "") -> str:
    """Adresse du relais avec le jeton en mot de passe (Proxy-Authorization Basic de git, curl, Python)."""
    url = urlparse(base)
    host = address or url.hostname
    host = f"[{host}]" if ":" in host else host
    return f"http://jeton:{quote(token, safe='')}@{host}:{url.port or 3128}"


def plan(config: dict, mission: str, info: dict, sid: str, address: str = "") -> dict:
    """Variables de sortie d'une session : relais de la porte, relais de l'agent (vide sans entrée agent), NO_PROXY,
    et empreinte (fp) qui change avec la liste. {} sans section egress. address : adresse du relais résolue par le
    hub (les sessions n'ont pas de DNS)."""
    rules = config.get("egress")
    if not rules:
        return {}
    secret = secret_of(config)
    allowed = domains(config, choices(config, info))
    gate = proxy_url(rules["proxy"], sign(secret, sid, mission, "porte", allowed["porte"]), address)
    agent = proxy_url(rules["proxy"], sign(secret, sid, mission, "agent", allowed["agent"]), address) if allowed["agent"] else ""
    no_proxy = ",".join([*LOCAL, *rules.get("direct", [])])
    fp = hashlib.sha256(json.dumps([allowed, address, rules["proxy"], no_proxy]).encode()).hexdigest()[:16]
    return {"gate": gate, "agent": agent, "no_proxy": no_proxy, "fp": fp, "domains": allowed}


def gate_env(values: dict) -> dict:
    """Variables de la porte d'après plan() : HTTPS_PROXY (git, Python) et le jeton de l'agent à lui remettre."""
    if not values:
        return {}
    return {"HTTPS_PROXY": values["gate"], "https_proxy": values["gate"], AGENT_VAR: values["agent"],
            "NO_PROXY": values["no_proxy"], "no_proxy": values["no_proxy"]}


def agent_env(env: dict) -> None:
    """Environnement d'OpenCode et des scripts de l'agent, construit depuis celui de la porte : jamais le relais de
    la porte ; celui de l'agent seulement si sa mission lui ouvre un domaine. Les appels locaux (relais LLM de la
    porte) ne passent jamais par le relais."""
    agent = env.pop(AGENT_VAR, "")
    for name in PROXY_VARS:
        env.pop(name, None)
    if agent:
        env["HTTPS_PROXY"] = env["https_proxy"] = agent
    hosts = [h for h in (env.get("NO_PROXY") or env.get("no_proxy") or "").split(",") if h.strip()]
    hosts += [h for h in LOCAL if h not in hosts]
    env["NO_PROXY"] = env["no_proxy"] = ",".join(hosts)


# -- connexions sortantes de la porte (http.client ne lit pas HTTPS_PROXY) ---------------------------------
def connection(url: str, timeout: float, context=None) -> http.client.HTTPConnection:
    """Connexion vers url, par le relais de HTTPS_PROXY si l'hôte n'est pas dans NO_PROXY (tunnel CONNECT avec
    le jeton en Proxy-Authorization), directe sinon."""
    target = urlparse(url)
    https = target.scheme == "https"
    kind = http.client.HTTPSConnection if https else http.client.HTTPConnection
    options = {"context": context} if https and context is not None else {}
    port = target.port or (443 if target.scheme == "https" else 80)
    proxy = urllib.request.getproxies_environment().get("https" if target.scheme == "https" else "http", "")
    if not proxy or urllib.request.proxy_bypass_environment(target.hostname or ""):
        return kind(target.hostname, port, timeout=timeout, **options)
    relay = urlparse(proxy)
    conn = kind(relay.hostname, relay.port or 3128, timeout=timeout, **options)
    headers = {}
    if relay.password is not None:
        pair = f"{unquote(relay.username or '')}:{unquote(relay.password)}".encode()
        headers["Proxy-Authorization"] = "Basic " + base64.b64encode(pair).decode()
    conn.set_tunnel(target.hostname, port, headers=headers)
    return conn
