"""Avancement d'une mission pour l'accueil du hub : workflow, zone, étape en cours et ce qu'elle attend.

Lu dans les fichiers de la mission (mission.json, puis le workflow.json de chaque workflow, skill decision-log),
par une fonction de lecture fournie par l'appelant :
- la porte d'une session lit le dernier commit de son dépôt (git, jamais le système de fichiers : un lien posé
  par l'agent n'y mène nulle part), donc le travail en cours, même non publié ;
- le hub lit la branche principale de la mission dans GitLab, avec le jeton de l'utilisateur (ce qu'il peut lire).
Ces fichiers sont écrits par l'agent : tout est contrôlé, borné et rendu en texte, jamais en HTML. Une mission
sans workflow, ou un fichier illisible, ne donne rien. Bibliothèque standard seulement.
"""

import importlib.util
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

MAX_FILE = 8 * 1024 * 1024       # workflow.json garde son journal : borné, mais large
MAX_WORKFLOWS = 3
MAX_TEXT = 80
CACHE_SECONDS = 120
STATUS = {"a-reprendre": "à reprendre", "en-revue": "en attente de validation", "en-cours": "en cours",
          "a-faire": "à démarrer", "termine": "terminé"}
ORDER = ("a-reprendre", "en-revue", "en-cours")  # ce qui demande l'attention d'abord
PHASE_STATES = ("done", "now", "todo")  # zone validée, entamée, pas commencée (barre d'avancement de l'accueil)


