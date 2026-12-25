# /// script
# requires-python = ">=3.10"
# ///
"""Assemble la présentation d'un dossier d'architecture à partir des étapes déjà validées.

Lit le dossier du workflow, sans rien demander au modèle :
- options.json (validé contre le schéma d'options_build.py) et le catalogue
  d'exigences qu'il cite ; decision.json s'il existe ;
- les PNG des schémas déjà exportés (schemas/option-<id>.drawio.png pour une
  option cloud, sinon la page de schemas/architectures.drawio).
Écrit presentation.md, au format que l'agent externe concepteur-deck convertit
(front matter, parties, une consigne de visuel par section) : chaque donnée
n'y figure qu'une fois (chiffres clés, exigences indispensables, notes par
critère en graphique, scores, écarts, comparaison, un schéma par option,
décision, couverture par l'option retenue, conséquences et questions
ouvertes). Le détail va dans les notes de l'orateur. La présentation se
délègue ensuite à concepteur-deck avec pptx_publish.py (skill markdown-publish). Les scores et contrôles
sont ceux d'options_build.py (skill architecture-options), appelé par son
contrat (`requires`).

Avec --readout synthese.json (readout.py, skill architecture-dossier), le support d'une restitution suit
le public de la synthèse : en bref, proposition de valeur (commercial), décisions attendues, besoin,
solution, bénéfices, coût (par parcours, coût complet et retour sur investissement repris de readout.py),
risques, schémas du public visé, suite ; le deck d'options passe en annexe (entier pour un public
technique, options et décision seulement sinon). Un dossier sans options.json (migration, urbanisation,
conformité, rétro-documentation) se restitue de même : pas de deck d'options, et pour un public technique
les PNG de ses schémas en annexe.

    uv run scripts/deck_build.py DOSSIER [--out presentation.md]
                                 [--readout synthese.json [--journeys P.json] [--totals T.json] [--scenario ID]]
                                 [--tender ao.json]

Avec --tender ao.json (tender-response), c'est le support de soutenance : critères de notation et leur
poids, une diapositive par critère noté tirée de la section memoire/<thème>.md du mémoire technique,
la synthèse de l'offre en tête si --readout est donné, la solution en annexe.
"""

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
from skill_paths import absent, find_script, load_module, schema_of  # noqa: E402
from spec_schema import check, input_schema, validate  # noqa: E402
from text_tools import data_file, from_data  # noqa: E402

# Mêmes scores, contrôles et libellés que la comparaison validée (skill architecture-options).
OPTIONS = load_module("architecture-options", "options_build.py")

PER_LIST = 6  # éléments visibles par liste ; la suite va dans les notes


def short(text: str, limit: int = 90) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def notes(lines: list[str]) -> list[str]:
    body = " ".join(" ".join(str(line).split()) for line in lines if line).replace("-->", "→")
    return [f"<!-- notes: {body} -->"] if body else []


def section(title: str, kind: str | None, body: list[str], speaker: list[str] = (), part: str | None = None) -> list[str]:
    head = [f"## {title}"] + ([f"<!-- part: {part} -->"] if part else []) + ([f"<!-- slide: {kind} -->"] if kind else [])
    return head + [""] + body + [""] + [n + "\n" for n in notes(list(speaker))]


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + \
           ["| " + " | ".join(OPTIONS.cell(v) for v in row) + " |" for row in rows]


def schema_image(folder: Path, option: dict, index: int) -> Path | None:
    """PNG déjà exporté : schéma cloud de l'option, sinon sa page de architectures.drawio."""
    names = [f"option-{option['id'].lower()}.drawio.png",
             "architectures.drawio.png" if index == 0 else f"architectures-{index + 1}.drawio.png"]
    return next((folder / "schemas" / n for n in names if (folder / "schemas" / n).is_file()), None)


