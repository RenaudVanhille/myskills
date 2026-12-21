# /// script
# requires-python = ">=3.10"
# ///
"""Repère les composants en fin de support ou vulnérables et classe les mises à niveau. Aucun accès réseau.

Le modèle complète et décide dans `composants.json` ; le script, et non le modèle :
- écrit le brouillon (--draft --from) depuis les manifestes d'un dépôt ou un
  SBOM CycloneDX, et rattache chaque composant à son produit ;
- lit la fin de support et les vulnérabilités connues dans les bases
  téléchargées avant par lifecycle_data.py, jamais en ligne ;
- classe : P1 (à traiter tout de suite), P2 (avant l'horizon), P3 (à suivre),
  et dit ce qu'il n'a pas pu vérifier au lieu de le croire sain ;
- écrit <nom>.md (synthèse et plan), <nom>.csv (relu) et <nom>.cdx.json (SBOM
  CycloneDX 1.6).

    uv run scripts/lifecycle_build.py composants.json --draft --from CHEMIN [CHEMIN ...] [--title T] [--data DOSSIER]
    uv run scripts/lifecycle_build.py composants.json [--today AAAA-MM-JJ] [--data DOSSIER] [--out-dir DOSSIER] [--strict] | --schema
"""

import argparse
import csv
import datetime
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import inventory  # noqa: E402
import lifecycle_store as store  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

FETCH = "uv run scripts/lifecycle_data.py"
BY_PURL = {kind: ecosystem for ecosystem, kind in store.ECOSYSTEMS.items()}
RANK = {"critique": 0, "haute": 1, "moyenne": 2, "inconnue": 3, "faible": 4}
ACTIONS = {"mettre-a-niveau": "mettre à niveau", "remplacer": "remplacer", "isoler": "isoler", "accepter": "accepter le risque"}
MAX_LISTED, MAX_ROWS, OLD_DAYS, DEFAULT_YEARS = 20, 50, 30, 3


def product_index(products: dict[str, dict]) -> dict[str, str]:
    """purl sans version -> produit de la base de fin de support."""
    return {i["id"].split("@")[0].split("?")[0].lower(): p["name"] for p in products.values() for i in p.get("identifiers", []) if i.get("type") == "purl"}


def product_of(item: dict, products: dict[str, dict], index: dict[str, str]) -> dict | None:
    if item.get("product"):
        return products.get(item["product"])
    purl = item.get("purl", "").split("@")[0].split("?")[0].lower()
    name = index.get(purl) or (item["name"].lower() if not purl or purl.startswith("pkg:docker/library/") else None)
    return products.get(name) if name else None


def draft(args, errors: list[str], warnings: list[str]) -> dict:
    merged: dict[tuple, dict] = {}
    for start in args.source:
        if not start.exists():
            errors.append(f"--from : {start} introuvable")
            continue
        files = inventory.manifests(start)
        if not files:
            errors.append(f"--from : {start} sans manifeste reconnu ({', '.join(inventory.NAMES)})")
        for path in files:
            where = path.relative_to(start).as_posix() if start.is_dir() else path.name
            try:
                found, notes = inventory.read(path, where)
            except inventory.ManifestError as error:
                (errors if start.is_file() else warnings).append(f"{where} : {error}")
                continue
            warnings += [f"{where} : {n}" for n in notes]
            for item in found:
                known = merged.setdefault((item.get("purl") or item["name"], item["version"]), {**item, "where": []})
                if item["where"] not in known["where"]:
                    known["where"].append(item["where"])
                if "scope" not in item:
                    known.pop("scope", None)  # utilisé en production quelque part : production
    products = store.products(store.data_root(args.data))
    index = product_index(products)
    components = sorted(merged.values(), key=lambda c: (c["name"].lower(), c["version"]))
    for item in components:
        product = product_of(item, products, index)
        if product:
            item["product"] = product["name"]
    year = datetime.date.today().year + DEFAULT_YEARS
    return {"title": args.title or "Composants", "horizon": f"{year}-12-31", "components": components, "decisions": [],
            "_a_faire": "horizon : date jusqu'à laquelle la solution doit rester soutenue ; ajouter ce que les manifestes ne disent pas "
                        "(base de données, système, serveur d'application, progiciels) avec name, version et product"}


