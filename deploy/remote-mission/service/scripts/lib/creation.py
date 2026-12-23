"""Nouvelle mission depuis le hub : projet GitLab créé dans un groupe des missions, squelette, droits.

Le hub crée le projet avec un jeton de groupe (creation.token_env, portée api, rôle Maintainer sur
les seuls groupes de creation.groups) : le jeton OAuth de l'utilisateur garde sa portée étroite
(read_api, write_repository). Étapes, toutes vérifiées :

    1. rôle de l'utilisateur sur le groupe (jeton de service, hérité compris) >= creation.level ;
    2. projet privé, topic des missions (discovery.topic), branche main ;
    3. squelette de mission de la couche choisie (myskills : mission.py init --no-git, skill
       mission-workspace ; autre couche : fichiers de son layer.json) en un commit, topic couche-<id> ;
    4. utilisateur Maintainer du projet (s'il ne l'est pas déjà par le groupe).

Un échec après la création du projet le supprime : rien n'est laissé à moitié.

Mission éphémère (creation.ephemeral) : mêmes contrôles, mais rien dans GitLab ; la session pose elle-même le
squelette (write_skeleton) et l'utilisateur télécharge le projet.
"""

import base64
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import access
import couches
import discovery
import egress

TITLE = re.compile(r"^[^\W_][\w .+-]{1,78}[^\W_]$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")
MAINTAINER = 40
EPHEMERAL = "~ephemere/"
MISSION_PY = Path(__file__).resolve().parents[5] / "skills" / "mission-workspace" / "scripts" / "mission.py"


class CreationError(Exception):
    """Refus ou échec affichable à l'utilisateur."""


def enabled(config: dict) -> bool:
    return bool(config.get("creation")) and discovery.enabled(config)