def build(folder: Path, spec: dict, criteria: list[dict], ranking: list[dict], catalog: dict,
          out: Path, warnings: list[str]) -> tuple[str, int, int]:
    options = {o["id"]: o for o in spec["options"]}
    decision, rec = spec.get("decision"), spec["recommendation"]
    target = options[(decision or rec)["option"]]
    kept = [r for r in catalog.values() if r.get("status", "retenue") == "retenue"]
    key = [r for r in kept if r["priority"] == "indispensable"]
    questions = [(r["id"], q) for r in kept for q in r.get("questions", [])]
    title = spec.get("title") or "Options d'architecture"
    context = " ".join((spec.get("context") or "").split())
    front = ["---", f"title: {json.dumps(short(title, 60), ensure_ascii=False)}"]
    if context and len(context) <= 140:
        front.append(f"subtitle: {json.dumps(context, ensure_ascii=False)}")
    if decision:
        front.append(f"author: {json.dumps(decision['by'], ensure_ascii=False)}")
        if decision.get("date"):
            front.append(f"date: {json.dumps(decision['date'])}")
    front += [f"purpose: {'technical' if decision else 'proposal'}", "lang: fr", "---", "", f"# {title}", ""]
    lines, sections, images = front, 0, 0

    def add(*args, **kwargs):
        nonlocal sections
        lines.extend(section(*args, **kwargs))
        sections += 1

    # 1. Le besoin
    functional = sum(1 for r in kept if OPTIONS.nature(r) == "fonctionnelle")
    figures = [f"- **{len(kept)}** exigences retenues, dont {functional} fonctionnelles",
               f"- **{len(key)}** indispensables, à couvrir par toute option recevable"]
    if questions:
        figures.append(f"- **{len(questions)}** questions encore ouvertes")
    docs = sorted({s["doc"] for r in kept for s in r.get("sources", [])})
    part = "Le besoin"
    if context and len(context) > 140:
        add("Contexte", "text", [context], part=part)
        part = None
    add("Les exigences en chiffres", "stats", ["Le catalogue validé à l'étape exigences.", ""] + figures,
        [f"Sources : {', '.join(docs)}." if docs else ""], part=part)
    add("Exigences indispensables", "table",
        table(["Exigence", "Intitulé", "Mesure"], [[r["id"], short(r["title"], 40), short(r.get("metric", "–"), 40)]
                                                   for r in key]))
    glossary = catalog_glossary(folder, spec)
    if glossary:
        add("Glossaire", "table", table(["Terme", "Définition"],
                                        [[g["term"], short(g["definition"], 80)] for g in glossary]))

    # 2. Les options
    add("Options étudiées", "cards", [f"- **Option {o['id']}**: {short(o['name'], 80)}" for o in spec["options"]],
        [f"Option {o['id']} : {o['summary']}" for o in spec["options"]], part="Les options")
    rows = [[short(c["name"], 30)] + [str(o["scores"].get(c["id"], 0)) for o in spec["options"]] for c in criteria]
    add("Notes par critère", "chart",
        ["Notes de 1 à 5, pondérées par la priorité des exigences du critère.", ""]
        + table(["Critère"] + [f"Option {o['id']}" for o in spec["options"]], rows),
        [f"{c['name']} (poids {c['weight']}) : " + " ; ".join(
            f"{o['id']} {o['scores'].get(c['id'], '-')}" + (f", {o['score_notes'][c['id']]}"
                                                            if c["id"] in o.get("score_notes", {}) else "")
            for o in spec["options"]) + "." for c in criteria])
    add("Score pondéré", "stats",
        [f"- **{r['score']} %** option {r['option']}, "
         + (f"éliminée : {', '.join(r['blocking'])} non couverte" if r["blocking"] else "recevable")
         for r in ranking],
        ["Somme des notes pondérées, en pourcentage du maximum ; une option qui laisse une exigence "
         "indispensable non couverte est éliminée."])
    gaps = [[gid, f"Option {o['id']}", OPTIONS.LEVELS[g["level"]], short(g["note"], 40)]
            for o in spec["options"] for gid, g in o.get("gaps", {}).items()]
    if gaps:
        add("Écarts aux exigences", "table", ["Les exigences absentes sont couvertes par toutes les options.", ""]
            + table(["Exigence", "Option", "Couverture", "Note"], gaps))
    lines += ["## Comparaison des options", ""]
    sections += 1
    for option in spec["options"]:
        items = [f"Avantage : {p}" for p in option.get("pros", [])] + \
            [f"Limite : {c}" for c in option.get("cons", [])] + [f"Risque : {r}" for r in option.get("risks", [])]
        lines += [f"### Option {option['id']}", ""] + [f"- {short(i, 80)}" for i in items[:7]] + [""]
    for index, option in enumerate(spec["options"]):
        image = schema_image(folder, option, index)
        if image is None:
            warnings.append(f"option {option['id']} : schéma non exporté, diapositive omise (uv run "
                            f"../diagram-export/scripts/export.py schemas/architectures.drawio --format png)")
            continue
        rel = Path(os.path.relpath(image, out.parent)).as_posix()
        comps = [c["label"] + (f" ({c['tech']})" if c.get("tech") else "") for c in option["components"]]
        add(f"Architecture de l'option {option['id']}", "image",
            [f"![Schéma de l'option {option['id']} : {option['name']}]({rel})", ""]
            + [f"- {short(c, 60)}" for c in comps[:PER_LIST]],
            [f"Autres composants : {', '.join(comps[PER_LIST:])}." if comps[PER_LIST:] else ""])
        images += 1

    # 3. La décision
    chosen = decision or rec
    head = "Décision" if decision else "Recommandation"
    quote = [f"> {chosen['why']}", ">", f"> — {decision['by']}" + (f", {decision['date']}" if decision.get("date") else "")] \
        if decision else [f"Option {rec['option']} recommandée : {rec['why']}"]
    speaker = [f"Exigences déterminantes : {', '.join(chosen['refs'])}." if chosen.get("refs") else ""]
    if decision and decision["option"] != rec["option"]:
        speaker.append(f"La recommandation était l'option {rec['option']} : {rec['why']}")
    add(f"{head} : option {target['id']}", None if decision else "text", quote, speaker, part="La décision")
    cover = []
    for r in kept:
        gap = target.get("gaps", {}).get(r["id"])
        comps = [c["label"] for c in target["components"] if r["id"] in c.get("refs", [])]
        # Un écart de l'option retenue est déjà détaillé plus haut : ici, son seul niveau.
        text = short(", ".join(comps), 40) if comps else ("" if gap else "–")
        if gap:
            text = f"{text} ({OPTIONS.LEVELS[gap['level']]})" if text else OPTIONS.LEVELS[gap["level"]]
        cover.append([r["id"], r["priority"], text])
    add(f"Couverture par l'option {target['id']}", "table",
        ["Composants de l'option qui portent chaque exigence retenue.", ""]
        + table(["Exigence", "Priorité", "Composants"], cover))
    follow = [f"{q} ({rid})" for rid, q in questions]
    if follow:
        add("Questions ouvertes", "bullets", [f"- {short(f, 95)}" for f in follow[:PER_LIST]],
            [" ".join(follow[PER_LIST:])])
    return "\n".join(lines).rstrip() + "\n", sections, images


