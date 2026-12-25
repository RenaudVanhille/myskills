# /// script
# requires-python = ">=3.10"
# ///
"""Diagnostique l'urbanisation d'un SI entier : applications, fonctions, flux et données de référence.

Avec --draft, tire la description de l'inventaire (CSV, note Markdown ou POS d'urbanization-map) et d'un CSV
des flux. Sinon contrôle les références, puis calcule :

- les constats URB-01 à URB-09 : doublons, fonctions sans application, socles hors support, données sans
  source de vérité, modifiées ou rediffusées ailleurs, liens fragiles, flux directs entre zones, couplage ;
- pour chaque axe, si l'inventaire est assez renseigné pour conclure (sinon l'absence de constat ne prouve rien) ;
- l'orientation de chaque application notée (modèle TIME : investir, moderniser, tolérer, éliminer).

Écrit <nom>.md et, avec --pos, la description du plan d'occupation des sols de l'existant pour pos_build.py.

    uv run scripts/landscape_build.py SI.json [--out-dir DOSSIER] [--pos POS.json] [--today AAAA-MM-JJ]
    uv run scripts/landscape_build.py SI.json --draft --from INVENTAIRE [--flows FLUX.csv] [--title TITRE] | --schema
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import landscape as si  # noqa: E402
from skill_paths import require_module  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

# Champ -> en-têtes acceptés dans l'inventaire (sans accents ni majuscules).
COLUMNS = {
    "name": ("application", "app", "nom", "nom de l'application"), "id": ("id", "code", "identifiant"),
    "zone": ("zone",), "quartier": ("quartier", "domaine"), "ilot": ("ilot", "ilot fonctionnel", "sous-domaine"),
    "kind": ("type", "kind"), "status": ("statut", "status"),
    "owner": ("proprietaire", "responsable", "owner"), "criticality": ("criticite", "criticality"),
    "technology": ("technologie", "socle", "technology"),
    "end_of_support": ("fin de support", "fin support", "end_of_support"),
    "users": ("utilisateurs", "users"), "annual_cost": ("cout annuel", "cout", "annual_cost"),
    "functions": ("fonctions", "fonction", "functions"),
    "business_fit": ("adequation metier", "valeur metier", "business_fit"),
    "technical_fit": ("etat technique", "sante technique", "technical_fit"),
    "master_of": ("reference pour", "donnees de reference", "fait foi pour"),
    "exchange": ("plateforme d'echange", "echange"),
}
FLOW_COLUMNS = {"id": ("id", "code"), "from": ("source", "de", "emetteur"), "to": ("cible", "vers", "recepteur"),
                "data": ("donnees", "donnee", "objet"), "mode": ("mode", "protocole", "type"),
                "via": ("via", "plateforme"), "frequency": ("frequence",)}
CRITICALITY = {"haute": ("haute", "elevee", "forte", "critique"), "moyenne": ("moyenne", "standard"),
               "basse": ("basse", "faible")}
# Mots d'un mode de flux -> mode ; le premier trouvé l'emporte.
MODES = (("manuel", ("manuel", "ressaisie", "mail", "excel")), ("base-partagee", ("base", "dblink", "sql")),
         ("messages", ("message", "evenement", "bus", "file d'attente", "kafka", "mq")),
         ("api", ("api", "rest", "soap", "webservice", "web service", "synchrone")),
         ("fichier", ("fichier", "ftp", "batch", "csv", "edi")))
# Champs dont l'absence limite le diagnostic -> libellé du manque.
EXPECTED = {"zone": "zone du POS", "owner": "propriétaire", "criticality": "criticité", "functions": "fonctions",
            "end_of_support": "fin de support", "business_fit": "note métier", "technical_fit": "note technique",
            "annual_cost": "coût annuel"}


def pick(row: dict, columns: dict) -> dict:
    """Valeurs non vides d'une ligne, par champ."""
    headers = {si.plain(h): h for h in row if h}
    found = {}
    for field, aliases in columns.items():
        for alias in aliases:
            value = str(row.get(headers.get(alias)) or "").strip()
            if value:
                found[field] = value
                break
    return found


def split(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;|]", value) if part.strip()]


def number(value: str) -> float | int | None:
    text = re.sub(r"[\s\u00a0\u202f€]", "", value).replace(",", ".")
    try:
        result = float(text)
    except ValueError:
        return None
    if not 0 <= result < 1e15:
        return None
    return int(result) if result == int(result) else result


