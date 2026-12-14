# /// script
# requires-python = ">=3.10"
# ///
"""Contrôle d'une PR par rapport à sa base : ce que tests/run.py ne voit pas en jugeant le dépôt seul.

- Périmètre : skills, agents et workflows touchés, zones sensibles (celles de .github/CODEOWNERS, sous
  « Zones sensibles »), cas de test d'un autre skill modifiés ou supprimés ; revue simple ou renforcée.
- Contrats : script, option, champ de rapport, skill ou agent retiré, champ d'entrée devenu obligatoire :
  rupture, qui exige « ! » dans le titre (version majeure par release-please).
- Dépendances ajoutées à shared/dependencies.json.
- Sécurité : règles Bandit choisies de ruff (exec, eval, pickle, shell, tarfile...) sur les scripts changés ;
  seules les alertes nouvelles par rapport à la base comptent.
- Jetons : descriptions des skills et des agents (chargées dans chaque session) avant et après, SKILL.md
  qui grossit, description proche d'un autre skill, nouveau skill sans demande dans tests/triggers.json ;
  mesure de coût attendue quand un agent, un workflow ou un SKILL.md existant change.

Sans gh ni réseau (sauf ruff, lancé par uvx). Avec --summary, le bilan en Markdown est ajouté au fichier
(résumé du job : $GITHUB_STEP_SUMMARY).

Usage :
    uv run scripts/check_pr.py [--base REF] [--title TITRE] [--summary FICHIER] [--no-lint] [--json]

Bilan en texte sur la sortie standard ; --json : rapport JSON sur une ligne (outillage du dépôt, sans schéma).
Code 0 succès, 1 erreur.
"""

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_commit  # noqa: E402
from tool_output import emit  # noqa: E402

# Règles de sécurité de ruff (sous-ensemble de Bandit) : celles qui visent un vrai danger dans un script de skill.
LINT_RULES = "S102,S103,S104,S108,S113,S202,S301,S307,S324,S501,S506,S602,S604,S605,S606"
RUFF = "ruff@0.16.9"
# Fichiers tirés d'une source par build.py : ils suivent leur source, ils ne comptent pas dans le périmètre.
GENERATED = ("agents/*", "com.github.copilot/*", "docs/reference/*", "docs/workflows/*", "catalog.json",
             "CATALOG.md", "layers/lecture.json", ".claude-plugin/*", "plugin.json")
DOCS = ("docs/*", "*.md")
WORKFLOWS = "skills/decision-log/workflows/"
# Au-delà, une description de skill ou d'agent coûte cher dans chaque session.
LONG_DESCRIPTION = 600
# Hausse d'un SKILL.md existant au-delà de laquelle on avertit.
GROWTH = 0.2
# Ressemblance des mots de deux descriptions (Jaccard) au-delà de laquelle le routage risque de se tromper.
SIMILAR = 0.3
STOP = set("avec dans pour sans sous une des les aux par sur que qui est son ses ces cette leur leurs plus "
           "selon puis entre vers depuis tout tous toute toutes afin avant après utiliser".split())


def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and result.returncode:
        raise RuntimeError(f"git {' '.join(args)} : {result.stderr.strip()}")
    return result.stdout if result.returncode == 0 else ""


def at_base(base: str, path: str) -> str | None:
    """Contenu d'un fichier dans la base, None s'il n'y existait pas."""
    result = subprocess.run(["git", "show", f"{base}:{path}"], cwd=ROOT, capture_output=True)
    return result.stdout.decode("utf-8", errors="replace") if result.returncode == 0 else None


def at_head(path: str) -> str | None:
    file = ROOT / path
    return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else None


def load_json(text: str | None) -> dict:
    try:
        return json.loads(text) if text else {}
    except ValueError:
        return {}


def matches(path: str, patterns) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def sensitive_patterns() -> list[str]:
    """Motifs de .github/CODEOWNERS sous le commentaire « Zones sensibles » (source unique de la liste)."""
    text = at_head(".github/CODEOWNERS") or ""
    zone = text.split("# Zones sensibles", 1)[1] if "# Zones sensibles" in text else ""
    patterns = []
    for line in zone.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            pattern = line.split()[0].lstrip("/")
            patterns.append(pattern + "*" if pattern.endswith("/") else pattern)
    return patterns


# ---------------------------------------------------------------- périmètre

