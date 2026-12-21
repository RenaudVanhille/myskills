# /// script
# requires-python = ">=3.10"
# ///
"""Construit le registre des risques : exposition, matrice probabilité-impact et provision pour risques.

Le modèle décrit chaque risque (cause, conséquence, probabilité, impact en
jours ou en euros, réponse, propriétaire) dans `risques.json` ; le script, et
non le modèle :
- contrôle le registre : identifiants uniques, mesure d'atténuation et
  propriétaire pour une réponse autre qu'accepter, risque résiduel jamais
  plus grave que l'initial, références connues dans exigences.json (--requirements) ;
- calcule l'impact en euros (jours × taux journalier `rate` si l'impact est en
  jours), l'exposition (probabilité × impact) initiale et résiduelle ;
- range les risques dans la matrice 5 × 5 probabilité-impact ;
- calcule la provision pour risques des risques ouverts sur le résiduel :
  espérance, P50, P80 et P90 par simulation (graine fixe, résultat stable),
  plus le coût des mesures d'atténuation ; avec --totals (<nom>.totaux.json de
  solution-estimate) ou `build_cost`, en pourcentage du coût de réalisation,
  à reporter dans `contingency` du chiffrage ;
- écrit <nom>.md (synthèse, matrice, registre trié par exposition),
  <nom>.csv (relu) et <nom>.provision.json.

    uv run scripts/risk_build.py risques.json [--out-dir DOSSIER] [--requirements exigences.json]
        [--totals FICHIER.totaux.json] [--scenario ID] | --schema
"""

import argparse
import csv
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, validate  # noqa: E402
from text_tools import beside  # noqa: E402

LEVELS = {"tres-faible": 0.05, "faible": 0.15, "moyenne": 0.35, "forte": 0.6, "tres-forte": 0.85}
# Références d'un autre registre : clause du dépouillement (R-01), hypothèse, exclusion, prérequis ou question
# de l'offre (H-, E-, P-, Q-), décision du journal (D-), menace (M001).
OTHER_REFS = re.compile(r"^([RHEPQD]-|M)\d+$")
# Bandes de la matrice : probabilité (≤), impact en part du coût de réalisation (≤) sinon en euros.
P_BANDS = (0.1, 0.25, 0.5, 0.75, 1.0)
I_SHARE = (0.005, 0.01, 0.03, 0.08, float("inf"))
I_EUROS = (5_000, 20_000, 50_000, 150_000, float("inf"))
DRAWS = 20_000
SEED = 20261220
RESPONSES = {"eviter": "éviter", "reduire": "réduire", "transferer": "transférer", "accepter": "accepter"}
MAX_LISTED = 15


def probability(value) -> float:
    return LEVELS[value] if isinstance(value, str) else value / 100


def euros(impact: dict, rate: float | None) -> float | None:
    """Impact en euros : montant donné, plus jours × taux ; None si des jours sans taux."""
    cost = impact.get("cost", 0)
    if impact.get("days"):
        if rate is None:
            return None
        cost += impact["days"] * rate
    return float(cost)


def band(value: float, bands: tuple) -> int:
    return next(i for i, limit in enumerate(bands, 1) if value <= limit)


