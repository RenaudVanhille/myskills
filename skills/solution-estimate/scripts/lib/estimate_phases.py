"""Chiffrage par phase de livraison (Phase 1, Phase 2...) : la réalisation répartie entre les phases.

Facultatif : seulement si le chiffrage cite ses phases (`releases` : phases.json de phases_build.py,
requirements-catalog). Rattachement d'une tâche, dans cet ordre : sa phase donnée (`release`), sinon les
phases de ses exigences (celles de la tâche et de son composant), au prorata du nombre d'exigences. Une tâche
sans exigence ni phase (cadrage, recette, mise en production...) est partagée, comme le pilotage, la
provision et le coût IA : répartis au prorata de la charge propre de chaque phase. Pour chaque hypothèse de
production, la somme des phases redonne la réalisation : contrôlé ici, puis à la relecture de
<nom>.phases.json (planning de transition-roadmap).
"""
from __future__ import annotations

import json
from pathlib import Path

from estimate_common import PHASES, days, hint, money, pct
from estimate_journeys import _spread
from text_tools import cell


def load(base: Path, spec: dict, load_json, errors: list[str], warnings: list[str]) -> dict | None:
    """phases.json cité par releases, validé contre le schéma de phases_build.py ; None sans phases."""
    if not spec.get("releases"):
        if any(t.get("release") for t in spec["work"]):
            errors.append("work : release donné sans releases (phases.json de phases_build.py) dans le chiffrage")
        return None
    return load_json(base, spec["releases"], "releases", "requirements-catalog", "phases_build.py", errors, warnings)


def links(spec: dict, phases: dict, comps: dict, errors: list[str]) -> dict[str, dict[str, float]]:
    """Part de chaque tâche par phase ; {} : tâche partagée."""
    ids = [r["id"] for r in phases["releases"]]
    of = {ref: r["id"] for r in phases["releases"] for ref in r["refs"]}
    out = {}
    for index, task in enumerate(spec["work"]):
        if task.get("release"):
            if task["release"] not in ids:
                errors.append(f"work/{index} ({task['id']})/release : phase inconnue « {task['release']} »"
                              f"{hint(task['release'], ids)}")
            out[task["id"]] = {task["release"]: 1.0}
            continue
        refs = set(task.get("refs", [])) | set(comps.get(task.get("component"), {}).get("refs", []))
        weights: dict[str, float] = {}
        for ref in refs:
            if ref in of:
                weights[of[ref]] = weights.get(of[ref], 0.0) + 1
        total = sum(weights.values())
        out[task["id"]] = {k: v / total for k, v in weights.items()} if total else {}
    return out


def allocate(spec: dict, found: dict, phases: dict | None, option: dict, errors: list[str],
             warnings: list[str]) -> dict | None:
    """Vue par phase de chaque hypothèse ; None sans phases ou en cas d'erreur."""
    if not phases:
        return None
    comps = {c["id"]: c for c in option["components"]}
    shares = links(spec, phases, comps, errors)
    if errors:
        return None
    ids = [r["id"] for r in phases["releases"]]
    tasks = {w["id"]: w for w in spec["work"]}
    for rid in ids:
        if not any(rid in s for s in shares.values()):
            warnings.append(f"phase {rid} sans tâche propre : elle ne reçoit que des postes partagés ; donner "
                            "release aux tâches qui la livrent")
    priced = spec.get("rates") is not None
    totals, per = [], {r: [] for r in ids}
    shared_part = 0.0
    for s_index, scen in enumerate(found["scenarios"]):
        direct = {r: [0.0, 0.0] for r in ids}
        for row in scen["rows"]:
            if row["type"] == "lot":
                for rid, share in shares.get(row["id"], {}).items():
                    direct[rid][0] += row["days"] * share
                    direct[rid][1] += row["cost"] * share
        build = scen["build"]
        own_days = sum(v[0] for v in direct.values())
        own_cost = sum(v[1] for v in direct.values())
        base = [own_days or 1.0, own_cost or own_days or 1.0]
        key = {r: (direct[r][0] / base[0] if own_days else 1 / len(ids),
                   (direct[r][1] / own_cost if own_cost else direct[r][0] / base[0] if own_days else 1 / len(ids)))
               for r in ids}
        span = [direct[r][0] + key[r][0] * (build["days"] - own_days) for r in ids]
        cost = [direct[r][1] + key[r][1] * (build["cost"] - own_cost) for r in ids]
        if s_index == 0:
            shared_part = 1 - (own_cost / build["cost"] if priced and build["cost"] else
                               own_days / build["days"] if build["days"] else 1)
        days_r, cost_r = _spread(span, build["days"], 0.1), _spread(cost, build["cost"], 1)
        totals.append({"id": scen["id"], "name": scen["name"], "days": build["days"], "cost": build["cost"]})
        for n, rid in enumerate(ids):
            per[rid].append({"id": scen["id"], "days": days_r[n], "cost": cost_r[n],
                             "own_days": round(direct[rid][0], 1),
                             "share": round(cost_r[n] / build["cost"], 3) if priced and build["cost"] else
                             round(days_r[n] / build["days"], 3) if build["days"] else 0.0})
    view = {"title": spec.get("title") or "Chiffrage", "option": option["id"],
            "currency": spec.get("currency", "€") if priced else None, "scenarios": totals,
            "shared": round(shared_part, 3), "phases": []}
    for order, rel in enumerate(phases["releases"], 1):
        own = [{"id": t, "name": tasks[t]["name"], "activity": tasks[t]["phase"], "share": round(s[rel["id"]], 3)}
               for t, s in shares.items() if rel["id"] in s]
        view["phases"].append({"id": rel["id"], "name": rel["name"], "order": order,
                               **({"goal": rel["goal"]} if rel.get("goal") else {}),
                               **({"target": rel["target"]} if rel.get("target") else {}),
                               "refs": rel["refs"], "tasks": own, "scenarios": per[rel["id"]]})
    view["shared_tasks"] = [{"id": t, "name": tasks[t]["name"], "activity": tasks[t]["phase"]}
                            for t, s in shares.items() if not s]
    errors += sums(view, "phases")
    return None if errors else view