def slug(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", text)).strip("-")[:60].strip("-")


def groups_for(config: dict, user: str) -> list[str]:
    """Groupes de creation.groups où l'utilisateur a le rôle requis (illisible : aucun)."""
    rules = config["creation"]
    need = rules.get("level", 30)
    found = []
    for group in rules["groups"]:
        try:
            if access.group_level(config["access"], group, user) >= need:
                found.append(group)
        except (PermissionError, OSError, ValueError):
            continue
    return found


def _token(config: dict) -> str:
    name = config["creation"].get("token_env", "GITLAB_CREATE_TOKEN")
    token = os.environ.get(name, "")
    if not token:
        raise CreationError(f"variable {name} vide : jeton du groupe des missions (portée api) attendu")
    return token


def _call(config: dict, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(config["access"]["api"].rstrip("/") + path, data=data, method=method,
                                     headers={"PRIVATE-TOKEN": _token(config), "Accept": "application/json",
                                              "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read() or b"null")
        except ValueError:
            return error.code, None


def choices(config: dict) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """Couches et natures proposées à la création : (couche, libellé, [(valeur couche/nature, libellé)])."""
    return [(name, layer["label"], [(f"{name}/{key}", label) for key, label in layer["natures"].items()])
            for name, layer in couches.configured(config).items()]


def skeleton(nature: str, title: str, layer: dict | None = None, description: str = "") -> list[dict]:
    """Fichiers du squelette de mission, en actions de commit GitLab : mission.py init --no-git (couche myskills)
    ou fichiers du layer.json de la couche."""
    if layer and layer["skeleton"]["mode"] == "files":
        return [{"action": "create", "file_path": name, "encoding": "base64", "content": base64.b64encode(data).decode()}
                for name, data in sorted(couches.skeleton_files(layer, title, description, nature).items())]
    try:
        return _skeleton(nature, title)
    except (OSError, subprocess.SubprocessError) as error:
        raise CreationError(f"squelette de mission impossible ({type(error).__name__} : {error})"[:300]) from error


def _skeleton(nature: str, title: str) -> list[dict]:
    with tempfile.TemporaryDirectory(prefix="myskills-creation-") as tmp:
        folder = Path(tmp) / "mission"
        done = subprocess.run([sys.executable, str(MISSION_PY), "init", str(folder), "--nature", nature,
                               "--name", title, "--no-git"], capture_output=True, text=True, encoding="utf-8",
                              timeout=60)
        try:
            report = json.loads(done.stdout or "{}")
        except ValueError:
            report = {}
        if done.returncode != 0 or report.get("errors"):
            raise CreationError("squelette de mission : " + "; ".join(report.get("errors") or [done.stderr[-200:]]))
        return [{"action": "create", "file_path": f.relative_to(folder).as_posix(), "encoding": "base64",
                 "content": base64.b64encode(f.read_bytes()).decode()}
                for f in sorted(folder.rglob("*")) if f.is_file()]


def validated(config: dict, user: str, group: str, title: str, nature: str, exits: list[str] | None) -> tuple[dict, str]:
    """(couche, nature) d'une demande de mission contrôlée : groupe, rôle de l'utilisateur, nature, nom, sorties."""
    rules = config["creation"]
    if group not in rules["groups"]:
        raise CreationError("groupe hors des groupes de création des missions")
    name, _, nature = nature.rpartition("/")
    layers = couches.configured(config)
    layer = layers.get(name or couches.default(config))
    if layer is None:
        raise CreationError(f"couche inconnue : {', '.join(layers)} possibles")
    if nature not in layer["natures"]:
        raise CreationError(f"nature inconnue pour {layer['label']} : {', '.join(layer['natures'])} possibles")
    path = slug(title)
    if not TITLE.match(title) or not SLUG.match(path):
        raise CreationError("nom de 3 à 80 caractères : lettres, chiffres, espaces, « . », « + », « - »")
    try:
        allowed = access.group_level(config["access"], group, user) >= rules.get("level", 30)
    except (PermissionError, OSError, ValueError) as error:
        raise CreationError(f"droits sur le groupe illisibles : {error}") from error
    if not allowed:
        raise CreationError(f"rôle {access.LEVELS.get(rules.get('level', 30))} requis sur le groupe {group}")
    unknown = sorted(set(exits or []) - set((config.get("egress") or {}).get("catalog", {})))
    if unknown:
        raise CreationError(f"sorties inconnues : {', '.join(unknown)}")
    return layer, nature


def ephemeral_enabled(config: dict) -> bool:
    return enabled(config) and bool(config["creation"].get("ephemeral"))


def ephemeral_days(config: dict) -> float:
    """Jours sans usage avant la suppression d'une session éphémère (creation.ephemeral.retention_days, 3)."""
    return float(((config.get("creation") or {}).get("ephemeral") or {}).get("retention_days", 3))


def ephemeral_mission(config: dict, user: str, group: str, title: str, nature: str, exits: list[str] | None = None) -> tuple[str, dict, dict]:
    """Mission éphémère : rien n'est créé dans GitLab. (identifiant, couche, ephemeral de la session). Le groupe donne
    le droit de l'ouvrir et d'y entrer. L'identifiant commence par « ~ », impossible dans un chemin GitLab, et ne dit
    rien de la mission (il part dans le suivi des coûts)."""
    title = title.strip()
    layer, nature = validated(config, user, group, title, nature, exits)
    if couches.where(layer, nature) == "local":
        raise CreationError("ce parcours lit du code et se mène sur votre poste : pas de mission éphémère")
    return EPHEMERAL + secrets.token_hex(6), layer, {
        "title": title, "group": group, "layer": layer["id"], "nature": nature, "exits": sorted(set(exits or []))}


def register_ephemeral(config: dict, user: str, info: dict, group: str, title: str, description: str = "") -> str:
    """Projet GitLab d'une mission éphémère à garder : mêmes contrôles et même projet qu'une mission créée dans GitLab,
    avec la nature et les sorties de la session. Renvoie son chemin ; CreationError sinon."""
    layers = couches.configured(config)
    name = info.get("layer") or next((n for n, layer in layers.items() if info.get("nature") in layer["natures"]), "")
    catalog = (config.get("egress") or {}).get("catalog", {})
    return create(config, user, group, title, f"{name}/{info.get('nature')}", description,
                  [key for key in info.get("exits") or [] if key in catalog])


def discard(config: dict, path: str) -> None:
    """Supprime le projet que le hub vient de créer et qui n'a rien reçu."""
    code, _ = _call(config, "DELETE", f"/projects/{quote(path, safe='')}")
    if code not in (200, 202, 204, 404):
        raise CreationError(f"projet {path} non supprimé (code {code})")


def write_skeleton(folder: Path, layer: dict, info: dict) -> int:
    """Squelette d'une mission éphémère écrit dans la session (copie d'un projet GitLab ailleurs) ; nombre de fichiers.
    Volume repris sans son état git : fichiers déjà là gardés, lien de l'agent hors du dossier jamais suivi."""
    files = skeleton(str(info.get("nature") or ""), str(info.get("title") or ""), layer, str(info.get("description") or ""))
    for item in files:
        target = folder / item["file_path"]
        if target.exists() or target.is_symlink() or not target.parent.resolve().is_relative_to(folder.resolve()):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(item["content"]))
    return len(files)


def create(config: dict, user: str, group: str, title: str, nature: str, description: str = "",
           exits: list[str] | None = None) -> str:
    """Crée la mission ; renvoie son chemin GitLab (groupe/projet). CreationError sinon. nature : « couche/nature »,
    ou nature seule pour la couche par défaut. exits : entrées de egress.catalog ouvertes (topics sortie-<id>)."""
    title, description = title.strip(), description.strip()[:500]
    layer, nature = validated(config, user, group, title, nature, exits)
    path = slug(title)
    files = skeleton(nature, title, layer, description)
    code, found = _call(config, "GET", f"/groups/{quote(group, safe='')}")
    if code != 200 or not isinstance(found, dict):
        raise CreationError(f"groupe {group} illisible avec le jeton de création (code {code})")
    code, project = _call(config, "POST", "/projects", {
        "name": title, "path": path, "namespace_id": found["id"], "description": description,
        "visibility": "private", "topics": [config["discovery"]["topic"], couches.TOPIC + layer["id"], *topics_of(config, exits),
                   *([couches.LOCAL_TOPIC] if couches.where(layer, nature) == "local" else [])], "default_branch": "main",
        "initialize_with_readme": False})
    if code == 400 and "taken" in json.dumps(project):
        raise CreationError(f"une mission {group}/{path} existe déjà")
    if code != 201 or not isinstance(project, dict):
        raise CreationError(f"projet non créé (code {code})")
    pid = project["id"]
    try:
        code, _ = _call(config, "POST", f"/projects/{pid}/repository/commits", {
            "branch": "main", "commit_message": f"Mission « {title} » créée depuis le hub par {user}", "actions": files})
        if code != 201:
            raise CreationError(f"squelette non enregistré (code {code})")
        uid = access.user_id(config["access"], user)
        if access.member_level(config["access"]["api"].rstrip("/"), os.environ.get(
                config["access"].get("token_env", "GITLAB_ACCESS_TOKEN"), ""), f"projects/{pid}", uid, path) < MAINTAINER:
            code, _ = _call(config, "POST", f"/projects/{pid}/members", {"user_id": uid, "access_level": MAINTAINER})
            if code not in (200, 201):
                raise CreationError(f"utilisateur non ajouté au projet (code {code})")
    except (CreationError, PermissionError, OSError, ValueError) as error:
        _call(config, "DELETE", f"/projects/{pid}")
        raise CreationError(str(error)) from error
    with discovery._lock:
        discovery._cache.clear()
    return project.get("path_with_namespace") or f"{group}/{path}"


def topics_of(config: dict, exits: list[str] | None) -> list[str]:
    catalog = (config.get("egress") or {}).get("catalog", {})
    return [egress.TOPIC + key for key in catalog if key in set(exits or [])]


def set_exits(config: dict, path: str, user: str, exits: list[str]) -> list[str]:
    """Sorties d'une mission choisies par un mainteneur : topics sortie-<id> remplacés dans GitLab avec le jeton de
    création (l'utilisateur n'a pas la portée api), les autres topics gardés. Renvoie le nouveau choix ;
    CreationError sinon (rôle, entrée inconnue, mission hors des groupes de création)."""
    catalog = (config.get("egress") or {}).get("catalog", {})
    unknown = sorted(set(exits) - set(catalog))
    if unknown:
        raise CreationError(f"sorties inconnues : {', '.join(unknown)}")
    try:
        if access.level(config, path, user) < MAINTAINER:
            raise CreationError("rôle Maintainer requis sur la mission pour choisir ses sorties")
    except (PermissionError, OSError, ValueError) as error:
        raise CreationError(f"droits illisibles : {error}") from error
    code, project = _call(config, "GET", f"/projects/{quote(path, safe='')}")
    if code != 200 or not isinstance(project, dict):
        raise CreationError(f"mission illisible avec le jeton de création (code {code}) : choisissez ses sorties dans "
                            f"GitLab (topics {egress.TOPIC}<id>)")
    topics = [t for t in project.get("topics") or project.get("tag_list") or [] if not str(t).startswith(egress.TOPIC)]
    code, _ = _call(config, "PUT", f"/projects/{project['id']}", {"topics": [*topics, *topics_of(config, exits)]})
    if code != 200:
        raise CreationError(f"sorties non enregistrées (code {code})")
    known = config["missions"].get(path)
    if known and known.get("_discovered"):
        known["egress"] = [key for key in catalog if key in set(exits)]
    with discovery._lock:
        discovery._cache.clear()
    return [key for key in catalog if key in set(exits)]