def pct(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def fmt(value: float, currency: str) -> str:
    return f"{value:,.0f}".replace(",", " ") + f" {currency}"


def simulate(risks: list[dict]) -> tuple[float, float, float]:
    """P50, P80, P90 du coût des risques ouverts (résiduel), tirage de Bernoulli par risque."""
    rng = random.Random(SEED)
    pairs = [(r["p_res"], r["eur_res"]) for r in risks]
    totals = sorted(sum(cost for p, cost in pairs if rng.random() < p) for _ in range(DRAWS))
    return tuple(totals[int(q * DRAWS) - 1] for q in (0.5, 0.8, 0.9))


def family(ref: str) -> str:
    return ref.partition("-")[0]


def assess(spec: dict, known: set[str] | None, errors: list[str], warnings: list[str]) -> list[dict]:
    rate = spec.get("rate")
    families = {family(ref) for ref in known or ()}
    seen, rows = set(), []
    for risk in spec["risks"]:
        rid = risk["id"]
        if rid in seen:
            errors.append(f"{rid} : identifiant en double")
        seen.add(rid)
        response = risk["response"]
        if response != "accepter" and not risk.get("mitigation"):
            errors.append(f"{rid} : réponse {RESPONSES[response]} sans mesure (mitigation)")
        if response != "accepter" and not risk.get("owner"):
            errors.append(f"{rid} : réponse {RESPONSES[response]} sans propriétaire (owner)")
        if not any(risk["impact"].get(k) for k in ("days", "cost")):
            errors.append(f"{rid} : impact vide (days ou cost attendu)")
            continue
        p0, i0 = probability(risk["probability"]), euros(risk["impact"], rate)
        residual = risk.get("residual") or {}
        p1 = probability(residual["probability"]) if "probability" in residual else p0
        i1 = euros(residual["impact"], rate) if "impact" in residual else i0
        if i0 is None or i1 is None:
            errors.append(f"{rid} : impact en jours sans taux journalier (rate)")
            continue
        if p1 > p0 or i1 > i0:
            errors.append(f"{rid} : risque résiduel plus grave que l'initial")
        response = risk["response"]
        if response != "accepter" and not residual:
            warnings.append(f"{rid} : mesure sans risque résiduel estimé : provision calculée sur l'initial")
        if response == "accepter" and risk.get("status") != "clos" and not risk.get("why"):
            warnings.append(f"{rid} : risque accepté sans raison (why)")
        if known is not None:
            for ref in risk.get("refs", []):
                # Une clause R-01 ou une hypothèse H-01 ne vient pas du catalogue : non vérifiée ici.
                if ref not in known and not (OTHER_REFS.match(ref) and family(ref) not in families):
                    errors.append(f"{rid} : référence {ref} absente d'exigences.json")
        mitigation = euros(risk.get("mitigation_cost") or {}, rate)
        if mitigation is None:
            errors.append(f"{rid} : coût de la mesure en jours sans taux journalier (rate)")
            mitigation = 0.0
        rows.append({**risk, "p0": p0, "eur0": i0, "p_res": p1, "eur_res": i1, "exp0": p0 * i0,
                     "exp_res": p1 * i1, "mitigation_eur": mitigation})
    return rows


def matrix(rows: list[dict], build: float | None) -> list[list[list[str]]]:
    grid = [[[] for _ in range(5)] for _ in range(5)]
    for r in rows:
        if r.get("status") == "clos":
            continue
        impact = band(r["eur_res"] / build, I_SHARE) if build else band(r["eur_res"], I_EUROS)
        grid[band(r["p_res"], P_BANDS) - 1][impact - 1].append(r["id"])
    return grid


def render(spec: dict, rows: list[dict], grid, provision: dict) -> str:
    cur = spec.get("currency", "€")
    out = [f"# Registre des risques : {spec['title']}", ""]
    ordered = sorted(rows, key=lambda r: -r["exp_res"])
    top = [r for r in ordered if r.get("status") != "clos"][:3]
    out += ["> [!summary] Provision pour risques",
            f"> {fmt(provision['p80'], cur)} au seuil de 80 % (espérance {fmt(provision['expected'], cur)}), "
            f"plus {fmt(provision['mitigation'], cur)} de mesures d'atténuation."]
    if provision.get("percent") is not None:
        out.append(f"> Soit {pct(provision['percent'])} % du coût de réalisation hors provision ({fmt(provision['build'], cur)}) : "
                   "valeur de `contingency` du chiffrage.")
    out.append("")
    if top:
        out += ["Risques les plus exposés après mesures : " + ", ".join(f"{r['id']} {r['title']}" for r in top) + ".", ""]
    out += ["## Matrice probabilité-impact (risque résiduel)", "",
            "| Probabilité \\ Impact | 1 négligeable | 2 faible | 3 moyen | 4 fort | 5 critique |",
            "| --- | --- | --- | --- | --- | --- |"]
    names = ("1 rare", "2 peu probable", "3 possible", "4 probable", "5 quasi certain")
    for i in range(4, -1, -1):
        out.append(f"| {names[i]} | " + " | ".join(", ".join(c) or " " for c in grid[i]) + " |")
    out += ["", "## Registre", "",
            "| Risque | Catégorie | Probabilité | Impact | Exposition | Réponse | Mesure | Propriétaire | Résiduel |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in ordered:
        title = f"{r['id']} {r['title']}" + (" (clos)" if r.get("status") == "clos" else "")
        cause = f" : {r['cause']} → {r['consequence']}" if r.get("cause") and r.get("consequence") else ""
        out.append(f"| {title}{cause} | {r['category']} | {r['p0'] * 100:.0f} % | {fmt(r['eur0'], cur)} | "
                   f"{fmt(r['exp0'], cur)} | {RESPONSES[r['response']]} | {r.get('mitigation') or r.get('why') or ''} | "
                   f"{r.get('owner', '')} | {fmt(r['exp_res'], cur)} |")
    out += ["", f"Provision calculée sur {provision['open']} risque(s) ouvert(s), résiduel, par {DRAWS} tirages "
            "(graine fixe) : P50 " + fmt(provision["p50"], cur) + ", P80 " + fmt(provision["p80"], cur) +
            ", P90 " + fmt(provision["p90"], cur) + "."]
    return "\n".join(out).replace("|  |", "| |") + "\n"


def write_csv(path: Path, rows: list[dict], errors: list[str]) -> None:
    header = ["id", "title", "category", "probability", "impact", "exposure", "response", "owner",
              "residual_probability", "residual_impact", "residual_exposure", "status"]
    lines = [[r["id"], r["title"], r["category"], f"{r['p0']:.2f}", f"{r['eur0']:.0f}", f"{r['exp0']:.0f}",
              r["response"], r.get("owner", ""), f"{r['p_res']:.2f}", f"{r['eur_res']:.0f}", f"{r['exp_res']:.0f}",
              r.get("status", "ouvert")] for r in rows]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows([header] + lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != [header] + lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="registre des risques (risques.json)")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--requirements", type=Path, help="exigences.json : références des risques vérifiées")
    parser.add_argument("--totals", type=Path, help="<nom>.totaux.json de solution-estimate : coût de réalisation")
    parser.add_argument("--scenario", help="hypothèse des totaux (défaut : la première)")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la description, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("registre des risques attendu (risques.json)")
    report = {"input": str(args.spec), "risks": 0, "open": 0, "expected": None, "p80": None, "percent": None,
              "outputs": [], "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]

    def done() -> int:
        errors[MAX_LISTED:] = [f"... et {len(errors) - MAX_LISTED} autres"] if len(errors) > MAX_LISTED else []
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
    known = None
    if args.requirements:
        try:
            data = json.loads(args.requirements.read_text(encoding="utf-8"))
            known = {r["id"] for r in data.get("requirements", []) if "id" in r}
        except (OSError, ValueError, AttributeError) as error:
            errors.append(f"{args.requirements} illisible : {error}")
            return done()
    build = spec.get("build_cost")
    if args.totals and "*" in args.totals.name:  # motif sans fichier (journal.py check) : chiffrage sans montants
        args.totals = None
    if args.totals:
        try:
            scenarios = json.loads(args.totals.read_text(encoding="utf-8"))["scenarios"]
            wanted = args.scenario or spec.get("scenario")
            chosen = next((s for s in scenarios if s["id"] == wanted), None) if wanted else scenarios[0]
            if chosen is None:
                errors.append(f"hypothèse {wanted} (scenario) absente de {args.totals.name} "
                              f"(connus : {', '.join(s['id'] for s in scenarios)})")
                return done()
            # Le total porte déjà la provision du chiffrage : le pourcentage se calcule sans elle.
            build = chosen["build"] - chosen.get("contingency", 0)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            errors.append(f"{args.totals} : totaux de estimate_build.py attendus ({error})")
            return done()
    rows = assess(spec, known, errors, warnings)
    if errors:
        return done()
    active = [r for r in rows if r.get("status") != "clos"]
    p50, p80, p90 = simulate(active) if active else (0.0, 0.0, 0.0)
    provision = {"currency": spec.get("currency", "€"), "open": len(active),
                 "expected": round(sum(r["exp_res"] for r in active), 2), "p50": p50, "p80": p80, "p90": p90,
                 "mitigation": round(sum(r["mitigation_eur"] for r in active), 2), "build": build,
                 "percent": round(p80 / build * 100, 2) if build else None, "draws": DRAWS, "seed": SEED}
    if provision["percent"] is not None and provision["percent"] > 25:
        warnings.append(f"provision de {pct(provision['percent'])} % du coût de réalisation : "
                        "revoir les risques majeurs ou le périmètre")
    if build is None:
        warnings.append("provision en euros seulement : --totals ou build_cost pour le pourcentage du chiffrage")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.spec.stem
    md, csv_path, prov = beside(out_dir / f"{stem}.md"), out_dir / f"{stem}.csv", out_dir / f"{stem}.provision.json"
    md.write_text(render(spec, rows, matrix(rows, build), provision), encoding="utf-8", newline="\n")
    write_csv(csv_path, rows, errors)
    prov.write_text(json.dumps(provision, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report.update({"risks": len(rows), "open": len(active), "expected": provision["expected"], "p80": p80,
                   "percent": provision["percent"], "outputs": [str(md), str(csv_path), str(prov)]})
    return done()


if __name__ == "__main__":
    sys.exit(main())
