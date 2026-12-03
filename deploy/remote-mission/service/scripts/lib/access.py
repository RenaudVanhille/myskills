"""Qui peut faire quoi dans quelle mission : rôle de l'utilisateur sur le projet GitLab de la mission.

Le hub vérifie le rôle de l'utilisateur connecté (nom GitLab) sur le projet de la mission, groupes
hérités compris (members/all), avec le jeton de service (read_api) : à l'affichage des missions,
à l'ouverture et à chaque entrée dans une session, puis toutes les hub.sweep_minutes.

    Reporter (20) et plus : voir la mission ; Developer (30) et plus : ouvrir une session.
    Seuils : access.read_level et access.write_level.

Toute erreur (GitLab injoignable, utilisateur introuvable) refuse l'accès.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlparse

LEVELS = {0: "aucun", 10: "Guest", 15: "Planner", 20: "Reporter", 30: "Developer", 40: "Maintainer", 50: "Owner"}
_cache: dict[tuple, tuple[float, int]] = {}
_lock = threading.Lock()


def project_of(mission: dict) -> str:
    """Chemin du projet GitLab : mission.project, sinon tiré de l'URL du dépôt."""
    if mission.get("project"):
        return mission["project"]
    repo = mission["repo"]
    path = urlparse(repo).path if "://" in repo else repo.split(":", 1)[-1]
    return path.strip("/").removesuffix(".git")


def _get(url: str, token: str) -> tuple[int, object]:
    request = urllib.request.Request(url, headers={"PRIVATE-TOKEN": token, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None


def gitlab_level(access: dict, project: str, user: str) -> int:
    token = os.environ.get(access.get("token_env", "GITLAB_ACCESS_TOKEN"), "")
    if not token:
        raise PermissionError(f"variable {access.get('token_env', 'GITLAB_ACCESS_TOKEN')} vide : "
                              "jeton GitLab (read_api) attendu pour lire les droits")
    api = access["api"].rstrip("/")
    if "@" in user:
        code, found = _get(f"{api}/users?search={quote(user)}", token)
        wanted = user.lower()
        users = [u for u in (found or []) if wanted in {str(u.get(k, "")).lower()
                                                      for k in ("email", "public_email", "commit_email")}]
    else:
        code, users = _get(f"{api}/users?username={quote(user)}", token)
    if code != 200:
        raise PermissionError(f"GitLab : recherche de l'utilisateur, code {code}")
    if len(users or []) != 1:
        raise PermissionError(f"utilisateur « {user} » introuvable dans GitLab (courriel public, ou jeton "
                              "administrateur pour les courriels privés)")
    return member_level(api, token, f"projects/{quote(project, safe='')}", users[0]["id"], project)


def member_level(api: str, token: str, scope: str, uid: int, label: str) -> int:
    """Rôle d'un utilisateur sur un projet ou un groupe (scope : projects/<id>, groups/<id>), hérité compris."""
    code, member = _get(f"{api}/{scope}/members/all/{uid}", token)
    if code == 404:
        return 0
    if code != 200:
        raise PermissionError(f"GitLab : droits sur {label}, code {code}")
    return int(member.get("access_level", 0))


def user_id(access: dict, user: str) -> int:
    """Identifiant GitLab d'un nom d'utilisateur (jeton de service)."""
    token = os.environ.get(access.get("token_env", "GITLAB_ACCESS_TOKEN"), "")
    code, users = _get(f"{access['api'].rstrip('/')}/users?username={quote(user)}", token)
    if code != 200 or len(users or []) != 1:
        raise PermissionError(f"utilisateur « {user} » introuvable dans GitLab")
    return int(users[0]["id"])


def group_level(access: dict, group: str, user: str) -> int:
    """Rôle de l'utilisateur sur un groupe GitLab (création de missions)."""
    token = os.environ.get(access.get("token_env", "GITLAB_ACCESS_TOKEN"), "")
    return member_level(access["api"].rstrip("/"), token, f"groups/{quote(group, safe='')}", user_id(access, user), group)


def level(config: dict, name: str, user: str) -> int:
    access = config["access"]
    key = (name, user.lower())
    with _lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < access.get("cache_seconds", 300):
            return hit[1]
    if name not in config.get("missions", {}):
        raise ValueError(f"mission « {name} » absente de la configuration du hub")
    found = gitlab_level(access, project_of(config["missions"][name]), user)
    with _lock:
        _cache[key] = (time.monotonic(), found)
    return found


ACTIONS = {"start": "ouvrir une session"}


def check(config: dict, name: str, user: str | None, write: bool, action: str | None = None) -> str | None:
    """None si l'utilisateur peut agir, sinon la raison du refus (affichée par le hub)."""
    access = config.get("access")
    if not access:
        return None
    if not user:
        return "utilisateur inconnu"
    try:
        got = level(config, name, user)
    except (PermissionError, OSError, ValueError) as error:
        return f"accès refusé, droits illisibles : {error}"
    need = access.get("write_level", 30) if write else access.get("read_level", 20)
    if got < need:
        return (f"accès refusé : {user} a le rôle {LEVELS.get(got, got)} sur la mission « {name} », "
                f"{LEVELS.get(need, need)} requis pour "
                f"{ACTIONS.get(action) or ('ouvrir une session' if write else 'voir la mission')}")
    return None