# Images d'une restitution par angle : schémas métier, et vues C4 pour un public technique.
PICTURES = {"fonctionnel": ["schemas/*.png", "schemas/excalidraw/**/*.png", "schemas/process/**/*.png",
                            "schemas/mermaid/**/*.png", "schemas/drawio/**/*.png"],
            "commercial": ["schemas/*.png", "schemas/excalidraw/**/*.png", "schemas/process/**/*.png"],
            "technique": ["schemas/c4/**/*.png", "schemas/*.png", "schemas/drawio/**/*.png", "schemas/mermaid/**/*.png"]}
ANNEX = {"technique": None, "fonctionnel": ("Options étudiées", "Décision", "Recommandation"),
         "commercial": ("Options étudiées", "Décision", "Recommandation")}


def annex(technical: str, keep: tuple[str, ...] | None, part: str) -> tuple[list[str], int]:
    """Sections du deck d'options gardées en annexe (toutes si keep est None), sous une seule partie."""
    lines, body = [], technical.split("\n---\n", 2)[-1].split("\n## ")[1:]
    kept = [s for s in body if keep is None or s.startswith(keep)]
    for index, block in enumerate(kept):
        head, _, rest = block.partition("\n")
        rest = "\n".join(x for x in rest.split("\n") if not x.startswith("<!-- part:"))
        lines += [f"## {head}"] + ([f"<!-- part: {part} -->"] if index == 0 else []) + [rest.rstrip(), ""]
    return lines, len(kept)


