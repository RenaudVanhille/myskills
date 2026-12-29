# /// script
# requires-python = ">=3.10"
# ///
"""Construit le plan de reprise des données : correspondance champ à champ, contrôles, chargement et bascule.

Le modèle décide des règles de transformation et de la bascule dans
`reprise.json` ; le script, et non le modèle :
- écrit le brouillon (--draft) depuis les modèles de données source et cible
  (modele.json de data-model, tiré du SQL d'un existant par model_import.py) :
  entités et champs rapprochés par leur nom, restes listés à traiter ;
- contrôle que rien n'est oublié : chaque entité et chaque champ source est
  repris ou écarté avec sa raison, chaque champ cible obligatoire est
  alimenté, types compatibles avec la règle, valeurs de transcodage données ;
- calcule l'ordre de chargement (clés étrangères et relations de la cible),
  la durée de chargement (volumes, débit), l'enchaînement de la bascule
  heure par heure et le dernier moment du retour arrière ;
- écrit <nom>.md (à lire) et <nom>.csv (correspondance, relu).

    uv run scripts/migration_build.py reprise.json --draft --source ID=modele.json [--source ...] --target modele.json [--title T]
    uv run scripts/migration_build.py reprise.json [--out-dir DOSSIER] | --schema
"""

import argparse
import csv
import difflib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from skill_paths import absent, schema_of  # noqa: E402
from spec_schema import check, print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, from_data, near  # noqa: E402

MODES = {"big-bang": "bascule en une fois", "lots": "bascule par lots", "parallele": "fonctionnement en parallèle",
         "fil-de-l-eau": "reprise au fil de l'eau"}
RULES = {"copie": "copie", "conversion": "conversion", "transcodage": "transcodage", "calcul": "calcul",
         "defaut": "valeur par défaut", "genere": "généré par la cible", "vide": "laissé vide"}
KINDS = {"arret": "arrêt", "extraction": "extraction", "chargement": "chargement", "controle": "contrôle",
         "go-no-go": "décision", "ouverture": "ouverture", "autre": "autre"}
# Types que la règle copie accepte sans perte : type source -> types cibles.
LOSSLESS = {"uuid": {"string", "text"}, "string": {"text"}, "text": set(), "integer": {"number", "decimal", "string", "text"},
            "number": {"string", "text"}, "decimal": {"string", "text"}, "boolean": {"string", "text"},
            "date": {"datetime", "string", "text"}, "datetime": {"string", "text"}, "json": {"text"}, "binary": set()}
CLOSE = 0.72
TODO = "à préciser"
MAX_LISTED = 20


def plain(name: str) -> str:
    """Nom sans accent ni casse ni séparateur, pour rapprocher deux noms."""
    text = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def number(value: float) -> str:
    text = f"{value:,.1f}".removesuffix(".0")
    return text.replace(",", " ").replace(".", ",")


def closest(name: str, choices) -> str | None:
    by_plain = {plain(c): c for c in choices}
    found = difflib.get_close_matches(plain(name), by_plain, n=1, cutoff=CLOSE)
    return by_plain[found[0]] if found else None


def read_model(path: Path, label: str, errors: list[str], warnings: list[str]) -> dict:
    """Entités d'un modele.json : {nom: {champ: définition}}, clés étrangères des relations comprises."""
    try:
        model = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{label} : {path} illisible ({error})")
        return {}
    schema = schema_of("data-model", "model_build.py")
    if schema is None:
        warnings.append(f"{label} : modèle non vérifié : " + absent("data-model", "model_build.py"))
    else:
        invalid = check(model, schema)
        if invalid:
            errors += [f"{label} : {path.name} : {e}" for e in invalid[:5]]
            return {}
    try:
        entities = {e["name"]: {f["name"]: dict(f) for f in e["fields"]} for e in model["entities"]}
        links = []
        for rel in model.get("relations", []):
            parent, child = rel["from"], rel["to"]
            if rel["kind"] == "n-n":
                links.append(f"{parent}-{child}")
            elif parent in entities and child in entities:
                known = any(f.get("ref") == parent for f in entities[child].values())
                if not known:
                    entities[child][f"{snake(parent)}_id"] = {
                        "name": f"{snake(parent)}_id", "type": key_type(entities[parent]), "ref": parent,
                        "required": bool(rel.get("required"))}
    except (KeyError, TypeError, AttributeError) as error:
        errors.append(f"{label} : {path.name} n'est pas un modele.json de data-model ({error})")
        return {}
    return {"entities": entities, "links": links}


