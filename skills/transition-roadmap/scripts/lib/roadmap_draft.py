"""Brouillon du planning de réalisation tiré d'un chiffrage (roadmap_build.py --draft --estimate).

Avec les phases de livraison (<nom>.phases.json de solution-estimate) : un chantier par phase, à la suite,
chacun suivi de son jalon de mise en service, avec la date cible de la phase comme échéance (`due`). Sans
phases : un chantier par activité du plan de charge (<nom>.charges.csv) : cadrage, conception, puis
réalisation, intégration et reprise de données en parallèle, tests et conduite du changement, déploiement,
puis le jalon de mise en service ; le pilotage court tout le long et n'est pas un chantier.
Durée d'un chantier = jours de l'hypothèse choisie / (équipe en ETP x 5 jours), arrondie à la demi-semaine.
Le modèle relit les durées et les dépendances ; le script calcule les dates (roadmap_build.py).
"""
from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

# Activité du chiffrage -> (code du chantier, libellé, activités juste avant).
ACTIVITIES = {"cadrage": ("CAD", "Cadrage", []), "conception": ("CON", "Conception", ["cadrage"]),
              "realisation": ("REA", "Réalisation", ["conception"]),
              "integration": ("INT", "Intégration", ["conception"]),
              "migration": ("MIG", "Reprise de données", ["conception"]),
              "tests": ("TES", "Tests et recette", ["realisation", "integration", "migration"]),
              "conduite-changement": ("CDC", "Conduite du changement", ["realisation", "integration"]),
              "deploiement": ("DEP", "Déploiement", ["tests", "conduite-changement"])}


def weeks_of(days: float, team: float) -> float:
    """Semaines d'un chantier : jours / (ETP x 5), à la demi-semaine, une demi au moins."""
    return max(0.5, round(days / (team * 5) * 2) / 2) if days > 0 else 0.0


def next_monday(today: date) -> date:
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


def _number(text: str) -> float:
    try:
        return float(str(text).replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0


def by_activity(path: Path, scenario: str | None, errors: list[str]) -> dict[str, float]:
    """Jours par activité des tâches du plan de charge (<nom>.charges.csv), dans l'hypothèse choisie."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter=";"))
    except OSError as error:
        errors.append(f"--estimate : plan de charge {path.name} illisible ({error}) ; lancez estimate_build.py")
        return {}
    column = "jours" if scenario in (None, "sans-ia") else f"jours {scenario}"
    if rows and column not in rows[0]:
        known = ["sans-ia"] + [c.removeprefix("jours ") for c in rows[0] if c.startswith("jours ")]
        errors.append(f"--scenario : « {scenario} » inconnu ({', '.join(known)})")
        return {}
    out: dict[str, float] = {}
    for row in rows:
        if row.get("type") == "lot" and row.get("activité") in ACTIVITIES:
            out[row["activité"]] = out.get(row["activité"], 0.0) + _number(row[column])
    return out


def draft(estimate: Path, team: float, scenario: str | None, start: date, errors: list[str],
          warnings: list[str]) -> dict | None:
    """Description du planning : phases de livraison si le chiffrage en a, sinon activités."""
    stem = estimate.name.removesuffix(".json")
    phases_file = estimate.with_name(f"{stem}.phases.json")
    items: list[dict] = []
    title = None
    if phases_file.is_file():
        try:
            view = json.loads(phases_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            errors.append(f"--estimate : {phases_file.name} illisible ({error})")
            return None
        ids = [s["id"] for s in view["scenarios"]]
        index = ids.index(scenario) if scenario in ids else 0
        if scenario and scenario not in ids:
            errors.append(f"--scenario : « {scenario} » inconnu ({', '.join(ids)})")
            return None
        title = view["title"]
        previous = None
        for p in view["phases"]:
            days = p["scenarios"][index]["days"]
            item = {"id": p["id"], "name": f"{p['id']} {p['name']}", "lot": "Phases de livraison",
                    "weeks": weeks_of(days, team), "after": [previous] if previous else [],
                    "_days": days}
            jalon = {"id": f"MES-{p['id']}", "name": f"Mise en service {p['id']}", "lot": "Jalons", "weeks": 0,
                     "after": [p["id"]]}
            if p.get("target"):
                jalon["due"] = p["target"]
            items += [item, jalon]
            previous = p["id"]
        source = phases_file.name
    else:
        charges = estimate.with_name(f"{stem}.charges.csv")
        days = by_activity(charges, scenario, errors)
        if errors:
            return None
        if not days:
            errors.append(f"--estimate : aucune tâche dans {charges.name} ; lancez estimate_build.py d'abord")
            return None
        present = [a for a in ACTIVITIES if days.get(a)]

        def upstream(activity: str) -> list[str]:
            """Activités présentes juste avant : une activité absente est remplacée par celles d'avant elle."""
            found: list[str] = []
            for before in ACTIVITIES[activity][2]:
                for a in ([before] if before in present else upstream(before)):
                    if a not in found:
                        found.append(a)
            return found
        for activity in present:
            code, name, _ = ACTIVITIES[activity]
            items.append({"id": code, "name": name, "lot": "Réalisation", "weeks": weeks_of(days[activity], team),
                          "after": [ACTIVITIES[a][0] for a in upstream(activity)], "_days": round(days[activity], 1)})
        last = [it["id"] for it in items if not any(it["id"] in other["after"] for other in items)]
        items.append({"id": "MES", "name": "Mise en service", "lot": "Jalons", "weeks": 0, "after": last})
        source = charges.name
        try:
            title = json.loads(estimate.read_text(encoding="utf-8")).get("title")
        except (OSError, ValueError, AttributeError):
            title = None
    warnings.append(f"durées tirées de {source} pour une équipe de {team:g} ETP (5 jours par semaine) : hypothèse "
                    "à confirmer avec l'utilisateur, comme les dépendances")
    for it in items:
        days = it.pop("_days", None)
        if days is not None:
            it["note"] = f"{days:g} jours, {team:g} ETP".replace(".", ",")
    spec = {"title": title or stem, "start": start.isoformat(), "items": items,
            "_draft": f"Brouillon de roadmap_build.py --draft depuis {source} ({scenario or 'sans-ia'}) : durées, "
                      "équipe et dépendances à relire ; deadline à donner si une date de fin est imposée."}
    return spec
