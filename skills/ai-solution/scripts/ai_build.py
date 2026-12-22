# /// script
# requires-python = ">=3.10"
# ///
"""Construit le dossier d'une solution à base d'IA générative : approche, évaluation, garde-fous, coût.

Le modèle décrit la solution dans `ia.json` ; le script, et non le modèle :
- écrit le brouillon (--draft) avec les risques OWASP à traiter ;
- contrôle modèles, sources, usages et exigences cités, dates et tarifs ;
- calcule le coût mensuel et annuel de chaque usage (jetons d'entrée, de
  cache et de sortie, tours, hypothèse basse, centrale et haute) et par appel ;
- compare les résultats mesurés aux seuils de l'évaluation ;
- relève les trous (règles IA-01 à IA-12) ;
- écrit <nom>.md (dossier) et <nom>.couts.csv (relu).

    uv run scripts/ai_build.py ia.json --draft [--actions] [--sources] [--memory] [--title T]
    uv run scripts/ai_build.py ia.json [--requirements exigences.json] [--out-dir DOSSIER] [--strict] | --schema
"""

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

RISKS = Path(__file__).resolve().parent.parent / "references" / "risques-ia.json"
APPROACHES = {"sans-ia": "sans IA générative", "consigne": "consigne simple", "recherche": "recherche documentaire (RAG)",
              "agent": "agent avec outils", "ajustement": "modèle ajusté"}
HOSTING = {"local": "chez le client", "ue": "dans l'Union européenne", "hors-ue": "hors de l'Union européenne"}
METHODS = {"regles": "règles", "humain": "relecture humaine", "modele-juge": "modèle juge"}
SEVERITIES = ("haute", "moyenne")
TODO = "à préciser"
MIN_CASES = 30  # en dessous, un écart de quelques points ne veut rien dire
OLD_PRICE_DAYS = 180
VOLUMES = ("low", "expected", "high")


def fr(value: float, digits: int = 2) -> str:
    text = f"{value:,.{digits}f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text).replace(",", " ").replace(".", ",")


def catalogue() -> dict[str, dict]:
    return {r["id"]: r for r in json.loads(RISKS.read_text(encoding="utf-8"))["risks"]}


def features(spec: dict) -> set[str]:
    """Ce que la solution fait, dont dépendent les risques à traiter."""
    uses = spec["uses"]
    return {"toujours", *(["sources"] if spec.get("sources") else []), *(["actions"] if any(u.get("actions") for u in uses) else []),
            *(["memoire"] if any(u.get("memory") for u in uses) else [])}


def draft(title: str, present: set[str]) -> dict:
    risks = [r for r in catalogue().values() if r["when"] in present]
    return {"title": title, "need": TODO, "approaches": [], "models": [], "sources": [], "uses": [], "evaluation": [],
            "guardrails": [{"risk": r["id"], "measure": TODO, "_risque": f"{r['name']} : {r['meaning']}", "_pistes": r["ask"]} for r in risks],
            "_a_faire": "need : le problème de l'utilisateur, sans parler d'IA ; approaches : au moins deux, dont une plus simple ; "
                        "tarifs des models : page du fournisseur et date, jamais de mémoire."}


def pending(spec: dict) -> list[str]:
    left = ["need : à écrire"] if spec["need"] == TODO else []
    left += [f"{key} : à écrire, le brouillon n'en propose pas" for key in ("approaches", "models", "uses") if not spec[key]]
    return left + [f"garde-fou {g['risk']} : mesure à écrire" for g in spec["guardrails"] if g["measure"] == TODO]


