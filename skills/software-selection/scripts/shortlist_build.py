# /// script
# requires-python = ">=3.10"
# ///
"""Présélectionne des progiciels : fiche de recherche sans donnée du client, candidats sourcés, tri éliminatoire.

Aucun accès au web : la recherche est faite par l'agent product-scout, qui n'a
que le web, ou par l'utilisateur, avec la fiche (brief). Le modèle décrit la catégorie et les candidats
dans `candidats.json` ; le script, et non le modèle :
- écrit le brouillon (--draft) : les exigences indispensables et l'hébergement
  en Europe comme critères à trier ;
- écrit des recherches prêtes à lancer, avec le libellé générique de chaque
  critère (search) et un numéro (C1, C2...) à la place de son identifiant, et
  refuse un terme du client (nom, projet, marque), quelle que soit son
  écriture, dans tout ce qui peut sortir ;
- lit la réponse de l'agent (--answer) : JSON contrôlé, critères renumérotés,
  textes du web neutralisés ;
- refuse un candidat confirmé sans source ni date de vérification, ou venu du
  web sans adresse https, écarte
  celui qui rate un critère éliminatoire, laisse « à confirmer » les autres ;
- écrit <nom>.md et rend la liste à passer à selection_build.py --products.

    uv run scripts/shortlist_build.py candidats.json --draft --requirements exigences.json [--title T]
    uv run scripts/shortlist_build.py candidats.json [--answer reponse.json] [--today AAAA-MM-JJ] [--out-dir DOSSIER] | --schema
"""

import argparse
import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import check, input_schema, print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

ORIGINS = {"dossier": "documents reçus", "utilisateur": "cité par l'utilisateur", "web": "recherche web", "modele": "connu du modèle"}
ANSWERS = {"oui": "oui", "non": "non", "inconnu": "?"}
TODO = "à préciser"
STALE_DAYS = 183
KEEP = (2, 5)
LIMIT = 300  # caractères d'un texte venu du web
MAX_FOUND = 12
PLACES = ["Socle interministériel de logiciels libres (SILL), pour un logiciel libre",
          "Avis d'attribution de marchés comparables (BOAMP, TED), pour les produits déjà retenus par des acheteurs publics",
          "Sites des éditeurs : fonctions, lieu d'hébergement, références, tarifs"]


def plain(text: str) -> str:
    return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()


def queries(spec: dict) -> list[str]:
    """Recherches génériques : catégorie et fonctions clés, jamais le contexte du client."""
    category = spec["category"]
    out = [f"logiciel {category} éditeur français", f"{category} SaaS hébergé en France ou en Europe",
           f"logiciel libre {category}", f"comparatif logiciels {category} {spec['_year']}", f"marché public attribution logiciel {category}"]
    return out + [f"logiciel {category} {word}" for word in spec.get("keywords", [])]


def leaks(spec: dict, texts: list[str]) -> list[str]:
    """Termes du client présents dans un texte destiné à sortir, quels que soient accents, casse et séparateurs :
    « SNCF Voyageurs » se trouve aussi dans « SNCF-Voyageurs » ou « sncfvoyageurs »."""
    found = []
    for term in spec["client_terms"]:
        words = re.findall(r"[a-z0-9]+", plain(term))
        if not words:
            continue
        pattern = re.compile(r"(?<![a-z0-9])" + r"[^a-z0-9]*".join(words) + r"(?![a-z0-9])")
        found += [f"« {term} » dans « {text} »" for text in texts if pattern.search(plain(text))]
    return found


def brief_of(spec: dict, today: datetime.date) -> dict:
    """Seul contenu qui sort de la mission : ni identifiant ni titre d'exigence, le libellé générique de chaque critère."""
    return {"category": spec["category"], "date": today.isoformat(), "searches": queries(spec),
            "criteria": [{"id": f"C{n}", "label": c.get("search", TODO), "kind": c["kind"]} for n, c in enumerate(spec["criteria"], 1)]}