def sums(view: dict, name: str) -> list[str]:
    """La somme des phases redonne la réalisation de chaque hypothèse."""
    errors = []
    for index, total in enumerate(view["scenarios"]):
        got = [p["scenarios"][index] for p in view["phases"]]
        cost, span = sum(x["cost"] for x in got), round(sum(x["days"] for x in got), 1)
        if cost != total["cost"] or abs(span - total["days"]) > 0.05:
            errors.append(f"{name} : {total['name']}, somme des phases {cost} ({days(span)} j) au lieu de "
                          f"{total['cost']} ({days(total['days'])} j)")
    return errors


def markdown(view: dict) -> list[str]:
    """Section « Par phase de livraison » du chiffrage et du plan de charge."""
    cur, scen = view["currency"], view["scenarios"]
    value = (lambda v: money(v["cost"], cur)) if cur else (lambda v: f"{days(v['days'])} j")
    out = ["## Par phase de livraison", "",
           "Une tâche va à sa phase (release), sinon aux phases de ses exigences, au prorata ; les tâches "
           "partagées (sans exigence), le pilotage, la provision et le coût IA sont répartis au prorata de la "
           f"charge propre de chaque phase ({pct(view['shared'])} de la réalisation sans IA). La somme des phases "
           "redonne la réalisation de chaque hypothèse : contrôlé par le script.", "",
           "| Phase | Date cible | " + " | ".join(s["name"] for s in scen) + " | Part |",
           "| --- " * (len(scen) + 3) + "|"]
    for p in view["phases"]:
        out.append(f"| {p['id']} {cell(p['name'])} | {p.get('target', '')} | "
                   + " | ".join(value(s) for s in p["scenarios"]) + f" | {pct(p['scenarios'][0]['share'])} |")
    out += ["| **Total** |  | " + " | ".join(f"**{value(s)}**" for s in scen) + " | 100 % |", ""]
    for p in view["phases"]:
        tasks = ", ".join(f"{t['id']}" + ("" if t["share"] >= 1 else f" ({pct(t['share'])})") for t in p["tasks"])
        out.append(f"- **{p['id']}** : {len(p['refs'])} exigences ; tâches : {tasks or 'aucune propre'}"
                   + (f" ; jours propres {days(p['scenarios'][0]['own_days'])}" if cur else ""))
    if view["shared_tasks"]:
        out.append("- **Partagées** : " + ", ".join(f"{t['id']} ({PHASES.get(t['activity'], t['activity'])})"
                                                   for t in view["shared_tasks"]))
    return out + [""]


def write(path: Path, view: dict) -> list[str]:
    """Écrit <nom>.phases.json et le relit : somme des phases par hypothèse."""
    path.write_text(json.dumps(view, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    try:
        again = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [f"{path.name} illisible : {error}"]
    return sums(again, path.name)
