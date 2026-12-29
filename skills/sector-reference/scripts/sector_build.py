# /// script
# requires-python = ">=3.10"
# ///
"""Applique le référentiel d'un secteur à une mission : fiche, vocabulaire, carte des domaines, exigences oubliées.

Un secteur est un fichier de données (references/secteurs/<id>.json, ou le
vôtre avec --file) ; le script, et non le modèle :
- contrôle le fichier (textes cités existants, identifiants, motifs) ;
- compare les thèmes du métier au catalogue d'exigences : « déjà abordé » avec
  les exigences qui en parlent (indice à relire), ou « à poser » ;
- signale un référentiel ancien, dont les textes ont pu changer ;
- écrit <secteur>.md (fiche), <secteur>.termes.json (glossaire de
  readability.py et dossier) et <secteur>.pos.json (entrée de pos_build.py).

    uv run scripts/sector_build.py --list
    uv run scripts/sector_build.py SECTEUR|--file FICHIER.json [--requirements exigences.json] [--today AAAA-MM-JJ] [--out-dir DOSSIER] | --schema
"""

import argparse
import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from text_tools import beside, cell, near  # noqa: E402

SECTORS = Path(__file__).resolve().parent.parent / "references" / "secteurs"
OLD_DAYS = 183
FIELDS = ("title", "text", "metric", "category", "description")


def plain(text: str) -> str:
    return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()


