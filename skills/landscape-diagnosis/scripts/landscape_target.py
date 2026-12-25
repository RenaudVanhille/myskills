# /// script
# requires-python = ">=3.10"
# ///
"""Applique à un SI existant les changements d'une cible, palier par palier, et refait le diagnostic.

La cible ne redécrit pas le SI : elle dit ce qui est retiré (et par quoi c'est repris), créé, changé, quelle
application fait foi et quels flux passent par la plateforme d'échange. Le script :

- reporte fonctions, flux et données d'une application retirée sur celle qui la remplace ;
- refuse un flux perdu, un remplaçant qui arrive après le retrait, une référence absente à un palier ;
- compare les constats de la cible à ceux de l'existant (réglés, restants, nouveaux), à chaque palier ;
- contrôle les règles d'urbanisme retenues, et signale un choix contraire à l'orientation TIME.

Écrit <nom>.md, <nom>.csv (sort de chaque application), <nom>.waves.json (paliers, repris par
transition-roadmap) et, avec --pos, le plan d'occupation des sols de la transformation pour pos_build.py.

    uv run scripts/landscape_target.py CIBLE.json [--out-dir DOSSIER] [--pos POS.json] [--today AAAA-MM-JJ] [--strict] | --schema
"""

import argparse
import copy
import csv
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import landscape as si  # noqa: E402
from spec_schema import check, input_schema, print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, from_data, near  # noqa: E402

RISKS = {"faible": "faible", "moyen": "moyen", "eleve": "élevé"}
FATES = {"conserver": "Conserver", "evoluer": "Faire évoluer", "remplacer": "Remplacer", "retirer": "Retirer",
         "creer": "Créer"}
# Sort -> statut de pos_build.py (conserver garde celui de l'existant).
POS_STATUS = {"evoluer": "a-faire-evoluer", "remplacer": "a-remplacer", "retirer": "a-remplacer", "creer": "nouvelle"}


def check_moves(base: dict, delta: dict, errors: list[str], warnings: list[str]) -> int:
    """Cohérence des changements entre eux et avec l'existant ; rend le nombre de paliers."""
    apps = si.by_id(base["applications"])
    added = {m["app"]["id"]: m for m in delta.get("add", [])}
    retired = {m["app"]: m for m in delta.get("retire", [])}
    changed = {m["app"]: m for m in delta.get("change", [])}
    everything = {**apps, **{i: m["app"] for i, m in added.items()}}
    for key in ("retire", "change"):
        ids = [m["app"] for m in delta.get(key, [])]
        errors += [f"{key} : {i} cité deux fois" for i in sorted({i for i in ids if ids.count(i) > 1})]
        errors += [f"{key}/{i} : application inconnue de l'existant{near(i, apps)}" for i in ids if i not in apps]
    errors += [f"add/{i} : identifiant déjà pris dans l'existant" for i in added if i in apps]
    for aid, move in changed.items():
        if aid in retired and retired[aid]["step"] <= move["step"]:
            errors.append(f"change/{aid} : changée au palier {move['step']}, déjà retirée au palier {retired[aid]['step']}")
    for aid, move in retired.items():
        heir = move.get("replaced_by")
        if heir is None:
            continue
        if heir not in everything or heir == aid:
            errors.append(f"retire/{aid}/replaced_by : application inconnue « {heir} »{near(heir, everything)}")
        elif heir in added and added[heir]["step"] > move["step"]:
            errors.append(f"retire/{aid} : retirée au palier {move['step']}, avant l'arrivée de {heir} "
                          f"au palier {added[heir]['step']}")
        elif heir in changed and changed[heir]["step"] > move["step"]:
            warnings.append(f"retire/{aid} : reprise par {heir} au palier {move['step']}, avant que {heir} évolue "
                            f"(palier {changed[heir]['step']})")
        chain, current = [aid], heir
        while current in retired and current not in chain:
            chain.append(current)
            current = retired[current].get("replaced_by")
        if current in chain:
            errors.append(f"retire : remplacements en cycle ({' -> '.join([*chain, current])})")
    functions = si.by_id(base.get("functions")) | si.by_id(delta.get("functions"))
    for aid, move in retired.items():
        errors += [f"retire/{aid}/drop_functions : fonction inconnue « {f} »{near(f, functions)}"
                   for f in move.get("drop_functions", []) if f not in functions]
    steps = {m["step"] for key in ("retire", "add", "change") for m in delta.get(key, [])}
    last = max(steps, default=0)
    if not steps:
        errors.append("aucun changement : retire, add ou change attendu")
    empty = sorted(set(range(1, last + 1)) - steps)
    if empty:
        errors.append(f"palier {', '.join(map(str, empty))} sans application créée, changée ou retirée : renuméroter")
    flows = {f["id"] for f in base.get("flows", []) + delta.get("flows_add", [])}
    for key in ("masters", "flows_remove", "flows_change", "flows_add"):
        for move in delta.get(key, []):
            if move.get("step", last) > last:
                errors.append(f"{key} : palier {move['step']} après le dernier ({last})")
            wanted = move.get("flows", [])
            errors += [f"{key} : flux inconnu « {f} »{near(f, flows)}" for f in wanted
                       if wanted != "inter-zones" and f not in flows]
    data = si.by_id(base.get("data")) | si.by_id(delta.get("data_add"))
    errors += [f"masters : donnée inconnue « {m['data']} »{near(m['data'], data)}"
               for m in delta.get("masters", []) if m["data"] not in data]
    return last