def folder_pictures(folder: Path, out: Path) -> tuple[list[str], int]:
    """Annexe d'un dossier sans options comparées : ses schémas exportés (cible, POS...), quatre au plus."""
    lines: list[str] = []
    pictures = sorted(p for p in folder.glob("schemas/*.png") if p.is_file())[:4]
    for index, picture in enumerate(pictures):
        rel = Path(os.path.relpath(picture, out.parent)).as_posix()
        lines += section(f"Schéma du dossier : {picture.stem.removesuffix('.drawio').replace('-', ' ')}", "image",
                         [f"![{picture.stem}]({rel})"], part="Annexe : les schémas du dossier" if index == 0 else None)
    return lines, len(pictures)


def readout_deck(readout, spec: dict, journeys: dict | None, totals: dict | None, scenario: str | None,
                 home: Path, out: Path, technical: str, tender: dict | None = None) -> tuple[str, int, int, str]:
    """Support d'une restitution, dans l'ordre du discours de la synthèse ; le deck d'options en annexe.
    Avec un dépouillement (soutenance), les critères de notation suivent la synthèse."""
    view = readout.angle(spec)
    if tender:
        view = "commercial"
    front = ["---", f"title: {json.dumps(short(spec['title'], 60), ensure_ascii=False)}",
             f"subtitle: {json.dumps(short(spec['summary'], 140), ensure_ascii=False)}",
             f"purpose: {'proposal' if view == 'commercial' else 'technical'}"]
    front += {"commercial": ["trame: propale"], "technique": ["trame: comite-archi"]}.get(view, [])
    if tender and tender.get("title"):
        front[1] = f"title: {json.dumps(short('Soutenance : ' + tender['title'].removeprefix('Dépouillement : '), 60), ensure_ascii=False)}"
    lines, count, images = front + ["lang: fr", "---", "", f"# {spec['title']}", ""], 0, 0

    def add(*args, **kwargs):
        nonlocal count
        lines.extend(section(*args, **kwargs))
        count += 1

    add("En bref", "statement", [spec["summary"]], part="La recommandation")
    if spec.get("value"):
        add("Notre proposition", "cards" if spec.get("differentiators") else "text",
            [spec["value"], ""] + [f"- {short(d, 80)}" for d in spec.get("differentiators", [])])
    add("Décisions attendues", "checklist",
        [f"- **{short(d['question'], 90)}**" + (f" Pour le {d['due']}." if d.get("due") else "") for d in spec["decisions"]],
        [f"{d['question']} Choix : {' ; '.join(d['options'])}." for d in spec["decisions"] if d.get("options")])
    add("Le besoin", "text", [spec["need"]], part="La solution")
    add("La solution proposée", "text", [spec["solution"]])
    add("Ce que cela change", "table", table(["Bénéfice", "Exigences"],
                                              [[short(b["text"], 90), ", ".join(b["refs"])] for b in spec["benefits"]]))
    pictures = sorted({p for pattern in PICTURES[view] for p in home.glob(pattern) if p.is_file()})
    for picture in pictures[:4 if view == "technique" else 2]:
        rel = Path(os.path.relpath(picture, out.parent)).as_posix()
        add(f"Schéma : {picture.stem.removesuffix('.drawio').replace('-', ' ')}", "image",
            [f"![{picture.stem}]({rel})"])
        images += 1
    cost = []
    if journeys:
        ids = [s["id"] for s in journeys["scenarios"]]
        index = ids.index(scenario) if scenario in ids else 0
        cur = journeys["currency"]
        value = (lambda x: readout.money(x["cost"], cur)) if cur else (lambda x: readout.days(x["days"]))
        rows = sorted(journeys["journeys"], key=lambda j: -j["scenarios"][index]["share"])
        cost += [f"- **{value(journeys['scenarios'][index])}** de réalisation"] + \
            [f"- {short(j['title'], 50)} : {value(j['scenarios'][index])}" for j in rows[:PER_LIST]]
    if spec.get("cost"):
        cost.append(f"- {short(spec['cost']['text'], 90)} ({spec['cost']['source']})")
    if spec.get("delay"):
        cost.append(f"- Délai : {short(spec['delay']['text'], 80)} ({spec['delay']['source']})")
    case = readout.business_case(totals, spec.get("gains", []), scenario) if totals else None
    if case:
        add("Coût complet et retour sur investissement", "stats", readout.case_lines(case),
            [f"Gain : {g['text']}, {g['source']}." for g in spec.get("gains", [])], part="Le coût")
    if cost:
        add("Coût et délai", "stats", cost, part=None if case else "Le coût")
    add("Risques et parades", "table", table(["Risque", "Parade"], [[short(r["text"], 70), short(r.get("mitigation", "–"), 70)]
                                                                   for r in spec["risks"]]), part="La suite")
    if spec.get("next_steps"):
        add("Prochaines étapes", "timeline", [f"{n}. {short(s, 90)}" for n, s in enumerate(spec["next_steps"], 1)])
    if tender:
        extra, n = criteria_slides(tender, home, out.parent)
        lines += extra
        count += n
    # Annexe : le deck d'options, entier pour un public technique, sinon options et décision seulement.
    extra, n = annex(technical, SOUTENANCE if tender else ANNEX[view], "Annexe : les options étudiées")
    lines += extra
    return "\n".join(lines).rstrip() + "\n", count + n, images, view