def check_brief(spec: dict, brief: dict) -> list[str]:
    """Erreurs qui empêchent la fiche de sortir."""
    errors = [f"{c['id']} : search attendu, le critère en mots généraux du marché (le titre de l'exigence ne sort pas)"
              for c in spec["criteria"] if c.get("search", TODO).strip() == TODO]
    texts = [brief["category"], *brief["searches"], *[c["label"] for c in brief["criteria"]]]
    errors += [f"{c['id']} : search recopie le titre de l'exigence, à réécrire en mots généraux"
               for c in spec["criteria"] if c.get("from_requirement") and plain(c.get("search", TODO)).strip(" .") == plain(c["label"]).strip(" .")]
    return errors + [f"terme du client dans la fiche de recherche : {leak}" for leak in leaks(spec, texts)]


def harmless(text: str, limit: int = LIMIT) -> str:
    """Texte venu du web rendu inerte dans une note Markdown : ni image, ni lien, ni adresse, ni HTML, une ligne, longueur bornée."""
    flat = " ".join(re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069]", " ", text).split())
    flat = re.sub(r"\(?(?:https?|ftp|file|data|javascript|obsidian):\S*", "", flat)
    flat = re.sub(r"[<>\[\]`!]", "", flat).strip()
    return flat if len(flat) <= limit else flat[:limit - 1].rstrip() + "…"


def safe_url(url: str) -> bool:
    """Adresse https d'un site public, sans identifiant ni caractère qui sortirait d'une cellule Markdown."""
    try:
        parts = urlsplit(url)
        return bool(parts.scheme == "https" and parts.hostname and "." in parts.hostname and not parts.username
                    and not parts.password and len(url) <= 500 and not re.search(r"[\s<>()\[\]|`\"\\]", url))
    except ValueError:
        return False