def check_refs(spec: dict, known: set[str] | None, errors: list[str], warnings: list[str]) -> None:
    for key in ("models", "sources", "uses", "evaluation"):
        ids = [x["id"] for x in spec.get(key, [])]
        errors += [f"{key} : {i} en double" for i in sorted({i for i in ids if ids.count(i) > 1})]
    models, sources, uses = ({x["id"] for x in spec.get(k, [])} for k in ("models", "sources", "uses"))
    for use in spec["uses"]:
        if use["model"] not in models:
            errors.append(f"{use['id']} : modèle {use['model']} inconnu{near(use['model'], models)}")
        errors += [f"{use['id']} : source {s} inconnue{near(s, sources)}" for s in use.get("sources", []) if s not in sources]
        volume = use["calls_per_month"]
        if not volume["low"] <= volume["expected"] <= volume["high"]:
            errors.append(f"{use['id']} : appels par mois attendus dans l'ordre low, expected, high")
        errors += [f"{use['id']} : exigence {r} inconnue{near(r, known)}" for r in use.get("refs", []) if known is not None and r not in known]
    for test in spec["evaluation"]:
        errors += [f"évaluation {test['id']} : usage {u} inconnu{near(u, uses)}" for u in test["uses"] if u not in uses]
    risks = catalogue()
    errors += [f"garde-fou : risque {g['risk']} inconnu{near(g['risk'], risks)}" for g in spec["guardrails"] if g["risk"] not in risks]
    chosen = [a for a in spec["approaches"] if a.get("chosen")]
    if len(chosen) != 1:
        errors.append(f"approaches : une seule approche retenue attendue (chosen), {len(chosen)} trouvée(s)")
    for model in spec["models"]:
        price = model["price"]
        try:
            age = (date.today() - date.fromisoformat(price["date"])).days
        except ValueError:
            errors.append(f"{model['id']} : date de tarif {price['date']} inexistante")
            continue
        if age > OLD_PRICE_DAYS:
            warnings.append(f"{model['id']} : tarif relevé il y a {age} jours, à revérifier")


def costs(spec: dict) -> list[dict]:
    """Coût d'un appel et du mois, par usage ; un appel compte tous ses tours."""
    models, rows = {m["id"]: m for m in spec["models"]}, []
    for use in spec["uses"]:
        price, turns = models[use["model"]]["price"], use.get("turns", 1)
        cached = use["input_tokens"] * use.get("cached_share", 0)
        fresh = use["input_tokens"] - cached
        call = turns * (fresh * price["input"] + cached * price.get("cached_input", price["input"]) + use["output_tokens"] * price["output"]) / 1e6
        rows.append({"use": use["id"], "name": use["name"], "model": use["model"], "call": call,
                     **{v: call * use["calls_per_month"][v] for v in VOLUMES}})
    return rows


def verdict(test: dict) -> str:
    if "result" not in test:
        return "à mesurer"
    good = test["result"] <= test["target"] if test.get("lower_is_better") else test["result"] >= test["target"]
    return "tenu" if good else "non tenu"


def findings(spec: dict) -> list[dict]:
    found = []

    def add(rule: str, severity: int, text: str, fix: str) -> None:
        found.append({"rule": rule, "severity": SEVERITIES[severity], "text": text, "fix": fix})
    if len(spec["approaches"]) < 2:
        add("IA-01", 1, "Une seule approche étudiée", "Comparer au moins à une approche plus simple, sans IA générative si possible")
    tested = {u for t in spec["evaluation"] for u in t["uses"]}
    for use in spec["uses"]:
        name = use["name"]
        if use["id"] not in tested:
            add("IA-02", 0, f"{name} : aucune évaluation", "Écrire un jeu de cas et un seuil avant de réaliser")
        for action in use.get("actions", []):
            if not action["reversible"] and not action["human_approval"]:
                add("IA-03", 0, f"{name} : {action['name']} sans retour ni validation humaine", "Faire valider l'action, ou la rendre annulable")
        if not use.get("fallback"):
            add("IA-04", 0, f"{name} : rien n'est prévu si le modèle ne répond pas ou se trompe", "Décrire le repli (fallback)")
        if use.get("actions") and use.get("turns", 1) > 1 and not spec.get("budget"):
            add("IA-05", 0, f"{name} : agent sans plafond de dépense", "Fixer un plafond mensuel et ce qui se passe quand il est atteint (budget)")
    for test in spec["evaluation"]:
        if test["cases"] < MIN_CASES:
            add("IA-06", 1, f"Évaluation « {test['measure']} » : {test['cases']} cas, trop peu pour conclure", f"Viser {MIN_CASES} cas au moins, difficiles compris")
        if test["method"] == "modele-juge" and not test.get("judge_check"):
            add("IA-07", 1, f"Évaluation « {test['measure']} » : modèle juge non contrôlé", "Comparer son avis à celui d'une personne sur un échantillon (judge_check)")
        if verdict(test) == "non tenu":
            add("IA-08", 0, f"Évaluation « {test['measure']} » : seuil non tenu", "Corriger l'approche ou renoncer à l'usage ; ne pas baisser le seuil")
    outside = [m["name"] for m in spec["models"] if m["hosting"] == "hors-ue"]
    for source in spec.get("sources", []):
        if source.get("sensitive") and outside:
            add("IA-09", 0, f"{source['name']} : donnée {source['sensitive']}, modèle hébergé hors de l'Union ({', '.join(outside)})",
                "Choisir un hébergement dans l'Union ou chez le client, ou retirer la donnée")
        if source.get("restricted") and not source.get("access_filter"):
            add("IA-10", 0, f"{source['name']} : accès restreint, droits non appliqués à la recherche", "Filtrer selon les droits de l'utilisateur avant d'interroger le modèle (access_filter)")
    for model in spec["models"]:
        if model["hosting"] != "local" and not model.get("retention"):
            add("IA-11", 1, f"{model['name']} : conservation et réutilisation des données par le fournisseur inconnues", "Lire le contrat, l'écrire dans retention")
    covered, present = {g["risk"] for g in spec["guardrails"]}, features(spec)
    for risk in catalogue().values():
        if risk["when"] in present and risk["id"] not in covered:
            add("IA-12", 0, f"{risk['id']} {risk['name']} : aucun garde-fou", f"À traiter : {risk['ask']}")
    return sorted(found, key=lambda f: (SEVERITIES.index(f["severity"]), f["rule"]))


