# /// script
# requires-python = ">=3.10"
# ///
"""Compare des progiciels aux exigences : adéquation, coût complet, dépendance, classement.

Le modèle juge chaque exigence pour chaque produit dans `progiciels.json` ;
le script, et non le modèle :
- écrit le brouillon (--draft) : une réponse à évaluer par exigence retenue
  et par produit, l'exigence en indice ;
- contrôle que chaque couple exigence-produit est évalué une fois, qu'une
  couverture affirmée cite sa preuve et qu'un spécifique est chiffré ;
- calcule l'adéquation pondérée par priorité, écarte un produit à qui manque
  une exigence indispensable, le coût complet sur l'horizon (licences
  indexées, mise en œuvre, spécifique et sa maintenance), le risque de
  dépendance, puis le classement et sa sensibilité aux poids ;
- écrit <nom>.md, <nom>.csv (relu) et les questions à poser aux éditeurs.

    uv run scripts/selection_build.py progiciels.json --draft --requirements exigences.json --products "A,B" [--title T]
    uv run scripts/selection_build.py progiciels.json [--out-dir DOSSIER] | --schema
"""

import argparse
import csv
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from skill_paths import absent, schema_of  # noqa: E402
from spec_schema import check, print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, from_data, near  # noqa: E402

FITS = {"standard": ("standard", 1.0), "parametrage": ("paramétrage", 0.85), "specifique": ("spécifique", 0.4),
        "absent": ("absent", 0.0), "inconnu": ("inconnu", 0.0)}
PRIORITY = {"indispensable": 5, "importante": 3, "souhaitable": 1}
WEIGHTS = {"fit": 50, "cost": 30, "independence": 20}
LABELS = {"fit": "adéquation", "cost": "coût", "independence": "indépendance"}
# Risque de dépendance : de 1 (faible) à 5 (fort) par question.
LOCKIN = {"donnees": "récupération de toutes les données dans un format ouvert", "interfaces": "interfaces documentées et standard",
          "contrat": "sortie du contrat et hausse des prix encadrées", "editeur": "solidité et feuille de route de l'éditeur",
          "competences": "intégrateurs et compétences disponibles sur le marché",
          "souverainete": "données hébergées dans l'Union européenne, éditeur hors de portée d'un droit extraterritorial"}
PROOFS = {"demonstration": "démonstration", "documentation": "documentation", "reference": "client de référence",
          "declaratif": "déclaration de l'éditeur"}
MAINTENANCE = 15  # % par an du coût du spécifique
MAX_LISTED = 20


def fmt(value: float, currency: str) -> str:
    return f"{value:,.0f}".replace(",", " ") + f" {currency}"


def pct(value: float) -> str:
    return f"{value:.0f} %"


def slug(name: str) -> str:
    text = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "produit"


