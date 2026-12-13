"""Fiches de référence pour les humains, générées depuis les contrats (remplacent CATALOG.md).

    docs/reference/README.md            index : une ligne par agent et par skill
    docs/reference/skills/<nom>.md      à quoi sert le skill, entrées, sorties, scripts et options, exemples des tests
    docs/reference/agents/<nom>.md      ce que l'agent reçoit, produit, ne fait jamais, skills, passages de main

Les contrats JSON restent la source qui fait foi ; ces pages se régénèrent à chaque `build.py`.
"""

import json
import re

from contracts_lib import REPO, agent_contracts, fields_line, schema, skill_contracts, skill_description

DOCS = REPO / "docs" / "reference"
CASES = REPO / "tests" / "cases.json"
HEADER = "<!-- Fichier généré par scripts/build.py depuis {source} : ne pas le modifier à la main. -->"
LEVELS = {"simple": "simple (travail mécanique, modèle léger)", "moyen": "moyen (rédiger ou corriger, modèle standard)",
          "complexe": "complexe (concevoir, analyser, modèle puissant)"}


def esc(text: str) -> str:
    """Texte de contrat dans du Markdown : `<sujet>` resterait une balise HTML invisible."""
    return text.replace("<", "&lt;").replace(">", "&gt;")


def first_sentence(text: str) -> str:
    """Première phrase d'une description, pour l'index."""
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]


def _bullets(items: list[str]) -> list[str]:
    return [f"- {esc(item)}" for item in items]


def _examples(name: str, cases: list[dict]) -> list[str]:
    mine = [c for c in cases if c.get("skill") == name and c.get("_note")][:4]
    if not mine:
        return []
    return ["## Exemples tirés des tests", "",
            "Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.", ""] + \
        [f"- **{c['id']}** : {esc(c['_note'])}" for c in mine] + [""]


def skill_page(name: str, contract: dict, cases: list[dict]) -> str:
    lines = [HEADER.format(source=f"skills/{name}/contract.json et SKILL.md"), "", f"# Skill `{name}`", "",
             "[Tous les agents et skills](../README.md)", "", esc(skill_description(name)), "",
             f"**Niveau** : {LEVELS[contract['level']]}.", "", "## Entrées", ""] + _bullets(contract["inputs"]) + \
        ["", "## Sorties", ""] + _bullets(contract["outputs"]) + [""]
    if contract["scripts"]:
        lines += ["## Scripts", ""]
        for script in contract["scripts"]:
            codes = " ; ".join(f"{code} {esc(meaning)}" for code, meaning in script["exit_codes"].items())
            lines += [f"### `{script['name']}`", "", esc(script["role"]), "", f"```text\n{script['usage']}\n```", ""]
            if script.get("options"):
                lines += ["| Option | Effet |", "| --- | --- |"]
                lines += [f"| `{opt}` | {esc(text).replace('|', '/')} |" for opt, text in script["options"].items()]
                lines.append("")
            lines += [f"Codes de sortie : {codes}.", ""]
    needs = contract.get("requires", [])
    if needs or contract.get("handoffs"):
        lines += ["## Liens avec les autres skills et agents", ""]
        for need in needs:
            mode = "facultatif" if need.get("optional") else "obligatoire"
            lines.append(f"- Utilise [`{need['skill']}`]({need['skill']}.md) (`{need['script']}`, {mode}) : {esc(need['why'])}.")
        for hand in contract.get("handoffs", []):
            target = hand["to"]
            link = {"skill": f"[`{target}`]({target}.md)", "agent": f"[`{target}`](../agents/{target}.md)"}.get(
                hand.get("kind"), f"`{target}`")
            lines.append(f"- Passe la main à {link} : {esc(hand['when'])}.")
        lines.append("")
    lines += _examples(name, cases)
    lines += ["## Fichiers", "", f"- Consigne de l'agent : [`SKILL.md`](../../../skills/{name}/SKILL.md)",
              f"- Contrat, qui fait foi : [`contract.json`](../../../skills/{name}/contract.json)", ""]
    return "\n".join(lines).rstrip() + "\n"


def agent_page(name: str, contract: dict, meta: dict) -> str:
    skills = [s.strip() for s in meta.get("skills", "").split(",") if s.strip()]
    lines = [HEADER.format(source=f"src/agents/{name}.contract.json"), "", f"# Agent `{name}`", "",
             "[Tous les agents et skills](../README.md)", "", esc(meta["description"].strip('"')), "",
             f"**Niveau** : {LEVELS[contract['level']]}.", "", "## Reçoit", ""] + _bullets(contract["receives"]) + \
        ["", "## Produit", ""] + _bullets(contract["produces"]) + [""]
    if contract.get("never"):
        lines += ["## Ne fait jamais", ""] + _bullets(contract["never"]) + [""]
    if skills:
        lines += ["## Skills", "", ", ".join(f"[`{s}`](../skills/{s}.md)" for s in skills), ""]
    if contract.get("handoffs"):
        lines += ["## Passe la main", ""]
        for hand in contract["handoffs"]:
            lines.append(f"- à `{hand['to']}` : {esc(hand.get('when', ''))}".rstrip(" :") + ".")
        lines.append("")
    lines += ["## Fichiers", "", f"- Consigne : [`src/agents/{name}.md`](../../../src/agents/{name}.md)",
              f"- Contrat, qui fait foi : [`{name}.contract.json`](../../../src/agents/{name}.contract.json)", ""]
    return "\n".join(lines).rstrip() + "\n"


def index(agents_meta: dict[str, dict]) -> str:
    lines = [HEADER.format(source="les contrats des agents et des skills"), "", "# Référence des agents et des skills", "",
             "Une fiche par agent et par skill, tirée de son contrat. Pour choisir, commencez plutôt par",
             "[Agents et skills](../utiliser/agents-et-skills.md). La version machine est",
             "[`catalog.json`](../../catalog.json).", "", "## Agents", "", "| Agent | Rôle |", "| --- | --- |"]
    lines += [f"| [`{n}`](agents/{n}.md) | {esc(first_sentence(agents_meta[n]['description'].strip(chr(34))))} |"
              for n in agent_contracts()]
    lines += ["", "## Skills", "", "| Skill | Rôle |", "| --- | --- |"]
    lines += [f"| [`{n}`](skills/{n}.md) | {esc(first_sentence(skill_description(n)))} |" for n in skill_contracts()]
    lines += ["", "## Messages entre agents", "",
              "- Message de passage, [`handoff.schema.json`](../../shared/schemas/handoff.schema.json) : "
              + fields_line(schema("handoff")) + ".",
              "- Rapport final, [`agent-report.schema.json`](../../shared/schemas/agent-report.schema.json) : "
              + fields_line(schema("agent-report")) + "."]
    return "\n".join(lines).rstrip() + "\n"


def reference_docs(agents_meta: dict[str, dict]) -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    files = {DOCS / "README.md": index(agents_meta)}
    for name, contract in skill_contracts().items():
        files[DOCS / "skills" / f"{name}.md"] = skill_page(name, contract, cases)
    for name, contract in agent_contracts().items():
        files[DOCS / "agents" / f"{name}.md"] = agent_page(name, contract, agents_meta[name])
    return files
