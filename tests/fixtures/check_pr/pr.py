"""check_pr.py sur une PR simulée, dans une copie du dépôt devenue un dépôt git à part (jamais le dépôt lui-même).

Usage : python pr.py RACINE_DU_DEPOT DOSSIER_DE_TRAVAIL ; code 0 si tout tient, 1 sinon (écarts sur la sortie
d'erreur)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

root, work = Path(sys.argv[1]), Path(sys.argv[2]) / "depot"
shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".myskills-tmp", ".venv", ".uv-cache"))
problems = []


def git(*args: str) -> None:
    subprocess.run(["git", "-c", "user.name=essai", "-c", "user.email=essai@example.invalid", *args], cwd=work,
                   check=True, capture_output=True)


def check(*args: str) -> dict:
    result = subprocess.run(["uv", "run", "--quiet", "scripts/check_pr.py", "--base", "main", "--json", *args], cwd=work,
                            capture_output=True, text=True, encoding="utf-8")
    report = json.loads(result.stdout)
    report["code"] = result.returncode
    return report


def expect(label: str, ok: bool, report: dict) -> None:
    if not ok:
        problems.append(f"{label} : {json.dumps(report, ensure_ascii=False)[:800]}")


git("init", "-q", "-b", "main")
git("add", "-A")
git("commit", "-q", "-m", "base")
git("checkout", "-q", "-b", "pr")

# PR d'un seul skill, sans rupture : revue simple, aucune erreur.
skill_md = work / "skills" / "diagram-brief" / "references"
(skill_md / "notes.md").write_text("# Notes\n\nPrécision.\n", encoding="utf-8")
report = check("--title", "docs(diagram-brief): notes", "--no-lint")
expect("PR simple", report["code"] == 0 and report["perimetre"]["niveau"] == "simple"
       and report["perimetre"]["skills"] == ["diagram-brief"], report)

# Option retirée : rupture, refusée sans « ! », acceptée avec.
path = work / "skills" / "diagram-brief" / "contract.json"
contract = json.loads(path.read_text(encoding="utf-8"))
del contract["scripts"][0]["options"]["--out"]
path.write_text(json.dumps(contract, ensure_ascii=False, indent=2), encoding="utf-8")
report = check("--title", "feat(diagram-brief): sans --out", "--no-lint")
expect("rupture sans !", report["code"] == 1 and "diagram-brief/brief.py : option --out retirée" in report["ruptures"], report)
report = check("--title", "feat(diagram-brief)!: sans --out", "--no-lint")
expect("rupture avec !", report["code"] == 0, report)

# Zone sensible, cas d'un autre skill supprimé, dépendance ajoutée, skill nouveau sans demande de déclenchement.
cases = json.loads((work / "tests" / "cases.json").read_text(encoding="utf-8"))
cases["cases"] = [c for c in cases["cases"] if c["id"] != "pos-impact"]
(work / "tests" / "cases.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
deps = json.loads((work / "shared" / "dependencies.json").read_text(encoding="utf-8"))
deps["packages"]["requests"] = {"licence": "Apache-2.0", "raison": "essai"}
(work / "shared" / "dependencies.json").write_text(json.dumps(deps, ensure_ascii=False), encoding="utf-8")
new = work / "skills" / "essai-sans-demande"
new.mkdir()
(new / "SKILL.md").write_text('---\nname: essai-sans-demande\ndescription: "Essai."\n---\n# Essai\n', encoding="utf-8")
report = check("--title", "feat!: essai", "--no-lint")
text = " ".join(report["warnings"] + report["errors"])
expect("revue renforcée", report["perimetre"]["niveau"] == "renforcée" and "cas pos-impact" in text
       and "tests/cases.json" in report["perimetre"]["sensibles"], report)
expect("dépendance ajoutée", report["dependances"] == ["requests"], report)
expect("skill sans demande", any("essai-sans-demande sans demande" in e for e in report["errors"]), report)

# Lint de sécurité : seule l'alerte nouvelle compte.
script = work / "skills" / "diagram-brief" / "scripts" / "brief.py"
script.write_text(script.read_text(encoding="utf-8") + "\n\ndef _essai(texte):\n    return eval(texte)\n",
                  encoding="utf-8")
report = check("--title", "feat!: essai")
if report["lint"]["fait"]:
    expect("lint", any("S307" in e for e in report["lint"]["nouvelles"]) and len(report["lint"]["nouvelles"]) == 1,
           report)

for problem in problems:
    print(f"écart : {problem}", file=sys.stderr)
sys.exit(1 if problems else 0)
