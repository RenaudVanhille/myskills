# /// script
# requires-python = ">=3.10"
# ///
"""Construit la matrice des droits : rôles, ressources, actions, périmètre, séparation des tâches, tests d'accès.

Le modèle décide des droits dans `droits.json` ; le script, et non le modèle :
- écrit le brouillon (--draft) depuis api.json (api-contract) et modele.json
  (data-model) : ressources, données personnelles, opérations à rattacher ;
- contrôle rôles, ressources, exigences et opérations cités, droits donnés
  deux fois, ressource ou opération que personne ne peut utiliser ;
- refuse un droit étendu sur une donnée sensible sans raison, un rôle qui
  cumule deux actions séparées et une opération publique non assumée ;
- écrit <nom>.md (matrice), <nom>.csv (relu) et <nom>.recette.json : cas de
  test d'accès permis et refusés, à joindre au plan de test-plan.

    uv run scripts/access_build.py droits.json --draft [--api api.json] [--model modele.json] [--title T]
    uv run scripts/access_build.py droits.json [--requirements exigences.json] [--out-dir DOSSIER] | --schema
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

ACTIONS = {"lire": "L", "creer": "C", "modifier": "M", "supprimer": "S", "valider": "V", "exporter": "E", "administrer": "A"}
VERBS = {"lire": "lire", "creer": "créer", "modifier": "modifier", "supprimer": "supprimer", "valider": "valider",
         "exporter": "exporter", "administrer": "administrer"}
SCOPES = {"propres": "ses données", "equipe": "son équipe", "entite": "son entité", "tout": "tout"}
WIDE = {"entite", "tout"}
KINDS = {"interne": "interne", "externe": "externe", "technique": "technique", "public": "public"}
METHODS = {"GET": "lire", "POST": "creer", "PUT": "modifier", "PATCH": "modifier", "DELETE": "supprimer"}
SENSITIVE = {"sante": "de santé", "financiere": "financière"}
MAX_LISTED = 20


def load(path: Path, label: str, errors: list[str]) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{label} : {path} illisible ({error})")
        return {}
    if not isinstance(data, dict):
        errors.append(f"{label} : {path.name} : un objet JSON est attendu")
        return {}
    return data


def identifier(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", name).lower()).strip("-")


def draft(title: str, api: dict, model: dict) -> dict:
    """Ressources et opérations connues ; les rôles et les droits restent à décider."""
    resources, operations = {}, []
    for entity in model.get("entities", []):
        personal = sorted({f["personal"] for f in entity["fields"] if f.get("personal")})
        item = {"id": identifier(entity["name"]), "name": entity.get("label") or entity["name"]}
        if personal:
            item["sensitive"] = "sante" if "sante" in personal else "personnelle"
        resources[item["id"]] = item
    for resource in api.get("resources", []):
        resources.setdefault(identifier(resource["name"]), {"id": identifier(resource["name"]), "name": resource["name"]})
    for op in api.get("operations", []):
        name = (op.get("response") or op.get("request") or "").removesuffix("[]")
        operations.append({"id": op["id"], "resource": identifier(name) if identifier(name) in resources else "a-preciser",
                           "action": METHODS[op["method"]], "_operation": f"{op['method']} {op['path']} : {op['summary']}",
                           **({"public": True, "why": "publique dans api.json"} if op.get("public") else {})})
    return {"title": title, "roles": [], "resources": list(resources.values()), "grants": [], "separations": [],
            "operations": operations, "_valeurs": {"actions": list(ACTIONS), "scope": SCOPES, "roles.kind": list(KINDS)}}


def check_grants(spec: dict, known: set[str] | None, errors: list[str], warnings: list[str]) -> dict:
    """Droits par (rôle, ressource) : {action: périmètre} ; contrôle chaque ligne."""
    roles = {r["id"]: r for r in spec["roles"]}
    resources = {r["id"]: r for r in spec["resources"]}
    for label, items, index in (("roles", spec["roles"], roles), ("resources", spec["resources"], resources)):
        if len(index) < len(items):
            errors.append(f"{label} : identifiant en double")
    rights = {}
    for grant in spec["grants"]:
        role, resource = grant["role"], grant["resource"]
        where = f"{role} / {resource}"
        if role not in roles:
            errors.append(f"{where} : rôle inconnu{near(role, roles)}")
        if resource not in resources:
            errors.append(f"{where} : ressource inconnue{near(resource, resources)}")
        if role not in roles or resource not in resources:
            continue
        held = rights.setdefault((role, resource), {})
        for action in grant["actions"]:
            if action in held:
                errors.append(f"{where} : {VERBS[action]} donné deux fois")
            held[action] = grant["scope"]
        sensitive = resources[resource].get("sensitive")
        if sensitive and grant["scope"] in WIDE and not grant.get("why"):
            errors.append(f"{where} : accès à {SCOPES[grant['scope']]} sur une donnée {SENSITIVE.get(sensitive, sensitive)} sans raison (why)")
        if roles[role]["kind"] == "public" and set(grant["actions"]) - {"lire", "creer"}:
            errors.append(f"{where} : un rôle public ne peut que lire ou créer")
        for ref in grant.get("refs", []):
            if known is not None and ref not in known:
                errors.append(f"{where} : exigence {ref} inconnue{near(ref, known)}")
    for resource, item in resources.items():
        owner = item.get("owner")
        if owner and owner not in roles:
            errors.append(f"{resource} : responsable {owner} inconnu{near(owner, roles)}")
        if not owner:
            warnings.append(f"{resource} : aucun rôle responsable des habilitations (owner)")
        if not any(r == resource for _, r in rights):
            errors.append(f"{resource} : aucun rôle n'y a accès")
    errors += [f"{r} : rôle sans aucun droit" for r in roles if not any(role == r for role, _ in rights)]
    return rights


def check_separations(spec: dict, rights: dict, errors: list[str]) -> None:
    resources, roles = {r["id"] for r in spec["resources"]}, {r["id"] for r in spec["roles"]}
    for rule in spec.get("separations", []):
        if rule["resource"] not in resources:
            errors.append(f"separations : ressource {rule['resource']} inconnue{near(rule['resource'], resources)}")
            continue
        wanted = set(rule["actions"])
        for (role, resource), held in rights.items():
            if resource == rule["resource"] and wanted <= set(held):
                errors.append(f"{role} / {resource} : cumule {' et '.join(VERBS[a] for a in rule['actions'])}, "
                              f"tâches à séparer ({rule['why']})")
    for rule in spec.get("exclusive_roles", []):
        errors += [f"exclusive_roles : rôle {r} inconnu{near(r, roles)}" for r in rule["roles"] if r not in roles]


def check_operations(spec: dict, rights: dict, errors: list[str]) -> list[dict]:
    """Rôles qui peuvent lancer chaque opération d'API."""
    resources, rows = {r["id"] for r in spec["resources"]}, []
    for op in spec.get("operations", []):
        if op["resource"] not in resources:
            errors.append(f"opération {op['id']} : ressource {op['resource']} inconnue{near(op['resource'], resources)}")
            continue
        allowed = [role for (role, resource), held in rights.items() if resource == op["resource"] and op["action"] in held]
        if op.get("public") and not op.get("why"):
            errors.append(f"opération {op['id']} : publique sans raison (why)")
        if not allowed and not op.get("public"):
            errors.append(f"opération {op['id']} : aucun rôle ne peut {VERBS[op['action']]} {op['resource']}")
        rows.append({**op, "roles": allowed})
    return rows