def check(spec: dict, errors: list[str]) -> None:
    texts = {t["id"] for t in spec["texts"]}
    for key in ("requirements", "texts"):
        ids = [x["id"] for x in spec[key]]
        errors += [f"{key} : {i} en double" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for item in spec["requirements"]:
        errors += [f"{item['id']} : texte {t} inconnu{near(t, texts)}" for t in item.get("texts", []) if t not in texts]
        try:
            re.compile(item["keywords"])
        except re.error as error:
            errors.append(f"{item['id']} : mots-clés illisibles ({error})")


def catalogue(path: Path, errors: list[str]) -> tuple[list, list]:
    """(identifiant, texte sans accents) des exigences en vigueur, puis des exigences retirées."""
    try:
        items = json.loads(path.read_text(encoding="utf-8"))["requirements"]
        live, retired = [], []
        for r in items:
            (retired if r.get("status") == "retiree" else live).append((r["id"], plain(" ".join(str(r.get(k, "")) for k in FIELDS))))
        return live, retired
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        errors.append(f"--requirements : {path} illisible ({error})")
        return [], []


def compare(spec: dict, known: list[tuple[str, str]], retired: list[tuple[str, str]]) -> list[dict]:
    rows = []
    for item in spec["requirements"]:
        pattern = re.compile(rf"(?<![a-z0-9])(?:{item['keywords']})")
        rows.append({**item, "found": [i for i, text in known if pattern.search(text)],
                     "retired": [i for i, text in retired if pattern.search(text)]})
    return rows


def to_say(spec: dict, rows: list[dict], retired: list[tuple[str, str]]) -> list[str]:
    """Ce que la réponse doit dire et que la comparaison seule cacherait."""
    out = []
    for ident, _ in retired:
        themes = [r["id"] for r in rows if ident in r["retired"]]
        out.append(f"{ident} : exigence retirée, non comptée" + (f" ; elle abordait {', '.join(themes)}, demander si le besoin a disparu" if themes else ""))
    out += [f"{t['title']}{' (si ' + t['when'] + ')' if t.get('when') else ''} : {t['change']}, à revérifier avant de le citer" for t in spec["texts"] if t.get("change")]
    return out


def render(spec: dict, rows: list[dict], compared: bool, notes: list[str]) -> str:
    day = datetime.date.fromisoformat(spec["date"])
    out = [f"# Référentiel métier : {spec['title']}", "", f"Champ : {spec['scope']}.", "",
           f"À jour au {day:%d/%m/%Y}. Aide-mémoire pour préparer les questions, pas un avis juridique : relire les textes à la date de la mission.", ""]
    show = lambda r: cell(r["question"]) + (f" (si {r['when']})" if r.get("when") else "")  # noqa: E731
    if notes:
        out += ["> [!warning] À signaler", *[f"> - {n}" for n in notes], ""]
    if compared:
        absent, present = [r for r in rows if not r["found"]], [r for r in rows if r["found"]]
        out += ["## Questions à poser", "", "Aucune exigence du catalogue n'en parle.", "", "| Réf. | Thème | Question | Pourquoi |", "| --- | --- | --- | --- |"]
        out += [f"| {r['id']} | {cell(r['theme'])} | {show(r)} | {cell(r['why'])} |" for r in absent]
        out += ["", "## Thèmes déjà abordés", "", "Repérés par mots-clés : vérifier que l'exigence répond bien à la question.", "",
                "| Réf. | Thème | Question | Exigences |", "| --- | --- | --- | --- |"]
        out += [f"| {r['id']} | {cell(r['theme'])} | {show(r)} | {', '.join(r['found'][:6])}{'...' if len(r['found']) > 6 else ''} |" for r in present]
    else:
        out += ["## Questions du métier", "", "| Réf. | Thème | Question | Pourquoi |", "| --- | --- | --- | --- |"]
        out += [f"| {r['id']} | {cell(r['theme'])} | {show(r)} | {cell(r['why'])} |" for r in rows]
    out += ["", "## Pointes de charge", "", "| Quand | Quoi | Ce que ça change |", "| --- | --- | --- |"]
    out += [f"| {cell(p['when'])} | {cell(p['what'])} | {cell(p['design'])} |" for p in spec["peaks"]]
    out += ["", "## Textes applicables", "", "| Texte | Objet | Dates |", "| --- | --- | --- |"]
    out += [f"| [{cell(t['title'])}]({t['url']}){' (si ' + t['when'] + ')' if t.get('when') else ''} | {cell(t['about'])} | {cell(t['dates'])}{' ; ' + cell(t['change']) if t.get('change') else ''} |" for t in spec["texts"]]
    out += ["", "## Domaines du système d'information", ""]
    for domain in spec["domains"]:
        out += [f"- **{domain['name']}**"] + [f"  - {b['name']} : {', '.join(b['functions'])}" for b in domain["blocks"]]
    out += ["", "## Vocabulaire", "", "| Terme | Sens |", "| --- | --- |"]
    out += [f"| {cell(term)} | {cell(meaning)} |" for term, meaning in sorted(spec["terms"].items(), key=lambda t: plain(t[0]))]
    return "\n".join(out) + "\n"


def pos(spec: dict) -> dict:
    return {"title": f"Domaines types : {spec['title']}", "detail": "ilot",
            "zones": [{"name": d["name"], "quartiers": [{"name": b["name"], "ilots": [{"name": f} for f in b["functions"]]} for b in d["blocks"]]} for d in spec["domains"]]}


def available() -> list[str]:
    return sorted(p.stem for p in SECTORS.glob("*.json"))


def build(args, report: dict) -> None:
    errors, warnings = report["errors"], report["warnings"]
    if not args.file and args.sector not in available():
        errors.append(f"secteur {args.sector} inconnu{near(args.sector, available())} ; fournis : {', '.join(available())} ; sinon --file FICHIER.json")
        return
    spec, invalid = read_spec(args.file or SECTORS / f"{args.sector}.json", __file__)
    errors += invalid
    if errors:
        return
    check(spec, errors)
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
        days = (today - datetime.date.fromisoformat(spec["date"])).days
    except ValueError as error:
        errors.append(f"date AAAA-MM-JJ attendue : {error}")
    known, retired = catalogue(args.requirements, errors) if args.requirements else ([], [])
    if errors:
        return
    if days > OLD_DAYS:
        warnings.append(f"référentiel vieux de {days} jours : textes et dates à revérifier avant de les citer")
    rows = compare(spec, known, retired)
    notes = to_say(spec, rows, retired)
    warnings += notes
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.name or spec["id"]
    md, terms, map_ = beside(args.out_dir / f"{stem}.md"), args.out_dir / f"{stem}.termes.json", args.out_dir / f"{stem}.pos.json"
    md.write_text(render(spec, rows, bool(args.requirements), notes), encoding="utf-8", newline="\n")
    for path, data in ((terms, {"terms": spec["terms"]}), (map_, pos(spec))):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    report.update({"sector": spec["id"], "to_ask": [f"{r['id']} {r['question']}{' (si ' + r['when'] + ')' if r.get('when') else ''}" for r in rows if not r["found"]],
                   "covered": {r["id"]: r["found"][:6] for r in rows if r["found"]}, "outputs": [str(md), str(terms), str(map_)]})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sector", nargs="?", help="identifiant d'un secteur fourni (--list)")
    parser.add_argument("--list", action="store_true", help="secteurs fournis")
    parser.add_argument("--file", type=Path, help="votre fichier de secteur, au même format (--schema)")
    parser.add_argument("--requirements", type=Path, help="exigences.json : thèmes du métier comparés au catalogue")
    parser.add_argument("--today", help="date du jour, pour l'âge du référentiel (défaut : aujourd'hui)")
    parser.add_argument("--out-dir", type=Path, default=Path("."), help="dossier des fichiers produits (défaut : dossier courant)")
    parser.add_argument("--name", help="nom des fichiers produits (défaut : identifiant du secteur)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not (args.sector or args.file or args.list):
        parser.error("secteur, --file ou --list attendu")
    report = {"sector": None, "available": available(), "to_ask": [], "covered": {}, "outputs": [], "errors": [], "warnings": []}
    if not args.list:
        build(args, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
