# /// script
# requires-python = ">=3.10"
# ///
"""Liste les agents et workflows qui peuvent répondre à une demande, classés, depuis le catalogue de routage.

Le catalogue (`lib/routes.json`, généré par scripts/build.py depuis les
contrats, les agents et les workflows) donne pour chaque agent, workflow et
skill son niveau, sa description en une phrase et ses entrées : quelques
lignes au lieu de catalog.json. Avec --query, les candidats sont classés
par les mots qu'ils partagent avec la demande (accents et mots vides
ignorés, racines de 5 lettres, mots rares pesant plus) et par les
extensions des fichiers fournis. Le score n'est qu'un indice : l'agent
orientation choisit en lisant les descriptions. Un workflow porte la nature
de mission qui l'ouvre (null : il reprend une mission existante).

Sans --kind, les skills les plus proches sont rendus à part (skills), avec
l'agent qui mène chacun seul : une demande qui tient en un livrable (contrat
d'API, audit RGAA...) n'a pas besoin d'un workflow.

Dans une mission (mission.json, skill mission-workspace, trouvé au-dessus
des fichiers fournis ou du dossier courant), le rapport donne sa nature, ses
workflows et son vault, et ses workflows passent devant à score proche.

    uv run scripts/route.py --query "TEXTE" [--files F1 F2...] [--kind agents|workflows|skills|all] [--top N]
    uv run scripts/route.py --list [--kind ...]
"""

import argparse
import json
import math
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from skill_paths import require_module, run_script  # noqa: E402

workspace = require_module("mission-workspace", "lib/workspace.py")

ROUTES = Path(__file__).resolve().parent / "lib" / "routes.json"
# Bonus d'un workflow de la mission (mission.json au-dessus des fichiers ou du dossier courant).
MISSION_BONUS = 2.0
# Skills rendus à côté des agents et des workflows : assez pour choisir, sans recopier tout le catalogue.
SKILLS_SHOWN = 5
STOP = set("""a au aux avec ce ces cette d dans de des du elle en et est il je la le les leur lui ma mais me
mes mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes ton tu un une vos votre
vous l j m n s t y fais faire faut peux veux voudrais besoin aide aider moi ici sont avoir etre tout tous plus
quoi comment partir leur leurs deux trois comme mettre dont lance lancer demarre""".split())
# Expressions ramenées à un mot avant découpage : « à jour » n'est pas « jours » de charge, « cahier des charges »
# n'est pas un plan de charge.
PHRASES = {"a jour": "actualise", "cahier des charges": "exigences", "non technique": "decideurs",
           "code source": "code", "demande de changement": "evolution",
           "schema directeur": "urbanisation"}
# Extension d'un fichier fourni -> mots qui la rapprochent des bons candidats.
EXTENSIONS = {".pdf": "pdf document convertit", ".docx": "word document convertit",
              ".pptx": "powerpoint presentation document", ".xlsx": "excel document",
              ".png": "image schema", ".jpg": "image", ".md": "markdown documentation",
              ".drawio": "schema drawio", ".tf": "terraform infrastructure code", ".yaml": "kubernetes infrastructure",
              ".yml": "docker compose infrastructure", ".csv": "inventaire applications", ".json": "description"}
KINDS = ("agents", "workflows", "skills")
# Familles de mots de même sens, ramenées à un seul mot avant comparaison.
SYNONYMS = {"coute": "chiff", "budge": "chiff", "prix": "chiff",
            "estim": "chiff", "combi": "chiff", "diagr": "schem", "dessi": "schem", "conve": "conve",
            "impor": "conve", "extra": "conve", "trans": "conve", "secur": "menac", "risqu": "menac", "strid": "menac",
            "exige": "exige", "besoi": "exige", "cahie": "exige", "spec": "exige", "speci": "exige",
            "publi": "publi", "expor": "publi", "infra": "infra", "terra": "infra", "kuber": "infra",
            "chang": "evolu", "modif": "evolu", "comit": "decid", "direc": "decid", "expli": "schem"}


def words(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^a-z0-9]+", " ", plain)
    for phrase, word in PHRASES.items():
        plain = re.sub(rf"\b{phrase}\b", word, plain)
    roots = {w[:5] for w in re.findall(r"[a-z0-9]+", plain) if w not in STOP and len(w) > 1}
    return {SYNONYMS.get(r, r) for r in roots}


def entry_text(kind: str, entry: dict) -> str:
    parts = [entry["name"].replace("-", " "), entry.get("title", ""), entry["description"], entry.get("match", ""),
             " ".join(entry.get("receives", []) or entry.get("inputs", [])), " ".join(entry.get("stages", []))]
    return " ".join(parts)