def _phases() -> dict[str, str]:
    """Libellés des zones, de la source unique du skill decision-log (repli : l'identifiant)."""
    source = Path(__file__).resolve().parents[5] / "skills" / "decision-log" / "scripts" / "lib" / "workflow_chart.py"
    try:
        spec = importlib.util.spec_from_file_location("myskills_workflow_chart", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return {pid: label for pid, label, _ in module.PHASES}
    except (OSError, ImportError, AttributeError, ValueError, TypeError):
        return {}


PHASES = _phases()


def _text(value, limit: int = MAX_TEXT) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _json(read, path: str):
    try:
        data = read(path)
        return json.loads(data) if data and len(data) <= MAX_FILE else None
    except (OSError, ValueError, UnicodeDecodeError, RuntimeError):
        return None


def workflow(state: dict, fallback: str) -> dict | None:
    """Résumé d'un workflow.json : titre, zone et libellé de l'étape à regarder, position, statut."""
    if not isinstance(state, dict) or not isinstance(state.get("stages"), list):
        return None
    definition = state.get("definition") if isinstance(state.get("definition"), dict) else {}
    defs = {d.get("id"): d for d in definition.get("stages") or [] if isinstance(d, dict)}
    stages = [s for s in state["stages"] if isinstance(s, dict) and isinstance(s.get("id"), str)
              and s.get("status") != "sautee"]
    if not stages:
        return None
    current, status = None, "termine"
    for wanted in ORDER:
        current = next((s for s in stages if s.get("status") == wanted), None)
        if current:
            status = wanted
            break
    if current is None:
        current = next((s for s in stages if s.get("status") == "a-faire"), None)
        status = "a-faire" if current else "termine"
    info = defs.get(current["id"], {}) if current else {}
    active = sum(1 for s in stages if s.get("status") in ORDER)
    seen: dict[str, list[str]] = {}
    for s in stages:
        zone = defs.get(s["id"], {}).get("phase")
        if isinstance(zone, str) and zone in PHASES:
            seen.setdefault(zone, []).append(s.get("status"))
    zones = [[_text(PHASES[z], 30), "done" if all(x == "validee" for x in seen[z])
              else "todo" if all(x == "a-faire" for x in seen[z]) else "now"] for z in PHASES if z in seen]
    return {"phases": zones, "workflow": _text(state.get("title") or fallback), "total": len(stages),
            "done": sum(1 for s in stages if s.get("status") == "validee"),
            "position": stages.index(current) + 1 if current else len(stages),
            "stage": _text(info.get("label") or (current or {}).get("id") or ""),
            "phase": _text(PHASES.get(info.get("phase"), "") if isinstance(info.get("phase"), str) else ""),
            "status": status, "parallel": max(0, active - 1)}


def workflow_paths(read) -> list[str]:
    """Chemins des workflow.json de la mission (mission.json, sinon la racine), au plus MAX_WORKFLOWS."""
    mission = _json(read, "mission.json")
    flows = mission.get("workflows") if isinstance(mission, dict) else None
    folders = []
    for flow in flows if isinstance(flows, list) else [{}]:
        folder = str(flow.get("folder") or ".") if isinstance(flow, dict) else "."
        parts = [p for p in folder.replace("\\", "/").split("/") if p not in ("", ".")]
        if ".." in parts or len(parts) > 8:
            continue
        path = "/".join([*parts, "workflow.json"])
        if path not in folders:
            folders.append(path)
    return folders[:MAX_WORKFLOWS]


def summary(read) -> list[dict]:
    """Avancement de chaque workflow de la mission (au plus MAX_WORKFLOWS). read(chemin) -> octets ou None."""
    out = []
    for path in workflow_paths(read):
        found = workflow(_json(read, path), path.rpartition("/")[0] or "workflow")
        if found:
            out.append(found)
    return out


def line(item: dict) -> str:
    """« Avant-vente · Solutioning · étape 5 sur 9, Architecture cible : en attente de validation »."""
    if item.get("status") == "termine":
        return f"{item['workflow']} · terminé ({item['done']} étape{'s' if item['done'] > 1 else ''} validée{'s' if item['done'] > 1 else ''})"
    where = " · ".join(p for p in (item["workflow"], item.get("phase")) if p)
    more = f" (+{item['parallel']} en parallèle)" if item.get("parallel") else ""
    return f"{where} · étape {item['position']} sur {item['total']}, {item['stage']} : {STATUS[item['status']]}{more}"


def clean(items) -> list[dict]:
    """Résumés reçus d'une porte, revérifiés par le hub (une porte compromise ne lui fait rien afficher d'autre)."""
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("status") not in STATUS:
            continue
        try:
            out.append({"workflow": _text(item.get("workflow")), "phase": _text(item.get("phase")),
                        "stage": _text(item.get("stage")), "status": item["status"],
                        "total": max(0, min(int(item.get("total", 0)), 999)), "done": max(0, min(int(item.get("done", 0)), 999)),
                        "position": max(0, min(int(item.get("position", 0)), 999)),
                        "parallel": max(0, min(int(item.get("parallel", 0)), 999)),
                        "phases": [[_text(z[0], 30), z[1]] for z in (item.get("phases") or [])[:8]
                                   if isinstance(z, list) and len(z) == 2 and z[1] in PHASE_STATES]})
        except (TypeError, ValueError):
            continue
    return out[:MAX_WORKFLOWS]


# -- lecture dans GitLab (hub) ------------------------------------------------------------------------
_cache: dict[tuple, tuple[float, list[dict]]] = {}
_lock = threading.Lock()


def gitlab_reader(api: str, project: str, ref: str, token: str, timeout: float = 5):
    """Lecture d'un fichier de la mission dans GitLab (API repository/files, jeton OAuth de l'utilisateur)."""
    def read(path: str) -> bytes | None:
        url = (f"{api.rstrip('/')}/projects/{quote(project, safe='')}/repository/files/{quote(path, safe='')}/raw"
               f"?ref={quote(ref, safe='')}")
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read(MAX_FILE + 1)
        except urllib.error.HTTPError:
            return None
    return read


def from_gitlab(api: str, project: str, ref: str, token: str) -> list[dict]:
    """Avancement de la branche principale d'une mission, gardé CACHE_SECONDS par mission et branche."""
    key = (project, ref)
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        found = summary(gitlab_reader(api, project, ref, token))
    except OSError:
        found = []
    with _lock:
        _cache[key] = (time.time(), found)
        if len(_cache) > 2000:
            _cache.pop(next(iter(_cache)))
    return found
