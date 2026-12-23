# /// script
# requires-python = ">=3.10"
# ///
"""Estime l'empreinte carbone annuelle de chaque option d'architecture à partir de son dimensionnement.

Entrée : `empreinte.json`, une option par résultat de dimensionnement
(<nom>.result.json de capacity-sizing) avec son hébergeur et son pays. Le
script, et non le modèle, applique la méthode de Cloud Carbon Footprint
(references/empreinte.json, coefficients datés et sourcés) :
- énergie du calcul (vCPU-heures × puissance à l'usage moyen), de la mémoire,
  du stockage (base et sauvegardes en SSD, fichiers en HDD, répliqués) et du
  réseau sortant, multipliée par le PUE de l'hébergeur ;
- émissions = énergie × intensité carbone de l'électricité du pays ;
- par option et par poste, en kWh et kg CO2e par an, et en g CO2e pour
  1 000 requêtes ; options classées, écart à la plus sobre.
Un PUE, une intensité ou un taux d'usage propres à l'option (`pue`, `grid`,
`cpu_utilization`) priment, avec leur source (`basis`). La fabrication du
matériel n'est pas comptée : c'est dit dans le livrable. Un dimensionnement sans
serveur (0 vCPU, celui des seules exigences) est refusé : le résultat serait faux.

    uv run scripts/footprint.py empreinte.json [--out empreinte.md] | --schema
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, validate  # noqa: E402
from text_tools import beside  # noqa: E402

FACTORS = Path(__file__).resolve().parent.parent / "references" / "empreinte.json"
HOURS = 8760
POSTS = ("calcul", "memoire", "stockage", "reseau")
LABELS = {"calcul": "Calcul", "memoire": "Mémoire", "stockage": "Stockage", "reseau": "Réseau"}


def num(value: float, digits: int = 0) -> str:
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def estimate(option: dict, sizing: dict, factors: dict, errors: list[str]) -> dict | None:
    name = factors["aliases"].get(option["provider"], option["provider"])
    provider = factors["providers"].get(name) or factors["providers"]["autre"]
    country = option.get("country", "FR")
    grid = option.get("grid") or (factors["grid_kg_per_kwh"].get(country) or {}).get("value")
    if grid is None:
        errors.append(f"{option['id']} : pays {country} sans intensité carbone connue "
                      f"(connus : {', '.join(factors['grid_kg_per_kwh'])}) ; donner grid et basis")
        return None
    pue = option.get("pue") or provider["pue"]
    usage = option.get("cpu_utilization", factors["cpu_utilization"] * 100) / 100
    watts = provider["min_watts"] + usage * (provider["max_watts"] - provider["min_watts"])
    vcpu = sum(c.get("vcpu", 0) for c in sizing.get("components", []))
    ram = sum(c.get("ram_gb", 0) for c in sizing.get("components", []))
    ssd_tb = (sizing.get("data_gb", 0) + sizing.get("backup_gb", 0)) / 1000
    hdd_tb = sizing.get("files_gb", 0) / 1000
    rep = factors["storage_replication"]
    kwh = {"calcul": vcpu * HOURS * watts / 1000,
           "memoire": ram * HOURS * factors["memory_kwh_per_gb_hour"],
           "stockage": (ssd_tb * factors["ssd_wh_per_tb_hour"] + hdd_tb * factors["hdd_wh_per_tb_hour"]) * rep * HOURS / 1000,
           "reseau": sizing.get("egress_gb_month", 0) * 12 * factors["network_kwh_per_gb"]}
    kwh = {k: v * pue for k, v in kwh.items()}
    total = sum(kwh.values())
    requests = sizing.get("requests_per_month", 0) * 12
    return {"id": option["id"], "name": option.get("name", option["id"]), "provider": option["provider"],
            "country": country, "pue": pue, "grid": grid, "vcpu": vcpu, "ram_gb": ram,
            "kwh": {k: round(v, 1) for k, v in kwh.items()}, "kwh_total": round(total, 1),
            "co2_kg": round(total * grid, 1), "g_per_1000_requests": round(total * grid * 1e6 / requests, 3) if requests else None,
            "basis": option.get("basis")}


def render(title: str, rows: list[dict], factors: dict) -> str:
    best = min(rows, key=lambda r: r["co2_kg"])
    out = [f"# Empreinte carbone des options : {title}", "",
           "> [!summary] " + ("Option la plus sobre" if len(rows) > 1 else "Empreinte estimée"),
           f"> {best['name']} : {num(best['co2_kg'])} kg CO2e et {num(best['kwh_total'])} kWh par an "
           "(utilisation seule, fabrication du matériel non comptée).", "",
           "| Option | Hébergeur | Pays | kWh par an | kg CO2e par an | g CO2e pour 1 000 requêtes | Écart |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in sorted(rows, key=lambda r: r["co2_kg"]):
        gap = "référence" if r is best else (f"+{num((r['co2_kg'] / best['co2_kg'] - 1) * 100)} %"
                                             if best["co2_kg"] else "–")
        per = num(r["g_per_1000_requests"], 2) if r["g_per_1000_requests"] is not None else "–"
        out.append(f"| {r['name']} | {r['provider']} | {r['country']} | {num(r['kwh_total'])} | {num(r['co2_kg'])} | "
                   f"{per} | {gap} |")
    out += ["", "## Énergie par poste (kWh par an, PUE compris)", "",
            "| Option | " + " | ".join(LABELS[p] for p in POSTS) + " | PUE | kg CO2e par kWh |",
            "| --- | " + " | ".join("---" for _ in POSTS) + " | --- | --- |"]
    for r in rows:
        out.append(f"| {r['name']} | " + " | ".join(num(r["kwh"][p]) for p in POSTS) +
                   f" | {num(r['pue'], 3)} | {num(r['grid'], 4)} |")
    out += ["", "## Méthode", "", factors["_source"]]
    out += [f"- {r['name']} : {r['basis']}" for r in rows if r.get("basis")]
    return "\n".join(out) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="options à comparer (empreinte.json)")
    parser.add_argument("--out", type=Path, help="livrable (défaut : <nom>.md à côté du .json)")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la description, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description attendue (empreinte.json)")
    report = {"input": str(args.spec), "options": [], "best": None, "output": None, "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]

    def done() -> int:
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{args.spec} illisible : {error}")
        return done()
    errors += validate(spec, __file__)
    if errors:
        return done()
    factors = json.loads(FACTORS.read_text(encoding="utf-8"))
    rows, ids = [], set()
    for option in spec["options"]:
        if option["id"] in ids:
            errors.append(f"{option['id']} : option en double")
            continue
        ids.add(option["id"])
        if (option.get("pue") or option.get("grid") or "cpu_utilization" in option) and not option.get("basis"):
            errors.append(f"{option['id']} : pue, grid ou cpu_utilization propres sans source (basis)")
        known = option["provider"] in factors["providers"] or option["provider"] in factors["aliases"]
        if not known and not option.get("pue"):
            warnings.append(f"{option['id']} : PUE par défaut de 1,5 ; donner celui publié par l'hébergeur (pue, basis)")
        path = (args.spec.parent / option["sizing"]).resolve()
        try:
            sizing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            errors.append(f"{option['id']} : dimensionnement {option['sizing']} illisible "
                          f"({error.strerror if isinstance(error, OSError) else error})")
            continue
        if not isinstance(sizing, dict) or not isinstance(sizing.get("components"), list):
            errors.append(f"{option['id']} : {option['sizing']} n'est pas un résultat de size_build.py (components)")
            continue
        if not sum(c.get("vcpu", 0) for c in sizing["components"]):
            errors.append(f"{option['id']} : {option['sizing']} ne décrit aucun serveur (0 vCPU), l'empreinte serait presque "
                          "nulle à tort ; dimensionner les composants de l'option (size_build.py de capacity-sizing), "
                          "sinon ne pas donner d'empreinte (retirer empreinte.json)")
            continue
        row = estimate(option, sizing, factors, errors)
        if row:
            rows.append(row)
    if errors:
        return done()
    out = args.out or beside(args.spec.with_suffix(".md"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(spec["title"], rows, factors), encoding="utf-8", newline="\n")
    best = min(rows, key=lambda r: r["co2_kg"])
    report.update(options=[{"id": r["id"], "kwh": r["kwh_total"], "co2_kg": r["co2_kg"]} for r in rows],
                  best=best["id"], output=str(out))
    return done()


if __name__ == "__main__":
    sys.exit(main())