def support(item: dict, product: dict | None, today: datetime.date, horizon: datetime.date) -> dict:
    """Fin de support : état (fini, avant-horizon, soutenu, inconnu), date, dernière version du cycle."""
    if not product:
        return {"state": "inconnu"}
    release = store.release_of(product, item["version"])
    if not release:
        return {"state": "inconnu", "product": product["name"]}
    out = {"product": product["name"], "cycle": release["name"], "latest": (release.get("latest") or {}).get("name")}
    end = release.get("eolFrom")
    if end:
        day = datetime.date.fromisoformat(end)
        return {**out, "date": end, "state": "fini" if day <= today else "avant-horizon" if day <= horizon else "soutenu"}
    return {**out, "state": "fini" if release.get("isEol") else "soutenu"}


def vulnerabilities(item: dict, root: Path, loaded: dict) -> tuple[list[dict], bool]:
    """(vulnérabilités, vérifié) : non vérifié si l'écosystème est inconnu ou sa base absente."""
    parts = inventory.split_purl(item.get("purl", ""))
    ecosystem = BY_PURL.get(parts[0]) if parts else None
    if not ecosystem or ecosystem not in loaded:
        return [], False
    found = []
    for entry in store.advisories(root, ecosystem, parts[1]):
        hit = store.affected_by(item["version"], entry)
        if hit:
            cve = next((a for a in entry["aliases"] if a.startswith("CVE-")), entry["id"])
            found.append({"id": cve, "severity": entry["severity"], "summary": entry["summary"], **hit})
    unique = {}
    for v in sorted(found, key=lambda v: (RANK[v["severity"]], v["id"])):
        unique.setdefault(v["id"], v)
    return list(unique.values()), True


def priority(row: dict) -> str | None:
    dev = row.get("scope") == "developpement"
    worst = min((RANK[v["severity"]] for v in row["vulns"]), default=9)
    state = row["support"]["state"]
    if not dev and (worst <= 1 or state == "fini"):
        return "P1"
    if worst <= 3 or state in ("fini", "avant-horizon"):
        return "P3" if dev and worst > 1 else "P2"
    return "P3" if worst < 9 else None


def target(row: dict) -> str:
    """Version conseillée : la plus haute des versions corrigées, sinon la dernière du cycle encore soutenu."""
    fixes = [v["fixed"] for v in row["vulns"] if v["fixed"]]
    if row["support"]["state"] in ("fini", "avant-horizon"):
        return "changer de cycle" + (f", {max(fixes, key=store.version_key)} au moins" if fixes else "")
    if fixes:
        return f"{max(fixes, key=store.version_key)} au moins"
    return "aucune correction connue" if row["vulns"] else ""


def analyse(spec: dict, root: Path, loaded: dict, today: datetime.date, horizon: datetime.date, errors: list[str]) -> list[dict]:
    products = store.products(root)
    index = product_index(products)
    names = {c["name"] for c in spec["components"]}
    for item in spec["components"]:
        if item.get("product") and products and item["product"] not in products:
            errors.append(f"{item['name']} : produit {item['product']} inconnu{near(item['product'], products)}")
    for d in spec.get("decisions", []):
        if d["component"] not in names:
            errors.append(f"décision : composant {d['component']} inconnu{near(d['component'], names)}")
        if d["action"] == "accepter" and not d.get("until"):
            errors.append(f"décision {d['component']} : un risque accepté a une date de fin (until)")
    if errors:
        return []
    decisions, rows = {d["component"]: d for d in spec.get("decisions", [])}, []
    for item in spec["components"]:
        vulns, checked = vulnerabilities(item, root, loaded)
        row = {**item, "support": support(item, product_of(item, products, index), today, horizon), "vulns": vulns, "checked": checked,
               "decision": decisions.get(item["name"])}
        row["priority"] = priority(row)
        row["target"] = target(row)
        rows.append(row)
    return sorted(rows, key=lambda r: (r["priority"] or "P9", min((RANK[v["severity"]] for v in r["vulns"]), default=9), r["name"].lower()))