# Soutenance : section du mémoire par thème de critère (memoire/<thème>.md, comme le gabarit memoire
# d'architecture-dossier) et sections du deck d'options gardées en annexe.
MEMOIRE = {"methode": "methodologie"}
SOUTENANCE = ("Options étudiées", "Architecture de l'option", "Décision", "Recommandation", "Couverture")


def leaves(tender: dict) -> list[dict]:
    parents = {c.get("parent") for c in tender.get("criteria", [])}
    return [c for c in tender.get("criteria", []) if c["id"] not in parents]


def memoire_section(home: Path, topic: str) -> Path:
    """Section du mémoire qui répond à un thème de critère ; pour la méthode, le planning à défaut de section, comme
    le gabarit memoire d'architecture-dossier. Le fichier rendu peut manquer."""
    section_file = home / "memoire" / f"{MEMOIRE.get(topic, topic)}.md"
    planning = home / "planning.md"
    return planning if topic == "methode" and not section_file.is_file() and planning.is_file() else section_file


def criteria_slides(tender: dict, home: Path, out_dir: Path) -> tuple[list[str], int]:
    """Une diapositive des critères et de leur poids, puis une par critère noté, tirée du mémoire."""
    lines: list[str] = []
    dossier = load_module("architecture-dossier", "dossier_build.py")
    marked = leaves(tender)
    lines += section("Vos critères de notation", "table",
                     table(["Critère", "Poids"], [[c["label"], f"{c['weight']:g}"] for c in marked]),
                     [f"Source : {tender['criteria'][0]['source']['doc']}." if tender.get("criteria") else ""],
                     part="Notre réponse, critère par critère")
    count = 1
    for crit in marked:
        if crit["topic"] == "prix":
            continue
        memo = memoire_section(home, crit["topic"])
        text = memo.read_text(encoding="utf-8") if memo.is_file() else ""
        if text and dossier:  # liens de la section, valables depuis memoire/, recalés sur le support
            text = dossier.relink(text, memo.resolve(), out_dir.resolve())
        heads = [h.strip("# ").strip() for h in text.splitlines() if h.startswith("## ")]
        paras = [p.strip() for p in text.split("\n\n") if p.strip() and not p.lstrip().startswith(("#", "|", "!", "<"))]
        body = [f"- {short(h, 80)}" for h in heads[:PER_LIST]] or ([short(paras[0], 300)] if paras else
                                                                    [f"Section memoire/{memo.name} à écrire."])
        lines += section(f"{short(crit['label'], 60)} ({crit['weight']:g})", "bullets" if heads else "text", body,
                         [" ".join(paras[:2])])
        count += 1
    return lines, count


def catalog_glossary(folder: Path, spec: dict) -> list[dict]:
    try:
        return json.loads(from_data(data_file(folder, "options.json").parent, spec.get("requirements", "exigences.json")).read_text(encoding="utf-8")) \
            .get("glossary", [])
    except (OSError, ValueError):
        return []