def read_answer(path: Path, spec: dict, errors: list[str]) -> list[dict]:
    """Candidats de la réponse de product-scout : mêmes champs que candidates, critères C1, C2... rendus à leur
    identifiant. Le texte vient du web : une forme inattendue est refusée, jamais corrigée."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"--answer : {path} illisible, une ligne de JSON attendue ({error})")
        return []
    found = data.get("candidates") if isinstance(data, dict) else None
    if not isinstance(found, list) or len(found) > MAX_FOUND:
        errors.append(f"--answer : candidates attendu, une liste de {MAX_FOUND} produits au plus")
        return []
    ids, rows = {f"C{n}": c["id"] for n, c in enumerate(spec["criteria"], 1)}, []
    whole = input_schema(__file__)
    schema = whole["properties"]["candidates"]["items"]
    for index, item in enumerate(found):
        row = {**item, "origin": "web"} if isinstance(item, dict) else item
        invalid = check(row, schema, whole)
        errors += [f"--answer : candidates/{index} : {e}" for e in invalid]
        if invalid:
            continue
        unknown = [c for c in row["criteria"] if c not in ids]
        errors += [f"--answer : {harmless(row['name'], 60)} : critère {harmless(c, 20)} absent de la fiche" for c in unknown]
        row["criteria"] = {ids[c]: a for c, a in row["criteria"].items() if c in ids}
        rows.append({**row, **{k: harmless(row[k]) for k in ("name", "vendor", "note") if k in row}})
    return rows


def sort_candidates(spec: dict, today: datetime.date, errors: list[str], warnings: list[str]) -> list[dict]:
    criteria = {c["id"]: c for c in spec["criteria"]}
    if len(criteria) < len(spec["criteria"]):
        errors.append("criteria : identifiant en double")
    seen, rows = set(), []
    for item in spec["candidates"]:
        if item["origin"] == "web":  # aussi quand la réponse a été recopiée à la main
            item = {**item, **{k: harmless(item[k]) for k in ("name", "vendor", "note") if k in item}}
        name = item["name"]
        if plain(name) in seen:
            errors.append(f"{name} : candidat en double")
        seen.add(plain(name))
        errors += [f"{name} : critère {c} inconnu{near(c, criteria)}" for c in item["criteria"] if c not in criteria]
        sourced = item.get("source") and item.get("checked_on")
        if item["confirmed"] and not sourced:
            errors.append(f"{name} : confirmé sans source ni date de vérification (source, checked_on)")
        if item["origin"] == "web" and not safe_url(item.get("source", "")):
            errors.append(f"{name} : venu du web, adresse https d'un site public attendue dans source")
        if item.get("checked_on"):
            try:
                age = (today - datetime.date.fromisoformat(item["checked_on"])).days
            except ValueError:
                errors.append(f"{name} : checked_on {item['checked_on']} n'est pas une date")
                continue
            if age < 0:
                errors.append(f"{name} : vérifié à une date future ({item['checked_on']})")
            elif age > STALE_DAYS:
                warnings.append(f"{name} : vérifié il y a plus de six mois ({item['checked_on']}), à revérifier")
        answers = {c: item["criteria"].get(c, "inconnu") for c in criteria}
        failed = [criteria[c]["label"] for c, a in answers.items() if a == "non" and criteria[c]["kind"] == "eliminatoire"]
        open_points = [criteria[c]["label"] for c, a in answers.items() if a == "inconnu" and criteria[c]["kind"] == "eliminatoire"]
        status = "ecarte" if failed else "retenu" if item["confirmed"] else "a-confirmer"
        if status == "retenu" and open_points:
            warnings.append(f"{name} : retenu avec {len(open_points)} critère(s) éliminatoire(s) inconnu(s) : {', '.join(open_points[:3])}")
        rows.append({**item, "answers": answers, "failed": failed, "status": status})
    return rows


def render(spec: dict, rows: list[dict]) -> str:
    names = {"retenu": "Retenus pour la comparaison", "a-confirmer": "À confirmer avant de comparer", "ecarte": "Écartés"}
    out = [f"# Présélection de progiciels : {spec['title']}", "", f"Catégorie recherchée : {spec['category']}.", "",
           "## Fiche de recherche", "", "À relire avant usage : ces recherches sortent de la mission, sans nom de client ni extrait du dossier.", ""]
    out += [f"- {q}" for q in queries(spec)] + ["", "Où regarder aussi :", ""] + [f"- {p}" for p in PLACES]
    out += ["", "## Critères de tri", "", "| Critère | Mots de la recherche | Nature |", "| --- | --- | --- |"]
    out += [f"| {cell(c['label'])} | {cell(c.get('search', TODO))} | {'éliminatoire' if c['kind'] == 'eliminatoire' else 'souhaité'} |" for c in spec["criteria"]]
    for status, title in names.items():
        group = [r for r in rows if r["status"] == status]
        if not group:
            continue
        out += ["", f"## {title}", "", "| Produit | Éditeur | Origine | Source | Vérifié le | Remarque |", "| --- | --- | --- | --- | --- | --- |"]
        for r in group:
            remark = "critère manqué : " + ", ".join(r["failed"]) if r["failed"] else r.get("note", "-")
            out.append(f"| {cell(r['name'])} | {cell(r.get('vendor', '?'))} | {ORIGINS[r['origin']]} | {cell(r.get('source', '-'))} | "
                       f"{r.get('checked_on', '-')} | {cell(remark)} |")
    if rows:
        out += ["", "## Tri par critère", "", "| Critère | " + " | ".join(cell(r["name"]) for r in rows) + " |", "| --- |" + " --- |" * len(rows)]
        out += [f"| {cell(c['label'])} | " + " | ".join(ANSWERS[r["answers"][c["id"]]] for r in rows) + " |" for c in spec["criteria"]]
    return "\n".join(out) + "\n"


def run_draft(args, report: dict) -> None:
    errors = report["errors"]
    if args.spec.exists():
        errors.append(f"{args.spec} existe déjà : le compléter, ou choisir un autre nom")
    if not args.requirements:
        errors.append("--requirements exigences.json attendu")
    if errors:
        return
    try:
        data = json.loads(args.requirements.read_text(encoding="utf-8"))
        wanted = [r for r in data["requirements"] if r.get("status") != "retiree" and r["priority"] == "indispensable"]
        criteria = [{"id": r["id"], "label": r["title"], "kind": "souhaite", "search": TODO, "from_requirement": True} for r in wanted]
    except (OSError, ValueError, KeyError, TypeError) as error:
        errors.append(f"requirements : {args.requirements} illisible ({error})")
        return
    spec = {"title": args.title or "Progiciels", "category": TODO, "keywords": [], "client_terms": [TODO],
            "criteria": [{"id": "HEB", "label": "Données hébergées dans l'Union européenne", "kind": "eliminatoire",
                          "search": "données hébergées dans l'Union européenne"}] + criteria,
            "candidates": [], "_a_faire": "category : catégorie générique ; client_terms : noms à ne jamais faire sortir ; "
                                          "search : chaque critère en mots généraux, seul texte qui sort ; "
                                          "kind eliminatoire : trois à cinq critères qui suffisent à écarter un produit"}
    args.spec.parent.mkdir(parents=True, exist_ok=True)
    args.spec.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report["outputs"] = [str(args.spec)]


def merge(args, spec: dict, errors: list[str]) -> None:
    """Ajoute les candidats de --answer à la présélection ; un produit déjà décrit garde sa description."""
    known = {plain(c["name"]) for c in spec["candidates"]}
    spec["candidates"] += [c for c in read_answer(args.answer, spec, errors) if plain(c["name"]) not in known]


def run_build(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    spec, invalid = read_spec(args.spec, __file__)
    errors += invalid
    if errors:
        return
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    except ValueError:
        errors.append(f"--today {args.today} : date AAAA-MM-JJ attendue")
        return
    if spec["category"] == TODO or TODO in spec["client_terms"]:
        errors.append("category et client_terms : à écrire, le brouillon n'en propose pas")
        return
    spec["_year"] = today.year
    brief = brief_of(spec, today)
    errors += check_brief(spec, brief)
    if args.answer and not errors:
        merge(args, spec, errors)
    rows = sort_candidates(spec, today, errors, warnings)
    if errors:
        return
    kept = [r["name"] for r in rows if r["status"] == "retenu"]
    if not rows:
        warnings.append("aucun candidat : lancer les recherches de la fiche, puis écrire candidates")
    elif not KEEP[0] <= len(kept) <= KEEP[1]:
        warnings.append(f"{len(kept)} produit(s) retenu(s) : la comparaison détaillée en attend de {KEEP[0]} à {KEEP[1]}")
    if args.answer:
        saved = {k: v for k, v in spec.items() if k != "_year"}
        args.spec.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    out_dir = args.out_dir or args.spec.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    md = beside(out_dir / f"{args.spec.stem}.md")
    md.write_text(render(spec, rows), encoding="utf-8", newline="\n")
    report.update({"brief": brief,
                   "retained": kept, "to_confirm": [r["name"] for r in rows if r["status"] == "a-confirmer"],
                   "rejected": {r["name"]: r["failed"] for r in rows if r["failed"]}, "outputs": [str(md)] + ([str(args.spec)] if args.answer else [])})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="présélection (candidats.json)")
    parser.add_argument("--draft", action="store_true", help="écrit les critères de tri depuis le catalogue d'exigences")
    parser.add_argument("--requirements", type=Path, help="avec --draft : exigences.json")
    parser.add_argument("--title", help="avec --draft : titre de la présélection")
    parser.add_argument("--answer", type=Path, help="réponse de product-scout (JSON) : ses candidats contrôlés sont ajoutés à la présélection")
    parser.add_argument("--today", help="date du jour, pour l'âge des vérifications (défaut : aujourd'hui)")
    parser.add_argument("--out-dir", type=Path, help="dossier du fichier produit (défaut : celui du .json)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("présélection attendue (candidats.json)")
    report = {"input": str(args.spec), "brief": {}, "retained": [], "to_confirm": [], "rejected": {}, "outputs": [], "errors": [], "warnings": []}
    (run_draft if args.draft else run_build)(args, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
