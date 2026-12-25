"""Modèle d'un SI (applications, fonctions, données, flux) : références contrôlées, constats d'urbanisation
calculés (URB-01 à URB-09) et part de l'inventaire qui permet de conclure. Commun à landscape_build.py
(existant) et landscape_target.py (cible).
"""

import unicodedata
from datetime import date

from text_tools import near

SEVERITIES = ("haute", "moyenne", "basse")
# Règle -> (axe du diagnostic, intitulé).
RULES = {
    "URB-01": ("doublons", "Fonction assurée par plusieurs applications"),
    "URB-02": ("couverture", "Fonction sans application"),
    "URB-03": ("obsolescence", "Socle hors support ou bientôt"),
    "URB-04": ("donnees", "Donnée sans application qui fait foi"),
    "URB-05": ("donnees", "Donnée modifiée hors de l'application qui fait foi"),
    "URB-06": ("donnees", "Donnée rediffusée par une application qui n'en a qu'une copie"),
    "URB-07": ("couplage", "Lien fragile : base partagée ou ressaisie"),
    "URB-08": ("couplage", "Flux directs entre zones, sans plateforme d'échange"),
    "URB-09": ("couplage", "Application reliée à trop d'autres"),
}
AXES = {"doublons": "Doublons", "couverture": "Fonctions non couvertes", "obsolescence": "Obsolescence",
        "donnees": "Données de référence", "couplage": "Couplage"}
# Part renseignée à partir de laquelle un axe conclut, puis conclut en partie.
CONCLUSIVE, PARTIAL = 0.8, 0.5
VERDICTS = {"concluant": "Concluant", "partiel": "Partiel", "non-concluant": "Non concluant"}
MAX_LINKS = 8
MANY_DIRECT = 5
# Modèle TIME : (adéquation métier bonne, état technique bon) -> orientation proposée.
TIME = {(True, True): "investir", (True, False): "moderniser", (False, True): "tolerer", (False, False): "eliminer"}
TIME_LABELS = {"investir": "Investir", "moderniser": "Moderniser", "tolerer": "Tolérer", "eliminer": "Éliminer"}
GOOD_FIT = 3
UNPLACED = "À classer"


def plain(text: str) -> str:
    """Minuscules sans accents ni espaces en trop, pour comparer des noms."""
    text = unicodedata.normalize("NFKD", str(text))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).lower().split())


def is_external(app: dict) -> bool:
    return plain(app.get("status", "")) in ("externe", "saas", "partenaire")


def names(ids, items: dict) -> str:
    return ", ".join(items[i]["name"] if i in items else i for i in ids)


def by_id(items) -> dict:
    return {item["id"]: item for item in items or []}


def valid_date(value: str | None, where: str, errors: list[str]) -> None:
    try:
        date.fromisoformat(value or "2000-01-01")
    except ValueError:
        errors.append(f"{where} : date inexistante « {value} »")