def key_type(fields: dict) -> str:
    return next((f["type"] for f in fields.values() if f.get("key")), "uuid")


def rule_for(source: dict, target: dict) -> str:
    same = source["type"] == target["type"] or target["type"] in LOSSLESS[source["type"]]
    return "copie" if same else "conversion"


def draft(title: str, sources: dict, target: dict, paths: dict, target_path: str) -> dict:
    """Correspondance proposée par les noms ; ce qui n'est pas rapproché reste dans _a_traiter."""
    mappings, done = [], set()
    free = {f"{sid}.{name}": fields for sid, model in sources.items() for name, fields in model["entities"].items()}
    for name, fields in target["entities"].items():
        ranked = {key.split(".", 1)[1]: key for key in free if key not in done}
        match = closest(name, ranked)
        if not match:
            continue
        key = ranked[match]
        done.add(key)
        left, rows, missing = dict(free[key]), [], []
        exact = {plain(f): f for f in left}
        for field in sorted(fields.values(), key=lambda f: plain(f["name"]) not in exact):
            found = exact.get(plain(field["name"])) if exact.get(plain(field["name"])) in left else closest(field["name"], left)
            if found:
                row = {"to": field["name"], "from": [found], "rule": rule_for(left.pop(found), field)}
                if row["rule"] == "conversion":
                    row["_a_preciser"] = "detail : règle de conversion"
                rows.append(row)
            else:
                missing.append(field["name"] + (" (obligatoire)" if field.get("required") or field.get("key") else ""))
        mappings.append({"target": name, "source": key, "volume": 0, "fields": rows, "ignored": [],
                         "_a_traiter": {"champs_cible_sans_source": missing, "champs_source_non_repris": sorted(left)}})
    mapped = {m["target"] for m in mappings}
    return {"title": title, "sources": [{"id": sid, "model": path} for sid, path in paths.items()],
            "target_model": target_path, "strategy": {"mode": "big-bang", "why": TODO}, "throughput": 0,
            "mappings": mappings, "not_migrated": [], "new_only": [], "rehearsals": [],
            "_a_traiter": {"entites_source_sans_cible": sorted(set(free) - done),
                           "entites_cible_sans_source": [n for n in target["entities"] if n not in mapped],
                           "relations_n_n_cible": target["links"],
                           "relations_n_n_source": [f"{sid}.{link}" for sid, m in sources.items() for link in m["links"]],
                           "regles_possibles": list(RULES), "modes_possibles": list(MODES),
                           "bascule": "cutover à écrire : window_hours, steps, rollback"}}


def check_field(where: str, row: dict, source: dict, goal: dict, errors: list[str], warnings: list[str]) -> None:
    rule, origin = row["rule"], row.get("from", [])
    unknown = [f for f in origin if f not in source]
    errors += [f"{where} : champ source {f} inconnu{near(f, source)}" for f in unknown]
    if unknown:
        return
    mandatory = goal.get("required") or goal.get("key")
    if rule in ("copie", "conversion", "transcodage") and not origin:
        errors.append(f"{where} : règle {rule} sans champ source (from)")
        return
    if rule in ("defaut", "genere", "vide") and origin:
        errors.append(f"{where} : règle {rule} avec un champ source : l'écarter dans ignored")
    if rule in ("conversion", "calcul", "defaut") and not row.get("detail"):
        errors.append(f"{where} : règle {rule} sans detail (formule, format ou valeur)")
    if rule == "transcodage" and not (row.get("values") or row.get("detail")):
        errors.append(f"{where} : transcodage sans table (values) ni référence de table (detail)")
    if rule == "vide" and mandatory:
        errors.append(f"{where} : champ obligatoire laissé vide")
    if rule == "copie":
        if len(origin) > 1:
            errors.append(f"{where} : copie de plusieurs champs : règle calcul ou conversion")
        elif source[origin[0]]["type"] != goal["type"] and goal["type"] not in LOSSLESS[source[origin[0]]["type"]]:
            errors.append(f"{where} : copie de {source[origin[0]]['type']} vers {goal['type']} : règle conversion")
    optional = [f for f in origin if not (source[f].get("required") or source[f].get("key"))]
    if mandatory and optional and rule != "calcul" and not row.get("if_empty"):
        warnings.append(f"{where} : obligatoire, mais {', '.join(optional)} peut être vide dans la source : dire quoi faire (if_empty)")


