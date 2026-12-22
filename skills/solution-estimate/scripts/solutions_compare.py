# /// script
# requires-python = ">=3.10"
# ///
"""Compare le chiffrage de plusieurs scénarios de solution, avant la décision ou après le chiffrage final.

Un scénario est une option d'options.json (ou la même option avec un autre
périmètre) chiffrée dans sa propre description, `scenario-<id>.json`, au
format d'estimate_build.py. À ne pas confondre avec les hypothèses de
production (sans IA, avec IA, IA natif), calculées pour chaque scénario.

Le script, et non le modèle :
- chiffre chaque scénario avec le calcul d'estimate_build.py ;
- refuse des scénarios non comparables (devise, horizon, taux d'un même
  profil, avec et sans taux) et signale ce qui fausserait l'écart : pilotage,
  provision ou run différents, même travail chiffré différemment, note du
  critère coût contredite par les montants ;
- écrit `scenarios.md` (coûts, écarts, année où un scénario plus cher à
  construire devient moins cher, exigences non couvertes, forces, faiblesses,
  hypothèses) et le détail de chacun dans `scenarios/<nom>.md`.

    uv run scripts/solutions_compare.py DOSSIER [--final chiffrage.json] [--out scenarios.md] | --schema

DOSSIER contient les `scenario-*.json` (`donnees/` d'un workflow) ; les
descriptions peuvent aussi être citées une à une. Avec `--final`, une fois
l'option retenue chiffrée en détail, ce chiffrage remplace son scénario et les
autres sont recalculés avec ses taux, son horizon et sa devise : les chiffres
de l'offre et des variantes restent cohérents, sans réécrire les scénarios.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import estimate_build  # noqa: E402
from estimate_checks import three_points  # noqa: E402
from estimate_common import PHASES, days, money, plain  # noqa: E402
from estimate_render import render_charges, render_md, years  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell  # noqa: E402

MAX_SCENARIOS = 5
SAME_EFFORT = 0.1  # écart de charge au-delà duquel un même travail est dit chiffré différemment
FINAL = ("currency", "horizon", "hours_per_day", "budget")  # valeurs du chiffrage final imposées aux autres
MARGINS = {"overheads": "pilotage", "contingency": "provision", "run": "run"}


def find_specs(paths: list[Path], errors: list[str]) -> list[Path]:
    """Descriptions citées, ou scenario-*.json d'un dossier (sans les fichiers produits, scenario-a.xxx.json)."""
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            found += sorted(p for p in path.glob("scenario-*.json") if p.name.count(".") == 1)
        else:
            found.append(path)
    if len(found) < 2:
        errors.append(f"{len(found)} scénario trouvé (scenario-<id>.json) : il en faut au moins deux à comparer")
    if len(found) > MAX_SCENARIOS:
        errors.append(f"{len(found)} scénarios : {MAX_SCENARIOS} au plus, au-delà la comparaison ne se lit plus")
    return found


def load(path: Path, errors: list[str]) -> dict | None:
    spec, invalid = read_spec(path, estimate_build.__file__)
    if not invalid and not spec.get("option"):  # sans option : celle de la décision, sinon la recommandation
        arch = estimate_build.load_json(path.parent, spec.get("architecture", "options.json"), "architecture",
                                        "architecture-options", "options_build.py", invalid, [])
        option, _ = estimate_build.pick_option(spec, arch, invalid, []) if arch else (None, "")
        spec["option"] = option["id"] if option else None
    errors += [f"{path.name} : {e}" for e in invalid]
    return None if invalid else {"file": path, "id": path.stem.removeprefix("scenario-"), "spec": spec, "final": False}


def put_final(items: list[dict], final: dict, warnings: list[str]) -> list[dict]:
    """Le chiffrage final remplace le scénario de la même option ; ses taux, son horizon et sa devise valent pour
    tous."""
    spec = final["spec"]
    same = [i for i in items if i["spec"]["option"] == spec["option"]]
    if len(same) == 1:
        final["id"] = same[0]["id"]
        items = [final if i is same[0] else i for i in items]
    else:
        warnings.append(f"--final : {len(same)} scénario(s) sur l'option {spec['option']} ; le chiffrage "
                        "final est ajouté comme un scénario de plus")
        items = [final, *items]
    for item in items:
        if item is final:
            continue
        for key in FINAL:
            item["spec"].pop(key, None)
            if key in spec:
                item["spec"][key] = spec[key]
        if "rates" in spec and "rates" in item["spec"]:
            item["spec"]["rates"] = {**item["spec"]["rates"], **spec["rates"]}
    return items