def perimeter(changes: list[tuple[str, str]], base: str, report: dict) -> dict:
    sensitive = sensitive_patterns()
    skills, agents, workflows, zones, reasons = set(), set(), set(), set(), []
    for status, path in changes:
        if matches(path, GENERATED) or re.fullmatch(r"skills/[^/]+/scripts/lib/[^/]+", path) \
                and (ROOT / "shared" / "scripts" / Path(path).name).is_file():
            continue
        if matches(path, sensitive):
            zones.add(path)
        if path.startswith(WORKFLOWS):
            workflows.add(Path(path).stem)
        elif path.startswith("skills/"):
            skills.add(path.split("/")[1])
        elif path.startswith("src/agents/"):
            agents.add(Path(path).name.split(".")[0])
    # Cas de test : suppression ou changement d'un cas d'un autre skill.
    old_cases = {c["id"]: c for c in load_json(at_base(base, "tests/cases.json")).get("cases", [])}
    new_cases = {c["id"]: c for c in load_json(at_head("tests/cases.json")).get("cases", [])}
    for case_id, case in old_cases.items():
        if case_id not in new_cases:
            reasons.append(f"cas {case_id} ({case.get('skill')}) supprimé")
        elif new_cases[case_id] != case and case.get("skill") not in skills:
            reasons.append(f"cas {case_id} d'un autre skill ({case.get('skill')}) modifié")
    if zones:
        reasons.append("zones sensibles : " + ", ".join(sorted(zones)[:8]) + (" ..." if len(zones) > 8 else ""))
    if len(skills) + len(agents) + len(workflows) > 1:
        reasons.append("plusieurs éléments touchés : " + ", ".join(sorted(skills | agents | workflows)))
    level = "renforcée" if reasons else "simple"
    report["warnings"] += [f"revue renforcée : {r}" for r in reasons]
    return {"niveau": level, "skills": sorted(skills), "agents": sorted(agents), "workflows": sorted(workflows),
            "sensibles": sorted(zones), "raisons": reasons}


# ---------------------------------------------------------------- contrats

def _props(schema) -> set[str]:
    return set((schema or {}).get("properties", {})) if isinstance(schema, dict) else set()


def _required(schema) -> set[str]:
    return set((schema or {}).get("required", [])) if isinstance(schema, dict) else set()


def contract_breaks(base: str) -> list[str]:
    breaks = []
    names = git("ls-tree", "--name-only", f"{base}:skills", check=False).split()
    for name in names:
        old = load_json(at_base(base, f"skills/{name}/contract.json"))
        if not old:
            continue
        new = load_json(at_head(f"skills/{name}/contract.json"))
        if not new:
            breaks.append(f"skill {name} retiré")
            continue
        new_scripts = {s["name"]: s for s in new.get("scripts", [])}
        for script in old.get("scripts", []):
            label = f"{name}/{script['name']}"
            now = new_scripts.get(script["name"])
            if now is None:
                breaks.append(f"{label} retiré")
                continue
            breaks += [f"{label} : option {o} retirée" for o in sorted(set(script.get("options", {}))
                                                                       - set(now.get("options", {})))]
            old_report, new_report = script.get("report", {}).get("schema"), now.get("report", {}).get("schema")
            breaks += [f"{label} : champ de rapport {f} retiré" for f in sorted(_props(old_report) - _props(new_report))]
            old_input = script.get("input", {}).get("schema")
            new_input = now.get("input", {}).get("schema")
            if old_input and new_input:
                breaks += [f"{label} : champ d'entrée {f} devenu obligatoire"
                           for f in sorted(_required(new_input) - _required(old_input))]
    agents = git("ls-tree", "--name-only", f"{base}:src/agents", check=False).split()
    breaks += [f"agent {Path(a).name.split('.')[0]} retiré" for a in agents
               if a.endswith(".contract.json") and at_head(f"src/agents/{Path(a).name}") is None]
    return breaks


# ---------------------------------------------------------------- dépendances et lint

def new_dependencies(base: str) -> list[str]:
    previous = at_base(base, "shared/dependencies.json")
    if previous is None:  # liste créée par cette PR : rien à comparer
        return []
    old = load_json(previous).get("packages", {})
    new = load_json(at_head("shared/dependencies.json")).get("packages", {})
    return sorted(set(new) - set(old))


def ruff(text: str, name: str) -> Counter:
    """Alertes de sécurité d'un contenu Python, sans les numéros de ligne (qui bougent d'une version à l'autre)."""
    result = subprocess.run(["uvx", "--quiet", RUFF, "check", "--select", LINT_RULES, "--output-format", "json",
                             "--no-cache", "--isolated", "--stdin-filename", name, "-"],
                            input=text, capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.strip()[-300:])
    return Counter((d["code"], d["message"]) for d in json.loads(result.stdout or "[]"))