def check_mappings(spec: dict, sources: dict, target: dict, errors: list[str], warnings: list[str]) -> list[dict]:
    """Correspondance contrôlée ; rend une ligne par champ cible, pour le document et le CSV."""
    entities = {f"{sid}.{n}": f for sid, m in sources.items() for n, f in m["entities"].items()}
    rows, used, fed = [], {}, {}
    for m in spec["mappings"]:
        where = f"{m['source']} → {m['target']}"
        source, goal = entities.get(m["source"]), target["entities"].get(m["target"])
        if source is None:
            errors.append(f"{where} : entité source inconnue{near(m['source'], entities)}")
        if goal is None:
            errors.append(f"{where} : entité cible inconnue{near(m['target'], target['entities'])}")
        if source is None or goal is None:
            continue
        taken = used.setdefault(m["source"], set())
        fed.setdefault(m["target"], []).append(m)
        seen = set()
        for row in m["fields"]:
            spot = f"{where} : {row['to']}"
            if row["to"] in seen:
                errors.append(f"{spot} : champ cible alimenté deux fois")
            seen.add(row["to"])
            if row["to"] not in goal:
                errors.append(f"{spot} : champ cible inconnu{near(row['to'], goal)}")
                continue
            check_field(spot, row, source, goal[row["to"]], errors, warnings)
            taken.update(row.get("from", []))
            rows.append({"mapping": m, "row": row,
                         "personal": goal[row["to"]].get("personal") or next(
                             (source[f]["personal"] for f in row.get("from", []) if source.get(f, {}).get("personal")), "")})
        for item in m.get("ignored", []):
            if item["field"] not in source:
                errors.append(f"{where} : champ écarté {item['field']} inconnu{near(item['field'], source)}")
            elif item["field"] in {f for row in m["fields"] for f in row.get("from", [])}:
                errors.append(f"{where} : {item['field']} est à la fois repris et écarté")
            taken.add(item["field"])
        missing = [n for n, f in goal.items() if (f.get("required") or f.get("key")) and n not in seen]
        if missing:
            errors.append(f"{where} : champ(s) obligatoire(s) non alimenté(s) : {', '.join(missing)}")
        empty = [n for n in goal if n not in seen and n not in missing]
        if empty:
            warnings.append(f"{where} : champ(s) cible laissé(s) vide(s) sans le dire (règle vide) : {', '.join(empty)}")
    for name, taken in used.items():
        lost = [f for f in entities[name] if f not in taken]
        if lost:
            errors.append(f"{name} : champ(s) source oublié(s), à reprendre ou à écarter (ignored) : {', '.join(lost)}")
    apart = {e["entity"] for e in spec.get("not_migrated", [])}
    fresh = {e["entity"] for e in spec.get("new_only", [])}
    errors += [f"not_migrated : {n} inconnue{near(n, entities)}" for n in sorted(apart - set(entities) - {f"{sid}.{link}" for sid, m in sources.items() for link in m["links"]})]
    errors += [f"new_only : {n} inconnue{near(n, target['entities'])}" for n in sorted(fresh - set(target["entities"]))]
    errors += [f"{n} : à la fois reprise et écartée (not_migrated)" for n in sorted(apart & set(used))]
    errors += [f"{n} : à la fois alimentée et déclarée neuve (new_only)" for n in sorted(fresh & set(fed))]
    errors += [f"{n} : entité source oubliée, à reprendre ou à écarter (not_migrated)" for n in entities if n not in used and n not in apart]
    errors += [f"{n} : entité cible sans source : la déclarer dans new_only" for n in target["entities"] if n not in fed and n not in fresh]
    for name, several in fed.items():
        if len(several) > 1 and not all(m.get("dedupe") for m in several):
            errors.append(f"{name} : alimentée par {len(several)} sources sans règle de dédoublonnage (dedupe)")
    joins = {f"{sid}.{link}" for sid, m in sources.items() for link in m["links"]}
    kept = {x["source"] for x in spec.get("links", []) if x.get("source")}
    errors += [f"links : source {n} inconnue{near(n, joins)}" for n in sorted(kept - joins)]
    errors += [f"{n} : relation n-n source oubliée, à reprendre (links.source) ou à écarter (not_migrated)"
               for n in sorted(joins - kept - apart)]
    declared = {x["relation"] for x in spec.get("links", [])}
    errors += [f"links : relation {n} inconnue{near(n, target['links'])}" for n in sorted(declared - set(target["links"]))]
    errors += [f"{n} : relation n-n de la cible sans règle de reprise (links)" for n in target["links"] if n not in declared]
    return rows