def comparable(items: list[dict], errors: list[str], warnings: list[str]) -> None:
    """Valeurs qui doivent être les mêmes (erreur) ou dont l'écart doit être voulu (avertissement)."""
    first = items[0]
    for item in items[1:]:
        a, b = first["spec"], item["spec"]
        names = f"{first['file'].name} et {item['file'].name}"
        if ("rates" in a) != ("rates" in b):
            errors.append(f"{names} : l'un a des taux (rates), l'autre non")
        for key, default in (("currency", "€"), ("horizon", 3), ("hours_per_day", 7)):
            if a.get(key, default) != b.get(key, default):
                errors.append(f"{names} : {key} différent ({a.get(key, default)} et {b.get(key, default)})")
        for profile in sorted(set(a.get("rates", {})) & set(b.get("rates", {}))):
            if a["rates"][profile] != b["rates"][profile]:
                errors.append(f"{names} : taux du profil {profile} différent ({a['rates'][profile]} et "
                              f"{b['rates'][profile]})")
        for key, label in MARGINS.items():
            if a.get(key) != b.get(key):
                warnings.append(f"{names} : valeurs de {label} ({key}) différentes ; à garder seulement si une "
                                "raison propre au scénario est écrite dans assumptions")
    # Même travail (activité, composant et nom), charge différente sans raison notée.
    efforts: dict[tuple, list[tuple]] = {}
    for item in items:
        for lot in item["spec"]["work"]:
            if lot.get("component") and lot["effort"]:
                total = sum(three_points(v)[3] for v in lot["effort"].values())
                efforts.setdefault((lot["phase"], lot["component"], plain(lot["name"])), []).append(
                    (total, item["id"], lot))
    for same in efforts.values():
        low, high = min(same, key=lambda x: x[0]), max(same, key=lambda x: x[0])
        if high[0] > low[0] * (1 + SAME_EFFORT) and not any(x[2].get("note") for x in same):
            warnings.append(f"« {low[2]['name']} » : {days(low[0])} j dans {low[1]}, {days(high[0])} j dans {high[1]} ; "
                            "aligner, ou dire pourquoi dans note")


def measure(item: dict, errors: list[str], warnings: list[str]) -> None:
    """Chiffre un scénario ; ses erreurs sont préfixées par son fichier."""
    path, own_errors, own_warnings = item["file"], [], []
    rules, _, invalid = estimate_build.workspace.rules("chiffrage", estimate_build.EXPECTED, [path])
    abaques, sources, more = estimate_build.workspace.abaques([path], None)
    own_errors += invalid + more
    if not own_errors:
        item.update(estimate_build.compute(item["spec"], path.parent, rules, abaques, sources, own_errors, own_warnings))
        if item["found"] and not own_errors:
            t = item["found"]["totals"]
            item["annual"] = t["infra"]["annual"] + t["run"]["annual"]
    errors += [f"{path.name} : {e}" for e in own_errors]
    # Chiffrer une option non retenue est ici voulu ; la complexité déduite n'a pas d'effet sur la comparaison.
    item["warnings"] = [w for w in own_warnings if "mais la décision retient" not in w
                        and not w.startswith("complexité déduite")]


def name_all(items: list[dict]) -> None:
    """Nom affiché : celui de l'option, sinon le titre du chiffrage quand deux scénarios ont la même option."""
    options = [i["option"]["id"] for i in items]
    for item in items:
        option = item["option"]
        item["name"] = (option["name"] if options.count(option["id"]) == 1
                        else f"{option['name']} : {item['spec'].get('title') or item['id']}")