def day(value: str) -> str | None:
    """Date ISO depuis AAAA-MM-JJ, JJ/MM/AAAA ou une année seule (31 décembre)."""
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value)
    text = f"{match[3]}-{int(match[2]):02d}-{int(match[1]):02d}" if match else \
        f"{value}-12-31" if re.fullmatch(r"\d{4}", value) else value
    try:
        return str(date.fromisoformat(text))
    except ValueError:
        return None


class Catalog:
    """Éléments nommés (fonctions, données) dont l'identifiant est donné au fil de la lecture."""

    def __init__(self, prefix: str) -> None:
        self.prefix, self.items = prefix, {}

    def ref(self, name: str) -> str:
        key = si.plain(name)
        if key not in self.items:
            self.items[key] = {"id": f"{self.prefix}-{len(self.items) + 1:02d}", "name": name}
        return self.items[key]["id"]


def pos_rows(spec: dict) -> list[dict]:
    """Une ligne par application d'un POS en JSON (urbanization-map)."""
    rows = []
    for zone in spec.get("zones", []):
        for district in zone.get("quartiers", []):
            for ilot in [{"apps": district.get("apps", [])}, *district.get("ilots", [])]:
                for app in ilot.get("apps", []):
                    app = app if isinstance(app, dict) else {"name": app}
                    rows.append({"application": app["name"], "statut": app.get("status", ""), "zone": zone["name"],
                                 "type": zone.get("kind", ""), "quartier": district["name"],
                                 "ilot": ilot.get("name", "")})
    return rows


def read_rows(path: Path, column: str, errors: list[str]) -> list[dict]:
    inventory = require_module("urbanization-map", "lib/inventory.py")
    if path.suffix.lower() not in inventory.SUFFIXES:
        errors.append(f"{path.name} : .json (POS), .csv ou .md attendu")
        return []
    try:
        text = inventory.read_text(path)
        if path.suffix.lower() == ".json":
            rows = pos_rows(json.loads(text))
        elif path.suffix.lower() == ".md":
            rows = inventory.markdown_rows(text, column)
        else:
            rows = inventory.csv_rows(text)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        errors.append(f"{path} illisible ({type(error).__name__} : {error})")
        return []
    if not rows:
        errors.append(f"{path.name} : aucune ligne (tableau avec une colonne « {column} » attendu)")
    return rows


def typed(row: dict, where: str, warnings: list[str]) -> dict:
    """Valeurs converties ; une valeur illisible est laissée de côté et signalée, jamais devinée."""
    app = {k: row[k] for k in ("zone", "quartier", "ilot", "kind", "status", "owner", "technology") if k in row}
    if "criticality" in row:
        level = next((k for k, words in CRITICALITY.items() if si.plain(row["criticality"]) in words), None)
        if level:
            app["criticality"] = level
        else:
            warnings.append(f"{where} : criticité « {row['criticality']} » non reconnue, laissée de côté")
    if "end_of_support" in row:
        value = day(row["end_of_support"])
        if value:
            app["end_of_support"] = value
            if re.fullmatch(r"\d{4}", row["end_of_support"]):
                warnings.append(f"{where} : fin de support en année seule, {value} retenu")
        else:
            warnings.append(f"{where} : fin de support « {row['end_of_support']} » illisible, laissée de côté")
    for field in ("users", "annual_cost", "business_fit", "technical_fit"):
        if field in row:
            value = number(row[field])
            if value is None or field != "annual_cost" and not isinstance(value, int) \
                    or field.endswith("_fit") and not 1 <= value <= 4:
                warnings.append(f"{where} : {field} « {row[field]} » illisible, laissé de côté")
            else:
                app[field] = value
    if si.plain(row.get("exchange", "")) in ("oui", "x", "true", "1", "vrai"):
        app["exchange"] = True
    return app


