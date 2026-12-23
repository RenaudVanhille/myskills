"""Missions découvertes dans GitLab : les projets qui portent le topic des missions.

Un projet GitLab qui porte le topic discovery.topic (et, si discovery.group est donné, rangé dans
ce groupe ou ses sous-groupes), non archivé, dont le dépôt est sur un hôte autorisé
(allowed_hosts), est une mission : rien à déclarer dans la configuration. Le hub liste les
missions avec le jeton de l'utilisateur (in_scope) et, à l'ouverture d'une session, lit le projet
avec le jeton de service (register) pour connaître son dépôt et sa branche par défaut.
"""

import os
import threading
import time
from urllib.parse import quote, urlparse

import access
import couches
import egress
import recherche_web

_cache: dict[str, tuple[float, list]] = {}
_lock = threading.Lock()


def access_allowed(host: str, patterns: list[str]) -> bool:
    return any(host == p or (p.startswith("*.") and host.endswith(p[1:])) for p in patterns)


def enabled(config: dict) -> bool:
    return bool(config.get("discovery"))


def _token(config: dict) -> str:
    name = config["access"].get("token_env", "GITLAB_ACCESS_TOKEN")
    token = os.environ.get(name, "")
    if not token:
        raise PermissionError(f"variable {name} vide : jeton GitLab (read_api) attendu pour lister les missions")
    return token


def entry(config: dict, project: dict) -> dict:
    """Mission tirée d'un projet GitLab (forme de missions.<nom> de remote.json)."""
    found = {"_discovered": True, "repo": project["http_url_to_repo"], "web": project["web_url"],
             "project": project["path_with_namespace"], "title": project.get("name") or project["path_with_namespace"],
             "layer": couches.of_topics(config, project.get("topics") or project.get("tag_list") or []),
             "egress": egress.of_topics(config, project.get("topics") or project.get("tag_list") or []),
             "web_search": recherche_web.TOPIC in (project.get("topics") or project.get("tag_list") or []),
             "_seen": time.monotonic()}
    if project.get("default_branch"):
        found["base"] = project["default_branch"]
    return found


def in_scope(config: dict, project: dict) -> bool:
    """Projet mission : topic, groupe, non archivé, dépôt sur un hôte autorisé (allowed_hosts)."""
    rules = config["discovery"]
    host = urlparse(project.get("http_url_to_repo", "")).hostname
    if host and not access_allowed(host, config.get("allowed_hosts", [])):
        return False
    group = rules.get("group", "").strip("/")
    path = project.get("path_with_namespace", "")
    return rules["topic"] in (project.get("topics") or project.get("tag_list") or []) and \
        (not group or path.startswith(group + "/")) and not project.get("archived")


def projects(config: dict) -> list[dict]:
    """Projets missions visibles du compte de service (mis en cache cache_seconds)."""
    rules = config["discovery"]
    with _lock:
        hit = _cache.get("all")
        if hit and time.monotonic() - hit[0] < rules.get("cache_seconds", 300):
            return hit[1]
    api, token = config["access"]["api"].rstrip("/"), _token(config)
    group = rules.get("group", "").strip("/")
    base = f"{api}/groups/{quote(group, safe='')}/projects?include_subgroups=true&" if group else f"{api}/projects?"
    found, page = [], 1
    while True:
        code, batch = access._get(f"{base}topic={quote(rules['topic'])}&archived=false&per_page=100&page={page}", token)
        if code != 200:
            raise PermissionError(f"GitLab : liste des missions, code {code}")
        found += [p for p in batch or [] if in_scope(config, p)]
        if len(batch or []) < 100:
            break
        page += 1
    with _lock:
        _cache["all"] = (time.monotonic(), found)
    return found


def find(config: dict, path: str) -> dict | None:
    """Mission d'après son chemin GitLab, ou None hors du périmètre (topic, groupe)."""
    code, project = access._get(f"{config['access']['api'].rstrip('/')}/projects/{quote(path.strip('/'), safe='')}",
                                _token(config))
    if code != 200 or not project or not in_scope(config, project):
        return None
    return entry(config, project)


def register(config: dict, path: str) -> bool:
    """Ajoute la mission découverte à config["missions"] (dépôt et branche de la session)."""
    if path in config["missions"]:
        return True
    found = find(config, path)
    if found:
        config["missions"][path] = found
    return found is not None


def refresh(config: dict, path: str) -> None:
    """Mission découverte relue dans GitLab si elle date de plus de cache_seconds : ses topics (sorties choisies)
    peuvent avoir changé depuis l'ouverture de la session. Mission sortie du périmètre : laissée telle quelle (les
    droits la refusent)."""
    known = config["missions"].get(path)
    if not known or not known.get("_discovered"):
        return
    if time.monotonic() - known.get("_seen", 0) < config["discovery"].get("cache_seconds", 300):
        return
    found = find(config, path)
    if found:
        config["missions"][path] = found
