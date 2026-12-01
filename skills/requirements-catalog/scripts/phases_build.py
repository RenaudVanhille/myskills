# /// script
# requires-python = ">=3.10"
# ///
"""Découpe le périmètre en phases de livraison (Phase 1, Phase 2...) et contrôle que chaque exigence en a une.

Notion facultative, à la demande de l'utilisateur. Le script, et non le
modèle :

- avec --draft, écrit phases.json depuis le catalogue (jamais par-dessus un
  fichier existant) : une phase par priorité (indispensable, importante,
  souhaitable), à renommer, fusionner ou redécouper ;
- valide phases.json contre son schéma, puis le catalogue contre celui de
  req_build.py ;
- contrôle chaque référence (exigence connue, retenue, dans une seule phase),
  que toute exigence retenue du périmètre a sa phase, que les dates cibles se
  suivent et qu'une exigence indispensable n'arrive pas après une phase sans
  elle ;
- écrit phases.md : synthèse par phase (objectif, date cible, exigences et
  indispensables) puis le détail.

Les identifiants des phases (PH1, PH2...) sont repris par le chiffrage
(solution-estimate : champ `releases`) et le planning ; dans le vault, une
note `phase` par phase regroupe ses exigences (vault_sync.py de
decision-log, clé de mémoire `phases`).

    uv run scripts/phases_build.py phases.json [--out phases.md] | phases.json --draft [--requirements exigences.json] | --schema
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, read_spec, schema_option, validate  # noqa: E402
from text_tools import beside, cell, from_data, near  # noqa: E402

CATALOG = Path(__file__).resolve().parent / "req_build.py"
BY_PRIORITY = [("indispensable", "Socle indispensable", "Mettre en service ce qui est indispensable."),
               ("importante", "Compléments importants", "Ajouter ce qui est important."),
               ("souhaitable", "Améliorations souhaitables", "Ajouter ce qui est souhaitable.")]


def kept(catalog: dict) -> list[dict]:
    """Exigences du périmètre : retenues et pas hors périmètre."""
    return [r for r in catalog.get("requirements", []) if r.get("status", "retenue") == "retenue"
            and r.get("priority") != "hors-perimetre"]


def draft(catalog: dict, requirements: str) -> dict:
    """Une phase par priorité présente, numérotées dans l'ordre."""
    releases = []
    for priority, name, goal in BY_PRIORITY:
        refs = [r["id"] for r in kept(catalog) if r["priority"] == priority]
        if refs:
            releases.append({"id": f"PH{len(releases) + 1}", "name": name, "goal": goal, "refs": refs})
    return {"title": "Phases de livraison", "requirements": requirements,
            "releases": releases}


def checks(spec: dict, catalog: dict, errors: list[str], warnings: list[str]) -> dict[str, str]:
    """Contrôles de couverture et d'ordre ; rend exigence -> phase."""
    every = {r["id"]: r for r in catalog.get("requirements", [])}
    scope = {r["id"]: r for r in kept(catalog)}
    where: dict[str, str] = {}
    seen: set[str] = set()
    for index, rel in enumerate(spec["releases"]):
        at = f"releases/{index} ({rel['id']})"
        if rel["id"] in seen:
            errors.append(f"{at} : phase « {rel['id']} » en double")
        seen.add(rel["id"])
        for ref in rel["refs"]:
            if ref not in every:
                errors.append(f"{at}/refs : exigence inconnue « {ref} »" + near(ref, list(every)))
            elif ref not in scope:
                warnings.append(f"{at}/refs : {ref} n'est pas dans le périmètre (écartée ou hors périmètre)")
            elif ref in where:
                errors.append(f"{at}/refs : {ref} est déjà dans {where[ref]} ; une exigence n'a qu'une phase")
            else:
                where[ref] = rel["id"]
    missing = [r for r in scope if r not in where]
    if missing:
        errors.append(f"exigences du périmètre sans phase : {', '.join(missing)} ; les ranger dans une phase "
                      "(ou les passer hors périmètre dans le catalogue)")
    dates = [(rel["id"], rel["target"]) for rel in spec["releases"] if rel.get("target")]
    for (a, da), (b, db) in zip(dates, dates[1:]):
        if db < da:
            warnings.append(f"date cible de {b} ({db}) avant celle de {a} ({da}) : les phases se livrent dans l'ordre")
    for rel in spec["releases"][1:]:
        late = [r for r in rel["refs"] if scope.get(r, {}).get("priority") == "indispensable"]
        if late and not any(scope.get(r, {}).get("priority") == "indispensable"
                            for r in spec["releases"][0]["refs"]):
            warnings.append(f"{rel['id']} porte des exigences indispensables ({', '.join(late[:5])}) alors que "
                            f"{spec['releases'][0]['id']} n'en porte aucune")
            break
    for rel in spec["releases"]:
        if not rel["refs"]:
            warnings.append(f"{rel['id']} sans exigence : la supprimer ou la remplir")
    return where


