# /// script
# requires-python = ">=3.10"
# ///
"""Crée un skill de départ qui passe déjà toutes les règles d'AGENTS.md.

Écrit skills/NOM/ (SKILL.md, contract.json, un script qui lit une description JSON, la valide contre son
schéma, écrit le livrable et rend un rapport JSON), deux exemples dans tests/fixtures/NOM/ (valide et
invalide), le cas de test dans tests/cases.json et une demande de déclenchement dans tests/triggers.json.
Il reste à écrire la logique du script et son schéma, puis à lancer build.py et run.py.

Usage :
    uv run scripts/new_skill.py NOM --level simple|moyen|complexe --description TEXTE --demande TEXTE [--dry-run] [--json]

Bilan en texte sur la sortie standard ; --json : rapport JSON (outillage du dépôt, sans schéma).
Code 0 succès, 1 erreur
(nom pris ou mal formé, texte trop long : rien n'est écrit).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from tool_output import emit  # noqa: E402
LEVELS = ("simple", "moyen", "complexe")
MAX_DESCRIPTION = 800  # règle de AGENTS.md (format Agent Skills : 1024)

SCRIPT = '''# /// script
# requires-python = ">=3.10"
# ///
"""{title}

Le modèle écrit une description courte en JSON ; le script la valide contre le schéma d'entrée de son
contrat (toutes les erreurs d'un coup), fait le travail mécanique et écrit le livrable avec --out.

    uv run scripts/{script} DESCRIPTION.json [--out LIVRABLE.json] | --json '{{...}}' | --schema
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, validate  # noqa: E402


def build(spec: dict) -> dict:
    """Le travail du skill : à écrire. Ici, la description validée, sans les clés en _."""
    return {{key: value for key, value in spec.items() if not key.startswith("_")}}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description JSON")
    parser.add_argument("--json", help="la description en JSON sur une ligne, au lieu d'un fichier")
    parser.add_argument("--out", type=Path, help="écrit le livrable dans ce fichier JSON")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la description, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec and not args.json:
        parser.error("description JSON attendue (fichier ou --json)")
    report = {{"input": str(args.spec or "--json"), "items": 0, "output": None, "errors": [], "warnings": []}}
    try:
        spec = json.loads(args.json if args.json else args.spec.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        report["errors"].append(str(error))
        print(json.dumps(report, ensure_ascii=False))
        return 1
    report["errors"] += validate(spec, __file__)
    if not report["errors"]:
        result = build(spec)
        report["items"] = len(result["items"])
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
            report["output"] = str(args.out)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
'''

SKILL_MD = """---
name: {name}
description: "{description}"
---

# {name}

Le modèle écrit une description courte en JSON ; `{script}` la valide, fait le
travail mécanique et écrit le livrable. Le modèle lit le rapport, pas le livrable.

## Contrat

## 1. Écrire la description

`uv run scripts/{script} --schema` affiche le schéma attendu.

```json
{{"title": "Exemple", "items": ["premier", "second"]}}
```

## 2. Lancer le script

```bash
uv run scripts/{script} description.json --out livrable.json
```

Code 1 et `errors` dans le rapport si la description est invalide : corriger
chaque chemin signalé, puis relancer.
"""


def contract(name: str, level: str, script: str) -> dict:
    return {
        "skill": name,
        "level": level,
        "inputs": ["Une description courte en JSON (titre, éléments)"],
        "outputs": ["Le livrable en JSON avec --out, et un rapport JSON court"],
        "scripts": [{
            "name": script,
            "role": "Valide la description courte et écrit le livrable.",
            "usage": f"uv run scripts/{script} DESCRIPTION.json [--out LIVRABLE.json] | --json '{{...}}' | --schema",
            "options": {
                "DESCRIPTION.json": "description courte",
                "--json": "la description en JSON sur une ligne, au lieu d'un fichier",
                "--out": "écrit le livrable dans ce fichier JSON",
                "--schema": "affiche le schéma JSON de la description sur une ligne, puis s'arrête",
            },
            "input": {
                "format": "json",
                "description": "Description courte écrite par le modèle.",
                "schema": {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "type": "object",
                    "required": ["title", "items"],
                    "additionalProperties": False,
                    "patternProperties": {"^_": {}},
                    "properties": {
                        "title": {"type": "string", "minLength": 1, "description": "Titre du livrable."},
                        "items": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}},
                    },
                },
            },
            "report": {
                "format": "json",
                "description": "Nombre d'éléments et fichier écrit.",
                "schema": {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "type": "object",
                    "required": ["input", "items", "output", "errors", "warnings"],
                    "additionalProperties": False,
                    "properties": {
                        "input": {"type": "string"},
                        "items": {"type": "integer", "minimum": 0},
                        "output": {"type": ["string", "null"]},
                        "errors": {"type": "array", "items": {"type": "string"}},
                        "warnings": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "exit_codes": {"0": "livrable écrit", "1": "description invalide ou illisible ; aucun fichier écrit"},
        }],
        "handoffs": [],
    }


LISTING = "docs/utiliser/agents-et-skills.md"


def add_listing_row(text: str, name: str, description: str) -> str | None:
    """Ajoute la ligne du skill à la fin du dernier tableau de la section « Skills » de la page des agents et skills
    (règle `doc` de tests/run.py) ; None si la page n'a pas la forme attendue."""
    end = text.find("\n## ", text.find("\n## Skills\n") + 1)
    if "\n## Skills\n" not in text or end < 0:
        return None
    lines = text[:end].rstrip("\n").split("\n")
    if not lines[-1].startswith("| "):
        return None
    role = description.split(". ")[0].rstrip(".").replace("|", "/")
    return "\n".join([*lines, f"| `{name}` | {role} |"]) + "\n" + text[end:]


def insert_case(text: str, line: str) -> str:
    """Ajoute une entrée à la fin de la liste « cases » d'un fichier JSON écrit à la main, sans le reformater."""
    end = text.rstrip().rfind("]")
    body = text[:end].rstrip()
    return f"{body},\n    {line}\n  {text[end:].lstrip()}"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", help="nom du skill, en minuscules avec tirets (ex. cost-report)")
    parser.add_argument("--level", required=True, choices=LEVELS, help="niveau (AGENTS.md §8)")
    parser.add_argument("--description", required=True, help="quand utiliser le skill (1024 caractères au plus)")
    parser.add_argument("--demande", required=True, help="une demande d'utilisateur qui doit déclencher le skill")
    parser.add_argument("--dry-run", action="store_true", help="afficher sans rien écrire")
    parser.add_argument("--json", action="store_true", help="rapport JSON sur une ligne au lieu du bilan en texte")
    args = parser.parse_args()
    name = args.name
    script = name.replace("-", "_") + ".py"
    report = {"skill": name, "script": script, "files": [], "dry_run": args.dry_run,
              "next": [], "errors": [], "warnings": []}
    if not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", name):
        report["errors"].append(f"nom « {name} » : minuscules, chiffres et tirets (ex. cost-report)")
    if (ROOT / "skills" / name).exists():
        report["errors"].append(f"skill {name} déjà présent : étendez-le plutôt (skills/{name}/)")
    taken = {p.name for p in ROOT.glob("skills/*/scripts/*.py")} | {p.name for p in ROOT.glob("scripts/*.py")}
    if script in taken:
        report["errors"].append(f"script {script} déjà utilisé par un autre skill : les rapports se rangent par nom")
    if len(args.description) > MAX_DESCRIPTION or '"' in args.description:
        report["errors"].append(f"description : {MAX_DESCRIPTION} caractères au plus, sans guillemet droit")
    if len(args.description) > 500:
        report["warnings"].append(f"description de {len(args.description)} caractères : chargée dans chaque "
                                  "session, visez moins de 500")
    if report["errors"]:
        emit(report, args.json, f"nouveau skill {name}")
        return 1
    files = {
        f"skills/{name}/SKILL.md": SKILL_MD.format(name=name, description=args.description, script=script),
        f"skills/{name}/contract.json": json.dumps(contract(name, args.level, script), ensure_ascii=False, indent=2) + "\n",
        f"skills/{name}/scripts/{script}": SCRIPT.format(title=f"Script du skill {name} : description JSON validée, livrable écrit.",
                                                         script=script),
        f"tests/fixtures/{name}/exemple.json": json.dumps({"title": "Exemple", "items": ["premier", "second"]},
                                                          ensure_ascii=False) + "\n",
        f"tests/fixtures/{name}/invalide.json": json.dumps({"titre": "Exemple", "items": []}, ensure_ascii=False) + "\n",
    }
    run = f"{{skills}}/{name}/scripts/{script}"
    case = {"id": name, "skill": name,
            "_note": "Description valide : livrable écrit ; description invalide refusée sans fichier.",
            "steps": [{"script": run, "args": [f"{{fixtures}}/{name}/exemple.json", "--out", "{out}/livrable.json"],
                       "exit": 0, "report": {"items": 2, "errors": []}},
                      {"script": run, "args": [f"{{fixtures}}/{name}/invalide.json", "--out", "{out}/invalide.json"],
                       "exit": 1, "report": {"output": None}, "report_contains": {"errors": "titre"}}],
            "files": ["livrable.json"], "absent": ["invalide.json"]}
    edits = {
        "tests/cases.json": insert_case((ROOT / "tests/cases.json").read_text(encoding="utf-8"),
                                        json.dumps(case, ensure_ascii=False)),
        "tests/triggers.json": insert_case((ROOT / "tests/triggers.json").read_text(encoding="utf-8"),
                                           json.dumps({"prompt": args.demande, "skill": name}, ensure_ascii=False)),
    }
    listing = ROOT / LISTING
    if listing.is_file():
        added = add_listing_row(listing.read_text(encoding="utf-8"), name, args.description)
        if added:
            edits[LISTING] = added
            report["warnings"].append(f"{name} ajouté au dernier tableau de {LISTING} : déplacez la ligne "
                                      "dans le tableau de sa famille et affinez son rôle")
        else:
            report["warnings"].append(f"ajoutez une ligne pour {name} dans {LISTING}")
    for path, text in {**files, **edits}.items():
        report["files"].append(path)
        if not args.dry_run:
            (ROOT / path).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / path).write_text(text, encoding="utf-8")
    report["next"] = [f"écrire la logique de skills/{name}/scripts/{script} et son schéma dans contract.json",
                      f"citer {name} dans skills et alone de l'agent qui le mène (src/agents/), pour que orientation "
                      "puisse le lancer",
                      "uv run scripts/build.py",
                      f"uv run tests/run.py --only {name},regles,contrats"]
    verb = "à écrire (--dry-run)" if args.dry_run else "écrits"
    emit(report, args.json, f"nouveau skill {name}",
         [f"fichiers {verb} : {', '.join(report['files'])}", "ensuite :", *(f"  {step}" for step in report["next"])])
    return 0


if __name__ == "__main__":
    sys.exit(main())