def render(spec: dict, rows: list[dict], found: list[dict]) -> str:
    models, sources, risks = {m["id"]: m for m in spec["models"]}, {s["id"]: s["name"] for s in spec.get("sources", [])}, catalogue()
    chosen = next(a for a in spec["approaches"] if a.get("chosen"))
    total = {v: sum(r[v] for r in rows) for v in VOLUMES}
    out = [f"# Solution à base d'IA : {spec['title']}", "", spec["need"], "",
           f"**Approche retenue** : {APPROACHES[chosen['kind']]}. {chosen['why']}", "",
           f"**Coût du modèle** : {fr(total['expected'], 0)} € par mois ({fr(total['low'], 0)} à {fr(total['high'], 0)} €), hors hébergement et réalisation."]
    if found:
        out += ["", "## Points à régler", "", "| Gravité | Constat | Correction |", "| --- | --- | --- |"]
        out += [f"| {f['severity']} | {cell(f['text'])} | {cell(f['fix'])} |" for f in found]
    out += ["", "## Approches étudiées", "", "| Approche | Avis | Raison |", "| --- | --- | --- |"]
    out += [f"| {APPROACHES[a['kind']]} | {'retenue' if a.get('chosen') else 'écartée'} | {cell(a['why'])} |" for a in spec["approaches"]]
    out += ["", "## Modèles", "", "| Modèle | Hébergement | Entrée / sortie, € par million de jetons | Conservation | Tarif relevé |", "| --- |" + " --- |" * 4]
    out += [f"| {cell(m['name'])} | {HOSTING[m['hosting']]} | {fr(m['price']['input'])} / {fr(m['price']['output'])} | {cell(m.get('retention', TODO))} | "
            f"{cell(m['price']['source'])}, {date.fromisoformat(m['price']['date']):%d/%m/%Y} |" for m in spec["models"]]
    if sources:
        out += ["", "## Sources", "", "| Source | Mise à jour | Sensibilité | Droits appliqués |", "| --- | --- | --- | --- |"]
        out += [f"| {cell(s['name'])} | {cell(s.get('refresh', TODO))} | {s.get('sensitive', '-')} | {cell(s.get('access_filter', '-'))} |" for s in spec["sources"]]
    out += ["", "## Usages", ""]
    for use in spec["uses"]:
        out += [f"### {use['name']}", "", f"- Modèle : {models[use['model']]['name']}", *([f"- Sources : {', '.join(sources[s] for s in use['sources'])}"] if use.get("sources") else []),
                *[f"- Action : {a['name']} ({'annulable' if a['reversible'] else 'sans retour'}, {'validée par une personne' if a['human_approval'] else 'automatique'})" for a in use.get("actions", [])],
                *([f"- Mémoire : {use['memory']}"] if use.get("memory") else []), f"- Repli : {use.get('fallback', TODO)}",
                *([f"- Exigences : {', '.join(use['refs'])}"] if use.get("refs") else []), ""]
    out += ["## Évaluation", "", "| Mesure | Usages | Cas | Méthode | Seuil | Résultat |", "| --- |" + " --- |" * 5]
    names = {u["id"]: u["name"] for u in spec["uses"]}
    out += [f"| {cell(t['measure'])} | {cell(', '.join(names[u] for u in t['uses']))} | {t['cases']} | {METHODS[t['method']]} | "
            f"{'au plus' if t.get('lower_is_better') else 'au moins'} {fr(t['target'])} {t.get('unit', '')}".rstrip()
            + f" | {fr(t['result']) + ' : ' if 'result' in t else ''}{verdict(t)} |" for t in spec["evaluation"]]
    out += ["", "## Garde-fous", "", "| Risque | Mesure |", "| --- | --- |"]
    out += [f"| {g['risk']} {risks[g['risk']]['name']} | {cell(g['measure'])} |" for g in spec["guardrails"]]
    out += ["", "## Coût du modèle", "", "| Usage | Par appel | Mois, bas | Mois, attendu | Mois, haut |", "| --- |" + " --- |" * 4]
    out += [f"| {cell(r['name'])} | {fr(r['call'], 4)} € | {fr(r['low'], 0)} € | {fr(r['expected'], 0)} € | {fr(r['high'], 0)} € |" for r in rows]
    out += [f"| **Total** | | {fr(total['low'], 0)} € | {fr(total['expected'], 0)} € | {fr(total['high'], 0)} € |", "",
            f"Soit {fr(total['expected'] * 12, 0)} € par an au volume attendu."]
    if spec.get("budget"):
        out += ["", f"Plafond : {fr(spec['budget']['monthly'], 0)} € par mois. Au-delà : {spec['budget']['when_reached']}"]
    return "\n".join(out) + "\n"


