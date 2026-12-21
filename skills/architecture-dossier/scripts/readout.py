# /// script
# requires-python = ">=3.10"
# ///
"""Écrit la synthèse d'une page d'une restitution pour un client, un PO ou un BA, depuis une description courte.

Le modèle écrit `synthese.json` : le besoin, la solution retenue dans les mots
du métier, les bénéfices (chacun relié aux exigences qu'il sert), le coût et
le délai avec leur source, trois risques au plus, les décisions attendues du
client et la suite. Le script met en page `synthese.md` dans un ordre fixe :
en bref, décisions attendues, besoin, solution, ce que cela change, coût et
délai, risques, prochaines étapes.

Les identifiants d'exigences des bénéfices sont vérifiés dans le catalogue
(`--requirements`, défaut ../exigences.json puis exigences.json) et liés à sa
version Markdown. Avec `--journeys` (`<nom>.parcours.json` de
solution-estimate), le coût vient du chiffrage validé, total puis un tableau
par parcours trié du plus cher au moins cher, sans rien recalculer ; sinon,
`cost` est requis avec sa source. La page est relue : une synthèse de plus de
`--max-words` mots est signalée.

Un argument à motif (`../*.parcours.json`) sans fichier est ignoré.

    uv run scripts/readout.py synthese.json [--out synthese.md] [--requirements exigences.json]
                              [--journeys chiffrage.parcours.json] [--scenario ID] [--max-words 450] | --schema
"""

import argparse
import json
import os
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from skill_paths import absent, schema_of  # noqa: E402
from spec_schema import check, print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

AUDIENCES = {"metier": "les métiers", "direction": "la direction", "comite": "le comité", "mixte": "un public mixte",
             "technique": "un public technique", "commercial": "un décideur ou un acheteur"}
# Angle de la restitution, tiré du public : il choisit le gabarit du document, le support et ce que la page met en avant.
ANGLES = {"metier": "fonctionnel", "mixte": "fonctionnel", "direction": "commercial", "commercial": "commercial",
          "comite": "technique", "technique": "technique"}
INTROS = {"fonctionnel": "Le détail technique est en annexe ; les termes techniques sont définis dans le glossaire.",
          "commercial": "Ce que la solution apporte, ce qu'elle coûte sur la durée et ce qu'elle rapporte ; le détail "
                        "est en annexe.",
          "technique": "Le document qui suit détaille la décision, les vues d'architecture, les revues et le plan "
                       "d'actions."}
# <nom>.totaux.json de solution-estimate (estimate_build.py) : totaux par hypothèse de production.
TOTALS_SCHEMA = {"type": "object", "required": ["currency", "horizon", "scenarios"], "properties": {
    "currency": {"type": "string"}, "horizon": {"type": "integer", "minimum": 1},
    "scenarios": {"type": "array", "minItems": 1, "items": {
        "type": "object", "required": ["id", "name", "build", "monthly", "tco"],
        "properties": {"id": {"type": "string"}, "name": {"type": "string"}, "build": {"type": "number"},
                       "monthly": {"type": "number"}, "tco": {"type": "number"}}}}}}


def angle(spec: dict) -> str:
    """fonctionnel, commercial ou technique, selon le public de synthese.json (défaut metier : fonctionnel)."""
    return ANGLES[spec.get("audience", "metier")]