def draft(source: Path, flows: Path | None, title: str | None, errors: list[str], warnings: list[str]) -> dict:
    functions, data = Catalog("FN"), Catalog("DON")
    apps: dict[str, dict] = {}
    masters: dict[str, str] = {}
    for index, raw in enumerate(read_rows(source, "application", errors), 2):
        row = pick(raw, COLUMNS)
        if not row.get("name"):
            warnings.append(f"{source.name} ligne {index} : sans nom d'application, ignorée")
            continue
        key = si.plain(row["name"])
        # Une application citée sur plusieurs lignes (plusieurs îlots) : première position, valeurs complétées.
        app = apps.setdefault(key, {"id": row.get("id") or f"APP-{len(apps) + 1:02d}", "name": row["name"]})
        for field, value in typed(row, f"{source.name} ligne {index}", warnings).items():
            app.setdefault(field, value)
        refs = [functions.ref(name) for name in split(row.get("functions", ""))]
        if refs:
            app["functions"] = list(dict.fromkeys(app.get("functions", []) + refs))
        for name in split(row.get("master_of", "")):
            ref = data.ref(name)
            if masters.setdefault(ref, app["id"]) != app["id"]:
                warnings.append(f"donnée « {name} » : {app['name']} et une autre application se disent source de vérité ; "
                                "première gardée, à trancher")
    links = []
    if apps and flows:
        lookup = {**{key: a["id"] for key, a in apps.items()}, **{si.plain(a["id"]): a["id"] for a in apps.values()}}
        known = [a["name"] for a in apps.values()]
        for index, raw in enumerate(read_rows(flows, "source", errors), 2):
            row = pick(raw, FLOW_COLUMNS)
            where = f"{flows.name} ligne {index}"
            ends = {k: lookup.get(si.plain(row.get(k, ""))) for k in ("from", "to", "via") if k in row}
            missing = [row[k] for k, value in ends.items() if value is None]
            if missing or not {"from", "to"} <= ends.keys():
                warnings.append(f"{where} : flux ignoré, "
                                + (f"application absente de l'inventaire « {missing[0]} »{near(missing[0], known)}"
                                   if missing else "source ou cible vide"))
                continue
            flow = {"id": row.get("id") or f"F-{len(links) + 1:02d}", **ends}
            if "data" in row:
                flow["data"] = [data.ref(name) for name in split(row["data"])]
            if "mode" in row:
                text = si.plain(row["mode"])
                mode = next((m for m, words in MODES if any(w in text for w in words)), None)
                if mode:
                    flow["mode"] = mode
                else:
                    warnings.append(f"{where} : mode « {row['mode']} » non reconnu, laissé de côté")
            if "frequency" in row:
                flow["frequency"] = row["frequency"]
            links.append(flow)
            if flow.get("via"):
                next(a for a in apps.values() if a["id"] == flow["via"])["exchange"] = True
    if not apps and not errors:
        errors.append(f"{source.name} : aucune application (colonne « application » attendue)")
    items = [{**item, **({"master": masters[item["id"]]} if item["id"] in masters else {})}
             for item in data.items.values()]
    return {"title": title or f"SI d'après {source.name}", "applications": list(apps.values()),
            **({"functions": list(functions.items.values())} if functions.items else {}),
            **({"data": items} if items else {}), **({"flows": links} if links else {})}


def missing_fields(spec: dict) -> dict[str, list[str]]:
    """Applications à compléter, par champ ; un service externe n'a ni socle ni état technique à suivre."""
    result = {}
    for field, label in EXPECTED.items():
        apps = [a["id"] for a in spec["applications"] if field not in a
                and not (field in ("end_of_support", "technical_fit") and si.is_external(a))
                and not (field == "functions" and a.get("exchange"))]
        if apps:
            result[label] = apps
    links = si.neighbours(spec)
    alone = [a["id"] for a in spec["applications"] if not links[a["id"]] and not a.get("no_flow")]
    if alone:
        result["flux (ou no_flow)"] = alone
    return result


def flow_chart(spec: dict) -> list[str]:
    """Flux agrégés entre quartiers, en Mermaid : le détail par application est dans le tableau des flux."""
    apps = si.by_id(spec["applications"])

    def place(app: dict) -> str:
        return app["name"] if app.get("exchange") else app.get("quartier") or app.get("zone") or si.UNPLACED

    totals: dict[tuple[str, str], int] = {}
    for flow in spec.get("flows", []):
        stops = [flow["from"], *([flow["via"]] if flow.get("via") else []), flow["to"]]
        for left, right in zip(stops, stops[1:]):
            pair = (place(apps[left]), place(apps[right]))
            if pair[0] != pair[1]:
                totals[pair] = totals.get(pair, 0) + 1
    if not totals:
        return []
    nodes = {name: f"q{i}" for i, name in enumerate(dict.fromkeys(n for pair in totals for n in pair), 1)}
    clean = {name: re.sub(r'["\[\]<>#]', " ", name) for name in nodes}
    return ["", "## Flux entre quartiers", "", "Nombre de flux d'un quartier à l'autre ; les plateformes d'échange "
            "sont montrées seules.", "", "```mermaid", "flowchart LR",
            *(f'  {key}["{clean[name]}"]' for name, key in nodes.items()),
            *(f"  {nodes[a]} -->|{n}| {nodes[b]}" for (a, b), n in totals.items()), "```"]