def load_order(target: dict, names: list[str], warnings: list[str]) -> list[list[str]]:
    """Vagues de chargement : une entité après celles qu'elle référence."""
    needs = {n: {f["ref"] for f in target["entities"][n].values() if f.get("ref") in names and f["ref"] != n} for n in names}
    loops = [n for n in names if any(f.get("ref") == n for f in target["entities"][n].values())]
    if loops:
        warnings.append(f"référence à soi-même ({', '.join(loops)}) : charger en deux passes ou contraintes différées")
    waves, done = [], set()
    while len(done) < len(names):
        wave = [n for n in names if n not in done and needs[n] <= done]
        if not wave:
            wave = [n for n in names if n not in done]
            warnings.append(f"références croisées entre {', '.join(wave)} : charger en deux passes ou contraintes différées")
        waves.append(wave)
        done.update(wave)
    return waves


def schedule(spec: dict, load_hours: float | None, errors: list[str], warnings: list[str]) -> list[dict]:
    """Bascule au plus tôt : début et fin de chaque étape en heures depuis l'arrêt."""
    cut = spec.get("cutover")
    if not cut:
        if spec["strategy"]["mode"] != "fil-de-l-eau":
            errors.append(f"cutover absent : obligatoire pour une {MODES[spec['strategy']['mode']]}"
                          if spec["strategy"]["mode"] != "parallele" else "cutover absent : la fin du parallèle est aussi une bascule")
        return []
    steps, ends, plan = {s["id"]: s for s in cut["steps"]}, {}, []
    if len(steps) < len(cut["steps"]):
        errors.append("cutover : identifiant d'étape en double")
        return []
    for s in cut["steps"]:
        errors += [f"cutover : {s['id']} après une étape inconnue ({a}){near(a, steps)}" for a in s.get("after", []) if a not in steps]
    if errors:
        return []
    while len(ends) < len(steps):
        ready = [s for s in cut["steps"] if s["id"] not in ends and all(a in ends for a in s.get("after", []))]
        if not ready:
            errors.append("cutover : étapes qui s'attendent en boucle : " + ", ".join(i for i in steps if i not in ends))
            return []
        for s in ready:
            start = max((ends[a] for a in s.get("after", [])), default=0)
            ends[s["id"]] = start + s["hours"]
            plan.append({**s, "start": start, "end": ends[s["id"]]})
    plan.sort(key=lambda s: (s["start"], s["end"]))
    total, window, back = max(ends.values()), cut["window_hours"], cut["rollback"]
    if total > window:
        warnings.append(f"bascule de {number(total)} h pour une fenêtre de {number(window)} h : réduire, découper en lots ou négocier")
    if not any(s["kind"] == "go-no-go" for s in plan):
        errors.append("cutover : aucune étape de décision (kind go-no-go) avant l'ouverture")
    if not any(s["kind"] == "controle" for s in plan):
        errors.append("cutover : aucune étape de contrôle des données chargées (kind controle)")
    if back["until"] not in steps:
        errors.append(f"cutover : rollback.until désigne une étape inconnue ({back['until']}){near(back['until'], steps)}")
    elif ends[back["until"]] + back["hours"] > window:
        warnings.append(f"retour arrière décidé à l'étape {back['until']} : fini à {number(ends[back['until']] + back['hours'])} h, "
                        f"hors de la fenêtre de {number(window)} h")
    planned = sum(s["hours"] for s in plan if s["kind"] == "chargement")
    if load_hours is not None and load_hours > planned:
        warnings.append(f"chargement estimé à {number(load_hours)} h (volumes et débit), {number(planned)} h prévues dans la bascule")
    return plan