def business_case(totals: dict, gains: list[dict], scenario: str | None) -> dict:
    """Coût complet sur l'horizon du chiffrage et, avec des gains annuels sourcés, gain net, retour sur
    investissement et délai de retour ; montants repris du chiffrage, rien n'est réestimé."""
    ids = [s["id"] for s in totals["scenarios"]]
    scen = totals["scenarios"][ids.index(scenario) if scenario in ids else 0]
    years = totals["horizon"]
    case = {"currency": totals["currency"], "horizon": years, "scenario": scen["id"], "name": scen["name"],
            "build": scen["build"], "monthly": scen["monthly"], "tco": scen["tco"], "gains_annual": None,
            "gains_total": None, "net": None, "roi": None, "payback_months": None}
    if gains:
        annual = sum(g["annual"] for g in gains)
        margin = annual / 12 - scen["monthly"]
        case.update(gains_annual=round(annual), gains_total=round(annual * years),
                    net=round(annual * years - scen["tco"]),
                    roi=round((annual * years - scen["tco"]) / scen["tco"] * 100) if scen["tco"] else None,
                    payback_months=math.ceil(scen["build"] / margin) if margin > 0 else None)
    return case


def case_lines(case: dict) -> list[str]:
    """Section « Coût complet et retour sur investissement » de la page et du support."""
    cur, years = case["currency"], case["horizon"]
    md = [f"- Réalisation : **{money(case['build'], cur)}**, puis **{money(case['monthly'], cur)}** par mois de "
          f"fonctionnement (hypothèse {case['name'][0].lower() + case['name'][1:]}).",
          f"- Coût complet sur {years} an{'s' if years > 1 else ''} : **{money(case['tco'], cur)}**."]
    if case["gains_annual"] is not None:
        md.append(f"- Gains attendus : **{money(case['gains_annual'], cur)}** par an, soit "
                  f"{money(case['gains_total'], cur)} sur la période.")
        md.append(f"- Gain net : **{money(case['net'], cur)}**" + (f", retour sur investissement de {case['roi']} %"
                                                                    if case["roi"] is not None else "") + ".")
        md.append(f"- Retour sur investissement atteint en **{case['payback_months']} mois**." if case["payback_months"]
                  else "- Les gains mensuels ne couvrent pas le fonctionnement : pas de retour sur investissement.")
    return md


def pick(value: str | None) -> Path | None:
    """Fichier d'une option : un motif prend le premier fichier trouvé, un motif sans fichier donne None."""
    if not value:
        return None
    if not any(c in value for c in "*?["):
        return Path(value)
    base = Path(value)
    anchor = Path(base.anchor) if base.is_absolute() else Path(".")
    found = sorted(anchor.glob(str(base.relative_to(anchor)) if base.is_absolute() else value))
    return found[0] if found else None


def money(value: float, currency: str) -> str:
    return f"{value:,.0f}".replace(",", " ") + f" {currency}"


def days(value: float) -> str:
    return f"{value:,.1f}".replace(",", " ").replace(".", ",").removesuffix(",0") + " j"