def render(spec: dict, diagnosis: dict, missing: dict, today: date) -> str:
    apps, functions = si.by_id(spec["applications"]), si.by_id(spec.get("functions"))
    findings, axes = diagnosis["findings"], diagnosis["axes"]
    counts = si.count_open(diagnosis)
    total, known = si.cost(spec)
    lines = [f"# Diagnostic du SI : {spec['title']}", "",
             f"État au {spec.get('date', today)} : {len(apps)} applications, {len(spec.get('flows', []))} flux, "
             f"{len(spec.get('data', []))} données de référence. Constats ouverts : {counts['haute']} de gravité haute, "
             f"{counts['moyenne']} moyenne, {counts['basse']} basse."]
    if known:
        lines.append(f"Coût annuel connu : {si.euros(total)}, pour {known} applications sur {len(apps)}.")
    weak = [si.AXES[a] for a, item in axes.items() if item["verdict"] != "concluant"]
    if weak:
        lines += ["", "> [!warning] Inventaire à compléter",
                  f"> Le diagnostic ne conclut pas, ou en partie seulement, sur : {', '.join(weak).lower()}. "
                  "Sur ces axes, l'absence de constat ne veut pas dire que tout va bien."]
    lines += ["", "## Ce que l'inventaire permet de conclure", "", *si.axes_table(axes, findings),
              "", "## Constats", ""]
    if findings:
        lines += ["| Gravité | Règle | Constat | Statut |", "| --- | --- | --- | --- |"]
        for f in findings:
            status = f"accepté : {f['accepted']}" if f.get("accepted") else "ouvert" if f["certain"] else "à vérifier"
            lines.append(f"| {f['severity']} | {f['rule']} | {cell(f['text'])} | {cell(status)} |")
        used = {f["rule"] for f in findings}
        lines += ["", *(f"- {rule} : {label.lower()}" for rule, (_, label) in si.RULES.items() if rule in used)]
    else:
        lines.append("Aucun constat.")
    rated = [(a, si.orientation(a)) for a in apps.values() if si.orientation(a)]
    if rated:
        lines += ["", "## Orientation des applications", "",
                  "Proposée par le modèle TIME d'après les notes métier et technique (3 ou 4 sur 4 : bon).", "",
                  "| Orientation | Applications |", "| --- | --- |"]
        lines += [f"| {label} | {cell(', '.join(a['name'] for a, o in rated if o == key))} |"
                  for key, label in si.TIME_LABELS.items() if any(o == key for _, o in rated)]
    if functions:
        lines += ["", "## Fonctions et applications", "", "| Fonction | Applications |", "| --- | --- |"]
        for fid, function in functions.items():
            users = [a["name"] for a in apps.values() if fid in a.get("functions", [])]
            lines.append(f"| {cell(function['name'])} | {cell(', '.join(users)) or '**aucune**'} |")
    if spec.get("data"):
        lines += ["", "## Données de référence", "", "| Donnée | Fait foi | Aussi modifiée par |", "| --- | --- | --- |"]
        for item in spec["data"]:
            others = [w for w in item.get("writers", []) if w != item.get("master")]
            master = cell(apps[item["master"]]["name"]) if item.get("master") else "**à désigner**"
            lines.append(f"| {cell(item['name'])} | {master} | {cell(si.names(others, apps))} |")
    lines += flow_chart(spec)
    if spec.get("flows"):
        data = si.by_id(spec.get("data"))
        lines += ["", "## Flux", "", "| Id | De | Vers | Données | Mode | Passe par |", "| --- | --- | --- | --- | --- | --- |"]
        for f in spec["flows"]:
            via = apps[f["via"]]["name"] if f.get("via") else ""
            lines.append(f"| {f['id']} | {cell(apps[f['from']]['name'])} | {cell(apps[f['to']]['name'])} | "
                         f"{cell(si.names(f.get('data', []), data))} | {f.get('mode', '')} | {cell(via)} |")
    if functions and not spec.get("functions_source"):
        lines += ["", "La liste des fonctions vient des applications : elle ne peut pas montrer une fonction que le SI "
                  "n'assure pas. La confronter à un référentiel métier ou à un atelier."]
    if missing:
        lines += ["", "## À compléter dans l'inventaire", "", "| Information | Applications sans elle |", "| --- | --- |"]
        lines += [f"| {label} | {len(ids)} sur {len(apps)} : {cell(', '.join(ids))} |" for label, ids in missing.items()]
    return "\n".join(lines) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="description SI.json")
    parser.add_argument("--draft", action="store_true", help="écrit SI.json depuis --from, jamais par-dessus un fichier")
    parser.add_argument("--from", dest="source", type=Path, help="inventaire : .csv, .md (tableau) ou POS .json")
    parser.add_argument("--flows", type=Path, help="avec --draft : flux (source, cible, donnees, mode, via)")
    parser.add_argument("--title", help="avec --draft : titre")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    parser.add_argument("--pos", type=Path, help="écrit aussi le POS de l'existant, pour pos_build.py")
    parser.add_argument("--today", help="date de référence des fins de support (défaut : aujourd'hui)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description JSON attendue")
    errors: list[str] = []
    warnings: list[str] = []
    report = {"input": str(args.spec), "outputs": [], "applications": 0, "flows": 0, "data": 0, "functions": 0,
              "errors": errors, "warnings": warnings}

    def finish() -> int:
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0

    def counts(spec: dict) -> None:
        report.update({k: len(spec.get(k, [])) for k in ("applications", "flows", "data", "functions")})

    if args.draft:
        report["draft"] = True
        if not args.source:
            errors.append("--draft demande --from INVENTAIRE")
        if args.spec.exists():
            errors.append(f"{args.spec} existe déjà : le brouillon ne l'écrase pas")
        spec = draft(args.source, args.flows, args.title, errors, warnings) if not errors else {}
        if spec and not errors:
            si.check_references(spec, errors)
        if errors:
            return finish()
        counts(spec)
        report["missing"] = {label: len(ids) for label, ids in missing_fields(spec).items()}
        args.spec.parent.mkdir(parents=True, exist_ok=True)
        args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        report["outputs"].append(str(args.spec))
        return finish()

    try:
        today = date.fromisoformat(args.today) if args.today else date.today()
    except ValueError:
        errors.append(f"--today : date invalide « {args.today} » (AAAA-MM-JJ)")
    # Description validée contre le schéma d'entrée du contract.json avant tout traitement.
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if not errors:
        si.valid_date(spec.get("horizon"), "horizon", errors)
        si.check_references(spec, errors)
    if errors:
        return finish()
    counts(spec)
    seen: dict[str, str] = {}
    for app in spec["applications"]:
        other = seen.setdefault(si.plain(app["name"]), app["id"])
        if other != app["id"]:
            warnings.append(f"{other} et {app['id']} portent le même nom « {app['name']} » : inscrite deux fois ?")
        if si.plain(app.get("status", "")) in ("nouvelle", "a creer"):
            warnings.append(f"{app['id']} {app['name']} : application à créer, sa place est dans la cible "
                            "(landscape_target.py)")
    diagnosis = si.diagnose(spec, today, warnings)
    missing = missing_fields(spec)
    name = args.spec.name.removesuffix(".json")
    out = beside((args.out_dir or args.spec.parent) / f"{name}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(spec, diagnosis, missing, today), encoding="utf-8", newline="\n")
    report["outputs"].append(str(out))
    if args.pos:
        plan = si.pos(f"{spec['title']} : existant", [(a, a.get("status") or "en-place") for a in spec["applications"]])
        args.pos.parent.mkdir(parents=True, exist_ok=True)
        args.pos.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        report["outputs"].append(str(args.pos))
    report.update(axes={k: v["verdict"] for k, v in diagnosis["axes"].items()}, findings=si.count_open(diagnosis),
                  top=[f"{f['rule']} {f['on']} : {f['text']}" for f in diagnosis["open"] if f["severity"] == "haute"],
                  missing={label: len(ids) for label, ids in missing.items()})
    return finish()


if __name__ == "__main__":
    sys.exit(main())
