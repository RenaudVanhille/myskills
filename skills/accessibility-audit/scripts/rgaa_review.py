# /// script
# requires-python = ">=3.10"
# ///
"""Grille d'audit RGAA 4.1.2 (106 critères) : taux de conformité, déclaration d'accessibilité et plan d'actions.

--draft écrit la grille à compléter (jamais par-dessus un fichier existant), préremplie par les constats
de rgaa_audit.py (--auto) : non-conforme là où un contrôle automatique a trouvé un écart, à évaluer
ailleurs. Le modèle juge ensuite chaque critère sur l'échantillon de pages (conforme, non-conforme,
non-applicable, derogation) ; le script contrôle la grille (106 critères, une seule fois chacun, raison
d'une non-conformité ou d'une dérogation, action d'une non-conformité, conforme contredit par un contrôle
automatique sans explication), calcule le taux global (conformes / applicables), l'état de conformité
(totalement à 100 %, partiellement dès 50 %, non conforme en dessous) et écrit audit-rgaa.md,
audit-rgaa.csv et declaration-accessibilite.md.

    uv run scripts/rgaa_review.py --draft --site NOM [--auto auto.json] [--today AAAA-MM-JJ] --out audit.json
    uv run scripts/rgaa_review.py audit.json [--auto auto.json] [--out-dir DOSSIER] | --schema
"""

import argparse
import csv
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, validate  # noqa: E402

RGAA = json.loads((Path(__file__).resolve().parent.parent / "references" / "rgaa-4.1.2.json").read_text(encoding="utf-8"))
CRITERIA = {c["id"]: c for c in RGAA["criteria"]}
AUTOMATED = {"1.1", "2.1", "3.2", "4.3", "5.6", "6.2", "8.1", "8.2", "8.3", "8.4", "8.5", "9.1", "9.2", "10.4", "10.11",
             "11.1", "11.9", "13.1"}  # critères dont rgaa_audit.py contrôle une partie
LABELS = {"conforme": "conforme", "non-conforme": "non conforme", "non-applicable": "non applicable",
          "derogation": "dérogation", "a-evaluer": "à évaluer"}
MAX_LISTED = 20


def key(cid: str) -> tuple:
    return tuple(int(x) for x in cid.split("."))