def check_rehearsals(spec: dict, personal: int, errors: list[str], warnings: list[str]) -> None:
    rehearsals = spec.get("rehearsals", [])
    if not rehearsals:
        warnings.append("aucune répétition prévue : au moins une à volume réel avant la bascule")
    elif not any(r.get("full_volume") for r in rehearsals):
        warnings.append("aucune répétition à volume réel (full_volume) : la durée de chargement reste une hypothèse")
    for r in rehearsals:
        # Une donnée pseudonymisée reste personnelle (RGPD, considérant 26) ; anonymisée, elle ne l'est plus.
        if r["data"] in ("reelles", "pseudonymisees") and personal and not r.get("protection"):
            kind = "réelles" if r["data"] == "reelles" else "pseudonymisées"
            errors.append(f"répétition {r['name']} : données personnelles {kind} sans mesure de protection (protection)")


def controls(rows: list[dict], target: dict, mappings: list[dict]) -> list[tuple[str, str]]:
    """Contrôles de rapprochement déduits de la correspondance."""
    out = []
    for m in mappings:
        goal = target["entities"][m["target"]]
        mine = [r["row"] for r in rows if r["mapping"] is m]
        out.append((m["target"], f"Lignes lues dans {m['source']}" + (f" (filtre : {m['filter']})" if m.get("filter") else "")
                    + " = lignes chargées + rejets" + (" + doublons écartés" if m.get("dedupe") else "")))
        sums = [r for r in mine if goal[r["to"]]["type"] in ("decimal", "number") and r["rule"] == "copie"]
        out += [(m["target"], f"Somme de {r['from'][0]} dans la source = somme de {r['to']} dans la cible, rejets compris") for r in sums]
        out += [(m["target"], f"{r['to']} : aucune valeur hors de la table de transcodage") for r in mine if r["rule"] == "transcodage"]
        refs = [f"{r['to']} ({goal[r['to']]['ref']})" for r in mine if goal[r["to"]].get("ref")]
        if refs:
            out.append((m["target"], "Aucune ligne orpheline : " + ", ".join(refs)))
        out += [(m["target"], text) for text in m.get("checks", [])]
    return out


def describe(row: dict) -> str:
    text = RULES[row["rule"]] + (f" : {row['detail']}" if row.get("detail") else "")
    if row.get("values"):
        text += " (" + ", ".join(f"{k} → {v}" for k, v in row["values"].items()) + ")"
    return text + (f" ; si vide : {row['if_empty']}" if row.get("if_empty") else "")


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count < 2 else many}"