def tests(spec: dict, rights: dict) -> list[dict]:
    """Cas d'accès permis, refusés et hors périmètre, au format des cas de test-plan."""
    roles, resources = ({r["id"]: r["name"] for r in spec[k]} for k in ("roles", "resources"))
    refs = {}
    for grant in spec["grants"]:
        refs.setdefault(grant["resource"], set()).update(grant.get("refs", []))
    sensitive = {r["id"] for r in spec["resources"] if r.get("sensitive")}
    cases = []

    def add(title: str, resource: str, step: str, expected: str) -> None:
        cases.append({"id": f"T-{len(cases) + 1:03d}", "title": title[:200], "refs": sorted(refs[resource]), "kind": "securite",
                      "priority": "haute" if resource in sensitive else "moyenne", "steps": [step], "expected": expected, "automated": True})
    for resource in resources:
        if not refs.get(resource):
            continue
        for role in roles:
            held = rights.get((role, resource), {})
            who, what = roles[role], resources[resource]
            refused = [VERBS[a] for a in ACTIONS if a not in held]
            if held:
                verbs = ", ".join(VERBS[a] for a in held)
                add(f"{who} : accès permis à {what}", resource, f"Avec le rôle {who}, {verbs} : {what}", "Chaque action réussit")
            if refused:
                add(f"{who} : accès refusé à {what}", resource, f"Avec le rôle {who}, tenter de {', '.join(refused)} : {what}",
                    "Chaque action est refusée et tracée, sans révéler l'existence de la donnée")
            if set(held.values()) - {"tout"}:
                scope = ", ".join(sorted({SCOPES[s] for s in held.values() if s != "tout"}))
                add(f"{who} : hors de son périmètre sur {what}", resource,
                    f"Avec le rôle {who}, viser {what} hors de : {scope}", "Accès refusé, y compris en changeant l'identifiant dans l'adresse")
    return cases


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count > 1 else ''}"


def upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def render(spec: dict, rights: dict, operations: list[dict], count: int) -> str:
    roles = spec["roles"]
    out = [f"# Matrice des droits : {spec['title']}", "",
           f"{plural(len(roles), 'rôle')}, {plural(len(spec['resources']), 'ressource')}. Ce qui n'est pas écrit ici est refusé.", "",
           "Lecture : " + ", ".join(f"{letter} {VERBS[a]}" for a, letter in ACTIONS.items()) + ".", "",
           "## Matrice", "", "| Ressource | " + " | ".join(cell(r["name"]) for r in roles) + " |", "| --- |" + " --- |" * len(roles)]
    for resource in spec["resources"]:
        cells = []
        for role in roles:
            by_scope = {}
            for action, scope in rights.get((role["id"], resource["id"]), {}).items():
                by_scope.setdefault(scope, []).append(action)
            cells.append(" ; ".join("".join(ACTIONS[a] for a in ACTIONS if a in acts) + f" ({SCOPES[s]})" for s, acts in by_scope.items()) or "-")
        mark = f" (donnée {SENSITIVE.get(resource['sensitive'], resource['sensitive'])})" if resource.get("sensitive") else ""
        out.append(f"| {cell(resource['name'])}{mark} | " + " | ".join(cells) + " |")
    out += ["", "## Rôles", "", "| Rôle | Nature | Description |", "| --- | --- | --- |"]
    out += [f"| {cell(r['name'])} | {KINDS[r['kind']]} | {cell(r['description'])} |" for r in roles]
    names, things = {r["id"]: r["name"] for r in roles}, {r["id"]: r["name"] for r in spec["resources"]}
    wide = [g for g in spec["grants"] if g.get("why") or g.get("condition")]
    if wide:
        out += ["", "## Droits à justifier ou sous condition", "", "| Rôle | Ressource | Raison | Condition |", "| --- | --- | --- | --- |"]
        out += [f"| {cell(names[g['role']])} | {cell(things[g['resource']])} | {cell(g.get('why', '-'))} | {cell(g.get('condition', '-'))} |" for g in wide]
    rules = [f"- {things[s['resource']]} : un même rôle ne peut pas à la fois {' et '.join(VERBS[a] for a in s['actions'])}. {upper(s['why'])}"
             for s in spec.get("separations", [])]
    rules += [f"- Rôles jamais donnés à la même personne : {', '.join(names[r] for r in s['roles'])}. {upper(s['why'])}"
              for s in spec.get("exclusive_roles", [])]
    if rules:
        out += ["", "## Séparation des tâches", ""] + rules
    if operations:
        out += ["", "## Opérations des API", "", "| Opération | Action | Ressource | Rôles |", "| --- | --- | --- | --- |"]
        out += [f"| {o['id']} | {VERBS[o['action']]} | {cell(things[o['resource']])} | "
                + (f"public : {cell(o['why'])}" if o.get("public") else ", ".join(cell(names[r]) for r in o["roles"])) + " |" for o in operations]
    out += ["", "## Responsables des habilitations", ""]
    out += [f"- {r['name']} : {names[r['owner']] if r.get('owner') else 'à désigner'}" for r in spec["resources"]]
    out += ["", f"{count} cas de test d'accès sont prêts à rejoindre le plan de recette."]
    return "\n".join(out) + "\n"