def pick(value: str | None) -> Path | None:
    """Fichier d'une option : un motif prend le premier fichier trouvé, un motif sans fichier donne None."""
    if not value or not any(c in value for c in "*?["):
        return Path(value) if value else None
    base = Path(value)
    anchor = Path(base.anchor) if base.is_absolute() else Path(".")
    found = sorted(anchor.glob(str(base.relative_to(anchor)) if base.is_absolute() else value))
    return found[0] if found else None


def load_tender(path: Path, errors: list[str], warnings: list[str]) -> dict | None:
    """Dépouillement validé contre le schéma de tender_build.py (skill tender-response, requires)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{path} illisible : {error}")
        return None
    schema = schema_of("tender-response", "tender_build.py")
    if schema is None:
        warnings.append(f"{path.name} non vérifié : " + absent("tender-response", "tender_build.py"))
    invalid = check(data, schema) if schema else []
    errors += [f"{path.name} : {e}" for e in invalid[:10]]
    return None if invalid else data


def load_readout(args, errors: list[str], warnings: list[str]):
    """Synthèse, chiffrage par parcours et totaux validés par readout.py (skill architecture-dossier, requires)."""
    readout = load_module("architecture-dossier", "readout.py")
    schema = schema_of("architecture-dossier", "readout.py")
    if readout is None or schema is None:
        errors.append(absent("architecture-dossier", "readout.py"))
        return None
    try:
        synthese = json.loads(args.readout.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{args.readout} illisible : {error}")
        return None
    errors += [f"{args.readout.name} : {e}" for e in check(synthese, schema)]
    journeys_path, totals_path = readout.pick(args.journeys), readout.pick(args.totals)
    journeys = readout.load_json(journeys_path, "solution-estimate", "journeys_view.py", errors, warnings) \
        if journeys_path else None
    totals = None
    if totals_path:
        try:
            totals = json.loads(totals_path.read_text(encoding="utf-8"))
            errors += [f"{totals_path.name} : {e}" for e in check(totals, readout.TOTALS_SCHEMA)]
        except (OSError, ValueError) as error:
            errors.append(f"{totals_path} illisible : {error}")
    if synthese.get("gains") and not totals_path and not errors:
        errors.append("gains : le retour sur investissement demande le coût complet du chiffrage (--totals)")
    return None if errors else (readout, synthese, journeys, totals)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="dossier du workflow (options.json, exigences, schemas/)")
    parser.add_argument("--out", type=Path, help="Markdown à écrire (défaut : DOSSIER/presentation.md)")
    parser.add_argument("--readout", help="synthese.json de readout.py : support de restitution pour son "
                                                     "public, deck d'options en annexe")
    parser.add_argument("--journeys", help="avec --readout : <nom>.parcours.json du chiffrage (motif sans fichier ignoré)")
    parser.add_argument("--totals", help="avec --readout : <nom>.totaux.json du chiffrage, coût complet et retour sur "
                                         "investissement (motif sans fichier ignoré)")
    parser.add_argument("--scenario", help="avec --readout : hypothèse de production montrée (défaut : la première)")
    parser.add_argument("--tender", type=Path, help="ao.json de tender-response : support de soutenance, critères de "
                                                    "notation et leur poids, une diapositive par critère tirée de memoire/")
    args = parser.parse_args()
    report = {"input": str(args.folder), "output": None, "sections": 0, "images": 0, "decided": None,
              "angle": None, "criteria": None, "errors": [], "warnings": []}

    def done(code: int) -> int:
        print(json.dumps(report, ensure_ascii=False))
        return code

    source = data_file(args.folder, "options.json")
    # Dossier sans options comparées (migration, urbanisation...) : le support tient à la seule synthèse.
    if not source.is_file() and not args.tender and pick(args.readout):
        args.readout, out = pick(args.readout), args.out or args.folder / "presentation.md"
        found = load_readout(args, report["errors"], report["warnings"])
        if found is None:
            return done(1)
        readout, synthese, journeys, totals = found
        home = args.readout.resolve().parent
        home = home.parent if home.name == "donnees" else home
        text, report["sections"], report["images"], report["angle"] = readout_deck(
            readout, synthese, journeys, totals, args.scenario, home, out.resolve(), "")
        if report["angle"] == "technique":
            extra, count = folder_pictures(args.folder.resolve(), out.resolve())
            text = "\n".join([text.rstrip(), ""] + extra).rstrip() + "\n"
            report["sections"] += count
            report["images"] += count
        report["warnings"].append("dossier sans options.json : support sans annexe des options")
        if not report["images"]:
            report["warnings"].append("aucun schéma de la restitution dans le support (schemas/**/*.png)")
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        report["output"] = str(out)
        return done(0)
    try:
        spec = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        report["errors"].append(f"options.json illisible : {error}")
        return done(1)
    options_script = find_script("architecture-options", "options_build.py")
    if OPTIONS is None or options_script is None:
        report["errors"].append(absent("architecture-options", "options_build.py"))
        return done(1)
    report["errors"] += [f"options.json : {e}" for e in validate(spec, options_script)]
    decision_file = data_file(args.folder, "decision.json")
    if decision_file.is_file() and not report["errors"]:
        try:
            spec["decision"] = json.loads(decision_file.read_text(encoding="utf-8"))
        except ValueError as error:
            report["errors"].append(f"decision.json illisible : {error}")
            return done(1)
        report["errors"] += [f"decision.json : {e}" for e in
                             check(spec["decision"], input_schema(options_script)["properties"]["decision"])]
    if report["errors"]:
        return done(1)
    found = OPTIONS.analyse(spec, source.parent)
    criteria, ranking, catalog, errors, warnings = (found[k] for k in
                                                    ("criteria", "ranking", "catalog", "errors", "warnings"))
    report["errors"] += errors
    report["warnings"] += warnings
    if errors:
        return done(1)
    out = args.out or args.folder / "presentation.md"
    deck_warnings: list[str] = []
    text, report["sections"], report["images"] = build(args.folder.resolve(), spec, criteria, ranking, catalog,
                                                       out.resolve(), deck_warnings)
    # Une synthèse donnée par un motif sans fichier (note de l'offre facultative) est ignorée.
    args.readout = pick(args.readout)
    tender = load_tender(args.tender, report["errors"], report["warnings"]) if args.tender else None
    if report["errors"]:
        return done(1)
    if args.tender and not args.readout:
        lines = ["---", f"title: {json.dumps(short('Soutenance : ' + (tender.get('title') or 'offre').removeprefix('Dépouillement : '), 60), ensure_ascii=False)}",
                 "purpose: proposal", "trame: propale", "lang: fr", "---", "", f"# {(tender.get('title') or 'Soutenance').removeprefix('Dépouillement : ')}", ""]
        extra, count = criteria_slides(tender, args.folder.resolve(), out.parent)
        more, kept = annex(text, SOUTENANCE, "Annexe : la solution")
        text = "\n".join(lines + extra + more).rstrip() + "\n"
        report.update(sections=count + kept, angle="commercial")
        report["warnings"] += deck_warnings
    elif not args.readout:
        report["warnings"] += deck_warnings
    else:
        found = load_readout(args, report["errors"], report["warnings"])
        if found is None:
            return done(1)
        readout, synthese, journeys, totals = found
        home = args.readout.resolve().parent
        home = home.parent if home.name == "donnees" else home
        text, report["sections"], report["images"], report["angle"] = readout_deck(
            readout, synthese, journeys, totals, args.scenario, home, out.resolve(), text, tender)
        # Les schémas d'options ne sont dans le support qu'en annexe technique entière.
        report["warnings"] += deck_warnings if report["angle"] == "technique" or tender else []
        if not report["images"]:
            report["warnings"].append("aucun schéma de la restitution dans le support (schemas/**/*.png)")
    if tender:
        report["criteria"] = sum(1 for c in leaves(tender) if c["topic"] != "prix")
        missing = [c["id"] for c in leaves(tender) if c["topic"] != "prix"
                   and not memoire_section(args.folder, c["topic"]).is_file()]
        report["warnings"] += [f"critère {c} sans section du mémoire (memoire/) : diapositive à compléter" for c in missing]
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    report.update(output=str(out), decided=(spec.get("decision") or {}).get("option"))
    return done(0)


if __name__ == "__main__":
    sys.exit(main())
