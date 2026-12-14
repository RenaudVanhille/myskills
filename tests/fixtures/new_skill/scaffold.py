"""Le gabarit de new_skill.py passe toutes les règles : si une règle nouvelle rend l'ajout d'un skill plus dur,
ce cas échoue. Travaille sur une copie du dépôt (sans .git), jamais sur le dépôt lui-même.

Usage : python scaffold.py RACINE_DU_DEPOT DOSSIER_DE_TRAVAIL ; code 0 si tout tient, 1 sinon."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

root, work = Path(sys.argv[1]), Path(sys.argv[2]) / "depot"
shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".myskills-tmp", ".venv", ".uv-cache"))


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["uv", "run", "--quiet", *args], cwd=work, capture_output=True, text=True, encoding="utf-8")


problems = []
created = run("scripts/new_skill.py", "rapport-essai", "--json", "--level", "simple",
              "--description", "Rapport d'essai du gabarit de skill : description JSON validée, livrable écrit.",
              "--demande", "Fais le rapport d'essai du gabarit.")
if created.returncode or json.loads(created.stdout)["errors"]:
    problems.append(f"new_skill.py : {created.stdout or created.stderr}")
taken = run("scripts/new_skill.py", "rapport-essai", "--json", "--level", "simple", "--description", "x", "--demande", "x")
if taken.returncode != 1 or "déjà présent" not in taken.stdout:
    problems.append(f"nom déjà pris non refusé : {taken.stdout}")
built = run("scripts/build.py")
if built.returncode:
    problems.append(f"build.py : {(built.stdout + built.stderr)[-500:]}")
checked = run("tests/run.py", "--only", "rapport-essai,regles,contrats")
if checked.returncode:
    problems.append(f"run.py : {(checked.stdout + checked.stderr)[-1500:]}")
for problem in problems:
    print(f"écart : {problem}", file=sys.stderr)
sys.exit(1 if problems else 0)