def heir_of(app: str, retired: dict) -> str | None:
    """Application qui reprend le rôle de app au palier considéré ; None si personne ne la remplace."""
    while app in retired:
        app = retired[app].get("replaced_by")
    return app


def apply(base: dict, delta: dict, step: int, last: int, errors: list[str]) -> dict:
    """SI obtenu à la fin du palier ; un changement de données ou de flux sans palier arrive au dernier."""
    spec = copy.deepcopy(base)

    def due(key: str) -> list[dict]:
        return [m for m in delta.get(key, []) if m.get("step", last) <= step]

    def without_step(move: dict) -> dict:
        return {k: v for k, v in copy.deepcopy(move).items() if k not in ("step", "why")}

    for key, source in (("functions", "functions"), ("data", "data_add")):
        spec[key] = spec.get(key, []) + copy.deepcopy(delta.get(source, []))
    apps = si.by_id(spec["applications"]) | {m["app"]["id"]: copy.deepcopy(m["app"]) for m in due("add")}
    for move in due("change"):
        apps[move["app"]].update(copy.deepcopy(move.get("set", {})))
    retired = {m["app"]: m for m in due("retire")}
    for aid, move in retired.items():
        heir = heir_of(aid, retired)
        if heir:
            kept = [f for f in apps[aid].get("functions", []) if f not in move.get("drop_functions", [])]
            merged = list(dict.fromkeys(apps[heir].get("functions", []) + kept))
            if merged:
                apps[heir]["functions"] = merged
    # Une fonction abandonnée que plus personne n'assure n'est pas un manque de la cible.
    dropped = {f for m in retired.values() for f in m.get("drop_functions", [])}
    dropped -= {f for i, a in apps.items() if i not in retired for f in a.get("functions", [])}
    spec["functions"] = [f for f in spec["functions"] if f["id"] not in dropped]
    removed = {f for m in due("flows_remove") for f in m["flows"]}
    flows = []
    for flow in spec.get("flows", []) + [without_step(f) for f in due("flows_add")]:
        if flow["id"] in removed:
            continue
        ends = {k: heir_of(flow[k], retired) for k in ("from", "to", "via") if flow.get(k)}
        if ends["to"] is None:
            continue  # plus de destinataire : le flux s'arrête avec lui
        lost = next((k for k, v in ends.items() if v is None), None)
        if lost:
            errors.append(f"palier {step} : {flow['id']} perd {flow[lost]}, retirée sans remplaçante ; donner "
                          f"replaced_by ou retirer le flux (flows_remove) si {flow['to']} s'en passe")
            continue
        if ends["from"] != ends["to"]:
            flows.append({**flow, **ends})
    for item in spec["data"]:
        master = heir_of(item["master"], retired) if item.get("master") else None
        writers = list(dict.fromkeys(w for w in (heir_of(w, retired) for w in item.get("writers", [])) if w))
        for key, value in (("master", master), ("writers", writers)):
            item.pop(key, None)
            if value:
                item[key] = value
    for move in due("masters"):
        item = next(d for d in spec["data"] if d["id"] == move["data"])
        item["master"] = heir_of(move["app"], retired) or move["app"]
        item["writers"] = move.get("writers", [])
    spec["applications"] = [a for i, a in apps.items() if i not in retired]
    spec["flows"] = flows
    if errors:
        return spec
    for move in due("flows_change"):
        zones = {f["id"] for f in si.direct_between_zones(spec)} if move["flows"] == "inter-zones" else set(move["flows"])
        for flow in spec["flows"]:
            if flow["id"] in zones:
                flow.update({k: move[k] for k in ("via", "mode") if k in move})
                if flow.get("via") in (flow["from"], flow["to"]):
                    del flow["via"]
    # Deux flux devenus identiques après un remplacement n'en font plus qu'un.
    unique: dict[tuple, dict] = {}
    for flow in spec["flows"]:
        kept = unique.setdefault((flow["from"], flow["to"], flow.get("mode"), flow.get("via")), flow)
        if kept is not flow and flow.get("data"):
            kept["data"] = list(dict.fromkeys(kept.get("data", []) + flow["data"]))
    spec["flows"] = list(unique.values())
    si.check_references(spec, errors, f"palier {step} : ")
    return spec