def why(row: dict) -> str:
    parts = []
    if row["support"]["state"] in ("fini", "avant-horizon"):
        day = row["support"].get("date")
        when = f" le {datetime.date.fromisoformat(day):%d/%m/%Y}" if day else ""
        parts.append(f"support terminé{when}" if row["support"]["state"] == "fini" else f"support finit{when}")
    if row["vulns"]:
        shown = [v["id"] + ("" if v["sure"] else " (à vérifier)") for v in row["vulns"][:3]]
        more = f" et {len(row['vulns']) - 3} autre(s)" if len(row["vulns"]) > 3 else ""
        parts.append(f"{row['vulns'][0]['severity']} : {', '.join(shown)}{more}")
    return " ; ".join(parts)


def decided(row: dict) -> str:
    d = row["decision"]
    if not d:
        return "à décider"
    return ACTIONS[d["action"]] + (f" avant le {datetime.date.fromisoformat(d['until']):%d/%m/%Y}" if d.get("until") else "") + (f", {d['owner']}" if d.get("owner") else "")


def render(spec: dict, rows: list[dict], loaded: dict, horizon: datetime.date, counts: dict) -> str:
    urgent = [r for r in rows if r["priority"]]
    out = [f"# Obsolescence et vulnérabilités : {spec['title']}", "",
           f"{len(rows)} composant(s) : {counts['P1']} à traiter tout de suite (P1), {counts['P2']} avant le {horizon:%d/%m/%Y} (P2), {counts['P3']} à suivre (P3).",
           "", f"Non vérifiés : {counts['no_support']} sans date de fin de support connue, {counts['no_vulns']} sans base de vulnérabilités. "
               "Ne pas les croire sains pour autant."]
    if urgent:
        out += ["", "## À mettre à niveau", "", "| Priorité | Composant | Version | Raison | Vers | Décision |", "| --- | --- | --- | --- | --- | --- |"]
        out += [f"| {r['priority']} | {cell(r['name'])} | {cell(r['version'])} | {cell(why(r))} | {cell(r['target'] or '-')} | {cell(decided(r))} |" for r in urgent[:MAX_ROWS]]
        if len(urgent) > MAX_ROWS:
            out += ["", f"Les {len(urgent) - MAX_ROWS} autres sont dans le fichier CSV."]
    dated = sorted((r for r in rows if r["support"].get("date")), key=lambda r: (r["support"]["date"], r["name"]))
    if dated:
        out += ["", "## Calendrier de fin de support", "", "| Fin | Composant | Version | Dernière version du cycle |", "| --- | --- | --- | --- |"]
        out += [f"| {datetime.date.fromisoformat(r['support']['date']):%d/%m/%Y} | {cell(r['name'])} | {cell(r['version'])} | {cell(r['support']['latest'] or '-')} |"
                for r in dated[:MAX_ROWS]]
    argued = [r["decision"] for r in rows if r["decision"] and r["decision"].get("why")]
    if argued:
        out += ["", "## Décisions", ""] + [f"- {d['component']} : {ACTIONS[d['action']]}. {d['why']}" for d in argued]
    label = {"products": "fin de support (endoflife.date)"}
    out += ["", "## Bases utilisées", ""] + [f"- {label.get(k, f'vulnérabilités {k} (OSV)')} : {datetime.date.fromisoformat(d):%d/%m/%Y}" for k, d in loaded.items()]
    return "\n".join(out) + "\n"


def sbom(spec: dict, today: datetime.date) -> dict:
    parts = [{"type": "library" if c.get("purl") and "/library/" not in c["purl"] else "platform", "bom-ref": f"c{i}", "name": c["name"], "version": c["version"],
              **({"purl": c["purl"]} if c.get("purl") else {}), **({"scope": "excluded"} if c.get("scope") == "developpement" else {})}
             for i, c in enumerate(spec["components"], 1)]
    serial = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(parts, sort_keys=True))
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": f"urn:uuid:{serial}", "version": 1,
            "metadata": {"timestamp": f"{today.isoformat()}T00:00:00Z", "component": {"type": "application", "name": spec["title"]}}, "components": parts}


