# /// script
# requires-python = ">=3.10"
# ///
"""Contrôle la conformité d'une solution à DORA, NIS2, Data Act, CRA, accessibilité ou PCI DSS : couverture des obligations, preuves, écarts.

Le modèle juge chaque obligation dans `reglementaire.json` (statut, raison,
preuves) ; le script, et non le modèle :
- avec --draft, écrit la grille des obligations des référentiels demandés
  (references/referentiels.json), avec en indice les exigences dont le texte
  touche chaque obligation (exigences.json, --requirements) ; jamais par-dessus
  un fichier existant ;
- contrôle la grille : chaque obligation des référentiels demandés évaluée une
  fois, raison de tout statut autre que couvert, au moins une preuve d'une
  obligation couverte ou partielle (exigence connue, menace connue, fichier du
  dossier qui existe), action, propriétaire et échéance d'un écart ;
- calcule le taux de couverture par référentiel et par chapitre (couvert = 1,
  partiel = 0,5, sur les obligations applicables) ;
- écrit <nom>.md (synthèse, couverture, matrice, plan d'actions des écarts)
  et <nom>.csv (relu).

    uv run scripts/reg_check.py reglementaire.json [--out-dir DOSSIER] [--requirements exigences.json] [--threats T.json]
    uv run scripts/reg_check.py reglementaire.json --draft --frameworks dora,nis2 [--requirements exigences.json]
    uv run scripts/reg_check.py --schema
"""

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, validate  # noqa: E402
from text_tools import beside, from_data  # noqa: E402

REFERENCE = Path(__file__).resolve().parent.parent / "references" / "referentiels.json"
STATUS = {"couvert": "couvert", "partiel": "partiel", "non-couvert": "non couvert", "non-applicable": "non applicable",
          "a-evaluer": "à évaluer"}