def rank(entries: list[tuple], wanted: set[str]) -> list[dict]:
    """Candidats (sorte, entrée, vocabulaire) notés par les mots partagés avec la demande."""
    # Poids d'un mot : rare parmi les candidats, il départage ; présent partout (architecture), il ne compte guère.
    frequency = {}
    for _, _, vocabulary in entries:
        for word in vocabulary:
            frequency[word] = frequency.get(word, 0) + 1
    scored = []
    for kind, entry, vocabulary in entries:
        # Un mot court de la demande (doc, appli) vaut pour les mots qui le prolongent (documents, application).
        common = sorted(w for w in wanted if w in vocabulary or len(w) >= 3 and any(v.startswith(w) for v in vocabulary))
        # Un mot du nom même du candidat (schema-designer pour « schéma ») pèse un point de plus.
        named = words(entry["name"].replace("-", " "))
        scored.append({**describe(kind, entry), "matched": common, "score": round(sum(
            math.log((len(entries) + 1) / frequency.get(w, 1)) + (w in named) for w in common), 2)})
    return scored


def describe(kind: str, entry: dict) -> dict:
    item = {"kind": kind[:-1], "name": entry["name"], "level": entry.get("level"), "description": entry["description"]}
    if kind == "workflows":
        nature = next((n for n, w in workspace.WORKFLOWS.items() if w == entry["name"]), None)
        item.update(agent=entry["agent"], stages=entry["stages"], nature=nature)
    elif kind == "skills":
        item["agent"] = entry["agent"]
    return item


def outdated(root: Path, warnings: list[str]) -> bool | None:
    """Mission ouverte avec une version antérieure de myskills ? mission.py upgrade à blanc (rien n'est écrit) ;
    None si la mise à niveau n'a pas pu être évaluée."""
    found = run_script("mission-workspace", "mission.py", ["upgrade", root])
    done = found.get("upgrade") or {}
    if "pending" not in done:
        warnings += [f"mise à niveau de la mission non évaluée : {e}" for e in found.get("errors", [])[:3]]
        return None
    return done["pending"]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--query", help="la demande de l'utilisateur, telle quelle")
    parser.add_argument("--files", nargs="*", default=[], help="fichiers fournis avec la demande")
    parser.add_argument("--kind", choices=KINDS + ("all",), default=None,
                        help="candidats à classer (défaut : agents et workflows, et les skills les plus proches à part ; "
                             "all : tous ensemble)")
    parser.add_argument("--top", type=int, default=0,
                        help="nombre de candidats rendus (défaut : tous, classés ; le score n'est qu'un indice)")
    parser.add_argument("--list", action="store_true", help="tous les candidats, sans classement")
    args = parser.parse_args()
    errors: list[str] = []
    warnings: list[str] = []
    report = {"query": args.query, "candidates": [], "skills": [], "mission": None, "errors": errors,
              "warnings": warnings}
    root = workspace.find(*args.files, Path.cwd())
    if root is not None:
        mission, invalid = workspace.load(root)
        warnings += invalid
        if mission:
            report["mission"] = {"root": str(root), "nature": mission["nature"],
                                 "workflows": [w["definition"] for w in workspace.workflows(mission)],
                                 "vault": str(workspace.path_of(root, mission, "vault")),
                                 "upgrade": outdated(root, warnings)}
    if not args.query and not args.list:
        errors.append("--query TEXTE (la demande) ou --list")
    try:
        routes = json.loads(ROUTES.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"catalogue de routage illisible ({ROUTES.name}) : {error} ; lancez uv run scripts/build.py")
    if errors:
        print(json.dumps(report, ensure_ascii=False))
        return 1
    kinds = KINDS if args.kind == "all" else (args.kind,) if args.kind else ("agents", "workflows")
    wanted = words(args.query or "")
    for name in args.files:
        wanted |= words(EXTENSIONS.get(Path(name).suffix.lower(), ""))

    def entries(*names: str) -> list[tuple]:
        return [(kind, entry, words(entry_text(kind, entry))) for kind in names for entry in routes[kind]]

    if args.list:
        scored = [describe(kind, entry) for kind, entry, _ in entries(*kinds)]
    else:
        scored = rank(entries(*kinds), wanted)
        for item in scored:
            if item["kind"] == "workflow" and report["mission"] and item["name"] in report["mission"]["workflows"]:
                item["score"] = round(item["score"] + MISSION_BONUS, 2)
        if args.kind is None:
            close = sorted(rank(entries("skills"), wanted), key=lambda c: (-c["score"], c["name"]))
            report["skills"] = [c for c in close if c["score"] > 0 and c["agent"]][:SKILLS_SHOWN]
    if args.list:
        report["candidates"] = scored
    else:
        # Un workflow enchaîne plusieurs agents : à score égal, il passe avant un agent seul.
        scored.sort(key=lambda c: (-c["score"], c["kind"] != "workflow", c["name"]))
        report["candidates"] = scored[:args.top] if args.top else scored
        if not report["candidates"] or report["candidates"][0]["score"] == 0:
            warnings.append("aucun candidat ne partage de mot avec la demande : posez la question à l'utilisateur, "
                            "ou relancez avec --list")
        elif len(report["candidates"]) > 1 and \
                report["candidates"][0]["score"] == report["candidates"][1]["score"]:
            warnings.append(f"{report['candidates'][0]['name']} et {report['candidates'][1]['name']} à égalité : "
                            "départagez par la description, ou posez une question")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