def write_csv(path: Path, spec: dict, rights: dict, errors: list[str]) -> None:
    lines = [["role", "resource", "action", "scope"]]
    lines += [[role, resource, action, scope] for (role, resource), held in rights.items() for action, scope in held.items()]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows(lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def run_draft(args, report: dict) -> None:
    errors = report["errors"]
    if args.spec.exists():
        errors.append(f"{args.spec} existe déjà : le compléter, ou choisir un autre nom")
    if not (args.api or args.model):
        errors.append("--api api.json ou --model modele.json attendu")
    api = load(args.api, "api", errors) if args.api else {}
    model = load(args.model, "model", errors) if args.model else {}
    if errors:
        return
    try:
        spec = draft(args.title or "Droits d'accès", api, model)
    except (KeyError, TypeError, AttributeError) as error:
        errors.append(f"brouillon impossible : api.json ou modele.json mal formé ({error})")
        return
    args.spec.parent.mkdir(parents=True, exist_ok=True)
    args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report.update({"resources": len(spec["resources"]), "operations": len(spec["operations"]), "outputs": [str(args.spec)]})


def run_build(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return
    known = None
    if args.requirements:
        data = load(args.requirements, "requirements", errors)
        known = {r["id"] for r in data.get("requirements", []) if isinstance(r, dict) and "id" in r}
    errors += [f"{key} : à écrire, le brouillon n'en propose pas" for key in ("roles", "grants") if not spec[key]]
    if errors:
        return
    rights = check_grants(spec, known, errors, warnings)
    check_separations(spec, rights, errors)
    operations = check_operations(spec, rights, errors)
    if errors:
        return
    cases = tests(spec, rights)
    bare = [r["id"] for r in spec["resources"] if not any(g["resource"] == r["id"] and g.get("refs") for g in spec["grants"])]
    if bare:
        warnings.append(f"aucune exigence citée (refs), donc aucun test d'accès : {', '.join(bare)}")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.spec.stem
    md, table, plan = beside(out_dir / f"{stem}.md"), out_dir / f"{stem}.csv", out_dir / f"{stem}.recette.json"
    md.write_text(render(spec, rights, operations, len(cases)), encoding="utf-8", newline="\n")
    write_csv(table, spec, rights, errors)
    plan.write_text(json.dumps({"cases": cases}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report.update({"roles": len(spec["roles"]), "resources": len(spec["resources"]), "operations": len(operations),
                   "tests": len(cases), "outputs": [str(md), str(table), str(plan)]})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="matrice des droits (droits.json)")
    parser.add_argument("--draft", action="store_true", help="écrit le brouillon depuis les API et le modèle de données")
    parser.add_argument("--api", type=Path, help="avec --draft : api.json d'api-contract")
    parser.add_argument("--model", type=Path, help="avec --draft : modele.json de data-model")
    parser.add_argument("--title", help="avec --draft : titre de la matrice")
    parser.add_argument("--requirements", type=Path, help="exigences.json : exigences citées vérifiées")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("matrice des droits attendue (droits.json)")
    report = {"input": str(args.spec), "roles": 0, "resources": 0, "operations": 0, "tests": 0, "outputs": [], "errors": [], "warnings": []}
    (run_draft if args.draft else run_build)(args, report)
    extra = len(report["errors"]) - MAX_LISTED
    if extra > 0:
        report["errors"][MAX_LISTED:] = [f"... et {extra} autres"]
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
