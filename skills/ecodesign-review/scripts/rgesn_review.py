# /// script
# requires-python = ">=3.10"
# ///
"""Évalue un service numérique contre le RGESN 2024 : taux de conformité, plan d'actions, déclaration.

Le modèle juge chaque critère dans `evaluation.json` (statut et justification) ;
le script, et non le modèle :
- avec --draft, écrit la grille des 78 critères (question, condition
  d'application, priorité), statut `a-evaluer`, jamais par-dessus un fichier
  existant ; --no-ml marque d'office non applicables les critères d'entraînement et
  d'inférence de la thématique Apprentissage ;
- contrôle la grille : chaque critère du référentiel évalué une fois, statut
  connu, justification d'un critère non conforme ou non applicable, action et
  échéance d'un non-conforme prioritaire, références connues (--requirements) ;
- calcule le taux de conformité (conformes sur applicables évalués), global,
  par thématique et par priorité ;
- écrit <nom>.md : déclaration d'écoconception (périmètre, taux, thématiques,
  plan d'actions trié par priorité puis difficulté, critères non applicables)
  et <nom>.csv (relu).

    uv run scripts/rgesn_review.py evaluation.json [--out-dir DOSSIER] [--requirements exigences.json]
    uv run scripts/rgesn_review.py evaluation.json --draft [--service NOM] [--no-ml]
    uv run scripts/rgesn_review.py --schema
"""

import argparse
import csv
import difflib
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, validate  # noqa: E402
from text_tools import beside  # noqa: E402

REFERENCE = Path(__file__).resolve().parent.parent / "references" / "rgesn-2024.json"
STATUS = {"conforme": "conforme", "non-conforme": "non conforme", "en-cours": "en cours",
          "non-applicable": "non applicable", "a-evaluer": "à évaluer"}
PRIORITIES = ("Prioritaire", "Recommandé", "Modéré")
DIFFICULTIES = ("Faible", "Moyen", "Fort")
MAX_LISTED = 15


def load_reference() -> dict:
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def draft(path: Path, service: str, no_ml: bool, ref: dict) -> dict:
    grid = []
    for c in ref["criteres"]:
        entry = {"id": c["id"], "status": "a-evaluer", "_critere": c["critere"], "_application": c["application"],
                 "_priorite": c["priorite"]}
        if no_ml and c["thematique"] == "Apprentissage" and not c["application"].startswith("Applicable à tous"):
            entry.update(status="non-applicable", why="le service n'utilise pas d'algorithme d'apprentissage")
        grid.append(entry)
    spec = {"service": service, "date": date.today().isoformat(), "scope": "",
            "_draft": "Pour chaque critère : status (conforme, non-conforme, en-cours, non-applicable), why (obligatoire "
                      "sauf conforme), pour un non-conforme action et due (AAAA-MM-JJ) ; champs en _ ignorés. Détail "
                      "d'un critère (objectif, contrôle) : references/rgesn-2024.json.",
            "criteria": grid}
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return spec


def check(spec: dict, ref: dict, known: set[str] | None, errors: list[str], warnings: list[str]) -> list[dict]:
    by_id = {c["id"]: c for c in ref["criteres"]}
    seen, rows = set(), []
    for item in spec["criteria"]:
        cid = item["id"]
        if cid not in by_id:
            near = difflib.get_close_matches(cid, by_id, n=1)
            errors.append(f"critère {cid} absent du RGESN 2024" + (f" ; vouliez-vous {near[0]} ?" if near else ""))
            continue
        if cid in seen:
            errors.append(f"critère {cid} évalué deux fois")
            continue
        seen.add(cid)
        c, status = by_id[cid], item["status"]
        if status in ("non-conforme", "non-applicable", "en-cours") and not item.get("why"):
            errors.append(f"{cid} : statut {STATUS[status]} sans justification (why)")
        if status == "non-conforme" and c["priorite"] == "Prioritaire" and not (item.get("action") and item.get("due")):
            errors.append(f"{cid} : critère prioritaire non conforme sans action ni échéance (action, due)")
        if status == "non-applicable" and c["application"].startswith("Applicable à tous"):
            errors.append(f"{cid} : non applicable alors que le critère s'applique à tous les services")
        if known is not None:
            errors += [f"{cid} : référence {r} absente d'exigences.json" for r in item.get("refs", []) if r not in known]
        rows.append({**c, **item})
    missing = [c["id"] for c in ref["criteres"] if c["id"] not in seen]
    if missing:
        errors.append(f"{len(missing)} critère(s) non évalué(s) : {', '.join(missing[:12])}"
                      + (" ..." if len(missing) > 12 else ""))
    todo = [r["id"] for r in rows if r["status"] == "a-evaluer"]
    if todo:
        errors.append(f"{len(todo)} critère(s) encore à évaluer : {', '.join(todo[:12])}" + (" ..." if len(todo) > 12 else ""))
    return rows


def rate(rows: list[dict]) -> tuple[int, int, float | None]:
    applicable = [r for r in rows if r["status"] in ("conforme", "non-conforme", "en-cours")]
    ok = sum(r["status"] == "conforme" for r in applicable)
    return ok, len(applicable), (round(ok / len(applicable) * 100, 1) if applicable else None)


def pct(value: float | None) -> str:
    return "–" if value is None else f"{value:.1f} %".replace(".", ",")