def lint(changes: list[tuple[str, str]], base: str, report: dict) -> dict:
    files = [p for s, p in changes if p.endswith(".py") and s != "D" and at_head(p) is not None]
    if not files:
        return {"fait": True, "fichiers": 0, "nouvelles": []}
    if not shutil.which("uvx"):
        report["warnings"].append("lint de sécurité non fait : uvx introuvable (https://docs.astral.sh/uv/)")
        return {"fait": False, "fichiers": len(files), "nouvelles": []}
    found = []
    try:
        for path in files:
            added = ruff(at_head(path), path) - ruff(at_base(base, path) or "", path)
            found += [f"{path} : {code} {message}" for (code, message), n in sorted(added.items()) for _ in range(n)]
    except (RuntimeError, ValueError, OSError) as error:
        report["warnings"].append(f"lint de sécurité non fait : {error}")
        return {"fait": False, "fichiers": len(files), "nouvelles": []}
    report["errors"] += [f"sécurité : {f} (corrigez, ou justifiez par # noqa: CODE en commentaire)" for f in found]
    return {"fait": True, "fichiers": len(files), "nouvelles": found}


# ---------------------------------------------------------------- jetons

def description(text: str | None) -> str:
    if not text or not text.startswith("---"):
        return ""
    front = text.split("---", 2)[1]
    match = re.search(r"^description:\s*(.*?)(?=^\w[\w-]*:|\Z)", front, re.M | re.S)
    return re.sub(r"\s+", " ", match.group(1)).strip().strip("\"'") if match else ""


def descriptions(read, paths: list[str]) -> dict[str, str]:
    return {p: d for p in paths if (d := description(read(p)))}


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ÿ0-9]+", text.lower()) if len(w) > 3 and w not in STOP}


def tokens(base: str, changes: list[tuple[str, str]], scope: dict, report: dict) -> dict:
    def listing(read_dir) -> list[str]:
        return [f"skills/{n}/SKILL.md" for n in read_dir("skills")] + \
               [f"src/agents/{n}" for n in read_dir("src/agents") if n.endswith(".md")]

    head_paths = listing(lambda d: [p.name for p in (ROOT / d).iterdir()] if (ROOT / d).is_dir() else [])
    base_paths = listing(lambda d: [Path(p).name for p in git("ls-tree", "--name-only", f"{base}:{d}", check=False).split()])
    before = descriptions(lambda p: at_base(base, p), base_paths)
    after = descriptions(at_head, head_paths)
    size_before, size_after = sum(map(len, before.values())), sum(map(len, after.values()))
    notes = []
    changed = {p for s, p in changes}
    for path, text in sorted(after.items()):
        if text == before.get(path):
            continue
        name = path.split("/")[1] if path.startswith("skills/") else Path(path).stem
        if len(text) > LONG_DESCRIPTION:
            notes.append(f"description de {name} : {len(text)} caractères (au-delà de {LONG_DESCRIPTION}, "
                         "chargée dans chaque session)")
        if path.startswith("skills/"):
            mine = words(text)
            close = max(((len(mine & words(other)) / max(1, len(mine | words(other))), p.split("/")[1])
                         for p, other in after.items() if p != path and p.startswith("skills/")), default=(0, ""))
            if close[0] >= SIMILAR:
                notes.append(f"description de {name} proche de celle de {close[1]} ({close[0]:.2f}) : risque de "
                             "mauvais routage, ajoutez des demandes qui les départagent dans tests/triggers.json")
    # SKILL.md existants qui grossissent ; nouveau skill sans demande de déclenchement.
    triggers = {c.get("skill") for c in load_json(at_head("tests/triggers.json")).get("cases", [])}
    for name in scope["skills"]:
        path = f"skills/{name}/SKILL.md"
        old, new = at_base(base, path), at_head(path)
        if old and new and len(new) > len(old) * (1 + GROWTH):
            notes.append(f"{path} : {len(old)} -> {len(new)} caractères (+{len(new) / len(old) - 1:.0%})")
        if new and not old and name not in triggers:
            report["errors"].append(f"nouveau skill {name} sans demande dans tests/triggers.json "
                                    "(au moins une, pour vérifier son déclenchement)")
    report["warnings"] += [f"jetons : {n}" for n in notes]
    measure = bool(scope["agents"] or scope["workflows"]
                   or any(p.endswith("/SKILL.md") and at_base(base, p) is not None for p in changed))
    if measure:
        report["warnings"].append("mesure de coût attendue (uv run tests/cost.py --repeat 3, avant et après) : "
                                  "faite par le mainteneur, jamais par la CI")
    return {"descriptions": {"avant": size_before, "apres": size_after,
                             "delta_jetons": round((size_after - size_before) / 4)},
            "notes": notes, "mesure_attendue": measure}