def merge_warnings(items: list[dict], warnings: list[str]) -> None:
    """Un avertissement commun à tous les scénarios n'est dit qu'une fois."""
    common = [w for w in items[0]["warnings"] if all(w in i["warnings"] for i in items)]
    warnings += [f"tous les scénarios : {w}" for w in common]
    warnings += [f"{i['file'].name} : {w}" for i in items for w in i["warnings"] if w not in common]


def gaps(item: dict) -> tuple[list[tuple[str, dict]], list[str]]:
    """Écarts de l'option aux exigences, et exigences indispensables non couvertes (option à éliminer)."""
    found = sorted(item["option"].get("gaps", {}).items(), key=lambda g: g[1]["level"] != "non")
    return found, [k for k, g in found
                   if g["level"] == "non" and item["catalog"].get(k, {}).get("priority") == "indispensable"]


def build_of(item: dict, index: int = 0) -> dict:
    return item["found"]["scenarios"][index]["build"]


def upfront(item: dict) -> float:
    return build_of(item)["cost"] + item["found"]["totals"]["infra"]["one_time"]


def crossings(items: list[dict]) -> list[dict]:
    """Scénario plus cher à construire mais moins cher à faire fonctionner : année où il devient le moins cher."""
    out = []
    for cheap in items:
        for dear in items:
            if upfront(dear) > upfront(cheap) and dear["annual"] < cheap["annual"]:
                out.append({"scenario": dear["id"], "than": cheap["id"],
                            "years": round((upfront(dear) - upfront(cheap)) / (cheap["annual"] - dear["annual"]), 1)})
    return out


def cost_scores(items: list[dict], warnings: list[str]) -> None:
    """Note du critère coût d'options.json contredite par le coût total chiffré."""
    for a in items:
        for b in items:
            sa, sb = a["option"].get("scores", {}).get("cout"), b["option"].get("scores", {}).get("cout")
            ta, tb = (x["found"]["totals"]["tco"]["total"] for x in (a, b))
            if sa is not None and sb is not None and sa > sb and ta > tb * 1.05:
                warnings.append(f"note du critère coût : l'option {a['option']['id']} ({sa}/5) est mieux notée que "
                                f"{b['option']['id']} ({sb}/5) mais coûte plus cher au total ; le dire à la revue")


def reading(items: list[dict], priced: bool, crossed: list[dict], currency: str) -> list[str]:
    """Lecture des chiffres, sans jugement : le moins cher, l'année de bascule, les fourchettes qui se recouvrent."""
    names = {i["id"]: f"« {i['name']} »" for i in items}
    unit = "cost" if priced else "days"
    show = (lambda x: money(x, currency)) if priced else (lambda x: f"{days(x)} j")
    order = sorted(items, key=lambda i: build_of(i)[unit])
    low, second = order[0], order[1]
    gap = build_of(second)[unit] - build_of(low)[unit]
    lines = [f"- À construire, {names[low['id']]} est le moins cher, {show(gap)} de moins que {names[second['id']]}." if gap
             else f"- À construire, {names[low['id']]} et {names[second['id']]} coûtent autant."]
    if gap and build_of(low)[f"{unit}_high"] >= build_of(second)[f"{unit}_low"]:
        lines.append("- Leurs fourchettes se recouvrent : cet écart seul ne départage pas les deux scénarios.")
    if priced:
        horizon = low["found"]["totals"]["tco"]["years"]
        best = min(items, key=lambda i: i["found"]["totals"]["tco"]["total"])
        lines.append(f"- Sur {years(horizon)}, {names[best['id']]} est le moins cher au total "
                     f"({money(best['found']['totals']['tco']['total'], currency)}).")
        lines += [f"- {names[c['scenario']]} coûte plus cher à construire que {names[c['than']]} et devient moins cher "
                  f"au bout de {days(c['years'])} an{'s' if c['years'] >= 2 else ''} de fonctionnement."
                  for c in crossed if c["years"] <= 10]
    return lines


def phase_days(item: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in item["found"]["lines"]:
        out[line["phase"]] = out.get(line["phase"], 0.0) + line["days"]
    return out


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows]