def write_csv(path: Path, rows: list[dict], errors: list[str]) -> None:
    lines = [["priority", "name", "version", "scope", "support", "end_of_support", "vulnerabilities", "worst", "target", "decision", "where"]]
    lines += [[r["priority"] or "", r["name"], r["version"], r.get("scope", "production"), r["support"]["state"], r["support"].get("date", ""),
               " ".join(v["id"] for v in r["vulns"]) if r["checked"] else "non vérifié", r["vulns"][0]["severity"] if r["vulns"] else "", r["target"],
               r["decision"]["action"] if r["decision"] else "", " ".join(r.get("where", []))] for r in rows]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows(lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def run_draft(args, report: dict) -> None:
    errors = report["errors"]
    if args.spec.exists():
        errors.append(f"{args.spec} existe déjà : le compléter, ou choisir un autre nom")
    if not args.source:
        errors.append("--from CHEMIN attendu : dépôt, manifeste ou SBOM CycloneDX")
    if errors:
        return
    spec = draft(args, errors, report["warnings"])
    if errors:
        return
    args.spec.parent.mkdir(parents=True, exist_ok=True)
    args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    kinds = {parts[0] for c in spec["components"] if (parts := inventory.split_purl(c.get("purl", "")))}
    needed = [e for e, kind in store.ECOSYSTEMS.items() if kind in kinds and e not in store.state(store.data_root(args.data))]
    if needed or "products" not in store.state(store.data_root(args.data)):
        report["warnings"].append(f"base(s) à télécharger avant l'analyse : {FETCH}" + (f" --ecosystems {','.join(needed)}" if needed else ""))
    report.update({"components": len(spec["components"]), "outputs": [str(args.spec)]})


def run_build(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
        horizon = datetime.date.fromisoformat(spec["horizon"])
        [datetime.date.fromisoformat(d["until"]) for d in spec.get("decisions", []) if d.get("until")]
    except ValueError as error:
        errors.append(f"date AAAA-MM-JJ attendue : {error}")
        return
    root = store.data_root(args.data)
    loaded = store.state(root)
    if "products" not in loaded:
        errors.append(f"base de fin de support absente de {root} : {FETCH} --ecosystems <PyPI,npm,Maven...>")
        return
    warnings += [f"base {name} vieille de {store.age(day, today)} jours : relancer {FETCH}" for name, day in loaded.items() if store.age(day, today) > OLD_DAYS]
    rows = analyse(spec, root, loaded, today, horizon, errors)
    if errors:
        return
    missing = sorted({BY_PURL[p[0]] for r in rows if not r["checked"] and (p := inventory.split_purl(r.get("purl", ""))) and p[0] in BY_PURL})
    if missing:
        warnings.append(f"vulnérabilités non vérifiées : {FETCH} --ecosystems {','.join(missing)}")
    counts = {p: sum(r["priority"] == p for r in rows) for p in ("P1", "P2", "P3")}
    counts |= {"no_support": sum(r["support"]["state"] == "inconnu" for r in rows), "no_vulns": sum(not r["checked"] for r in rows)}
    out_dir, stem = args.out_dir or args.spec.parent, args.spec.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table, bom = beside(out_dir / f"{stem}.md"), out_dir / f"{stem}.csv", out_dir / f"{stem}.cdx.json"
    md.write_text(render(spec, rows, loaded, horizon, counts), encoding="utf-8", newline="\n")
    write_csv(table, rows, errors)
    bom.write_text(json.dumps(sbom(spec, today), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    urgent = [r for r in rows if r["priority"] == "P1"]
    report.update({"components": len(rows), "counts": counts, "urgent": [f"{r['name']} {r['version']} : {why(r)}" for r in urgent[:MAX_LISTED]],
                   "outputs": [str(md), str(table), str(bom)]})
    undecided = sum(not r["decision"] for r in urgent)
    if args.strict and undecided:
        errors.append(f"{undecided} composant(s) P1 sans décision (--strict)")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="composants (composants.json)")
    parser.add_argument("--draft", action="store_true", help="écrit l'inventaire depuis les manifestes")
    parser.add_argument("--from", dest="source", type=Path, nargs="+", help="avec --draft : dépôts, manifestes ou SBOM CycloneDX")
    parser.add_argument("--title", help="avec --draft : nom de la solution")
    parser.add_argument("--data", type=Path, help="dossier des bases (défaut : cache de myskills)")
    parser.add_argument("--today", help="date du jour (défaut : aujourd'hui)")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--strict", action="store_true", help="code 1 si un composant P1 n'a pas de décision")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("composants attendus (composants.json)")
    report = {"input": str(args.spec), "components": 0, "counts": {}, "urgent": [], "outputs": [], "errors": [], "warnings": []}
    (run_draft if args.draft else run_build)(args, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
