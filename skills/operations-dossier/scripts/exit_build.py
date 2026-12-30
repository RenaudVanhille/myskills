# /// script
# requires-python = ">=3.10"
# ///
"""Construit le plan de réversibilité : ce qui est rendu, sous quel format, par qui, en combien de temps.

Le modèle décrit la sortie dans `reversibilite.json` ; le script, et non le modèle :
- contrôle les références, l'ordre des étapes (sans cycle) et les rôles ;
- relève les trous (règles REV-01 à REV-10) : nature d'actif oubliée, format
  propriétaire sans conversion, donnée sans contrôle à la restitution ni
  preuve d'effacement, connaissance non transférée, sortie jamais répétée ;
- calcule la durée de la sortie, le chemin critique et la charge par partie,
  et les compare au préavis et à la période de transition du contrat ;
- écrit <nom>.md (plan) et <nom>.csv (inventaire de ce qui est rendu, relu).

    uv run scripts/exit_build.py reversibilite.json [--out-dir DOSSIER] [--strict] | --schema
"""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

KINDS = {"donnees": "données", "code": "code et automatisation", "configuration": "configuration", "documentation": "documentation",
         "acces": "comptes, secrets et certificats", "licence": "licences et abonnements", "infrastructure": "infrastructure"}
EXPECTED = ("donnees", "configuration", "documentation", "acces")
PARTIES = {"sortant": "prestataire sortant", "client": "client", "repreneur": "repreneur"}
SEVERITIES = ("haute", "moyenne")
WEEKS_PER_MONTH = 52 / 12
# Data Act, règlement (UE) 2023/2854, art. 25 : préavis et transition d'un service de traitement de données.
CLOUD_NOTICE_MONTHS, CLOUD_TRANSITION_WEEKS = 2, 30 / 7