def fates(base: dict, delta: dict) -> list[dict]:
    """Sort de chaque application de l'existant, puis applications créées."""
    moves = {m["app"]: ("change", m) for m in delta.get("change", [])}
    moves |= {m["app"]: ("retire", m) for m in delta.get("retire", [])}
    rows = []
    for app in base["applications"]:
        kind, move = moves.get(app["id"], (None, {}))
        fate = "conserver" if kind is None else "evoluer" if kind == "change" else \
            "remplacer" if move.get("replaced_by") else "retirer"
        rows.append({"app": app, "fate": fate, "move": move, "time": si.orientation(app)})
    return rows + [{"app": m["app"], "fate": "creer", "move": m, "time": None} for m in delta.get("add", [])]


def against_time(rows: list[dict]) -> list[str]:
    """Choix contraires à l'orientation du diagnostic, à justifier devant l'utilisateur."""
    odd = {"eliminer": ("conserver",), "investir": ("remplacer", "retirer"), "moderniser": ("conserver",)}
    return [f"{r['app']['id']} {r['app']['name']} : « {FATES[r['fate']].lower()} » alors que le diagnostic oriente vers "
            f"« {si.TIME_LABELS[r['time']].lower()} », à justifier" for r in rows if r["fate"] in odd.get(r["time"], ())]


def compare(before: list[dict], after: list[dict]) -> dict[str, list[dict]]:
    old, new = {(f["rule"], f["on"]): f for f in before}, {(f["rule"], f["on"]): f for f in after}
    return {"resolved": [f for k, f in old.items() if k not in new],
            "remaining": [f for k, f in new.items() if k in old], "new": [f for k, f in new.items() if k not in old]}


def step_moves(delta: dict, step: int) -> list[dict]:
    """Applications touchées par un palier : créées, changées, puis retirées."""
    rows = []
    for key, fate in (("add", "creer"), ("change", "evoluer"), ("retire", "retirer")):
        for m in delta.get(key, []):
            if m["step"] == step:
                app = m["app"] if key == "add" else None
                rows.append({"id": app["id"] if app else m["app"], "fate":
                             "remplacer" if m.get("replaced_by") else fate, "effort": m["effort"]})
    return rows