def render(items: list[dict], priced: bool, currency: str, crossed: list[dict], details: dict[str, str],
           final: bool) -> str:
    arch = items[0]["arch"]
    heads = [cell(f"{i['name']}" + (" (chiffrage final)" if i["final"] else "")) for i in items]
    t = [i["found"]["totals"] for i in items]
    out = [f"# Scénarios chiffrés : {arch['title']}", "",
           "Chaque scénario est une solution complète, chiffrée avec les mêmes taux et le même horizon. "
           "Montants dans l'hypothèse de production sans IA, sauf mention contraire.", ""]
    if final:
        out += ["Le scénario retenu porte son chiffrage final ; les autres gardent leur découpage d'avant la décision, "
                "moins détaillé.", ""]
    out += ["## Comparaison", ""]
    rows = [["Option d'architecture"] + [i["option"]["id"] for i in items]]
    if priced:
        best = min(x["tco"]["total"] for x in t)
        horizon = t[0]["tco"]["years"]
        rows += [
            ["Réalisation"] + [money(build_of(i)["cost"], currency) for i in items],
            ["Fourchette P10-P90"] + [f"{money(build_of(i)['cost_low'], currency)} à "
                                      f"{money(build_of(i)['cost_high'], currency)}" for i in items],
            ["Infrastructure, ponctuel"] + [money(x["infra"]["one_time"], currency) for x in t],
            ["Infrastructure par an"] + [money(x["infra"]["annual"], currency) for x in t],
            ["Maintenance et exploitation par an"] + [money(x["run"]["annual"], currency) for x in t],
            [f"**Coût total sur {years(horizon)}**"] + [f"**{money(x['tco']['total'], currency)}**" for x in t],
            ["Écart avec le moins cher"] + ["moins cher" if x["tco"]["total"] == best else
                                            f"+{(x['tco']['total'] - best) / best * 100:.0f} %" if best else "" for x in t]]
        if any(x["budget"] for x in t):
            rows.append(["Budget"] + ["non fixé" if not x["budget"] else "dépassé" if x["budget"]["over"] else "tenu"
                                      for x in t])
    rows += [["Charge de réalisation"] + [f"{days(build_of(i)['days'])} j" for i in items],
             ["Fourchette de la charge"] + [f"{days(build_of(i)['days_low'])} à {days(build_of(i)['days_high'])} j"
                                            for i in items]]
    must = [gaps(i)[1] for i in items]
    rows.append(["Exigences indispensables non couvertes"] + [", ".join(m) or "aucune" for m in must])
    out += table(["", *heads], rows) + ["", "## Lecture", ""] + reading(items, priced, crossed, currency)
    out += [f"- « {i['name']} » ne couvre pas {', '.join(m)} : à écarter, ou exigence à renégocier."
            for i, m in zip(items, must) if m]
    out += ["", "## Selon l'hypothèse de production", ""]
    rows = []
    for index, scen in enumerate(items[0]["found"]["scenarios"]):
        values = [i["found"]["scenarios"][index] for i in items]
        rows.append([scen["name"]] + [(f"{money(v['tco']['total'], currency)} (réalisation "
                                       f"{money(v['build']['cost'], currency)})") if priced
                                      else f"{days(v['build']['days'])} j" for v in values])
    out += table(["Coût total" if priced else "Charge", *heads], rows)
    out += ["", "## D'où vient l'écart", "", "Charge par activité, en jours.", ""]
    split = [phase_days(i) for i in items]
    out += table(["Activité", *heads], [[label] + [days(s.get(key, 0.0)) for s in split]
                                       for key, label in PHASES.items() if any(s.get(key) for s in split)])
    for item, head in zip(items, heads):
        option, spec = item["option"], item["spec"]
        out += ["", f"## {head}", "", cell(option["summary"])]
        if details.get(item["id"]):
            out += ["", f"Détail : [{Path(details[item['id']]).name}]({details[item['id']]})."]
        found, _ = gaps(item)
        blocks = [("Forces", option.get("pros", [])), ("Faiblesses", option.get("cons", [])),
                  ("Risques", option.get("risks", [])),
                  ("Exigences non couvertes", [f"{k} ({'non couverte' if g['level'] == 'non' else 'en partie'}) : "
                                               f"{g['note']}" if g.get("note") else k for k, g in found]),
                  ("Hypothèses du chiffrage", spec.get("assumptions", [])), ("Exclusions", spec.get("exclusions", []))]
        for title, lines in blocks:
            if lines:
                out += ["", f"{title} :", ""] + [f"- {cell(x)}" for x in lines]
    return "\n".join(out) + "\n"