def markdown(spec: dict, catalog: dict) -> list[str]:
    every = {r["id"]: r for r in catalog.get("requirements", [])}
    md = [f"# {spec['title']}", "", "Le périmètre est livré en phases successives ; chaque exigence retenue "
          "appartient à une seule phase. Le chiffrage et le planning reprennent ce découpage.", "",
          "| Phase | Objectif | Date cible | Exigences | Indispensables |", "| --- | --- | --- | --- | --- |"]
    for rel in spec["releases"]:
        must = sum(1 for r in rel["refs"] if every.get(r, {}).get("priority") == "indispensable")
        md.append(f"| {rel['id']} {cell(rel['name'])} | {cell(rel.get('goal', ''))} | {rel.get('target', '')} | "
                  f"{len(rel['refs'])} | {must} |")
    md.append("")
    for rel in spec["releases"]:
        md += [f"## {rel['id']}. {rel['name']}", ""]
        if rel.get("goal"):
            md += [rel["goal"], ""]
        md += [f"- {r} {every[r]['title']} ({every[r]['priority']})" if r in every else f"- {r}"
               for r in rel["refs"]] + [""]
    return md


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description phases.json")
    parser.add_argument("--out", type=Path, help="Markdown produit (défaut : phases.md, à la racine du workflow si "
                                                 "phases.json est dans donnees/)")
    parser.add_argument("--draft", action="store_true", help="écrit le brouillon de phases.json depuis le catalogue")
    parser.add_argument("--requirements", help="avec --draft : catalogue, relatif à phases.json (défaut : exigences.json)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("phases.json attendu")
    report = {"input": str(args.spec), "draft": bool(args.draft), "output": None, "phases": [], "requirements": 0,
              "assigned": 0, "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]
    if args.draft:
        if args.spec.exists():
            errors.append(f"{args.spec} existe déjà : le brouillon n'écrase jamais un fichier")
        else:
            rel = args.requirements or "exigences.json"
            catalog, invalid = read_spec(from_data(args.spec.parent, rel), CATALOG)
            errors += [f"{rel} : {e}" for e in invalid]
            if not errors:
                spec = draft(catalog, rel)
                args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                report["output"] = str(args.spec)
                report["phases"] = [{"id": r["id"], "name": r["name"], "requirements": len(r["refs"])}
                                    for r in spec["releases"]]
                report["requirements"] = report["assigned"] = sum(len(r["refs"]) for r in spec["releases"])
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    catalog = {}
    if not errors:
        path = from_data(args.spec.parent, spec["requirements"])
        catalog, invalid = read_spec(path, CATALOG)
        errors += [f"{spec['requirements']} : {e}" for e in invalid]
    if not errors:
        where = checks(spec, catalog, errors, warnings)
        report["requirements"] = len(kept(catalog))
        report["assigned"] = len(where)
        report["phases"] = [{"id": r["id"], "name": r["name"], "requirements": len(r["refs"])} for r in spec["releases"]]
    if errors:
        print(json.dumps(report, ensure_ascii=False))
        return 1
    out = args.out or beside(args.spec.with_suffix(".md"))
    out.write_text("\n".join(markdown(spec, catalog)), encoding="utf-8", newline="\n")
    report["output"] = str(out)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
