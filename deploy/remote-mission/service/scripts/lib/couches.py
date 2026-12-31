"""Couches des sessions : ce qu'une méthode (myskills, BMAD...) ajoute à l'image de base des sessions.

Une couche est décrite par deploy/remote-mission/layers/<id>/layer.json (schéma layers/layer.schema.json) :
skills et agents d'OpenCode, consignes, commandes du shell, conversation de démarrage, natures proposées
par le hub, squelette d'une mission créée. La porte de la session lit la couche de son image
(SESSION_LAYER, défaut : myskills) ; le hub lit celles de hub.json (layers : image et variables par couche)
et retrouve la couche d'une mission par son topic GitLab couche-<id> (sans topic : default_layer). Sans layers dans hub.json, une seule
couche, myskills, avec backend.image : comme avant les couches.

Bibliothèque standard seulement (validation par shared/scripts/spec_schema.py quand il est là).
"""

import json
import sys
from pathlib import Path

LAYERS = Path(__file__).resolve().parents[3] / "layers"
DEFAULT = "myskills"
TOPIC = "couche-"
LOCAL_TOPIC = "mission-locale"  # nature qui lit du code : menée sur le poste, le hub n'ouvre pas de session
READING = "lecture.json"
NO_PROJECT = "aucun (mission éphémère, supprimée après quelques jours sans usage : je télécharge le projet en zip)"
sys.path.insert(1, str(Path(__file__).resolve().parents[5] / "shared" / "scripts"))
try:
    import spec_schema
except ImportError:  # image sans shared/ : contrôle réduit aux champs requis
    spec_schema = None


class LayerError(Exception):
    """Couche absente ou invalide."""


def load(name: str, folder: Path | None = None) -> dict:
    """Manifeste validé de la couche name ; _folder ajouté (dossier de la couche)."""
    folder = folder or LAYERS
    path = folder / name / "layer.json"
    try:
        layer = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LayerError(f"couche « {name} » illisible ({path.name} : {type(error).__name__})") from error
    errors = check(layer, folder)
    if not errors and layer.get("id") != name:
        errors.append(f"id « {layer.get('id')} » différent du dossier « {name} »")
    if errors:
        raise LayerError(f"couche « {name} » : " + " ; ".join(errors))
    return {**layer, "_folder": str(folder / name)}


def check(layer, folder: Path | None = None) -> list[str]:
    """Erreurs du manifeste au regard de layers/layer.schema.json, puis contrôles hors schéma."""
    folder = folder or LAYERS
    schema = json.loads((LAYERS / "layer.schema.json").read_text(encoding="utf-8"))
    if spec_schema is not None:
        errors = spec_schema.check(layer, schema)
    else:
        errors = [f"{key} manquant" for key in schema["required"] if not isinstance(layer, dict) or key not in layer]
    if errors:
        return errors
    for key in sorted(set(layer.get("nature_cards") or {}) - set(layer["natures"])):
        errors.append(f"nature_cards/{key} : nature absente de natures ({', '.join(layer['natures'])})")
    for key in sorted(set((layer.get("paces") or {}).get("natures", [])) - set(layer["natures"])):
        errors.append(f"paces/natures : « {key} » absente de natures ({', '.join(layer['natures'])})")
    if layer["skills"]["mode"] == "copy" and not layer["skills"].get("path"):
        errors.append("skills/path : dossier des skills attendu en mode copy")
    if layer["skills"]["mode"] == "project" and not (layer["skills"].get("seed") and layer["skills"].get("marker")):
        errors.append("skills/seed, skills/marker : projet type et marqueur attendus en mode project")
    if any(".." in path.split("/") for path in [layer["skills"].get("marker", ""), *layer["skills"].get("fill", [])]):
        errors.append("skills/marker, skills/fill : chemin hors de la mission")
    if layer["skeleton"]["mode"] == "files" and not layer["skeleton"].get("files"):
        errors.append("skeleton/files : au moins un fichier attendu en mode files")
    if not (folder / layer["id"] / layer["rules"]).is_file():
        errors.append(f"rules : {layer['rules']} absent du dossier de la couche")
    if any(".." in name.split("/") for name in layer["skeleton"].get("files", {})):
        errors.append("skeleton/files : chemin hors de la mission")
    return errors


def rules(layer: dict) -> str:
    return (Path(layer["_folder"]) / layer["rules"]).read_text(encoding="utf-8")


def reading() -> dict:
    """Commandes de lecture communes à toutes les couches (layers/lecture.json, générée par scripts/build.py) ;
    illisible : aucune, la couche garde ses seules commandes."""
    try:
        rules = json.loads((LAYERS / READING).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"allow": [], "deny": []}
    return {key: [c for c in rules.get(key, []) if isinstance(c, str)] for key in ("allow", "deny")}


def shell_permissions(layer: dict) -> list[dict]:
    """Règles shell d'OpenCode : tout refusé, puis les commandes de la couche et celles de lecture, enfin les
    motifs de lecture refusés (la dernière règle qui correspond l'emporte)."""
    rules = reading()
    allowed = list(dict.fromkeys(layer["shell"] + rules["allow"]))
    return [{"action": "shell", "resource": "*", "effect": "deny"}] + \
           [{"action": "shell", "resource": command, "effect": "allow"} for command in allowed] + \
           [{"action": "shell", "resource": command, "effect": "deny"} for command in rules["deny"]]


def with_shell(config: dict, layer: dict) -> dict:
    """Configuration d'OpenCode dont les règles shell sont celles de la couche (les autres règles gardées), skills hors
    du périmètre de la couche refusés (deny_skills)."""
    kept = [rule for rule in config.get("permissions") or [] if not (isinstance(rule, dict) and rule.get("action") == "shell")]
    denied = [{"action": "skill", "resource": name, "effect": "deny"} for name in layer.get("deny_skills", [])]
    return {**config, "permissions": kept + shell_permissions(layer) + denied}