def summary(item: dict, priced: bool) -> dict:
    t, build = item["found"]["totals"], build_of(item)
    return {"id": item["id"], "option": item["option"]["id"], "name": item["name"], "days": build["days"],
            "build": build["cost"] if priced else None, "annual": round(item["annual"]) if priced else None,
            "tco": t["tco"]["total"] if priced else None,
            "budget_over": (t["budget"] or {}).get("over", []) if priced else [], "uncovered_must": gaps(item)[1]}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("specs", type=Path, nargs="*", help="dossier des scenario-*.json, ou descriptions une à une")
    parser.add_argument("--final", type=Path, help="chiffrage final de l'option retenue : remplace son scénario et "
                                                   "impose ses taux, son horizon et sa devise")
    parser.add_argument("--out", type=Path, help="Markdown produit (défaut : scenarios.md, ou variantes.md avec --final ; "
                                                 "depuis donnees/, à la racine du workflow)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.specs:
        parser.error("dossier des scénarios ou descriptions JSON attendus")
    errors: list[str] = []
    warnings: list[str] = []
    report = {"input": " ".join(str(p) for p in args.specs), "outputs": [], "currency": None, "scenarios": [],
              "cheapest": None, "crossings": [], "errors": errors, "warnings": warnings}
    paths = find_specs(args.specs, errors)
    items = [i for i in (load(p, errors) for p in paths) if i] if not errors else []
    final = load(args.final, errors) if args.final and not errors else None
    if not errors:
        if final:
            final["final"] = True
            items = put_final(items, final, warnings)
        comparable(items, errors, warnings)
    if not errors:
        for item in items:
            measure(item, errors, warnings)
    if errors:
        print(json.dumps(report, ensure_ascii=False))
        return 1
    name_all(items)
    merge_warnings(items, warnings)
    priced, currency = "rates" in items[0]["spec"], items[0]["spec"].get("currency", "€")
    crossed = crossings(items) if priced else []
    if priced:
        cost_scores(items, warnings)
    for item in items:
        if gaps(item)[1]:
            warnings.append(f"{item['file'].name} : l'option {item['option']['id']} ne couvre pas "
                            f"{', '.join(gaps(item)[1])}, indispensable(s) ; scénario à écarter ou exigence à renégocier")

    folder = beside(paths[0].parent / "x.md").parent
    out = args.out or folder / ("variantes.md" if final else "scenarios.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    details: dict[str, str] = {}
    for item in items:
        if item["final"]:
            target = beside(item["file"].with_suffix(".md"))
        else:
            target = folder / "scenarios" / f"{item['file'].stem}.md"
            if not final:  # avec --final, le détail déjà validé n'est pas réécrit
                target.parent.mkdir(parents=True, exist_ok=True)
                text = (render_md(item["spec"], item["option"], item["status"], item["found"], item["providers"])
                        if priced else render_charges(item["spec"], item["option"], item["status"], item["found"]))
                target.write_text(text, encoding="utf-8", newline="\n")
                report["outputs"].append(str(target))
        if target.is_file():
            try:
                details[item["id"]] = target.resolve().relative_to(out.parent.resolve()).as_posix()
            except ValueError:  # comparaison écrite ailleurs : pas de lien
                pass
    out.write_text(render(items, priced, currency, crossed, details, bool(final)), encoding="utf-8", newline="\n")
    report["outputs"].insert(0, str(out))
    # Relecture : une section par scénario et ses liens présents.
    text = out.read_text(encoding="utf-8")
    errors += [f"{out.name} : section absente pour {i['name']}" for i in items if f"\n## {cell(i['name'])}" not in text]
    report.update(currency=currency if priced else None, scenarios=[summary(i, priced) for i in items],
                  crossings=crossed)
    report["cheapest"] = min(report["scenarios"], key=lambda s: s["tco"] if priced else s["days"])["id"]
    print(json.dumps(report, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