# ---------------------------------------------------------------- bilan

def summary(report: dict) -> str:
    scope, tok = report["perimetre"], report["jetons"]
    lines = [f"### Contrôle de la PR ({'échec' if report['errors'] else 'réussi'})", "",
             f"- Revue : **{scope['niveau']}**",
             f"- Touchés : {', '.join(scope['skills'] + scope['agents'] + scope['workflows']) or 'aucun skill ni agent'}",
             f"- Jetons fixes par session (descriptions) : {tok['descriptions']['delta_jetons']:+d}",
             f"- Ruptures de contrat : {len(report['ruptures'])}", ""]
    lines += [f"- ❌ {e}" for e in report["errors"]] + [f"- ⚠️ {w}" for w in report["warnings"]]
    return "\n".join(lines) + "\n"


def details(report: dict) -> list[str]:
    scope, tok, lint_ = report["perimetre"], report["jetons"], report["lint"]
    touched = scope["skills"] + scope["agents"] + scope["workflows"]
    lines = [f"revue {scope['niveau']}",
             f"touchés : {', '.join(touched) or 'aucun skill, agent ni workflow'}",
             f"ruptures de contrat : {len(report['ruptures'])}, dépendances ajoutées : {len(report['dependances'])}",
             "lint de sécurité : " + (f"{lint_['fichiers']} fichier(s), {len(lint_['nouvelles'])} alerte(s) nouvelle(s)"
                                      if lint_["fait"] else "non fait"),
             f"jetons fixes par session (descriptions) : {tok['descriptions']['delta_jetons']:+d}"]
    return lines + (["mesure de coût attendue (tests/cost.py --repeat 3)"] if tok["mesure_attendue"] else [])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="référence de comparaison (défaut : origin/main)")
    parser.add_argument("--title", help="titre de la PR (Conventional Commits) : une rupture y exige « ! »")
    parser.add_argument("--summary", type=Path, help="ajoute le bilan en Markdown à ce fichier")
    parser.add_argument("--no-lint", action="store_true", help="sans le lint de sécurité (ruff)")
    parser.add_argument("--json", action="store_true", help="rapport JSON sur une ligne au lieu du bilan en texte")
    args = parser.parse_args()
    report = {"base": args.base, "title": args.title, "perimetre": None, "ruptures": [], "dependances": [],
              "lint": None, "jetons": None, "errors": [], "warnings": []}
    try:
        merge_base = git("merge-base", args.base, "HEAD").strip()
    except RuntimeError as error:
        report["errors"].append(f"base {args.base} introuvable ({error}) ; récupérez-la (git fetch origin main, "
                                "ou fetch-depth: 0 en CI)")
        emit(report, args.json, f"contrôle de la PR face à {args.base}")
        return 1
    changes = []  # (A, M, D ou R, chemin) ; un fichier renommé compte sous son nouveau nom, l'ancien comme retiré
    for line in git("diff", "--name-status", "-M", merge_base).splitlines():
        status, *paths = line.split("\t")
        if status.startswith("R"):
            changes.append(("D", paths[0]))
        changes.append((status[0], paths[-1]))
    changes += [("A", p) for p in git("ls-files", "--others", "--exclude-standard").splitlines()]
    report["perimetre"] = perimeter(changes, merge_base, report)
    report["ruptures"] = contract_breaks(merge_base)
    if report["ruptures"]:
        if args.title is None:
            report["warnings"].append("ruptures de contrat : le titre de la PR doit porter « ! » (--title pour le "
                                      "vérifier) : " + " ; ".join(report["ruptures"]))
        elif not check_commit.check(args.title)["breaking"]:
            report["errors"].append("ruptures de contrat sans « ! » dans le titre (ex. feat(skill)!: ...) : "
                                    + " ; ".join(report["ruptures"]))
    report["dependances"] = new_dependencies(merge_base)
    report["warnings"] += [f"dépendance ajoutée : {d} (licence et raison relues en revue)" for d in report["dependances"]]
    report["lint"] = {"fait": False, "fichiers": 0, "nouvelles": []} if args.no_lint else lint(changes, merge_base, report)
    report["jetons"] = tokens(merge_base, changes, report["perimetre"], report)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as out:
            out.write(summary(report))
    emit(report, args.json, f"contrôle de la PR face à {args.base}", details(report))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
