# /// script
# requires-python = ">=3.10"
# ///
"""Construit le plan de conduite du changement : populations, formations, communications, accompagnement.

Le modèle décrit les publics et ce qui change dans `changement.json` ; le
script, et non le modèle :
- contrôle les publics cités, les dates et leur ordre autour de la mise en
  service ;
- calcule sessions, jours de formateur, jours passés en formation et durée du
  déploiement, et vérifie qu'elle tient avant la mise en service ;
- relève les trous (règles CHG-01 à CHG-08) : public très touché sans
  formation, sans message ou sans relais, formation trop tôt, rien de mesuré ;
- écrit <nom>.md (plan) et <nom>.csv (calendrier relu).

    uv run scripts/change_build.py changement.json [--out-dir DOSSIER] [--strict] | --schema
"""

import argparse
import csv
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

FORMATS = {"presentiel": "en salle", "distance": "à distance", "autoformation": "autoformation", "tutorat": "tutorat"}
IMPACTS = ("fort", "moyen", "faible")
SEVERITIES = ("haute", "moyenne")
DAY_HOURS = 7
EARLY_WEEKS = 8  # au-delà, une formation donnée avant la mise en service s'oublie


def fr(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def day(value: str, where: str, errors: list[str]) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(f"{where} : date {value} inexistante")
        return None


def training_rows(spec: dict, sizes: dict[str, int], errors: list[str]) -> list[dict]:
    """Effectif, sessions, jours et période de chaque formation."""
    rows = []
    for t in spec.get("trainings", []):
        start = day(t["start"], f"formation {t['id']}", errors)
        if not start or any(p not in sizes for p in t["populations"]):
            continue
        people = sum(sizes[p] for p in t["populations"])
        alone = t["format"] == "autoformation"
        if not alone and "group_size" not in t:
            errors.append(f"formation {t['id']} : taille de groupe attendue (group_size)")
            continue
        sessions = 0 if alone else math.ceil(people / t["group_size"])
        weeks = t.get("weeks", 1) if alone else math.ceil(sessions / t.get("sessions_per_week", 5))
        rows.append({**t, "people": people, "sessions": sessions, "trainer_days": sessions * t["hours"] / DAY_HOURS * t.get("trainers", 1),
                     "learner_days": people * t["hours"] / DAY_HOURS, "from": start, "to": start + timedelta(weeks=weeks) - timedelta(days=1)})
    return rows


def findings(spec: dict, rows: list[dict], messages: list[dict], live: date) -> list[dict]:
    found = []

    def add(rule: str, severity: int, text: str, fix: str) -> None:
        found.append({"rule": rule, "severity": SEVERITIES[severity], "text": text, "fix": fix})
    for p in spec["populations"]:
        name, strong = p["name"], p["impact"] == "fort"
        if p["impact"] != "faible" and not any(p["id"] in r["populations"] for r in rows):
            add("CHG-01", 0 if strong else 1, f"{name} : aucune formation prévue", "Prévoir une formation ou un tutorat")
        if not any(p["id"] in m["populations"] and m["day"] < live for m in messages):
            add("CHG-02", 0 if strong else 1, f"{name} : aucun message avant la mise en service", "Dire ce qui change, pourquoi et quand")
        if strong and not p.get("relays"):
            add("CHG-03", 1, f"{name} : aucun relais désigné", "Nommer des relais de proximité, à former en premier")
    for r in rows:
        if r["format"] != "tutorat" and r["to"] >= live:
            add("CHG-04", 0, f"{r['name']} : finit le {r['to']:%d/%m/%Y}, après la mise en service",
                "Commencer plus tôt, ajouter des sessions par semaine ou déployer par vagues")
        elif live - r["to"] > timedelta(weeks=EARLY_WEEKS):
            add("CHG-05", 1, f"{r['name']} : finit plus de {EARLY_WEEKS} semaines avant la mise en service", "Rapprocher la formation, ou prévoir un rappel")
    if not spec.get("support"):
        add("CHG-06", 0, "Aucun accompagnement après la mise en service", "Prévoir une assistance renforcée et sa durée (support)")
    if not spec.get("indicators"):
        add("CHG-07", 1, "Rien ne mesure l'adoption", "Choisir deux ou trois mesures avec leur cible (indicators)")
    if not spec.get("fallback"):
        add("CHG-08", 1, "Aucune marche à suivre si les équipes ne sont pas prêtes", "Dire qui décide de reporter, et sur quel critère (fallback)")
    return sorted(found, key=lambda f: (SEVERITIES.index(f["severity"]), f["rule"]))


def calendar(rows: list[dict], messages: list[dict], names: dict[str, str], live: date) -> list[list[str]]:
    who = lambda item: ", ".join(names[p] for p in item["populations"])  # noqa: E731
    lines = [(r["from"], ["formation", r["name"], who(r), r["from"].isoformat(), r["to"].isoformat()]) for r in rows]
    lines += [(m["day"], ["communication", m["message"], who(m), m["date"], m["date"]]) for m in messages]
    lines.append((live, ["jalon", "Mise en service", "", live.isoformat(), live.isoformat()]))
    return [line for _, line in sorted(lines, key=lambda x: x[0])]


def render(spec: dict, rows: list[dict], lines: list[list[str]], found: list[dict], live: date) -> str:
    people = sum(p["size"] for p in spec["populations"])
    out = [f"# Conduite du changement : {spec['title']}", "",
           f"Mise en service le {live:%d/%m/%Y}. {len(spec['populations'])} public(s), {people} personne(s)."]
    if found:
        out += ["", "## Points à régler", "", "| Gravité | Constat | Correction |", "| --- | --- | --- |"]
        out += [f"| {f['severity']} | {cell(f['text'])} | {cell(f['fix'])} |" for f in found]
    out += ["", "## Publics", "", "| Public | Effectif | Impact | Ce qui change | Relais |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {cell(p['name'])} | {p['size']} | {p['impact']} | {cell(p['changes'])} | {cell(p.get('relays', '-'))} |"
            for p in sorted(spec["populations"], key=lambda p: IMPACTS.index(p["impact"]))]
    if rows:
        out += ["", "## Formations", "", "| Formation | Forme | Durée | Personnes | Sessions | Du | Au | Jours de formateur | Jours en formation |",
                "| --- |" + " --- |" * 8]
        out += [f"| {cell(r['name'])} | {FORMATS[r['format']]} | {fr(r['hours'])} h | {r['people']} | {r['sessions'] or '-'} | {r['from']:%d/%m/%Y} | "
                f"{r['to']:%d/%m/%Y} | {fr(r['trainer_days'])} | {fr(r['learner_days'])} |" for r in rows]
        prepare = sum(r.get("preparation_days", 0) for r in rows)
        out += ["", f"Total : {fr(sum(r['trainer_days'] for r in rows))} jours de formateur, {fr(prepare)} jours de préparation, "
                    f"{fr(sum(r['learner_days'] for r in rows))} jours passés en formation par les équipes."]
    out += ["", "## Calendrier", "", "| Du | Au | Quoi | Pour |", "| --- | --- | --- | --- |"]
    show = lambda iso: f"{date.fromisoformat(iso):%d/%m/%Y}"  # noqa: E731
    out += [f"| {show(a)} | {show(b)} | {cell(name)} | {cell(who or 'tous')} |" for _, name, who, a, b in lines]
    support = spec.get("support")
    out += ["", "## Après la mise en service", ""]
    out += [f"{support['what']} Durée : {fr(support['weeks'])} semaines."] if support else ["À prévoir."]
    if spec.get("indicators"):
        out += ["", "| Mesure | Cible |", "| --- | --- |"] + [f"| {cell(i['name'])} | {cell(i['target'])} |" for i in spec["indicators"]]
    if spec.get("resistances"):
        out += ["", "## Réticences attendues", "", "| Réticence | Réponse |", "| --- | --- |"]
        out += [f"| {cell(r['what'])} | {cell(r['answer'])} |" for r in spec["resistances"]]
    out += ["", "## Si les équipes ne sont pas prêtes", "", spec.get("fallback") or "À décider."]
    return "\n".join(out) + "\n"


def write_csv(path: Path, lines: list[list[str]], errors: list[str]) -> None:
    lines = [["type", "name", "populations", "start", "end"], *lines]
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
    names, sizes = ({p["id"]: p[k] for p in spec["populations"]} for k in ("name", "size"))
    if len(names) < len(spec["populations"]):
        errors.append("populations : identifiant en double")
    cited = [(f"formation {t['id']}", t) for t in spec.get("trainings", [])]
    cited += [(f"communication du {m['date']}", m) for m in spec.get("communications", [])]
    errors += [f"{where} : public {p} inconnu{near(p, names)}" for where, item in cited for p in item["populations"] if p not in names]
    live = day(spec["go_live"], "go_live", errors)
    rows = training_rows(spec, sizes, errors)
    messages = [{**m, "day": day(m["date"], f"communication du {m['date']}", errors)} for m in spec.get("communications", [])]
    if errors:
        return
    found, lines = findings(spec, rows, messages, live), calendar(rows, messages, names, live)
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.csv"
    md.write_text(render(spec, rows, lines, found, live), encoding="utf-8", newline="\n")
    write_csv(table, lines, errors)
    report.update({"people": sum(sizes.values()), "sessions": sum(r["sessions"] for r in rows),
                   "trainer_days": round(sum(r["trainer_days"] + r.get("preparation_days", 0) for r in rows), 1),
                   "learner_days": round(sum(r["learner_days"] for r in rows), 1), "findings": found, "outputs": [str(md), str(table)]})
    high = sum(f["severity"] == "haute" for f in found)
    if args.strict and high:
        errors.append(f"{high} constat(s) de gravité haute (--strict)")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description du changement (changement.json)")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--strict", action="store_true", help="code 1 dès un constat de gravité haute")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description attendue (changement.json)")
    report = {"input": str(args.spec), "people": 0, "sessions": 0, "trainer_days": 0, "learner_days": 0, "findings": [], "outputs": [],
              "errors": [], "warnings": []}
    build(args, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
