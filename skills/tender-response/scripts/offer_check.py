# /// script
# requires-python = ">=3.10"
# ///
"""Contrôle la cohérence d'une offre avant envoi : critères, montants, dates, liens, pièces.

Le script relit les livrables de l'offre d'un dossier de mission (mémoire
technique, note de synthèse, support de soutenance et fichiers Markdown des
pièces) contre le dépouillement (ao.json de tender_build.py) et les totaux du
chiffrage (<nom>.totaux.json de solution-estimate), sans modèle :
- chaque critère noté (hors prix, sous-critères plutôt que leur parent) est traité dans le mémoire technique, et dans
  le support de soutenance s'il existe ;
- chaque montant cité près d'un mot de coût (total, coût, budget, réalisation,
  fonctionnement...) correspond à un total du chiffrage, à l'arrondi affiché près ;
  ou à un montant donné par l'acheteur (exigences, dépouillement) ;
  avec `scenario`, un montant d'une autre hypothèse est signalé ;
- aucune date de démarrage, de livraison ou de mise en service avant la remise
  des offres, démarrage cité différent de celui du règlement signalé, date
  limite de remise passée ou proche ;
- un délai de reprise ou une perte de données admise (RTO, RPO) promis dans l'offre vient d'une exigence, ou figure en
  hypothèse au registre, et n'est pas plus court que celui évalué par la revue d'architecture ;
- aucun lien ou image local cassé, aucun wikilien sans note ;
- aucun reste de brouillon (TODO, à compléter, XXX, lorem ipsum) ;
- aucune mention interne (provision pour risques, jury blanc, hypothèse de production) ;
- avec remise.json (--pieces, sinon donnees/remise.json ou remise.json), chaque pièce à fournir du dépouillement a son fichier,
  présent et non vide ; sans lui, seul le mémoire technique est cherché.
Sans ao.json ou sans livrable, ce qui ne peut être contrôlé est signalé en
avertissement : le reste l'est quand même.
Avec --soutenance, seul le support est relu (presentation.md), sans la date de
remise ni les pièces : l'offre est déjà partie. Écrit controle-soutenance.md.
Écrit controle-offre.md (constats triés par gravité, avec fichier et ligne).

    uv run scripts/offer_check.py DOSSIER [--tender AO.json] [--totals FICHIER ...] [--pieces remise.json]
        [--out controle-offre.md] [--today AAAA-MM-JJ] [--soutenance] | --schema
"""

import argparse
import glob
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from spec_schema import print_schema, validate  # noqa: E402
from text_tools import cell  # noqa: E402
from tender_build import DATE_NUM, DATE_TEXT, MONTHS, normalize  # noqa: E402

DOCUMENTS = ("memoire-technique.md", "note-offre.md", "presentation.md")
SUPPORT = ("presentation.md",)
CLOSE_DAYS = 3
DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
# Montant : 120 000 €, 1 250,50 €, 85 k€, 1,2 M€, 120000 EUR (espaces fines et insécables compris).
AMOUNT = re.compile(r"(?<![\w.,])(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:,(\d+))?\s*(k|M|m)?\s*(?:€|EUR|euros?)\b"
                    r"|(?<![\w.,])(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:,(\d+))?\s*(k|M|m)?\s*€")
COST_WORDS = re.compile(r"total|cout|budget|montant|prix|realisation|fonctionnement|mensuel|par mois|par an"
                        r"|tco|complet|investissement|enveloppe")
START_WORDS = re.compile(r"demarrage|debut des (travaux|prestations)|lancement du projet|livraison|mise en service"
                         r"|mise en production|go live")
DRAFT_LEFT = re.compile(r"\bTODO\b|\bTBD\b|\bXXX+\b|\bFIXME\b|à compléter|a completer|à préciser|lorem ipsum"
                        r"|section memoire/\S+ à écrire",
                        re.IGNORECASE)