def read_requirements(path: Path, errors: list[str], warnings: list[str]) -> dict[str, dict]:
    """Exigences retenues du catalogue, par identifiant."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"requirements : {path} illisible ({error})")
        return {}
    schema = schema_of("requirements-catalog", "req_build.py")
    if schema is None:
        warnings.append("requirements : catalogue non vérifié : " + absent("requirements-catalog", "req_build.py"))
    else:
        invalid = check(data, schema)
        if invalid:
            errors += [f"requirements : {path.name} : {e}" for e in invalid[:5]]
            return {}
    kept = {r["id"]: r for r in data.get("requirements", []) if r.get("status") != "retiree" and r.get("priority") in PRIORITY}
    if not kept:
        errors.append(f"requirements : aucune exigence retenue dans {path.name}")
    return kept


def draft(title: str, products: list[str], reqs: dict[str, dict], relative: str) -> dict:
    ids = [slug(p) for p in products]
    return {"title": title, "requirements": relative, "years": 5,
            "products": [{"id": pid, "name": name, "kind": "saas",
                          "costs": {}, "lockin": {k: {"score": 3, "why": "à évaluer"} for k in LOCKIN}} for pid, name in zip(ids, products)],
            "answers": [{"ref": rid, "_exigence": f"{r['title']} ({r['priority']}) : {r.get('metric') or r['text']}",
                         "fits": {pid: {"fit": "inconnu"} for pid in ids}} for rid, r in reqs.items()],
            "_valeurs": {"fit": list(FITS), "proof": list(PROOFS), "lockin": LOCKIN}}


def check_answers(spec: dict, reqs: dict[str, dict], errors: list[str], warnings: list[str]) -> None:
    ids = [p["id"] for p in spec["products"]]
    if len(set(ids)) < len(ids):
        errors.append("products : identifiant en double")
    seen = set()
    for answer in spec["answers"]:
        ref = answer["ref"]
        if ref in seen:
            errors.append(f"{ref} : évaluée deux fois")
        seen.add(ref)
        if ref not in reqs:
            errors.append(f"{ref} : absente des exigences retenues{near(ref, reqs)}")
        errors += [f"{ref} : produit {p} inconnu{near(p, ids)}" for p in answer["fits"] if p not in ids]
        errors += [f"{ref} : produit {p} non évalué (au moins « inconnu »)" for p in ids if p not in answer["fits"]]
        for pid, item in answer["fits"].items():
            where = f"{ref} / {pid}"
            if item["fit"] in ("standard", "parametrage") and not (item.get("proof") and item.get("source")):
                errors.append(f"{where} : couverture affirmée sans preuve (proof et source)")
            if item["fit"] == "specifique" and item.get("days") is None:
                errors.append(f"{where} : spécifique sans charge (days)")
            if item["fit"] in ("specifique", "absent") and not item.get("why"):
                errors.append(f"{where} : {FITS[item['fit']][0]} sans explication (why)")
    errors += [f"{r} : exigence retenue non évaluée" for r in reqs if r not in seen]
    for product in spec["products"]:
        missing = [k for k in LOCKIN if k not in product["lockin"]]
        errors += [f"{product['id']} : lockin.{k} non évalué ({LOCKIN[k]})" for k in missing]
        pending = [k for k, v in product["lockin"].items() if v["why"] == "à évaluer"]
        if pending:
            errors.append(f"{product['id']} : dépendance laissée au brouillon : {', '.join(pending)}")
        if not product["costs"]:
            warnings.append(f"{product['id']} : aucun coût donné : coût complet inconnu, 0 au critère du coût ; demander un devis")
    weights = spec.get("weights", WEIGHTS)
    if sum(weights.values()) <= 0:
        errors.append("weights : au moins un poids positif")


def cost_of(product: dict, days: float, spec: dict) -> dict:
    """Coût complet sur l'horizon : une fois, récurrent indexé, spécifique et sa maintenance."""
    costs, years = product["costs"], spec["years"]
    growth = 1 + costs.get("indexation", 0) / 100
    yearly = costs.get("license_year", 0) + costs.get("run_year", 0)
    recurring = sum(yearly * growth ** y for y in range(years))
    build = (costs.get("setup_days", 0) + days) * spec.get("rate", 0) + costs.get("setup", 0) + costs.get("license_once", 0)
    upkeep = days * spec.get("rate", 0) * spec.get("maintenance", MAINTENANCE) / 100 * (years - 1)
    return {"build": round(build, 2), "recurring": round(recurring, 2), "upkeep": round(upkeep, 2), "tco": round(build + recurring + upkeep, 2)}


def assess(spec: dict, reqs: dict[str, dict]) -> list[dict]:
    out = []
    total = sum(PRIORITY[r["priority"]] for r in reqs.values())
    for product in spec["products"]:
        answers = {a["ref"]: a["fits"][product["id"]] for a in spec["answers"]}
        earned = sum(PRIORITY[reqs[r]["priority"]] * FITS[a["fit"]][1] for r, a in answers.items())
        days = sum(a.get("days", 0) for a in answers.values() if a["fit"] == "specifique")
        blocking = [r for r, a in answers.items() if a["fit"] == "absent" and reqs[r]["priority"] == "indispensable"]
        out.append({"id": product["id"], "name": product["name"], "product": product, "answers": answers,
                    "fit": round(earned / total * 100, 1), "days": days, "blocking": blocking,
                    "unknown": [r for r, a in answers.items() if a["fit"] == "inconnu"],
                    "declared": [r for r, a in answers.items() if a.get("proof") == "declaratif"],
                    # Sans devis ni tarif, seul le spécifique est connu : ni coût à afficher, ni avantage au classement.
                    "priced": any(k != "indexation" for k in product["costs"]),
                    "lockin": round(sum(v["score"] for v in product["lockin"].values()) / len(LOCKIN), 1),
                    **cost_of(product, days, spec)})
    return out