MAX_LISTED = 15


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def load_json(path: Path, errors: list[str], what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{what} {path} illisible : {getattr(error, 'strerror', None) or error}")
        return None


def hints(control: dict, requirements: list[dict]) -> list[str]:
    pattern = re.compile(control["keywords"])
    return [r["id"] for r in requirements
            if pattern.search(plain(" ".join(str(r.get(k, "")) for k in ("title", "text", "metric", "category"))))]


def draft(path: Path, frameworks: list[str], ref: dict, requirements: list[dict], title: str) -> dict:
    grid = []
    for fw in frameworks:
        for c in ref["frameworks"][fw]["controls"]:
            entry = {"id": c["id"], "status": "a-evaluer", "_article": c["article"], "_obligation": c["obligation"]}
            found = hints(c, requirements)
            if found:
                entry["_indices"] = found
            grid.append(entry)
    spec = {"title": title, "frameworks": frameworks,
            "_draft": "Pour chaque obligation : status (couvert, partiel, non-couvert, non-applicable), why (sauf couvert), "
                      "evidence (exigences, menaces ou fichiers du dossier) pour couvert et partiel, action, owner et due pour "
                      "un écart ; _indices : exigences dont le texte touche l'obligation, à vérifier.",
            "controls": grid}
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return spec


def check(spec: dict, ref: dict, base: Path, known_req: set | None, known_threats: set | None,
          errors: list[str]) -> list[dict]:
    wanted = {c["id"]: {**c, "framework": fw} for fw in spec["frameworks"] for c in ref["frameworks"][fw]["controls"]}
    every = {c["id"] for fw in ref["frameworks"].values() for c in fw["controls"]}
    seen, rows = set(), []
    for item in spec["controls"]:
        cid, status = item["id"], item["status"]
        if cid not in wanted:
            errors.append(f"{cid} : " + ("référentiel non demandé (frameworks)" if cid in every else "obligation inconnue"))
            continue
        if cid in seen:
            errors.append(f"{cid} : évaluée deux fois")
            continue
        seen.add(cid)
        if status == "a-evaluer":
            continue
        if status != "couvert" and not item.get("why"):
            errors.append(f"{cid} : statut {STATUS[status]} sans raison (why)")
        evidence = item.get("evidence", [])
        if status in ("couvert", "partiel") and not evidence:
            errors.append(f"{cid} : {STATUS[status]} sans preuve (evidence)")
        for proof in evidence:
            if "requirement" in proof and known_req is not None and proof["requirement"] not in known_req:
                errors.append(f"{cid} : exigence {proof['requirement']} absente d'exigences.json")
            if "threat" in proof and known_threats is not None and proof["threat"] not in known_threats:
                errors.append(f"{cid} : menace {proof['threat']} absente du modèle de menaces")
            if "file" in proof and not from_data(base, proof["file"]).is_file():
                errors.append(f"{cid} : preuve {proof['file']} introuvable dans le dossier")
        if status in ("non-couvert", "partiel") and not (item.get("action") and item.get("owner") and item.get("due")):
            errors.append(f"{cid} : écart sans action, propriétaire ou échéance (action, owner, due)")
        rows.append({**wanted[cid], **item})
    todo = [cid for cid in wanted if cid not in seen] + \
           [i["id"] for i in spec["controls"] if i["id"] in wanted and i["status"] == "a-evaluer"]
    if todo:
        errors.append(f"{len(todo)} obligation(s) non évaluée(s) : {', '.join(todo[:12])}" + (" ..." if len(todo) > 12 else ""))
    return rows


def only_asked(rows: list[dict]) -> list[str]:
    """Obligations couvertes ou partielles que seules des exigences appuient : une demande, pas une mesure en place."""
    return [r["id"] for r in rows if r["status"] in ("couvert", "partiel") and all("requirement" in p and "file" not in p and "threat" not in p
                                                                                   for p in r["evidence"])]


def coverage(rows: list[dict]) -> tuple[float, int, float | None]:
    applicable = [r for r in rows if r["status"] != "non-applicable"]
    points = sum({"couvert": 1, "partiel": 0.5}.get(r["status"], 0) for r in applicable)
    return points, len(applicable), (round(points / len(applicable) * 100, 1) if applicable else None)


def pct(value) -> str:
    return "–" if value is None else f"{value:.1f} %".replace(".", ",")


def proof_text(proof: dict) -> str:
    return proof.get("requirement") or proof.get("threat") or proof.get("file") or ""


def shared_reasons(rows: list[dict]) -> dict[str, str]:
    """Raisons identiques pour trois obligations ou plus : écrites une fois sous le tableau, avec un repère."""
    seen = Counter(r["why"] for r in rows if len(r.get("why", "")) > 60)
    return {text: f"raison {number}" for number, text in enumerate((t for t, n in seen.items() if n >= 3), 1)}


def same_action(rows: list[dict]) -> int:
    """Nombre d'écarts qui partagent la même action, si elle sert à plus de quatre : une action type ne dit pas quoi faire."""
    top = Counter(r["action"].strip() for r in rows if r.get("action")).most_common(1)
    return top[0][1] if top and top[0][1] > 4 else 0


def render(spec: dict, ref: dict, rows: list[dict]) -> str:
    out = [f"# Conformité réglementaire : {spec['title']}", ""]
    gaps = [r for r in rows if r["status"] in ("non-couvert", "partiel")]
    out += ["> [!warning] Écarts à traiter" if gaps else "> [!success] Obligations couvertes",
            f"> {len(gaps)} {'écarts' if len(gaps) > 1 else 'écart'} pour {len(rows)} {'obligations évaluées' if len(rows) > 1 else 'obligation évaluée'}." if gaps
            else f"> {len(rows)} {'obligations évaluées' if len(rows) > 1 else 'obligation évaluée'}, aucune non couverte.", "",
            "| Référentiel | Couverture | Applicables | Non applicables |", "| --- | --- | --- | --- |"]
    for fw in spec["frameworks"]:
        sub = [r for r in rows if r["framework"] == fw]
        _, total, score = coverage(sub)
        out.append(f"| {ref['frameworks'][fw]['name']} | {pct(score)} | {total} | {len(sub) - total} |")
    for fw in spec["frameworks"]:
        out += ["", f"## {ref['frameworks'][fw]['name']}", "", f"Champ : {ref['frameworks'][fw]['scope']}.", "",
                "| Obligation | Statut | Preuves | Raison |", "| --- | --- | --- | --- |"]
        mine = [r for r in rows if r["framework"] == fw]
        shared = shared_reasons(mine)
        for r in mine:
            proofs = ", ".join(proof_text(p) for p in r.get("evidence", []))
            out.append(f"| {r['id']} ({r['article']}) {r['obligation']} | {STATUS[r['status']]} | {proofs} | {shared.get(r.get('why'), r.get('why', ''))} |")
        out += [line for text, mark in shared.items() for line in ("", f"{mark.capitalize()} : {text}")]
    asked = only_asked(rows)
    if asked:
        out += ["", "> [!warning] Statuts à revoir",
                f"> {', '.join(asked)} : appuyés par des exigences seules. Elles disent ce qui est demandé, pas ce qui est en place."]
    if gaps:
        out += ["", "## Plan d'actions", "", "| Obligation | Statut | Action | Propriétaire | Échéance |",
                "| --- | --- | --- | --- | --- |"]
        out += [f"| {r['id']} ({r['article']}) | {STATUS[r['status']]} | {r['action']} | {r['owner']} | {r['due']} |"
                for r in sorted(gaps, key=lambda r: (r["status"] != "non-couvert", r["due"]))]
    out += ["", "> [!note] Portée", f"> {ref['_source']}"]
    return "\n".join(out) + "\n"


def write_csv(path: Path, rows: list[dict], errors: list[str]) -> None:
    header = ["id", "referentiel", "article", "statut", "preuves", "raison", "action", "proprietaire", "echeance"]
    lines = [[r["id"], r["framework"], r["article"], r["status"], " ".join(proof_text(p) for p in r.get("evidence", [])),
              r.get("why", ""), r.get("action", ""), r.get("owner", ""), r.get("due", "")] for r in rows]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows([header] + lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != [header] + lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="grille de conformité (reglementaire.json)")
    parser.add_argument("--draft", action="store_true", help="écrit la grille des obligations à évaluer")
    parser.add_argument("--frameworks", default="dora,nis2", help="avec --draft : référentiels, séparés par des virgules")
    parser.add_argument("--title", help="avec --draft : titre de la solution")
    parser.add_argument("--requirements", type=Path, help="exigences.json : indices du brouillon, preuves vérifiées")
    parser.add_argument("--threats", type=Path, help="modèle de menaces JSON (threat-model) : preuves vérifiées")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la grille, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("grille attendue (reglementaire.json)")
    report = {"input": str(args.spec), "controls": 0, "applicable": 0, "gaps": 0, "coverage": {}, "outputs": [],
              "errors": [], "warnings": []}
    errors = report["errors"]

    def done() -> int:
        if len(errors) > MAX_LISTED:
            errors[MAX_LISTED:] = [f"... et {len(errors) - MAX_LISTED} autres"]
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0

    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    requirements = None
    if args.requirements:
        data = load_json(args.requirements, errors, "exigences")
        requirements = (data or {}).get("requirements") if isinstance(data, dict) else None
        if isinstance(data, dict) and data.get("title"):
            report["requirements_title"] = str(data["title"])
        if data is not None and not isinstance(requirements, list):
            errors.append(f"{args.requirements} : exigences.json de requirements-catalog attendu (requirements)")
    threats = None
    if args.threats:
        data = load_json(args.threats, errors, "menaces")
        if isinstance(data, dict):
            threats = {t["id"] for t in data.get("threats", []) if isinstance(t, dict) and "id" in t}
    if errors:
        return done()
    if args.draft:
        frameworks = [f.strip() for f in args.frameworks.split(",") if f.strip()]
        unknown = [f for f in frameworks if f not in ref["frameworks"]]
        if unknown:
            errors.append(f"--frameworks : {', '.join(unknown)} inconnu(s) (connus : {', '.join(ref['frameworks'])})")
        if args.spec.exists():
            errors.append(f"{args.spec} existe : --draft ne réécrit pas une grille")
        if errors:
            return done()
        args.spec.parent.mkdir(parents=True, exist_ok=True)
        spec = draft(args.spec, frameworks, ref, requirements or [], args.title or "Solution")
        report.update(controls=len(spec["controls"]), outputs=[str(args.spec)])
        return done()
    spec = load_json(args.spec, errors, "grille")
    if spec is None:
        return done()
    errors += validate(spec, __file__)
    if errors:
        return done()
    known_req = {r["id"] for r in requirements} if requirements is not None else None
    rows = check(spec, ref, args.spec.parent, known_req, threats, errors)
    if errors:
        return done()
    asked = only_asked(rows)
    if asked:
        report["warnings"].append(f"{', '.join(asked)} : couvert ou partiel sur la seule foi d'exigences, qui disent ce qui est demandé et non ce qui "
                                  "est en place ; citer une preuve (dossier d'architecture, politique, contrat, mesure de menace) ou passer en non-couvert")
    if count := same_action(rows):
        report["warnings"].append(f"{count} écarts ont la même action : une action type ne dit pas quoi faire ; écrire la mesure ou la preuve attendue "
                                  "pour chacun, ou une seule action qui les règle ensemble en le disant")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.csv"
    md.write_text(render(spec, ref, rows), encoding="utf-8", newline="\n")
    write_csv(table, rows, errors)
    for fw in spec["frameworks"]:
        report["coverage"][fw] = coverage([r for r in rows if r["framework"] == fw])[2]
    report.update(controls=len(rows), applicable=sum(r["status"] != "non-applicable" for r in rows),
                  gaps=sum(r["status"] in ("non-couvert", "partiel") for r in rows), outputs=[str(md), str(table)])
    return done()


if __name__ == "__main__":
    sys.exit(main())