def render(spec: dict, ref: dict, rows: list[dict]) -> str:
    ok, total, score = rate(rows)
    out = [f"# Déclaration d'écoconception : {spec['service']}", "",
           f"Évaluation du {spec.get('date') or date.today().isoformat()} selon le Référentiel général "
           "d'écoconception de services numériques (RGESN, version 2024, Arcep et Arcom).", ""]
    if spec.get("scope"):
        out += [f"**Périmètre** : {spec['scope']}", ""]
    out += ["> [!summary] Taux de conformité",
            f"> {pct(score)} : {ok} critère(s) conforme(s) sur {total} applicable(s) ; "
            f"{sum(r['status'] == 'non-applicable' for r in rows)} non applicable(s).", "",
            "## Par thématique", "", "| Thématique | Conformes | Applicables | Taux |", "| --- | --- | --- | --- |"]
    for theme in ref["thematiques"]:
        sub = [r for r in rows if r["thematique"] == theme["nom"]]
        t_ok, t_total, t_score = rate(sub)
        out.append(f"| {theme['nom']} | {t_ok} | {t_total} | {pct(t_score)} |")
    out += ["", "| Priorité | Conformes | Applicables | Taux |", "| --- | --- | --- | --- |"]
    for prio in PRIORITIES:
        p_ok, p_total, p_score = rate([r for r in rows if r["priorite"] == prio])
        out.append(f"| {prio} | {p_ok} | {p_total} | {pct(p_score)} |")
    plan = sorted((r for r in rows if r["status"] in ("non-conforme", "en-cours")),
                  key=lambda r: (PRIORITIES.index(r["priorite"]), DIFFICULTIES.index(r["difficulte"]), r["id"]))
    out += ["", "## Plan d'actions", ""]
    if plan:
        out += ["| Critère | Priorité | Difficulté | Statut | Constat | Action | Échéance |",
                "| --- | --- | --- | --- | --- | --- | --- |"]
        out += [f"| {r['id']} {r['critere']} | {r['priorite']} | {r['difficulte']} | {STATUS[r['status']]} | "
                f"{r.get('why', '')} | {r.get('action', '')} | {r.get('due', '')} |".replace("\n", " ") for r in plan]
    else:
        out.append("Aucune action : tous les critères applicables sont conformes.")
    na = [r for r in rows if r["status"] == "non-applicable"]
    if na:
        out += ["", "## Critères non applicables", "", "| Critère | Raison |", "| --- | --- |"]
        out += [f"| {r['id']} {r['critere']} | {r['why']} |" for r in na]
    return "\n".join(out) + "\n"


def write_csv(path: Path, rows: list[dict], errors: list[str]) -> None:
    header = ["id", "thematique", "priorite", "difficulte", "statut", "justification", "action", "echeance"]
    lines = [[r["id"], r["thematique"], r["priorite"], r["difficulte"], r["status"], r.get("why", ""),
              r.get("action", ""), r.get("due", "")] for r in rows]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows([header] + lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != [header] + lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="grille d'évaluation (evaluation.json)")
    parser.add_argument("--draft", action="store_true", help="écrit la grille des 78 critères à évaluer")
    parser.add_argument("--service", help="nom du service évalué (avec --draft)")
    parser.add_argument("--no-ml", action="store_true",
                        help="avec --draft : thématique Apprentissage non applicable (aucun algorithme d'apprentissage)")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--requirements", type=Path, help="exigences.json : références des critères vérifiées")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la grille, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("grille d'évaluation attendue (evaluation.json)")
    report = {"input": str(args.spec), "criteria": 0, "applicable": 0, "compliant": 0, "score": None,
              "actions": 0, "outputs": [], "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]

    def done() -> int:
        if len(errors) > MAX_LISTED:
            errors[MAX_LISTED:] = [f"... et {len(errors) - MAX_LISTED} autres"]
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0

    ref = load_reference()
    if args.draft:
        if args.spec.exists():
            errors.append(f"{args.spec} existe : --draft ne réécrit pas une grille")
            return done()
        args.spec.parent.mkdir(parents=True, exist_ok=True)
        spec = draft(args.spec, args.service or "Service numérique", args.no_ml, ref)
        report.update(criteria=len(spec["criteria"]), outputs=[str(args.spec)])
        return done()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{args.spec} illisible : {error}")
        return done()
    errors += validate(spec, __file__)
    if errors:
        return done()
    known = None
    if args.requirements:
        try:
            known = {r["id"] for r in json.loads(args.requirements.read_text(encoding="utf-8"))["requirements"]}
        except (OSError, ValueError, KeyError, TypeError) as error:
            errors.append(f"{args.requirements} : exigences.json de requirements-catalog attendu ({error})")
            return done()
    rows = check(spec, ref, known, errors, warnings)
    if errors:
        return done()
    ok, total, score = rate(rows)
    late = [r["id"] for r in rows if r.get("due") and r["due"] < date.today().isoformat() and r["status"] != "conforme"]
    if late:
        warnings.append(f"échéance dépassée : {', '.join(late)}")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.csv"
    md.write_text(render(spec, ref, rows), encoding="utf-8", newline="\n")
    write_csv(table, rows, errors)
    report.update(criteria=len(rows), applicable=total, compliant=ok, score=score,
                  actions=sum(r["status"] in ("non-conforme", "en-cours") for r in rows), outputs=[str(md), str(table)])
    return done()


if __name__ == "__main__":
    sys.exit(main())