# Ce qui reste chez nous : provision, jury blanc, hypothèse de production, façon dont un prix a été cherché.
INTERNAL = re.compile(r"provision (?:pour|de|des|calculee)[ a-z]*(?:risques?|aleas?)\b|jury blanc|\b(?:sans-ia|avec-ia|ia-natif)\b"
                      r"|hypothese de production|points a regler|aucun tarif (?:cherche|consulte)")
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
WIKI = re.compile(r"!?\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
# Engagement de reprise, dans un texte passé par normalize().
RECOVERY = re.compile(r"\brpo\b|\brto\b|pertes? de donnees|reprise (?:apres|d.activite|du service|sur (?:incident|sinistre))")
REVIEWED = re.compile(r"\b(rpo|rto)\b[^0-9.;,]{0,20}(\d+(?:[.,]\d+)?) ?h", re.I)
FENCE = re.compile(r"^\s*(```|~~~)")


def finding(level: str, check: str, where: str, text: str) -> dict:
    return {"level": level, "check": check, "where": where, "text": text}


def read_json(path: Path, errors: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{path.name} illisible : {error}")
        return None


def text_lines(path: Path) -> list[str]:
    """Lignes du document, blocs de code remplacés par des lignes vides (numéros gardés)."""
    lines, fenced = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE.match(line):
            fenced = not fenced
            lines.append("")
            continue
        lines.append("" if fenced else line)
    return lines


def amount_value(match: re.Match) -> tuple[float, float]:
    """Valeur du montant et sa tolérance d'arrondi (moitié de l'unité affichée)."""
    whole, decimals, unit = (match.group(1), match.group(2), match.group(3)) if match.group(1) \
        else (match.group(4), match.group(5), match.group(6))
    digits = re.sub(r"[ \u00a0\u202f.]", "", whole)
    value = float(f"{digits}.{decimals}" if decimals else digits)
    step = 10 ** -len(decimals) if decimals else 1
    scale = {"k": 1_000, "M": 1_000_000, "m": 1_000_000}.get(unit or "", 1)
    if not decimals and not unit and value >= 10_000:
        # 120 000 € est souvent un arrondi au millier ; 123 456 € ne l'est pas (tolérance de 0,5 %).
        step = 1_000 if value % 1_000 == 0 else 1
    return value * scale, max(step * scale / 2, value * scale * 0.005)


def parse_dates(line: str) -> list[date]:
    found = []
    plain = normalize(line)
    for d, m, y in DATE_TEXT.findall(plain):
        found.append((int(y), MONTHS[m], int(d)))
    for d, m, y in DATE_NUM.findall(line):
        found.append((int(y), int(m), int(d)))
    for y, m, d in DATE_ISO.findall(line):
        found.append((int(y), int(m), int(d)))
    dates = []
    for y, m, d in found:
        try:
            dates.append(date(y, m, d))
        except ValueError:
            continue
    return dates


def references(totals: list[dict], scenario: str | None) -> tuple[list[tuple], set[str]]:
    """(valeur, libellé, hypothèse) de chaque total du chiffrage ; hypothèses connues."""
    refs, known = [], set()
    for data in totals:
        for item in data.get("scenarios", []):
            known.add(item["id"])
            for key, label, value in (("build", "réalisation", item.get("build")),
                                      ("monthly", "fonctionnement mensuel", item.get("monthly")),
                                      ("run", "maintenance et exploitation par an", item.get("run_annual")),
                                      ("infra", "hébergement par an", item.get("infra_annual")),
                                      ("yearly", "fonctionnement annuel", (item.get("monthly") or 0) * 12),
                                      ("tco", "coût complet", item.get("tco"))):
                if isinstance(value, (int, float)) and value > 0:
                    refs.append((float(value), f"{label} ({item.get('name') or item['id']})", item["id"]))
    return refs, known


def buyer_amounts(folder: Path, tender: dict) -> set[float]:
    """Montants écrits par l'acheteur (exigences et dépouillement) : l'offre peut les citer sans les chiffrer."""
    catalog = first_existing(folder, ("donnees/exigences.json", "exigences.json"))
    text = json.dumps(tender, ensure_ascii=False) + (catalog.read_text(encoding="utf-8") if catalog else "")
    return {amount_value(match)[0] for match in AMOUNT.finditer(text)}


def check_document(path: Path, rel: str, folder: Path, ctx: dict, findings: list[dict]) -> str:
    lines = text_lines(path)
    stems = ctx["stems"]
    for number, line in enumerate(lines, 1):
        where = f"{rel}:{number}"
        plain = normalize(line)
        if DRAFT_LEFT.search(line):
            findings.append(finding("erreur", "brouillon", where, f"reste de brouillon : « {line.strip()[:80]} »"))
        if internal := INTERNAL.search(plain):
            findings.append(finding("erreur", "interne", where,
                                    f"mention interne à retirer avant envoi : « {internal.group(0)} »"))
        for target in LINK.findall(line):
            target = unquote(target.partition("#")[0])
            if target and not re.match(r"^[a-z][a-z0-9+.-]+:", target) and not (path.parent / target).exists():
                findings.append(finding("erreur", "liens", where, f"lien local sans fichier : {target}"))
        for target in WIKI.findall(line):
            name = Path(target.strip()).name
            if name.lower() not in stems and Path(name).stem.lower() not in stems:
                findings.append(finding("erreur", "liens", where, f"wikilien sans note : [[{target.strip()}]]"))
        if ctx["refs"] is not None and COST_WORDS.search(plain):
            for match in AMOUNT.finditer(line):
                value, tolerance = amount_value(match)
                if value < 1_000:
                    continue  # taux journalier, prix unitaire : hors totaux
                hits = [ref for ref in ctx["refs"] if abs(ref[0] - value) <= tolerance]
                shown = match.group(0).strip()
                if not hits and value in ctx["buyer"]:
                    continue  # budget, pénalité ou plafond donné par l'acheteur
                if not hits:
                    findings.append(finding("erreur", "montants", where,
                                            f"{shown} ne correspond à aucun total du chiffrage"))
                elif ctx["scenario"] and all(ref[2] != ctx["scenario"] for ref in hits):
                    findings.append(finding("avertissement", "montants", where,
                                            f"{shown} : {hits[0][1]}, autre que l'hypothèse offerte "
                                            f"({ctx['scenario']})"))
                else:
                    ctx["matched"] += 1
        if START_WORDS.search(plain):
            for day in parse_dates(line):
                if ctx["remise"] and day < ctx["remise"]:
                    findings.append(finding("erreur", "dates", where,
                                            f"{day.isoformat()} : démarrage ou livraison avant la remise des "
                                            f"offres ({ctx['remise'].isoformat()})"))
                elif ctx["start"] and "demarrage" in plain and day != ctx["start"] and day < ctx["start"]:
                    findings.append(finding("avertissement", "dates", where,
                                            f"{day.isoformat()} : démarrage avant celui du règlement "
                                            f"({ctx['start'].isoformat()})"))
    return "\n".join(lines)


def recovery(folder: Path, texts: dict[str, str], buyer: str, findings: list[dict]) -> None:
    """Délai de reprise ou perte de données promis sans exigence ni hypothèse, ou plus court que celui de la revue."""
    promised = [rel for rel, text in texts.items() if RECOVERY.search(text)]
    if not promised:
        return
    register = first_existing(folder, ("donnees/registre.json", "registre.json"))
    if register and not RECOVERY.search(buyer) and not RECOVERY.search(normalize(register.read_text(encoding="utf-8"))):
        findings.append(finding("avertissement", "engagements", ", ".join(promised),
                                "délai de reprise ou perte de données promis sans exigence de l'acheteur ni hypothèse au registre"))
    run, review = (first_existing(folder, (f"donnees/{n}", n)) for n in ("exploitation.json", "revue.json"))
    if not run or not review:
        return
    try:
        services = json.loads(run.read_text(encoding="utf-8")).get("services", [])
    except (ValueError, AttributeError):
        return  # ops_build.py contrôle ce fichier
    seen = REVIEWED.findall(review.read_text(encoding="utf-8"))
    for key in ("rpo", "rto"):
        ours = [s[f"{key}_hours"] for s in services if isinstance(s.get(f"{key}_hours"), (int, float))]
        theirs = [float(v.replace(",", ".")) for k, v in seen if k.lower() == key]
        if ours and theirs and min(ours) < max(theirs):
            findings.append(finding("avertissement", "engagements", "exploitation.json",
                                    f"{key.upper()} de {min(ours):g} h promis, {max(theirs):g} h évalué par la revue d'architecture : à accorder"))


def render(title: str, findings: list[dict], counts: dict, support: bool = False) -> str:
    title = re.sub(r"^D[ée]pouillement\s*:\s*", "", title)
    what = "Support" if support else "Offre"
    subject = "du support de soutenance" if support else "de l'offre"
    out = [f"# Contrôle {subject} : {title}", ""]
    errors = sum(f["level"] == "erreur" for f in findings)
    warnings = len(findings) - errors
    if errors:
        out += [f"> [!warning] {what} à reprendre avant envoi",
                f"> {errors} erreur{'s' if errors > 1 else ''} et {warnings} avertissement"
                f"{'s' if warnings > 1 else ''} : voir le tableau.", ""]
    elif warnings:
        out += [f"> [!note] {what} cohérent{'' if support else 'e'}, avec des points à vérifier",
                f"> {warnings} avertissement{'s' if warnings > 1 else ''}.", ""]
    else:
        out += [f"> [!success] {what} cohérent{'' if support else 'e'}", "> Aucun écart trouvé.", ""]
    out += ["| Contrôle | Résultat |", "| --- | --- |"]
    out += [f"| {cell(name)} | {cell(value)} |" for name, value in counts.items()]
    if findings:
        out += ["", "## Constats", "", "| Gravité | Contrôle | Où | Constat |", "| --- | --- | --- | --- |"]
        order = sorted(findings, key=lambda f: (f["level"] != "erreur", f["check"], f["where"]))
        out += [f"| {f['level']} | {f['check']} | {cell(f['where'])} | {cell(f['text'])} |" for f in order]
    return "\n".join(out) + "\n"


def first_existing(folder: Path, names: tuple[str, ...]) -> Path | None:
    return next((folder / n for n in names if (folder / n).is_file()), None)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, nargs="?", help="dossier de la mission ou du workflow")
    parser.add_argument("--tender", type=Path, help="dépouillement (défaut : donnees/ao.json, sinon ao.json)")
    parser.add_argument("--totals", nargs="*", help="totaux du chiffrage, motifs admis "
                                                    "(défaut : donnees/*.totaux.json, *.totaux.json)")
    parser.add_argument("--pieces", type=Path, help="remise.json : fichier(s) de chaque pièce à fournir "
                                                      "(défaut : donnees/remise.json, sinon remise.json)")
    parser.add_argument("--out", type=Path, help="compte rendu (défaut : DOSSIER/controle-offre.md)")
    parser.add_argument("--today", help="date du jour AAAA-MM-JJ (défaut : aujourd'hui)")
    parser.add_argument("--soutenance", action="store_true",
                        help="ne relire que le support de soutenance (controle-soutenance.md)")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de remise.json, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.folder:
        parser.error("dossier de la mission attendu")
    folder = args.folder.resolve()
    report = {"folder": str(folder), "tender": None, "documents": [], "totals": [], "criteria": 0, "amounts": 0,
              "pieces": 0, "findings": 0, "output": None, "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]

    def done(code: int) -> int:
        print(json.dumps(report, ensure_ascii=False))
        return code

    if not folder.is_dir():
        errors.append(f"{folder} : dossier introuvable")
        return done(1)
    try:
        today = date.fromisoformat(args.today) if args.today else date.today()
    except ValueError:
        errors.append(f"--today {args.today} : date AAAA-MM-JJ attendue")
        return done(1)
    tender_path = args.tender or first_existing(folder, ("donnees/ao.json", "ao.json"))
    if args.tender and not args.tender.is_file():
        errors.append(f"{args.tender} : dépouillement introuvable (ao.json de tender_build.py)")
        return done(1)
    tender = {}
    if tender_path:
        report["tender"] = str(tender_path)
        tender = read_json(Path(tender_path), errors)
    else:
        warnings.append("critères, pièces et date de remise non contrôlés : aucun ao.json (tender_build.py)")
    if tender_path and tender is not None:
        errors += [e.replace("description :", "ao.json :") for e in
                   validate(tender, Path(__file__).with_name("tender_build.py"))]
    remise = None
    pieces_path = args.pieces or first_existing(folder, ("donnees/remise.json", "remise.json"))
    if pieces_path:
        remise = read_json(pieces_path, errors)
        if remise is not None:
            errors += [e.replace("description :", "remise.json :") for e in validate(remise, __file__)]
    patterns = args.totals if args.totals is not None else ["donnees/*.totaux.json", "*.totaux.json"]
    total_files = sorted({Path(p) for pat in patterns
                          for p in glob.glob(str(pat if Path(pat).is_absolute() else folder / pat))})
    totals = []
    for path in total_files:
        data = read_json(path, errors)
        if data is not None and not isinstance(data.get("scenarios") if isinstance(data, dict) else None, list):
            errors.append(f"{path.name} : liste scenarios attendue (totaux de estimate_build.py)")
        elif data is not None:
            totals.append(data)
            report["totals"].append(str(path))
    if errors:
        return done(1)

    findings: list[dict] = []
    dates = {d["kind"]: date.fromisoformat(d["date"]) for d in tender.get("dates", []) if d["kind"] != "autre"}
    remise_day = dates.get("remise")
    if args.soutenance:
        pass  # l'offre est déjà remise
    elif remise_day and remise_day < today:
        findings.append(finding("erreur", "dates", "ao.json", f"date limite de remise passée ({remise_day})"))
    elif remise_day and (remise_day - today).days < CLOSE_DAYS:
        findings.append(finding("avertissement", "dates", "ao.json",
                                f"remise dans {(remise_day - today).days} jour(s) ({remise_day})"))
    scenario = (remise or {}).get("scenario")
    refs, known = references(totals, scenario)
    if scenario and known and scenario not in known:
        errors.append(f"remise.json : scenario {scenario} absent des totaux (connus : {', '.join(sorted(known))})")
        return done(1)
    if not totals:
        warnings.append("montants non contrôlés : aucun <nom>.totaux.json (estimate_build.py avec rates)")
    stems = {p.stem.lower() for p in folder.rglob("*") if p.is_file()} | \
            {p.name.lower() for p in folder.rglob("*") if p.is_file()}
    ctx = {"refs": refs if totals else None, "scenario": scenario, "remise": remise_day,
           "start": dates.get("demarrage"), "stems": stems, "matched": 0,
           "buyer": buyer_amounts(folder, tender)}

    # Pièces à fournir : fichiers de remise.json, sinon le seul mémoire technique.
    wanted = SUPPORT if args.soutenance else DOCUMENTS
    docs = [folder / n for n in wanted if (folder / n).is_file()]
    pieces = [] if args.soutenance else tender.get("pieces", [])
    if args.soutenance:
        remise = None
    given = {p["id"]: p for p in (remise or {}).get("pieces", [])}
    for pid in sorted(set(given) - {p["id"] for p in pieces}):
        findings.append(finding("erreur", "pièces", "remise.json", f"{pid} : pièce absente du dépouillement"))
    for piece in pieces:
        entry = given.get(piece["id"])
        if remise is None:
            if piece.get("memoire") and not (folder / "memoire-technique.md").is_file():
                findings.append(finding("erreur", "pièces", piece["id"],
                                        f"{piece['label']} : memoire-technique.md absent"))
            continue
        if not entry:
            findings.append(finding("erreur", "pièces", piece["id"], f"{piece['label']} : aucun fichier prévu"))
            continue
        for name in entry["files"]:
            path = folder / name
            if not path.is_file() or path.stat().st_size == 0:
                findings.append(finding("erreur", "pièces", piece["id"],
                                        f"{piece['label']} : {name} {'vide' if path.is_file() else 'absent'}"))
            else:
                report["pieces"] += 1
                if path.suffix == ".md" and path not in docs:
                    docs.append(path)
    if remise is None and pieces:
        warnings.append(f"{sum(not p.get('memoire') for p in pieces)} pièce(s) hors mémoire non vérifiée(s) : "
                        "--pieces remise.json")
    if not docs:
        findings.append(finding("avertissement", "livrables", folder.name, "aucun livrable à relire : ni "
                                + ", ni ".join(wanted)))

    texts = {}
    for path in docs:
        rel = path.relative_to(folder).as_posix()
        report["documents"].append(rel)
        texts[rel] = normalize(check_document(path, rel, folder, ctx, findings))
    report["amounts"] = ctx["matched"]

    catalog = first_existing(folder, ("donnees/exigences.json", "exigences.json"))
    recovery(folder, texts, normalize(json.dumps(tender, ensure_ascii=False) + (catalog.read_text(encoding="utf-8") if catalog else "")), findings)

    # Critères notés (les plus fins) : traités dans le mémoire, et dans la soutenance si elle existe.
    parents = {c.get("parent") for c in tender.get("criteria", [])}
    for crit in tender.get("criteria", []):
        if crit["topic"] == "prix" or crit["id"] in parents:  # un critère à sous-critères : traité par eux
            continue
        report["criteria"] += 1
        label = normalize(crit["label"])
        for rel, level in (("memoire-technique.md", "erreur"), ("presentation.md", "avertissement")):
            if rel in texts and label not in texts[rel] and normalize(crit["id"]) not in texts[rel]:
                findings.append(finding(level, "critères", rel, f"{crit['id']} {crit['label']} "
                                                                 f"({crit['weight']}) non traité"))

    counts = {"livrables relus": len(docs), "critères notés": report["criteria"],
              "montants conformes au chiffrage": ctx["matched"] if totals else "non contrôlés",
              "pièces trouvées": report["pieces"] if remise is not None else "seul le mémoire cherché"}
    out = args.out or folder / ("controle-soutenance.md" if args.soutenance else "controle-offre.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(tender.get("title") or folder.name, findings, counts, args.soutenance), encoding="utf-8", newline="\n")
    report["output"] = str(out)
    report["findings"] = len(findings)
    errors += [f"{f['where']} : {f['text']}" for f in findings if f["level"] == "erreur"]
    warnings += [f"{f['where']} : {f['text']}" for f in findings if f["level"] != "erreur"]
    if len(errors) > 15:
        errors[15:] = [f"... et {len(errors) - 15} autres ({out.name})"]
    if len(warnings) > 15:
        warnings[15:] = [f"... et {len(warnings) - 15} autres ({out.name})"]
    return done(1 if errors else 0)


if __name__ == "__main__":
    sys.exit(main())