def rank(rows: list[dict], weights: dict) -> list[tuple[str, float]]:
    """Produits non éliminés, notés sur 100 : coût relatif au moins cher, indépendance inverse du risque."""
    alive = [r for r in rows if not r["blocking"]]
    priced = [r["tco"] for r in alive if r["priced"] and r["tco"] > 0]
    cheapest, total = min(priced, default=0), sum(weights.values())
    scores = []
    for r in alive:
        parts = {"fit": r["fit"], "cost": cheapest / r["tco"] * 100 if r["priced"] and r["tco"] else 0, "independence": (5 - r["lockin"]) / 4 * 100}
        scores.append((r["id"], round(sum(parts[k] * weights.get(k, 0) for k in WEIGHTS) / total, 1)))
    return sorted(scores, key=lambda s: -s[1])


def sensitivity(rows: list[dict], weights: dict) -> list[str]:
    """Critères dont le doublement change le premier du classement."""
    first = rank(rows, weights)
    if len(first) < 2:
        return []
    return [LABELS[k] for k in WEIGHTS if weights.get(k)
            and rank(rows, {**weights, k: weights[k] * 2})[0][0] != first[0][0]]


def render(spec: dict, reqs: dict, rows: list[dict], scores: list, fragile: list[str]) -> str:
    cur, names, points = spec.get("currency", "€"), {r["id"]: r["name"] for r in rows}, dict(scores)
    weights = spec.get("weights", WEIGHTS)
    out = [f"# Choix de progiciel : {spec['title']}", "", "> [!summary] En bref"]
    if scores:
        out.append(f"> En tête : {names[scores[0][0]]}, {scores[0][1]:.0f} points sur 100.".replace(".0 ", " "))
    else:
        out.append("> Aucun produit ne couvre toutes les exigences indispensables.")
    out += [f"> {r['name']} est écarté : {', '.join(r['blocking'])}, indispensable et non couverte." for r in rows if r["blocking"]]
    if fragile:
        out.append(f"> Classement fragile : doubler le poids du critère {' ou '.join(fragile)} change le premier.")
    head = "| Critère | " + " | ".join(cell(r["name"]) for r in rows) + " |"
    line = "| --- |" + " --- |" * len(rows)

    def row(label: str, value) -> str:
        return f"| {label} | " + " | ".join(value(r) for r in rows) + " |"
    years = spec["years"]
    out += ["", "## Comparaison", "", head, line,
            row("Note sur 100", lambda r: f"{points[r['id']]:.0f}" if r["id"] in points else "écarté"),
            row("Adéquation pondérée", lambda r: pct(r["fit"])),
            row("Spécifique à développer", lambda r: f"{r['days']:g} j".replace(".", ",")),
            row("Exigences au statut inconnu", lambda r: str(len(r["unknown"]))),
            row("Couverture seulement déclarée", lambda r: str(len(r["declared"]))),
            row(f"Coût complet sur {years} ans", lambda r: fmt(r["tco"], cur) if r["priced"] else "inconnu"),
            row("dont mise en place", lambda r: fmt(r["build"], cur) if r["priced"] else f"{fmt(r['build'], cur)} (spécifique seul)" if r["build"] else "inconnu"),
            row("dont récurrent", lambda r: fmt(r["recurring"], cur) if r["priced"] else "inconnu"),
            row("dont maintenance du spécifique", lambda r: fmt(r["upkeep"], cur)),
            row("Risque de dépendance (1 à 5)", lambda r: f"{r['lockin']:g}".replace(".", ",")), "",
            "Poids : " + ", ".join(f"{LABELS[k]} {weights.get(k, 0):g}" for k in WEIGHTS) + ". Une exigence indispensable absente écarte le produit.",
            "", "## Adéquation par exigence", "", "| Exigence | Priorité | " + " | ".join(cell(r["name"]) for r in rows) + " |",
            "| --- | --- |" + " --- |" * len(rows)]
    for rid, req in reqs.items():
        cells = []
        for r in rows:
            a = r["answers"][rid]
            extra = f" ({a['days']:g} j)" if a["fit"] == "specifique" else ""
            note = a.get("why") or (f"{PROOFS[a['proof']]}, {a['source']}" if a.get("proof") else "")
            cells.append(cell(FITS[a["fit"]][0] + extra + (f" : {note}" if note else "")))
        out.append(f"| {rid} {cell(req['title'])} | {req['priority']} | " + " | ".join(cells) + " |")
    out += ["", "## Dépendance à l'éditeur", "", "| Question | " + " | ".join(cell(r["name"]) for r in rows) + " |", line]
    out += [f"| {text.capitalize()} | " + " | ".join(cell(f"{r['product']['lockin'][k]['score']} : {r['product']['lockin'][k]['why']}") for r in rows) + " |"
            for k, text in LOCKIN.items()]
    questions = [(r["name"], ref, "la fonction existe-t-elle, en standard ou par paramétrage ?") for r in rows for ref in r["unknown"]]
    questions += [(r["name"], ref, "à montrer en démonstration : couverture seulement déclarée") for r in rows for ref in r["declared"]
                  if reqs[ref]["priority"] == "indispensable"]
    if questions:
        out += ["", "## Questions aux éditeurs", "", "| Produit | Exigence | Question |", "| --- | --- | --- |"]
        out += [f"| {cell(name)} | {ref} {cell(reqs[ref]['title'])} | {text} |" for name, ref, text in questions]
    return "\n".join(out) + "\n"