def _field(info: dict, key: str, size: int) -> str:
    return " ".join(str(info.get(key) or "").split())[:size]


def nature_label(layer: dict, nature: str) -> str:
    label = layer["natures"].get(nature, nature)
    return label[:1].lower() + label[1:]


def kickoff_text(layer: dict, info: dict) -> str:
    """Premier message à l'agent : mission créée depuis le hub (start) ou reprise (resume), champs bornés."""
    description = _field(info, "description", 500)
    values = {"user": _field(info, "user", 100), "title": _field(info, "title", 80),
              "project": NO_PROJECT if info.get("ephemeral") else _field(info, "project", 200),
              "nature": nature_label(layer, _field(info, "nature", 20)),
              "description": f"\n\nDescription donnée à la création : {description}" if description else ""}
    template = layer["kickoff"]["resume" if info.get("resume") else "start"]
    return template.format_map(values) + pace_text(layer, info) + passed_text(info) + deposited_text(info.get("deposited"))


def pace_of(layer: dict, nature: str, wanted: str) -> str:
    """Rythme retenu à la création : celui demandé s'il existe pour cette nature, sinon vide."""
    paces = layer.get("paces") or {}
    return wanted if nature in paces.get("natures", []) and wanted in paces.get("choices", {}) else ""


def pace_text(layer: dict, info: dict) -> str:
    """Rythme choisi à la création (paces) : phrase ajoutée au premier message."""
    pace = pace_of(layer, str(info.get("nature") or ""), str(info.get("pace") or ""))
    text = layer["paces"]["choices"][pace].get("text", "") if pace and not info.get("resume") else ""
    return f"\n\nRythme choisi, à suivre dès que les documents sont là : {text}" if text else ""


def passed_text(info: dict) -> str:
    """Mission reprise d'un collègue : résumé demandé à l'agent."""
    name = _field(info, "passed_by", 100)
    return (f"\n\n{name} me passe la main et je découvre la mission. Résume-la d'abord en une page : la demande du client, ce qui est "
            "fait et validé, les décisions prises et pourquoi, les hypothèses et questions ouvertes, ce que je dois faire maintenant."
            if name else "")


def follow_text(layer: dict, key: str, title: str, request: str) -> str:
    """Premier message d'une suite (follow_ups) lancée depuis le hub sur une mission existante."""
    label = " ".join(layer["follow_ups"][key]["label"].split())
    request = request.strip()[:2000]
    return (f"Je lance une suite de la mission « {' '.join(title.split())[:80]} » : {label}, workflow {key}. Elle reprend le travail "
            "déjà validé, dans son propre sous-dossier. Vérifie d'abord que les étapes dont elle part sont validées ; s'il en "
            "manque, dis-moi lesquelles et ne commence rien.\n\n"
            + (f"Ma demande : {request}" if request else "Demande-moi ce qu'il te manque avant de commencer."))


def deposited_text(paths: object) -> str:
    """Documents joints à la création, déjà dans l'espace : ajoutés au premier message."""
    names = [" ".join(str(p).split())[:200] for p in paths[:20]] if isinstance(paths, list) else []
    return ("\n\nDocuments que j'ai déjà déposés à la création : " + ", ".join(names) + ". Prends-les en compte et dis-moi "
            "s'il en manque.") if names else ""


def skeleton_files(layer: dict, title: str, description: str, nature: str) -> dict[str, bytes]:
    """Squelette en mode files : chemin -> contenu (champs remplis)."""
    values = {"title": title, "description": description, "nature": layer["natures"].get(nature, nature)}
    return {name: text.format_map(values).encode("utf-8") for name, text in layer["skeleton"]["files"].items()}


# -- hub ----------------------------------------------------------------------------------------------
def configured(config: dict) -> dict[str, dict]:
    """Couches du hub, dans l'ordre de hub.json : id -> manifeste + image et variables. Sans layers : myskills."""
    declared = config.get("layers") or {DEFAULT: {}}
    return {name: {**load(name), **{k: v for k, v in spec.items()}} for name, spec in declared.items()}


def default(config: dict) -> str:
    """Couche des missions sans topic de couche (missions d'avant les couches) : default_layer de hub.json, sinon
    myskills si elle est déclarée, sinon la première de layers (l'ordre d'un fichier généré par Helm est alphabétique)."""
    names = config.get("layers") or {DEFAULT: {}}
    if config.get("default_layer") in names:
        return config["default_layer"]
    return DEFAULT if DEFAULT in names else next(iter(names))


def where(layer: dict, nature: str) -> str:
    """Où se mène une nature de la couche : hub (session, défaut) ou local (elle lit du code, voir nature_cards)."""
    return ((layer.get("nature_cards") or {}).get(nature) or {}).get("where", "hub")


def of_topics(config: dict, topics: list) -> str:
    names = config.get("layers") or {DEFAULT: {}}
    for topic in topics or []:
        if isinstance(topic, str) and topic.startswith(TOPIC) and topic[len(TOPIC):] in names:
            return topic[len(TOPIC):]
    return default(config)


def backend_for(backend: dict, layer: dict | None) -> dict:
    """Backend des sessions de la couche : son image et ses variables par-dessus celles du backend."""
    if not layer:
        return backend
    merged = dict(backend)
    if layer.get("image"):
        merged["image"] = layer["image"]
    if layer.get("session_env"):
        merged["session_env"] = {**backend.get("session_env", {}), **layer["session_env"]}
    return merged