def render(delta: dict, base: dict, rows: list[dict], steps: list[dict], diff: dict, rules: list[dict],
           axes: dict) -> str:
    first, final = steps[0], steps[-1]
    every = si.by_id(base["applications"]) | {m["app"]["id"]: m["app"] for m in delta.get("add", [])}
    totals = {f: sum(r["fate"] == f for r in rows) for f in FATES}
    lines = [f"# SI cible : {delta['title']}", "",
             f"{first['applications']} applications aujourd'hui, {final['applications']} à la cible : "
             + ", ".join(f"{FATES[f].lower()} {n}" for f, n in totals.items() if n) + ".",
             f"{len(diff['resolved'])} constats du diagnostic réglés, {len(diff['remaining'])} restants, "
             f"{len(diff['new'])} nouveaux."]
    weak = [si.AXES[a].lower() for a, item in axes.items() if item["verdict"] != "concluant"]
    if weak:
        lines += ["", "> [!warning] Conclusion partielle",
                  f"> L'inventaire de l'existant ne permet pas de conclure sur : {', '.join(weak)}."]
    if rules:
        lines += ["", "## Règles d'urbanisme", "", "| Id | Règle | Pourquoi | Dans la cible |", "| --- | --- | --- | --- |"]
        lines += [f"| {r['id']} | {cell(r['rule'])} | {cell(r.get('why', ''))} | {r['status']} |" for r in rules]
    lines += ["", "## Paliers", "", "| Palier | Changements | Applications | Constats ouverts (haute / tous) | Coût annuel connu |",
              "| --- | --- | --- | --- | --- |"]
    names = {s["step"]: s["name"] for s in delta.get("steps", [])}
    for s in steps:
        label = "Existant" if s["step"] == 0 else f"{s['step']}. {names.get(s['step'], '')}".rstrip(". ") \
            if s["step"] in names else str(s["step"])
        moves = "; ".join(f"{FATES[m['fate']].lower()} {every[m['id']]['name']} ({m['effort']})"
                          for m in step_moves(delta, s["step"])) if s["step"] else ""
        price = f"{si.euros(s['annual_cost'])} ({s['costed']} applications sur {s['applications']})" if s["costed"] else "non renseigné"
        lines.append(f"| {cell(label)} | {cell(moves)} | {s['applications']} | {s['high']} / {s['open']} | {price} |")
    lines += ["", "## Sort de chaque application", "",
              "| Application | Sort | Palier | Reprise par | Effort | Risque | Pourquoi |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        m = r["move"]
        heir = every[m["replaced_by"]]["name"] if m.get("replaced_by") else ""
        lines.append(f"| {cell(r['app']['name'])} | {FATES[r['fate']]} | {m.get('step', '')} | {cell(heir)} | "
                     f"{m.get('effort', '')} | {RISKS.get(m.get('risk'), '')} | {cell(m.get('why', ''))} |")
    for key, title in (("new", "Constats nouveaux, créés par la cible"), ("remaining", "Constats restants"),
                       ("resolved", "Constats réglés")):
        if diff[key]:
            lines += ["", f"## {title}", ""]
            lines += [f"- {f['rule']} ({f['severity']}) : {f['text']}"
                      + (f" ; accepté : {f['accepted']}" if f.get("accepted") else "") for f in diff[key]]
    return "\n".join(lines) + "\n"


def write_data(delta: dict, rows: list[dict], last: int, folder: Path, name: str) -> list[str]:
    path = folder / f"{name}.csv"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["id", "application", "sort", "palier", "reprise_par", "effort", "risque", "pourquoi"])
        for r in rows:
            m = r["move"]
            writer.writerow([r["app"]["id"], r["app"]["name"], r["fate"], m.get("step", ""), m.get("replaced_by", ""),
                             m.get("effort", ""), m.get("risk", ""), m.get("why", "")])
    labels = {r["app"]["id"]: r["app"]["name"] for r in rows}
    waves = {"title": delta["title"], "source": f"{name}.json", "waves": [
        {"id": f"P{s}", "applications": [{"id": m["id"], "name": labels[m["id"]], "strategy": m["fate"],
                                           "effort": m["effort"]} for m in step_moves(delta, s)]}
        for s in range(1, last + 1)]}
    plan = folder / f"{name}.waves.json"
    plan.write_text(json.dumps(waves, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return [str(path), str(plan)]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description CIBLE.json")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--pos", type=Path, help="écrit aussi le POS de la transformation, pour pos_build.py")
    parser.add_argument("--today", help="date de référence des fins de support (défaut : aujourd'hui)")
    parser.add_argument("--strict", action="store_true",
                        help="code 1 si la cible garde un constat ouvert de gravité haute ou enfreint une règle")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description JSON attendue")
    errors: list[str] = []
    warnings: list[str] = []
    report = {"input": str(args.spec), "outputs": [], "errors": errors, "warnings": warnings}

    def finish() -> int:
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0

    try:
        today = date.fromisoformat(args.today) if args.today else date.today()
    except ValueError:
        errors.append(f"--today : date invalide « {args.today} » (AAAA-MM-JJ)")
    # Descriptions validées contre les schémas du contract.json avant tout traitement : la cible, puis l'existant.
    delta, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return finish()
    source = from_data(args.spec.resolve().parent, delta["base"])
    builder = Path(__file__).with_name("landscape_build.py")
    try:
        base = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"base : {delta['base']} illisible ({error})")
        return finish()
    errors += [f"base : {e}" for e in check(base, input_schema(builder))[:10]]
    if not errors:
        si.check_references(base, errors, "base : ")
    if errors:
        return finish()
    last = check_moves(base, delta, errors, warnings)
    if errors:
        return finish()

    start = si.diagnose(base, today)
    diagnosis, target, steps = start, base, []
    for step in range(last + 1):
        if step:
            target = apply(base, delta, step, last, errors)
            if errors:
                return finish()
            if step == last:
                target["accepted"] = base.get("accepted", []) + delta.get("accepted", [])
            diagnosis = si.diagnose(target, today)
        amount, costed = si.cost(target)
        steps.append({"step": step, "applications": len(target["applications"]), "open": len(diagnosis["open"]),
                      "high": si.count_open(diagnosis)["haute"], "annual_cost": amount, "costed": costed})
    si.diagnose({**target, "accepted": delta.get("accepted", [])}, today, warnings)

    diff = compare(start["findings"], diagnosis["findings"])
    rules = []
    for rule in delta.get("principles", []):
        hits = [f for f in diagnosis["findings"] if f["rule"] in rule.get("checks", [])]
        opened = sum(not f.get("accepted") for f in hits)
        status = "à contrôler en revue" if not rule.get("checks") else f"enfreinte ({opened})" if opened else \
            f"respectée, {len(hits)} dérogation(s)" if hits else "respectée"
        rules.append({**rule, "status": status, "broken": bool(opened)})
    rows = fates(base, delta)
    warnings += against_time(rows)
    weak = [si.AXES[a].lower() for a, item in start["axes"].items() if item["verdict"] != "concluant"]
    if weak:
        warnings.append(f"inventaire de l'existant trop incomplet pour conclure sur : {', '.join(weak)}")

    unpriced = [r["app"]["id"] for r in rows if r["fate"] == "creer" and "annual_cost" not in r["app"]]
    if unpriced and si.cost(base)[1]:
        warnings.append(f"coût annuel absent pour {', '.join(unpriced)} : l'économie apparente est surestimée")

    name = args.spec.name.removesuffix(".json")
    folder = args.out_dir or args.spec.parent
    folder.mkdir(parents=True, exist_ok=True)
    out = beside(folder / f"{name}.md")
    out.write_text(render(delta, base, rows, steps, diff, rules, start["axes"]), encoding="utf-8", newline="\n")
    report["outputs"] += [str(out), *write_data(delta, rows, last, folder, name)]
    if args.pos:
        plan = si.pos(f"{delta['title']} : cible", [
            (r["app"], POS_STATUS.get(r["fate"]) or r["app"].get("status") or "en-place") for r in rows])
        args.pos.parent.mkdir(parents=True, exist_ok=True)
        args.pos.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        report["outputs"].append(str(args.pos))
    high = [f for f in diagnosis["open"] if f["severity"] == "haute"]
    broken = [r["id"] for r in rules if r["broken"]]
    report.update(fates={f: n for f in FATES if (n := sum(r["fate"] == f for r in rows))}, steps=steps,
                  findings={k: len(v) for k, v in diff.items()}, broken_rules=broken,
                  high=[f"{f['rule']} {f['on']} : {f['text']}" for f in high])
    if args.strict and (high or broken):
        errors.append(f"--strict : {len(high)} constat(s) ouvert(s) de gravité haute, "
                      f"{len(broken)} règle(s) enfreinte(s) dans la cible")
    return finish()


if __name__ == "__main__":
    sys.exit(main())