def read_auto(path: Path | None, errors: list) -> dict:
    """Constats de rgaa_audit.py : {critère: [(page, message)]} et les pages auditées."""
    if not path:
        return {"by": {}, "pages": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        by: dict[str, list] = {}
        for page in data["pages"]:
            for finding in page["findings"]:
                by.setdefault(finding["criterion"], []).append((page["page"], finding["message"]))
        return {"by": by, "pages": [(p["page"], p.get("title") or p["page"]) for p in data["pages"]]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        errors.append(f"{path} : constats de rgaa_audit.py attendus ({error})")
        return {"by": {}, "pages": []}


def summary(found: list) -> str:
    parts = [f"{page} : {message}" for page, message in found[:3]]
    more = f" ; et {len(found) - 3} autres" if len(found) > 3 else ""
    return "contrôle automatique : " + " ; ".join(parts) + more


def draft(args, report: dict) -> int:
    if args.out is None:
        report["errors"].append("--draft demande --out (grille à écrire)")
        return 1
    if args.out.exists():
        report["errors"].append(f"{args.out} existe déjà : grille gardée, rien n'est écrit")
        return 1
    if not args.site:
        report["errors"].append("--draft demande --site (nom du site ou du service audité)")
        return 1
    auto = read_auto(args.auto, report["errors"])
    if report["errors"]:
        return 1
    criteria = []
    for cid, crit in CRITERIA.items():
        row = {"id": cid, "title": crit["title"], "status": "a-evaluer"}
        if cid in auto["by"]:
            found = auto["by"][cid]
            row.update(status="non-conforme", why=summary(found), action="",
                       pages=sorted({page for page, _ in found}))
        elif args.auto and cid in AUTOMATED:
            row["_controle"] = "aucun écart détecté automatiquement : à confirmer à la main"
        criteria.append(row)
    grid = {"site": args.site, "entity": "", "contact": "", "date": args.today or datetime.date.today().isoformat(),
            "technologies": ["HTML5", "CSS"], "environment": [],
            "tools": ["rgaa_audit.py (Playwright, Chromium)"] if args.auto else [],
            "pages": [{"title": title, "url": page} for page, title in auto["pages"]], "criteria": criteria}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(grid, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    report.update(criteria=len(criteria), non_compliant=sum(1 for c in criteria if c["status"] == "non-conforme"),
                  to_evaluate=sum(1 for c in criteria if c["status"] == "a-evaluer"), outputs=[str(args.out)])
    report["warnings"].append("grille à compléter : juger chaque critère « a-evaluer », écrire l'action des non-conformités")
    return 0


def check(spec: dict, auto: dict, errors: list, warnings: list) -> list[dict]:
    seen, rows = set(), []
    urls = {p["url"] for p in spec["pages"]}
    for i, row in enumerate(spec["criteria"]):
        cid, status, where = row["id"], row["status"], f"criteria/{i} ({row['id']})"
        if cid not in CRITERIA:
            errors.append(f"{where} : critère inconnu du RGAA 4.1.2")
            continue
        if cid in seen:
            errors.append(f"{where} : critère déjà évalué plus haut")
            continue
        seen.add(cid)
        why = row.get("why", "").strip()
        if status in ("non-conforme", "derogation") and not why:
            errors.append(f"{where} : {LABELS[status]} sans raison (why)")
        if status == "non-conforme" and not row.get("action", "").strip():
            errors.append(f"{where} : non conforme sans action corrective (action)")
        if status == "conforme" and cid in auto["by"] and not why:
            errors.append(f"{where} : conforme alors que le contrôle automatique a trouvé {len(auto['by'][cid])} écart(s) ; "
                          "corriger le statut ou expliquer la fausse alerte (why)")
        if status == "a-evaluer" and cid in auto["by"]:
            warnings.append(f"{where} : {len(auto['by'][cid])} écart(s) détecté(s) automatiquement, critère encore à évaluer")
        for page in row.get("pages", []):
            if page not in urls:
                errors.append(f"{where} : page « {page} » absente de pages (connues : {', '.join(sorted(urls))})")
        rows.append({**row, **{k: CRITERIA[cid][k] for k in ("theme", "title", "level")}})
    missing = sorted(set(CRITERIA) - seen, key=key)
    if missing:
        listed = ", ".join(missing[:10]) + (f" et {len(missing) - 10} autres" if len(missing) > 10 else "")
        errors.append(f"{len(missing)} critère(s) absent(s) de la grille : {listed} (repartir de --draft)")
    for field in ("entity", "contact"):
        if not spec[field].strip():
            errors.append(f"{field} vide : la déclaration d'accessibilité nomme l'entité et un contact")
    return sorted(rows, key=lambda r: key(r["id"]))


def rate_of(rows: list[dict]) -> float | None:
    ok = sum(1 for r in rows if r["status"] == "conforme")
    applicable = ok + sum(1 for r in rows if r["status"] == "non-conforme")
    return round(100 * ok / applicable, 1) if applicable else None


def state_of(rate: float | None) -> str:
    if rate is None:
        return "non conforme"
    return "totalement conforme" if rate == 100 else "partiellement conforme" if rate >= 50 else "non conforme"


def pct(rate: float | None) -> str:
    return "-" if rate is None else f"{rate:g} %".replace(".", ",")


def cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def write_audit(spec: dict, rows: list[dict], result: dict, auto: dict, out: Path) -> None:
    lines = [f"# Audit d'accessibilité RGAA 4.1.2 : {spec['site']}", "",
             f"Audit du {spec['date']} sur {len(spec['pages'])} page(s). Taux de conformité : "
             f"**{pct(result['rate'])}** ({result['state']})."]
    if result["to_evaluate"]:
        lines += ["", f"> [!warning] Audit incomplet\n> {result['to_evaluate']} critère(s) encore à évaluer : "
                      "taux et état provisoires."]
    lines += ["", "## Par thématique", "", "| Thématique | Conformes | Non conformes | Non applicables | À évaluer | Taux |",
              "| --- | --- | --- | --- | --- | --- |"]
    for theme in dict.fromkeys(r["theme"] for r in rows):
        sub = [r for r in rows if r["theme"] == theme]
        count = lambda s: sum(1 for r in sub if r["status"] == s)  # noqa: E731
        rate = rate_of(sub)
        lines.append(f"| {theme} | {count('conforme')} | {count('non-conforme')} | {count('non-applicable')} | "
                     f"{count('a-evaluer')} | {pct(rate)} |")
    bad = [r for r in rows if r["status"] == "non-conforme"]
    if bad:
        lines += ["", "## Plan d'actions", "", "| Critère | Niveau | Pages | Constat | Action | Responsable | Échéance |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for r in bad:
            lines.append(f"| {r['id']} {cell(r['title'])} | {r['level']} | {cell(', '.join(r.get('pages', [])) or 'toutes')} | "
                         f"{cell(r['why'])} | {cell(r['action'])} | {cell(r.get('owner', '-'))} | {r.get('due', '-')} |")
    derog = [r for r in rows if r["status"] == "derogation"]
    if derog:
        lines += ["", "## Dérogations", ""] + [f"- {r['id']} {r['title']} : {r['why']}" for r in derog]
    todo = [r["id"] for r in rows if r["status"] == "a-evaluer"]
    if todo:
        lines += ["", "## Critères à évaluer", "", ", ".join(todo)]
    if auto["by"]:
        lines += ["", "## Contrôles automatiques", "", "Écarts trouvés par rgaa_audit.py, par critère : " +
                  ", ".join(f"{c} ({len(v)})" for c, v in sorted(auto["by"].items(), key=lambda kv: key(kv[0]))) + "."]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_declaration(spec: dict, rows: list[dict], result: dict, out: Path) -> None:
    site, entity = spec["site"], spec["entity"]
    because = "" if result["state"] == "totalement conforme" else ", en raison des non-conformités énumérées ci-dessous"
    lines = ["# Déclaration d'accessibilité", "",
             f"{entity} s'engage à rendre ses sites internet, intranet, extranet et ses progiciels accessibles "
             "conformément à l'article 47 de la loi n° 2005-102 du 11 février 2005.", "",
             f"Cette déclaration d'accessibilité s'applique à {site}.", "", "## État de conformité", "",
             f"{site} est **{result['state']}** avec le référentiel général d'amélioration de l'accessibilité (RGAA), "
             f"version 4.1.2{because}.", "", "## Résultats des tests", "",
             f"L'audit de conformité révèle que {pct(result['rate'] or 0)} des critères "
             "du RGAA version 4.1.2 sont respectés."]
    if result["to_evaluate"]:
        lines += ["", f"> [!warning] Déclaration provisoire\n> {result['to_evaluate']} critère(s) restent à évaluer."]
    bad = [r for r in rows if r["status"] == "non-conforme"]
    derog = [r for r in rows if r["status"] == "derogation"]
    if bad or derog:
        lines += ["", "## Contenus non accessibles"]
    if bad:
        lines += ["", "### Non-conformités", ""] + [f"- {r['id']} {r['title']} : {r['why']}" for r in bad]
    if derog:
        lines += ["", "### Dérogations pour charge disproportionnée", ""] + [f"- {r['id']} {r['title']} : {r['why']}" for r in derog]
    lines += ["", "## Établissement de cette déclaration d'accessibilité", "",
              f"Cette déclaration a été établie le {spec['date']}."]
    for title, field in (("Technologies utilisées pour la réalisation du site", "technologies"),
                         ("Environnement de test", "environment"), ("Outils pour évaluer l'accessibilité", "tools")):
        if spec.get(field):
            lines += ["", f"### {title}", ""] + [f"- {v}" for v in spec[field]]
    lines += ["", "### Pages du site ayant fait l'objet de la vérification de conformité", ""] + \
             [f"- {p['title']} : {p['url']}" for p in spec["pages"]]
    lines += ["", "## Retour d'information et contact", "",
              "Si vous n'arrivez pas à accéder à un contenu ou à un service, vous pouvez contacter le responsable "
              f"du site pour être orienté vers une alternative accessible ou obtenir le contenu sous une autre forme : "
              f"{spec['contact']}.", "", "## Voies de recours", "",
              "Si vous constatez un défaut d'accessibilité vous empêchant d'accéder à un contenu ou une fonctionnalité "
              "du site, que vous nous le signalez et que vous ne parvenez pas à obtenir une réponse de notre part, "
              "vous êtes en droit de faire parvenir vos doléances ou une demande de saisine au Défenseur des droits "
              "(formulaire en ligne, délégué de votre région, ou courrier gratuit : Défenseur des droits, "
              "Libre réponse 71120, 75342 Paris CEDEX 07)."]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_csv(rows: list[dict], out: Path) -> int:
    fields = ["id", "theme", "title", "level", "status", "pages", "why", "action", "owner", "due"]
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(fields)
        for r in rows:
            writer.writerow([", ".join(r.get(f, [])) if f == "pages" else r.get(f, "") for f in fields])
    with out.open(encoding="utf-8", newline="") as handle:
        return sum(1 for _ in csv.reader(handle, delimiter=";")) - 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="grille d'audit (audit.json)")
    parser.add_argument("--draft", action="store_true", help="écrit la grille des 106 critères à compléter (--out)")
    parser.add_argument("--site", help="--draft : nom du site ou du service audité")
    parser.add_argument("--auto", type=Path, help="constats de rgaa_audit.py (auto.json)")
    parser.add_argument("--today", help="--draft : date de l'audit (AAAA-MM-JJ, défaut : aujourd'hui)")
    parser.add_argument("--out", type=Path, help="--draft : grille à écrire")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui de la grille)")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la grille, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    report = {"input": str(args.spec) if args.spec else None, "criteria": 0, "compliant": 0, "non_compliant": 0,
              "not_applicable": 0, "derogations": 0, "to_evaluate": 0, "rate": None, "state": None,
              "outputs": [], "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]

    def done(code: int | None = None) -> int:
        for items in (errors, warnings):
            items[MAX_LISTED:] = [f"... et {len(items) - MAX_LISTED} autres"] if len(items) > MAX_LISTED else []
        print(json.dumps(report, ensure_ascii=False))
        return code if code is not None else (1 if errors else 0)

    if args.draft:
        return done(draft(args, report))
    if not args.spec:
        parser.error("grille attendue (audit.json), ou --draft")
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{args.spec} illisible : {error}")
        return done()
    errors += validate(spec, __file__)
    auto = read_auto(args.auto, errors)
    if errors:
        return done()
    rows = check(spec, auto, errors, warnings)
    if errors:
        return done()
    count = lambda s: sum(1 for r in rows if r["status"] == s)  # noqa: E731
    rate = rate_of(rows)
    result = {"rate": rate, "state": state_of(rate), "to_evaluate": count("a-evaluer")}
    report.update(criteria=len(rows), compliant=count("conforme"), non_compliant=count("non-conforme"),
                  not_applicable=count("non-applicable"), derogations=count("derogation"),
                  to_evaluate=result["to_evaluate"], rate=rate, state=result["state"])
    if result["to_evaluate"]:
        warnings.append(f"{result['to_evaluate']} critère(s) à évaluer : taux et déclaration provisoires")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    audit_md, audit_csv, declaration = out_dir / "audit-rgaa.md", out_dir / "audit-rgaa.csv", out_dir / "declaration-accessibilite.md"
    write_audit(spec, rows, result, auto, audit_md)
    write_declaration(spec, rows, result, declaration)
    if write_csv(rows, audit_csv) != len(rows):
        errors.append(f"{audit_csv} : relecture incomplète")
    report["outputs"] = [str(audit_md), str(audit_csv), str(declaration)]
    return done()


if __name__ == "__main__":
    sys.exit(main())