def render(spec: dict, rows: list[dict], target: dict, waves: list, plan: list, facts: dict) -> str:
    mode = spec["strategy"]
    out = [f"# Reprise des données : {spec['title']}", "", "> [!summary] En bref",
           # La raison reprend souvent le nom de la stratégie : il n'est alors pas écrit deux fois.
           f"> {mode['why']}" if mode["why"].lower().startswith(MODES[mode["mode"]]) else f"> {MODES[mode['mode']].capitalize()} : {mode['why']}",
           f"> {plural(len(spec['mappings']), 'entité reprise', 'entités reprises')}, {plural(len(rows), 'champ alimenté', 'champs alimentés')}, "
           f"{number(facts['volume'])} lignes"
           + (f", chargement estimé à {number(facts['load_hours'])} h" if facts["load_hours"] is not None else "") + "."]
    if plan:
        out.append(f"> Bascule en {number(facts['cutover_hours'])} h pour une fenêtre de {number(spec['cutover']['window_hours'])} h.")
    if facts["personal"]:
        out.append(f"> {plural(facts['personal'], 'champ de données personnelles repris', 'champs de données personnelles repris')}.")
    out += ["", "## Correspondance", ""]
    for m in spec["mappings"]:
        out += [f"### {m['source']} → {m['target']}", ""]
        notes = [f"{number(m['volume'])} lignes"] + [f"{label} : {m[k].rstrip(' .')}" for k, label in
                 (("filter", "filtre"), ("dedupe", "dédoublonnage"), ("rejects", "rejets")) if m.get(k)]
        out += ["Volume et règles : " + " ; ".join(notes) + ".", "", "| Champ cible | Champ source | Règle | Donnée personnelle |",
                "| --- | --- | --- | --- |"]
        out += [f"| {r['row']['to']} | {', '.join(r['row'].get('from', [])) or '-'} | {cell(describe(r['row']))} | {r['personal'] or '-'} |"
                for r in rows if r["mapping"] is m]
        if m.get("ignored"):
            out += ["", "Champs source écartés :", ""] + [f"- {i['field']} : {i['why']}" for i in m["ignored"]]
        out.append("")
    if spec.get("links"):
        out += ["### Relations n-n", ""] + [f"- {x['relation']} : {x['rule']}" for x in spec["links"]] + [""]
    if spec.get("not_migrated"):
        out += ["## Données non reprises", ""] + [f"- {e['entity']} : {e['why']}" for e in spec["not_migrated"]] + [""]
    if spec.get("new_only"):
        out += ["## Entités neuves", ""] + [f"- {e['entity']} : {e['why']}" for e in spec["new_only"]] + [""]
    out += ["## Ordre de chargement", ""] + [f"{i}. {', '.join(w)}" for i, w in enumerate(waves, 1)]
    out += ["", "## Contrôles de rapprochement", "", "| Entité | Contrôle |", "| --- | --- |"]
    out += [f"| {name} | {cell(text)} |" for name, text in controls(rows, target, spec["mappings"])]
    if spec.get("rehearsals"):
        out += ["", "## Répétitions", "", "| Répétition | Données | Volume réel | Objectif | Protection |", "| --- | --- | --- | --- | --- |"]
        names = {"reelles": "réelles", "pseudonymisees": "pseudonymisées", "anonymisees": "anonymisées", "fictives": "fictives"}
        out += [f"| {cell(r['name'])} | {names[r['data']]} | {'oui' if r.get('full_volume') else 'non'} | {cell(r['goal'])} | "
                f"{cell(r.get('protection', '-'))} |" for r in spec["rehearsals"]]
    if plan:
        out += ["", "## Bascule", "", "| Début | Fin | Étape | Nature | Responsable |", "| --- | --- | --- | --- | --- |"]
        out += [f"| H+{number(s['start'])} | H+{number(s['end'])} | {s['id']} {cell(s['title'])} | {KINDS[s['kind']]} | {cell(s['owner'])} |" for s in plan]
        back = spec["cutover"]["rollback"]
        end = next(s["end"] for s in plan if s["id"] == back["until"])
        out += ["", f"Retour arrière possible jusqu'à la fin de {back['until']} (H+{number(end)}), en {number(back['hours'])} h : {back['how']}"]
    return "\n".join(out) + "\n"


def write_csv(path: Path, rows: list[dict], errors: list[str]) -> None:
    lines = [["source", "source_fields", "target", "target_field", "rule", "detail", "personal"]]
    lines += [[r["mapping"]["source"], ", ".join(r["row"].get("from", [])), r["mapping"]["target"], r["row"]["to"],
               r["row"]["rule"], describe(r["row"]), r["personal"]] for r in rows]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, delimiter=";").writerows(lines)
    with open(path, encoding="utf-8", newline="") as handle:
        if list(csv.reader(handle, delimiter=";")) != lines:
            errors.append(f"{path.name} : relecture différente des lignes écrites")