def write_csv(path: Path, reqs: dict, rows: list[dict], errors: list[str]) -> None:
    lines = [["requirement", "title", "priority", "product", "fit", "days", "proof", "source", "why"]]
    for rid, req in reqs.items():
        for r in rows:
            a = r["answers"][rid]
            lines.append([rid, req["title"], req["priority"], r["id"], a["fit"], str(a.get("days", "")), a.get("proof", ""),
                          a.get("source", ""), a.get("why", "")])
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows(lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def run_draft(args, report: dict) -> None:
    errors = report["errors"]
    products = [p.strip() for p in (args.products or "").split(",") if p.strip()]
    if args.spec.exists():
        errors.append(f"{args.spec} existe déjà : le compléter, ou choisir un autre nom")
    if len({slug(p) for p in products}) < max(len(products), 2):
        errors.append("--products : au moins deux noms différents, séparés par des virgules")
    if not args.requirements:
        errors.append("--requirements exigences.json attendu")
    if errors:
        return
    reqs = read_requirements(args.requirements, errors, report["warnings"])
    if errors:
        return
    relative = Path(os.path.relpath(args.requirements, args.spec.parent)).as_posix()
    spec = draft(args.title or "Progiciels", products, reqs, relative)
    args.spec.parent.mkdir(parents=True, exist_ok=True)
    args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report.update({"requirements": len(reqs), "products": len(products), "outputs": [str(args.spec)]})


def run_build(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return
    reqs = read_requirements(from_data(args.spec.parent, spec["requirements"]), errors, warnings)
    if errors:
        return
    check_answers(spec, reqs, errors, warnings)
    if errors:
        return
    rows = assess(spec, reqs)
    if any(r["days"] or r["product"]["costs"].get("setup_days") for r in rows) and not spec.get("rate"):
        errors.append("rate : taux journalier attendu, des jours sont à chiffrer")
        return
    weights = spec.get("weights", WEIGHTS)
    scores = rank(rows, weights)
    fragile = sensitivity(rows, weights)
    for r in rows:
        if r["unknown"]:
            warnings.append(f"{r['id']} : {len(r['unknown'])} exigence(s) au statut inconnu, comptée(s) absente(s) dans la note")
    if not scores:
        warnings.append("aucun produit ne couvre toutes les exigences indispensables")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.csv"
    md.write_text(render(spec, reqs, rows, scores, fragile), encoding="utf-8", newline="\n")
    write_csv(table, reqs, rows, errors)
    report.update({"requirements": len(reqs), "products": len(rows), "fragile": fragile, "outputs": [str(md), str(table)],
                   "ranking": [{"id": pid, "score": score, "fit": r["fit"], "tco": r["tco"], "lockin": r["lockin"]}
                               for pid, score in scores for r in rows if r["id"] == pid],
                   "rejected": {r["id"]: r["blocking"] for r in rows if r["blocking"]}})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="comparaison des produits (progiciels.json)")
    parser.add_argument("--draft", action="store_true", help="écrit la grille à évaluer depuis le catalogue d'exigences")
    parser.add_argument("--requirements", type=Path, help="avec --draft : exigences.json")
    parser.add_argument("--products", help="avec --draft : noms des produits, séparés par des virgules")
    parser.add_argument("--title", help="avec --draft : titre de la comparaison")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("comparaison attendue (progiciels.json)")
    report = {"input": str(args.spec), "requirements": 0, "products": 0, "ranking": [], "rejected": {}, "fragile": [],
              "outputs": [], "errors": [], "warnings": []}
    (run_draft if args.draft else run_build)(args, report)
    extra = len(report["errors"]) - MAX_LISTED
    if extra > 0:
        report["errors"][MAX_LISTED:] = [f"... et {extra} autres"]
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