def load_json(path: Path, skill: str, script: str, errors: list[str], warnings: list[str]) -> dict | None:
    """JSON d'un autre skill, validé contre le schéma de son script s'il est installé."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{path} illisible : {error}")
        return None
    schema = schema_of(skill, script)
    if schema is None:
        warnings.append(f"{path.name} non vérifié : " + absent(skill, script))
    invalid = check(data, schema) if schema else []
    errors.extend(f"{path.name} : {e}" for e in invalid[:5])
    return None if invalid else data


def cost_section(spec: dict, journeys: dict | None, scenario: str | None, source: str | None) -> list[str]:
    """Coût et délai : le chiffrage par parcours s'il est donné (le plus cher d'abord), sinon cost du JSON."""
    md = ["## Coût et délai", ""]
    if journeys:
        ids = [s["id"] for s in journeys["scenarios"]]
        index = ids.index(scenario) if scenario in ids else 0
        scen, cur = journeys["scenarios"][index], journeys["currency"]
        value = (lambda x: money(x["cost"], cur)) if cur else (lambda x: days(x["days"]))
        md += [f"Réalisation : **{value(scen)}**" + (f" ({days(scen['days'])} de travail)" if cur else "")
               + f", hypothèse {scen['name'][0].lower() + scen['name'][1:]} (source : {source}).", "",
               "Coût par parcours, du plus cher au moins cher :", "", "| Parcours | Pour qui | Coût | Part |",
               "| --- | --- | --- | --- |"]
        rows = sorted(journeys["journeys"], key=lambda j: -j["scenarios"][index]["share"])
        md += [f"| {cell(j['title'])} | {cell(j.get('persona', ''))} | {value(j['scenarios'][index])} | "
               f"{j['scenarios'][index]['share'] * 100:.0f} % |" for j in rows]
        md.append("")
    if spec.get("cost"):
        md += [f"{'Autres coûts' if journeys else 'Coût'} : {spec['cost']['text']} (source : {spec['cost']['source']}).", ""]
    if spec.get("delay"):
        md += [f"Délai : {spec['delay']['text']} (source : {spec['delay']['source']}).", ""]
    return md


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="synthese.json")
    parser.add_argument("--out", type=Path, help="synthèse produite (défaut : synthese.md à côté de l'entrée)")
    parser.add_argument("--requirements", help="catalogue d'exigences (défaut : ../exigences.json, puis exigences.json)")
    parser.add_argument("--journeys", help="<nom>.parcours.json de solution-estimate : coût par parcours ; motif sans fichier ignoré")
    parser.add_argument("--scenario", help="hypothèse de production montrée (défaut : la première, sans IA)")
    parser.add_argument("--totals", help="<nom>.totaux.json de solution-estimate : coût complet repris du chiffrage, "
                        "retour sur investissement avec les gains ; motif sans fichier ignoré")
    parser.add_argument("--max-words", type=int, default=450, help="mots au plus pour tenir sur une page (défaut 450)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("synthese.json attendu")
    out = args.out or beside(args.spec.parent / "synthese.md")
    report = {"input": str(args.spec), "output": None, "words": 0, "benefits": 0, "risks": 0, "decisions": 0,
              "journeys": 0, "angle": None, "business_case": None, "requirements": [], "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    folder = args.spec.parent
    req_path = pick(args.requirements) if args.requirements else next(
        (p for p in (folder / ".." / "exigences.json", folder / "exigences.json") if p.is_file()), None)
    catalog = load_json(req_path, "requirements-catalog", "req_build.py", errors, warnings) if req_path else None
    journeys_path = pick(args.journeys)
    journeys = load_json(journeys_path, "solution-estimate", "journeys_view.py", errors, warnings) \
        if journeys_path else None
    totals_path = pick(args.totals)
    totals = None
    if totals_path:
        try:
            totals = json.loads(totals_path.read_text(encoding="utf-8"))
            errors.extend(f"{totals_path.name} : {e}" for e in check(totals, TOTALS_SCHEMA)[:5])
        except (OSError, ValueError) as error:
            errors.append(f"{totals_path} illisible : {error}")
    if spec and not invalid:
        if totals and args.scenario and args.scenario not in [s["id"] for s in totals["scenarios"]]:
            errors.append(f"--scenario : « {args.scenario} » inconnu du coût complet (permis : "
                          f"{', '.join(s['id'] for s in totals['scenarios'])})")
        if spec.get("gains") and not totals_path:
            errors.append("gains : le retour sur investissement demande le coût complet du chiffrage (--totals)")
        if angle(spec) == "commercial" and not spec.get("value"):
            warnings.append("public commercial sans proposition de valeur (value)")
        if angle(spec) == "commercial" and not totals_path:
            warnings.append("public commercial sans coût complet : --totals <nom>.totaux.json du chiffrage")
        known = {r["id"] for r in catalog["requirements"]} if catalog else set()
        refs = [r for b in spec["benefits"] for r in b["refs"]]
        if catalog:
            errors += [f"benefits : exigence inconnue {r}{near(r, known)}" for r in dict.fromkeys(refs) if r not in known]
        elif refs:
            warnings.append("exigences des bénéfices non vérifiées : aucun catalogue (--requirements)")
        if not journeys and not totals and not spec.get("cost"):
            errors.append("cost : requis sans chiffrage par parcours (--journeys) ni coût complet (--totals) ; "
                          "donnez le coût et sa source")
        if journeys and not totals and args.scenario and args.scenario not in [s["id"] for s in journeys["scenarios"]]:
            errors.append(f"--scenario : « {args.scenario} » inconnu (permis : "
                          f"{', '.join(s['id'] for s in journeys['scenarios'])})")
        report["requirements"] = sorted(set(refs))
    if errors:
        print(json.dumps(report, ensure_ascii=False))
        return 1

    page = req_path.with_suffix(".md") if req_path else None

    def link(ref: str) -> str:
        """Exigence liée à la version Markdown du catalogue, si elle existe."""
        if not page or not page.is_file():
            return ref
        try:
            rel = Path(os.path.relpath(page.resolve(), out.resolve().parent)).as_posix()
        except ValueError:
            rel = page.resolve().as_posix()
        return f"[{ref}]({rel})"

    audience, view = AUDIENCES[spec.get("audience", "metier")], angle(spec)
    case = business_case(totals, spec.get("gains", []), args.scenario) if totals else None
    md = [f"# {spec['title']}", "", f"> **En bref.** {spec['summary']}", "",
          f"Synthèse d'une page pour {audience}. {INTROS[view]}", ""]
    if spec.get("value"):
        md += ["## Notre proposition", "", spec["value"], ""]
        md += [f"- {d.rstrip(' .')}." for d in spec.get("differentiators", [])] + ([""] if spec.get("differentiators") else [])
    md += ["## Décisions attendues de votre part", ""]
    for d in spec["decisions"]:
        line = f"- **{d['question']}**"
        if d.get("options"):
            line += " Choix : " + " ; ".join(d["options"]) + "."
        if d.get("due"):
            line += f" Pour le {d['due']}."
        md.append(line)
    md += ["", "## Le besoin", "", spec["need"], "", "## La solution proposée", "", spec["solution"], "",
           "## Ce que cela change pour vous", ""]
    md += [f"- {b['text'].rstrip(' .')} ({', '.join(link(r) for r in b['refs'])})." for b in spec["benefits"]]
    md += [""] + cost_section(spec, journeys, args.scenario, journeys_path.name if journeys_path else None)
    if case:
        md += ["## Coût complet et retour sur investissement", ""] + case_lines(case) + [
            "", f"Source : {totals_path.name}" + (" ; gains : " + " ; ".join(
                f"{g['text']} ({money(g['annual'], case['currency'])} par an, {g['source']})"
                for g in spec["gains"]) if spec.get("gains") else "") + ".", ""]
    md += ["## Les risques majeurs", ""]
    md += [f"- **{r['text']}**" + (f" Parade : {r['mitigation']}" if r.get("mitigation") else "") for r in spec["risks"]]
    if spec.get("next_steps"):
        md += ["", "## Prochaines étapes", ""] + [f"{n}. {s}" for n, s in enumerate(spec["next_steps"], 1)]
    text = "\n".join(md).rstrip() + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    # Relecture : sections attendues présentes, une page au plus.
    written = out.read_text(encoding="utf-8")
    for heading in ("## Décisions attendues de votre part", "## Ce que cela change pour vous", "## Coût et délai",
                    "## Les risques majeurs"):
        if heading not in written:
            errors.append(f"{out.name} : section absente « {heading[3:]} »")
    words = len(re.findall(r"\w+", re.sub(r"\]\([^)]*\)|\|", " ", written)))
    if words > args.max_words:
        warnings.append(f"{out.name} : {words} mots pour {args.max_words} au plus (une page) : raccourcir le besoin, "
                        "la solution ou les bénéfices")
    report.update(output=str(out), words=words, benefits=len(spec["benefits"]), risks=len(spec["risks"]),
                  decisions=len(spec["decisions"]), journeys=len(journeys["journeys"]) if journeys else 0,
                  angle=view, business_case=case)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