def run_draft(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    if args.spec.exists():
        errors.append(f"{args.spec} existe déjà : le compléter, ou choisir un autre nom")
    pairs = dict(s.split("=", 1) for s in args.source or [] if re.match(r"^[A-Za-z][A-Za-z0-9-]*=.", s))
    if len(pairs) < len(args.source or []) or not pairs:
        errors.append("--source ID=modele.json attendu, un identifiant différent par système source")
    if not args.target:
        errors.append("--target modele.json attendu")
    if errors:
        return
    sources = {sid: read_model(Path(p), f"source {sid}", errors, warnings) for sid, p in pairs.items()}
    target = read_model(args.target, "cible", errors, warnings)
    if errors:
        return

    def relative(path) -> str:
        return Path(os.path.relpath(path, args.spec.parent)).as_posix()
    spec = draft(args.title or "Reprise", sources, target, {s: relative(p) for s, p in pairs.items()}, relative(args.target))
    args.spec.parent.mkdir(parents=True, exist_ok=True)
    args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report.update({"mappings": len(spec["mappings"]), "fields": sum(len(m["fields"]) for m in spec["mappings"]),
                   "outputs": [str(args.spec)]})
    warnings.append("brouillon rapproché par les noms seulement : relire chaque ligne et vider les listes _a_traiter")


def run_build(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return
    base = args.spec.parent
    if len({s["id"] for s in spec["sources"]}) < len(spec["sources"]):
        errors.append("sources : identifiant en double")
    sources = {s["id"]: read_model(from_data(base, s["model"]), f"source {s['id']}", errors, warnings) for s in spec["sources"]}
    target = read_model(from_data(base, spec["target_model"]), "cible", errors, warnings)
    if errors:
        return
    if spec["strategy"]["why"] == TODO:
        errors.append("strategy : mode et raison (why) à choisir, le brouillon n'en propose pas")
    rows = check_mappings(spec, sources, target, errors, warnings)
    personal = sum(1 for r in rows if r["personal"])
    check_rehearsals(spec, personal, errors, warnings)
    volume = sum(m["volume"] for m in spec["mappings"])
    unknown = [m["source"] for m in spec["mappings"] if not m["volume"]]
    if unknown:
        warnings.append(f"volume inconnu (0) : {', '.join(unknown)}")
    load_hours = round(volume / spec["throughput"], 1) if spec.get("throughput") else None
    if load_hours is None:
        warnings.append("débit de chargement (throughput, lignes par heure) inconnu : durée non estimée, à mesurer en répétition")
    plan = schedule(spec, load_hours, errors, warnings)
    if errors:
        return
    names = [n for n in target["entities"] if any(m["target"] == n for m in spec["mappings"])]
    waves = load_order(target, names, warnings)
    facts = {"volume": volume, "load_hours": load_hours, "personal": personal,
             "cutover_hours": max((s["end"] for s in plan), default=None)}
    out_dir = args.out_dir or base
    out_dir.mkdir(parents=True, exist_ok=True)
    md, table = beside(out_dir / f"{args.spec.stem}.md"), out_dir / f"{args.spec.stem}.csv"
    md.write_text(render(spec, rows, target, waves, plan, facts), encoding="utf-8", newline="\n")
    write_csv(table, rows, errors)
    report.update({"mappings": len(spec["mappings"]), "fields": len(rows), **facts, "load_waves": waves,
                   "outputs": [str(md), str(table)]})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="plan de reprise (reprise.json)")
    parser.add_argument("--draft", action="store_true", help="écrit le brouillon depuis les modèles source et cible")
    parser.add_argument("--source", action="append", metavar="ID=modele.json", help="avec --draft : modèle d'un système source")
    parser.add_argument("--target", type=Path, help="avec --draft : modèle de données cible")
    parser.add_argument("--title", help="avec --draft : titre du plan")
    parser.add_argument("--out-dir", type=Path, help="dossier des fichiers produits (défaut : celui du .json)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("plan de reprise attendu (reprise.json)")
    report = {"input": str(args.spec), "mappings": 0, "fields": 0, "volume": 0, "load_hours": None, "personal": 0,
              "cutover_hours": None, "load_waves": [], "outputs": [], "errors": [], "warnings": []}
    (run_draft if args.draft else run_build)(args, report)
    for key in ("errors", "warnings"):
        extra = len(report[key]) - MAX_LISTED
        if extra > 0:
            report[key][MAX_LISTED:] = [f"... et {extra} autres"]
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