def check_references(spec: dict, errors: list[str], prefix: str = "") -> None:
    """Identifiants uniques et connus, plateforme d'échange déclarée, dates réelles : toutes les erreurs d'un coup."""
    apps, functions = by_id(spec["applications"]), by_id(spec.get("functions"))
    data, objectives = by_id(spec.get("data")), by_id(spec.get("objectives"))

    def known(value: str, items: dict, where: str, label: str) -> None:
        if value not in items:
            errors.append(f"{prefix}{where} : {label} « {value} »{near(value, items)}")

    for key in ("applications", "functions", "data", "objectives", "flows"):
        ids = [item["id"] for item in spec.get(key, [])]
        errors += [f"{prefix}{key} : identifiant en double « {i} »" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for function in spec.get("functions", []):
        for ref in function.get("objectives", []):
            known(ref, objectives, f"functions/{function['id']}/objectives", "objectif inconnu")
    for app in spec["applications"]:
        for ref in app.get("functions", []):
            known(ref, functions, f"applications/{app['id']}/functions", "fonction inconnue")
        valid_date(app.get("end_of_support"), f"{prefix}applications/{app['id']}/end_of_support", errors)
    for item in spec.get("data", []):
        for ref in filter(None, [item.get("master"), *item.get("writers", [])]):
            known(ref, apps, f"data/{item['id']}", "application inconnue")
    for flow in spec.get("flows", []):
        where = f"flows/{flow['id']}"
        for key in ("from", "to", "via"):
            if flow.get(key):
                known(flow[key], apps, f"{where}/{key}", "application inconnue")
        if flow["from"] == flow["to"]:
            errors.append(f"{prefix}{where} : l'application s'envoie à elle-même")
        if flow.get("via") in apps and not apps[flow["via"]].get("exchange"):
            errors.append(f"{prefix}{where}/via : {flow['via']} n'est pas une plateforme d'échange (exchange: true)")
        for ref in flow.get("data", []):
            known(ref, data, f"{where}/data", "donnée inconnue")


def direct_between_zones(spec: dict) -> list[dict]:
    """Flux entre deux zones connues qui ne passent par aucune plateforme d'échange."""
    apps = by_id(spec["applications"])
    found = []
    for flow in spec.get("flows", []):
        source, target = apps[flow["from"]], apps[flow["to"]]
        if flow.get("via") or source.get("exchange") or target.get("exchange"):
            continue
        if source.get("zone") and target.get("zone") and plain(source["zone"]) != plain(target["zone"]):
            found.append(flow)
    return found


def neighbours(spec: dict) -> dict[str, set[str]]:
    """Applications reliées à chacune ; un flux qui passe par la plateforme d'échange ne relie qu'à elle."""
    links: dict[str, set[str]] = {a["id"]: set() for a in spec["applications"]}
    for flow in spec.get("flows", []):
        pairs = [(flow["from"], flow["via"]), (flow["via"], flow["to"])] if flow.get("via") \
            else [(flow["from"], flow["to"])]
        for left, right in pairs:
            if left != right:
                links[left].add(right)
                links[right].add(left)
    return links


def axes_coverage(spec: dict) -> dict[str, dict]:
    """Part de l'inventaire renseignée pour chaque axe : sans elle, l'absence de constat ne prouve rien."""
    apps = spec["applications"]
    own = [a for a in apps if not is_external(a)]
    flows = spec.get("flows", [])
    links = neighbours(spec)
    with_functions = [a for a in apps if a.get("functions") or a.get("exchange")]
    basis = {
        "doublons": (len(with_functions), len(apps), "applications avec leurs fonctions"),
        # Une liste de fonctions tirée des applications ne montrera jamais une fonction qu'aucune n'assure.
        "couverture": (len(with_functions), len(apps), "applications rapprochées de la liste des fonctions")
        if spec.get("functions_source") else (0, len(apps), "applications : liste des fonctions sans source propre"),
        "obsolescence": (sum(bool(a.get("end_of_support")) for a in own), len(own),
                         "applications internes avec leur fin de support"),
        "donnees": (sum(bool(f.get("data")) for f in flows), len(flows), "flux avec les données transportées"),
        "couplage": (sum(bool(links[a["id"]] or a.get("no_flow")) for a in apps), len(apps),
                     "applications avec leurs flux (ou no_flow)"),
    }
    result = {}
    for axis, (known, total, label) in basis.items():
        share = known / total if total else 0
        verdict = "concluant" if share >= CONCLUSIVE else "partiel" if share >= PARTIAL else "non-concluant"
        result[axis] = {"verdict": verdict, "known": known, "total": total, "basis": label}
    return result


def find(spec: dict, today: date, axes: dict) -> list[dict]:
    """Constats calculés, du plus grave au moins grave ; certain à faux : à vérifier, l'inventaire ne suffit pas."""
    apps, functions, data = by_id(spec["applications"]), by_id(spec.get("functions")), by_id(spec.get("data"))
    found: list[dict] = []

    def add(rule: str, on: str, severity: str, text: str, certain: bool = True) -> None:
        found.append({"rule": rule, "on": on, "severity": severity, "text": text, "certain": certain})

    for fid, function in functions.items():
        users = [a["id"] for a in apps.values() if fid in a.get("functions", [])]
        if len(users) > 1:
            add("URB-01", fid, "haute" if len(users) > 2 else "moyenne",
                f"{function['name']} : assurée par {len(users)} applications ({names(users, apps)})")
        elif not users:
            add("URB-02", fid, "haute" if function.get("objectives") else "moyenne",
                f"{function['name']} : aucune application ne l'assure"
                + (f" (objectif {', '.join(function['objectives'])})" if function.get("objectives") else ""),
                axes["couverture"]["verdict"] == "concluant")
    blocks: dict[tuple, list[str]] = {}
    for app in apps.values():
        if app.get("ilot") and not app.get("functions") and not app.get("exchange"):
            blocks.setdefault((app.get("zone", ""), app.get("quartier", ""), app["ilot"]), []).append(app["id"])
    for place, users in blocks.items():
        if len(users) > 1:
            add("URB-01", " / ".join(p for p in place if p), "moyenne",
                f"îlot {place[2]} : {len(users)} applications ({names(users, apps)}) dont les fonctions ne sont pas "
                "données, doublon possible", False)

    horizon = date.fromisoformat(spec["horizon"]) if spec.get("horizon") else None
    for app in apps.values():
        if not app.get("end_of_support") or is_external(app):
            continue
        end = date.fromisoformat(app["end_of_support"])
        critical = app.get("criticality") == "haute"
        if end <= today:
            add("URB-03", app["id"], "haute" if critical else "moyenne",
                f"{app['name']} : socle hors support depuis le {end}")
        elif horizon and end <= horizon:
            add("URB-03", app["id"], "moyenne" if critical else "basse",
                f"{app['name']} : support terminé le {end}, avant l'horizon du {horizon}")

    for did, item in data.items():
        carried = [f for f in spec.get("flows", []) if did in f.get("data", [])]
        master = item.get("master")
        if not master:
            sources = sorted({f["from"] for f in carried if not apps[f["from"]].get("exchange")})
            add("URB-04", did, "haute" if len(sources) > 1 else "moyenne",
                f"{item['name']} : aucune application désignée comme source de vérité"
                + (f", diffusée par {names(sources, apps)}" if sources else ""))
            continue
        others = [w for w in item.get("writers", []) if w != master]
        if others:
            add("URB-05", did, "haute", f"{item['name']} : {apps[master]['name']} fait foi, mais "
                f"{names(others, apps)} la modifie{'nt' if len(others) > 1 else ''} aussi")
        copies = sorted({f["from"] for f in carried if f["from"] != master and f["to"] != master
                         and not apps[f["from"]].get("exchange")})
        if copies:
            add("URB-06", did, "moyenne", f"{item['name']} : diffusée par {names(copies, apps)} au lieu de "
                f"{apps[master]['name']}, qui fait foi")

    for flow in spec.get("flows", []):
        if flow.get("mode") in ("base-partagee", "manuel"):
            label = "base de données partagée" if flow["mode"] == "base-partagee" else "ressaisie ou transfert manuel"
            add("URB-07", flow["id"], "haute" if flow["mode"] == "base-partagee" else "moyenne",
                f"{apps[flow['from']]['name']} vers {apps[flow['to']]['name']} : {label}")
    direct = direct_between_zones(spec)
    if direct:
        add("URB-08", "SI", "moyenne" if len(direct) >= MANY_DIRECT else "basse",
            f"{len(direct)} flux direct{'s' if len(direct) > 1 else ''} entre zones : "
            f"{', '.join(f['id'] for f in direct[:12])}{'...' if len(direct) > 12 else ''}")
    limit = spec.get("max_links", MAX_LINKS)
    for aid, linked in neighbours(spec).items():
        if len(linked) > limit and not apps[aid].get("exchange"):
            add("URB-09", aid, "moyenne", f"{apps[aid]['name']} : reliée à {len(linked)} applications (seuil {limit})")
    return sorted(found, key=lambda f: (SEVERITIES.index(f["severity"]), f["rule"], f["on"]))


def orientation(app: dict) -> str | None:
    """Orientation TIME, si les deux notes sont données."""
    if "business_fit" not in app or "technical_fit" not in app:
        return None
    return TIME[(app["business_fit"] >= GOOD_FIT, app["technical_fit"] >= GOOD_FIT)]


def diagnose(spec: dict, today: date, warnings: list[str] | None = None) -> dict:
    """Constats (acceptés à part), axes et orientations d'un SI aux références déjà contrôlées."""
    axes = axes_coverage(spec)
    findings = find(spec, today, axes)
    index = {(f["rule"], f["on"]): f for f in findings}
    for item in spec.get("accepted", []):
        key = (item["rule"], item["on"])
        if key in index:
            index[key]["accepted"] = item["why"]
        elif warnings is not None:
            warnings.append(f"accepted : aucun constat {item['rule']} sur « {item['on']} » "
                            f"{near(item['on'], [on for rule, on in index if rule == item['rule']])}".rstrip())
    return {"axes": axes, "findings": findings, "open": [f for f in findings if not f.get("accepted")]}


def count_open(diagnosis: dict) -> dict[str, int]:
    return {s: sum(f["severity"] == s for f in diagnosis["open"]) for s in SEVERITIES}


def cost(spec: dict) -> tuple[float, int]:
    """Coût annuel connu et nombre d'applications qui le donnent."""
    values = [a["annual_cost"] for a in spec["applications"] if "annual_cost" in a]
    return sum(values), len(values)


def euros(value: float) -> str:
    return f"{value:,.0f} €".replace(",", " ")


def pos(title: str, applications: list[tuple[dict, str]]) -> dict:
    """Description pos_build.py (urbanization-map) : applications rangées en zones, quartiers et îlots."""
    zones: dict = {}
    for app, status in applications:
        zone = zones.setdefault(app.get("zone") or UNPLACED, {"quartiers": {}})
        if app.get("kind"):
            zone["kind"] = app["kind"]
        district = zone["quartiers"].setdefault(app.get("quartier") or "—", {"ilots": {}, "apps": []})
        target = district["ilots"].setdefault(app["ilot"], []) if app.get("ilot") else district["apps"]
        target.append({"name": app["name"], "status": status})
    return {"title": title, "zones": [
        {"name": name, **({"kind": zone["kind"]} if "kind" in zone else {}), "quartiers": [
            {"name": district, **({"ilots": [{"name": i, "apps": a} for i, a in content["ilots"].items()]}
                                  if content["ilots"] else {}),
             **({"apps": content["apps"]} if content["apps"] else {})}
            for district, content in zone["quartiers"].items()]} for name, zone in zones.items()]}


def axes_table(axes: dict, findings: list[dict]) -> list[str]:
    lines = ["| Axe | Conclusion | Base | Constats ouverts |", "| --- | --- | --- | --- |"]
    for axis, item in axes.items():
        number = sum(RULES[f["rule"]][0] == axis for f in findings if not f.get("accepted"))
        lines.append(f"| {AXES[axis]} | {VERDICTS[item['verdict']]} | {item['known']} sur {item['total']} "
                     f"{item['basis']} | {number} |")
    return lines