def write_csv(path: Path, rows: list[dict], errors: list[str]) -> None:
    lines = [["use", "model", "cost_per_call", "month_low", "month_expected", "month_high"]]
    lines += [[r["use"], r["model"], f"{r['call']:.6f}", *(f"{r[v]:.2f}" for v in VOLUMES)] for r in rows]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows(lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def run_draft(args, report: dict) -> None:
    if args.spec.exists():
        report["errors"].append(f"{args.spec} existe déjà : le compléter, ou choisir un autre nom")
        return
    present = {"toujours"} | {name for name, on in (("actions", args.actions), ("sources", args.sources), ("memoire", args.memory)) if on}
    args.spec.parent.mkdir(parents=True, exist_ok=True)
    args.spec.write_text(json.dumps(draft(args.title or "Assistant", present), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report["outputs"] = [str(args.spec)]


def known_requirements(path: Path, errors: list[str]) -> set[str]:
    try:
        return {r["id"] for r in json.loads(path.read_text(encoding="utf-8"))["requirements"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        errors.append(f"--requirements : {path} illisible ({error})")
        return set()


def run_build(args, report: dict) -> None:
    errors = report["errors"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if not errors:
        errors += pending(spec)
    known = known_requirements(args.requirements, errors) if args.requirements else None
    if errors:
        return
    check_refs(spec, known, errors, report["warnings"])
    if errors:
        return
    rows, found = costs(spec), findings(spec)
    expected = sum(r["expected"] for r in rows)
    if spec.get("budget") and expected > spec["budget"]["monthly"]:
        report["warnings"].append(f"coût attendu {fr(expected, 0)} € par mois, au-dessus du plafond de {fr(spec['budget']['monthly'], 0)} €")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.couts.csv"
    md.write_text(render(spec, rows, found), encoding="utf-8", newline="\n")
    write_csv(table, rows, errors)
    report.update({"uses": len(rows), "monthly": {v: round(sum(r[v] for r in rows), 2) for v in VOLUMES}, "findings": found,
                   "outputs": [str(md), str(table)]})
    high = sum(f["severity"] == "haute" for f in found)
    if args.strict and high:
        errors.append(f"{high} constat(s) de gravité haute (--strict)")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description de la solution (ia.json)")
    parser.add_argument("--draft", action="store_true", help="écrit le brouillon avec les risques à traiter")
    parser.add_argument("--actions", action="store_true", help="avec --draft : le modèle déclenche des actions")
    parser.add_argument("--sources", action="store_true", help="avec --draft : le modèle lit des documents ou des données")
    parser.add_argument("--memory", action="store_true", help="avec --draft : le modèle garde une mémoire entre les échanges")
    parser.add_argument("--title", help="avec --draft : titre de la solution")
    parser.add_argument("--requirements", type=Path, help="exigences.json : exigences citées vérifiées")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--strict", action="store_true", help="code 1 dès un constat de gravité haute")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description attendue (ia.json)")
    report = {"input": str(args.spec), "uses": 0, "monthly": {}, "findings": [], "outputs": [], "errors": [], "warnings": []}
    (run_draft if args.draft else run_build)(args, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