def fr(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def schedule(steps: list[dict], errors: list[str]) -> dict[str, dict]:
    """Début, fin et chemin critique de chaque étape, en semaines ; prédécesseur inconnu ou en cycle : erreur."""
    known = {s["id"]: s for s in steps}
    if len(known) < len(steps):
        errors.append("steps : identifiant en double")
    for step in steps:
        errors += [f"étape {step['id']} : prédécesseur {a} inconnu{near(a, known)}" for a in step.get("after", []) if a not in known]
    if errors:
        return {}
    plan: dict[str, dict] = {}
    while len(plan) < len(known):
        ready = [s for i, s in known.items() if i not in plan and all(a in plan for a in s.get("after", []))]
        if not ready:
            errors.append(f"steps : étapes en cycle ({', '.join(i for i in known if i not in plan)})")
            return {}
        for step in ready:
            previous = max(step.get("after", []), key=lambda a: plan[a]["end"], default=None)
            start = plan[previous]["end"] if previous else 0.0
            plan[step["id"]] = {"start": start, "end": start + step["weeks"], "previous": previous, "critical": False}
    last = max(plan, key=lambda i: plan[i]["end"])
    while last:
        plan[last]["critical"] = True
        last = plan[last]["previous"]
    return plan


def findings(spec: dict, weeks: float) -> list[dict]:
    """Trous du plan : règle, gravité, constat et correction."""
    found = []

    def add(rule: str, severity: int, text: str, fix: str) -> None:
        found.append({"rule": rule, "severity": SEVERITIES[severity], "text": text, "fix": fix})
    assets, contract = spec["assets"], spec["contract"]
    for kind in EXPECTED:
        if not any(a["kind"] == kind for a in assets) and kind not in {n["kind"] for n in spec.get("not_applicable", [])}:
            add("REV-01", 0, f"Rien n'est prévu pour : {KINDS[kind]}", "Décrire ce qui est rendu, ou dire pourquoi c'est sans objet (not_applicable)")
    for a in assets:
        if a.get("open") is False and not a.get("conversion"):
            add("REV-02", 0, f"{a['name']} : format propriétaire ({a['format']}) sans conversion", "Prévoir un export ouvert et documenté (conversion)")
        if a["kind"] == "donnees" and not a.get("check"):
            add("REV-03", 0, f"{a['name']} : aucun contrôle à la restitution", "Dire ce qui prouve que tout est rendu : comptes, sommes, empreintes (check)")
        if a["kind"] == "donnees" and not a.get("erasure"):
            add("REV-04", 0, f"{a['name']} : effacement chez le sortant non prévu", "Fixer le délai et la preuve d'effacement, sauvegardes comprises (erasure)")
        if a["kind"] in ("code", "documentation", "configuration") and not a.get("rights"):
            add("REV-05", 1, f"{a['name']} : droits d'usage non précisés", "Dire qui peut réutiliser et modifier (rights)")
    if not spec.get("knowledge"):
        add("REV-06", 0, "Aucun transfert de connaissances", "Lister les sujets à transmettre, la forme et les jours (knowledge)")
    available = contract.get("transition_weeks")
    if available is None:
        add("REV-07", 0, "Durée de transition du contrat inconnue", "La demander, ou la proposer au contrat (contract.transition_weeks)")
    elif weeks > available:
        add("REV-07", 0, f"La sortie demande {fr(weeks)} semaines, le contrat en donne {fr(available)}", "Raccourcir le chemin critique ou négocier la durée")
    if contract.get("cloud_service"):
        over = [f"préavis de {fr(contract['notice_months'])} mois"] if contract.get("notice_months", 0) > CLOUD_NOTICE_MONTHS else []
        if available is not None and available > CLOUD_TRANSITION_WEEKS:
            over.append(f"transition de {fr(available)} semaines")
        if over:
            add("REV-08", 1, f"Service cloud : {' et '.join(over)}, au-delà des durées de principe du Data Act (deux mois, 30 jours)",
                "Faire vérifier la clause par un juriste : règlement (UE) 2023/2854, article 25 et ses exceptions")
        if contract.get("exit_fees"):
            add("REV-08", 1, "Service cloud : frais de changement prévus", "Faire vérifier : le Data Act les supprime à compter du 12 janvier 2027 (article 29)")
    if not spec.get("rehearsal"):
        add("REV-09", 1, "La restitution n'est jamais répétée", "Prévoir un essai d'export et de relecture pendant la vie du contrat (rehearsal)")
    if not spec.get("acceptance"):
        add("REV-10", 1, "Rien ne dit quand la réversibilité est terminée", "Écrire les critères de fin, signés par les parties (acceptance)")
    return sorted(found, key=lambda f: (SEVERITIES.index(f["severity"]), f["rule"]))


def charges(spec: dict) -> dict[str, float]:
    """Jours par partie : étapes et transfert de connaissances (compté pour qui transmet et pour qui reçoit)."""
    total: dict[str, float] = {}
    for step in spec["steps"]:
        for party, days in step.get("days", {}).items():
            total[party] = total.get(party, 0) + days
    for topic in spec.get("knowledge", []):
        for party in ("sortant", topic.get("to", "repreneur")):
            total[party] = total.get(party, 0) + topic["days"]
    return total


def render(spec: dict, plan: dict, weeks: float, load: dict, found: list[dict]) -> str:
    c = spec["contract"]
    facts = [("Préavis", f"{fr(c['notice_months'])} mois" if "notice_months" in c else "non fixé par le contrat"),
             ("Période de transition au contrat", f"{fr(c['transition_weeks'])} semaines" if "transition_weeks" in c else "non fixée par le contrat"),
             ("Durée calculée de la sortie", f"{fr(weeks)} semaines"),
             ("Frais de sortie", c.get("exit_fees") or "aucun prévu"), ("Référence", c.get("clause") or "aucune clause citée")]
    out = [f"# Plan de réversibilité : {spec['title']}", ""] + ([spec["context"], ""] if spec.get("context") else [])
    out += ["| Cadre | Valeur |", "| --- | --- |"] + [f"| {k} | {cell(v)} |" for k, v in facts]
    if found:
        out += ["", "## Points à régler", "", "| Gravité | Constat | Correction |", "| --- | --- | --- |"]
        out += [f"| {f['severity']} | {cell(f['text'])} | {cell(f['fix'])} |" for f in found]
    out += ["", "## Ce qui est rendu", "", "| Élément | Nature | Format | Volume | Contrôle | Effacement | Droits |", "| --- |" + " --- |" * 6]
    for a in spec["assets"]:
        form = a["format"] + (f", converti : {a['conversion']}" if a.get("conversion") else "")
        out.append("| " + " | ".join(cell(x) for x in (a["name"], KINDS[a["kind"]], form, a.get("volume", "-"), a.get("check", "-"),
                                                         a.get("erasure", "-"), a.get("rights", "-"))) + " |")
    out += [f"\nSans objet : {KINDS[n['kind']]} ({n['why']})." for n in spec.get("not_applicable", [])]
    out += ["", "## Étapes", "", "| Étape | Responsable | Début | Fin | Critique |", "| --- | --- | --- | --- | --- |"]
    for s in sorted(spec["steps"], key=lambda s: (plan[s["id"]]["start"], plan[s["id"]]["end"])):
        p = plan[s["id"]]
        out.append(f"| {cell(s['name'])} | {PARTIES[s['who']]} | S+{fr(p['start'])} | S+{fr(p['end'])} | {'oui' if p['critical'] else ''} |")
    if spec.get("knowledge"):
        out += ["", "## Transfert de connaissances", "", "| Sujet | Forme | Vers | Jours | Acquis quand |", "| --- | --- | --- | --- | --- |"]
        out += [f"| {cell(k['topic'])} | {cell(k['how'])} | {PARTIES[k.get('to', 'repreneur')]} | {fr(k['days'])} | {cell(k.get('done_when', 'à préciser'))} |"
                for k in spec["knowledge"]]
    if load:
        out += ["", "## Charge", "", "| Partie | Jours |", "| --- | --- |"] + [f"| {PARTIES[p]} | {fr(load[p])} |" for p in PARTIES if p in load]
    if spec.get("continuity"):
        out += ["", "## Service pendant la sortie", ""] + [f"- {x}" for x in spec["continuity"]]
    out += ["", "## Répétition", "", spec.get("rehearsal") or "À prévoir.", "", "## Fin de la réversibilité", ""]
    out += [f"- {x}" for x in spec.get("acceptance", [])] or ["À préciser."]
    return "\n".join(out) + "\n"


def write_csv(path: Path, spec: dict, errors: list[str]) -> None:
    keys = ["id", "name", "kind", "format", "conversion", "volume", "check", "erasure", "rights"]
    lines = [keys] + [[a.get(k, "") for k in keys] for a in spec["assets"]]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows(lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def build(args, report: dict) -> None:
    errors = report["errors"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return
    if len({a["id"] for a in spec["assets"]}) < len(spec["assets"]):
        errors.append("assets : identifiant en double")
    plan = schedule(spec["steps"], errors)
    if errors:
        return
    weeks = math.ceil(max(p["end"] for p in plan.values()) * 10 - 1e-9) / 10
    load, found = charges(spec), findings(spec, weeks)
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.csv"
    md.write_text(render(spec, plan, weeks, load, found), encoding="utf-8", newline="\n")
    write_csv(table, spec, errors)
    report.update({"assets": len(spec["assets"]), "weeks": weeks, "critical": [i for i, p in plan.items() if p["critical"]],
                   "days": load, "findings": found, "outputs": [str(md), str(table)]})
    high = sum(f["severity"] == "haute" for f in found)
    if args.strict and high:
        errors.append(f"{high} constat(s) de gravité haute (--strict)")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description de la sortie (reversibilite.json)")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--strict", action="store_true", help="code 1 dès un constat de gravité haute")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description attendue (reversibilite.json)")
    report = {"input": str(args.spec), "assets": 0, "weeks": 0, "critical": [], "days": {}, "findings": [], "outputs": [], "errors": [], "warnings": []}
    build(args, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
