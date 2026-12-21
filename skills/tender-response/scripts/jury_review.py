# /// script
# requires-python = ">=3.10"
# ///
"""Jury blanc d'une offre : note pondérée des critères du règlement, preuves vérifiées, points à gagner.

Le modèle note le mémoire technique comme le ferait la commission d'analyse
des offres, critère par critère, dans `jury.json` ; le script, et non le modèle :
- avec --draft, écrit la grille à noter : un critère par critère noté le plus
  fin du dépouillement (hors prix), avec son poids et les sections du mémoire
  qui en parlent ; jamais par-dessus un fichier existant ;
- contrôle la notation : chaque critère noté une fois, note sur l'échelle,
  justification, au moins une faiblesse et une amélioration sous la note
  maximale, chaque force citée mot pour mot dans le mémoire (citation
  retrouvée, ligne donnée), gain d'une amélioration dans l'échelle ;
- calcule la note technique pondérée (sur le poids total des critères notés et
  sur 100), les points perdus par critère et la note atteignable si les
  améliorations sont faites ;
- écrit jury-blanc.md : note, critères triés par points perdus, forces
  prouvées, faiblesses, améliorations à faire avant l'envoi.

    uv run scripts/jury_review.py jury.json [--out jury-blanc.md]
    uv run scripts/jury_review.py jury.json --draft --tender ao.json --memoire memoire-technique.md
    uv run scripts/jury_review.py --schema
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from spec_schema import print_schema, validate  # noqa: E402
from text_tools import DATA_DIR, beside, cell, from_data  # noqa: E402
from tender_build import normalize  # noqa: E402

MAX_LISTED = 15


def leaves(tender: dict) -> list[dict]:
    """Critères notés les plus fins (un critère à sous-critères est noté par eux), prix exclu."""
    criteria = tender.get("criteria", [])
    parents = {c.get("parent") for c in criteria}
    return [c for c in criteria if c["topic"] != "prix" and c["id"] not in parents]


def headings(lines: list[str]) -> list[tuple[int, str]]:
    return [(n, line.lstrip("#").strip()) for n, line in enumerate(lines, 1) if re.match(r"^#{1,4}\s", line)]


def sections_for(crit: dict, heads: list[tuple[int, str]]) -> list[str]:
    label, cid = normalize(crit["label"]), crit["id"].lower()
    words = {w for w in label.split() if len(w) > 4}
    found = []
    for _, title in heads:
        plain = normalize(title)
        if cid in plain or label in plain or (words and len(words & set(plain.split())) >= max(1, len(words) // 2)):
            found.append(title)
    return found


def read(path: Path, errors: list[str], what: str):
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        errors.append(f"{what} {path} illisible : {error.strerror}")
        return None


def locate(quote: str, lines: list[str], flat: str) -> int | None:
    """Ligne du mémoire où commence la citation (texte normalisé), sinon None."""
    target = normalize(quote)
    if not target or target not in flat:
        return None
    head = target[:40]
    return next((n for n, line in enumerate(lines, 1) if head[:20] in normalize(line)), 0)


def draft(path: Path, tender_rel: str, memoire_rel: str, tender: dict, lines: list[str], scale: int) -> dict:
    heads = headings(lines)
    spec = {"tender": tender_rel, "memoire": memoire_rel, "scale": scale,
            "_draft": "Notez comme la commission d'analyse des offres : score sur scale, why, strengths (text et quote "
                      "mot pour mot du mémoire), weaknesses, improvements (text, gain en points d'échelle) ; champs en _ ignorés.",
            "criteria": [{"id": c["id"], "score": 0, "why": "", "strengths": [], "weaknesses": [], "improvements": [],
                          "_label": c["label"], "_weight": c["weight"], "_sections": sections_for(c, heads)}
                         for c in leaves(tender)]}
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return spec


def evaluate(spec: dict, tender: dict, lines: list[str], errors: list[str], warnings: list[str]) -> list[dict]:
    flat = normalize("\n".join(lines))
    scale = spec["scale"]
    by_id = {c["id"]: c for c in leaves(tender)}
    seen, rows = set(), []
    for item in spec["criteria"]:
        cid = item["id"]
        if cid not in by_id:
            errors.append(f"{cid} : pas un critère noté du dépouillement (critères : {', '.join(by_id)})")
            continue
        if cid in seen:
            errors.append(f"{cid} : noté deux fois")
            continue
        seen.add(cid)
        crit, score = by_id[cid], item["score"]
        if score > scale:
            errors.append(f"{cid} : note {score} au-dessus de l'échelle ({scale})")
            continue
        if not item.get("why", "").strip():
            errors.append(f"{cid} : note sans justification (why)")
        if score < scale and not item.get("weaknesses"):
            errors.append(f"{cid} : note {score}/{scale} sans faiblesse qui l'explique")
        if score < scale and not item.get("improvements"):
            errors.append(f"{cid} : note {score}/{scale} sans amélioration proposée")
        proofs = []
        for strength in item.get("strengths", []):
            line = locate(strength["quote"], lines, flat)
            if line is None:
                errors.append(f"{cid} : citation introuvable dans le mémoire : « {strength['quote'][:60]} »")
            else:
                proofs.append({**strength, "line": line})
        if score >= scale * 0.7 and not item.get("strengths"):
            warnings.append(f"{cid} : note {score}/{scale} sans force prouvée par une citation")
        gain = sum(i.get("gain", 0) for i in item.get("improvements", []))
        weight = crit["weight"]
        rows.append({"id": cid, "label": crit["label"], "weight": weight, "score": score, "why": item.get("why", ""),
                     "points": weight * score / scale, "lost": weight * (scale - score) / scale,
                     "reachable": weight * min(scale, score + gain) / scale, "strengths": proofs,
                     "weaknesses": item.get("weaknesses", []), "improvements": item.get("improvements", [])})
    missing = [cid for cid in by_id if cid not in seen]
    if missing:
        errors.append(f"critère(s) non noté(s) : {', '.join(missing)}")
    return rows


def render(title: str, rows: list[dict], total: float, scale: int) -> str:
    got, reach = sum(r["points"] for r in rows), sum(r["reachable"] for r in rows)
    fmt = lambda v: f"{v:.1f}".replace(".", ",")  # noqa: E731
    out = [f"# Jury blanc : {title}", "",
           "> [!summary] Note technique estimée",
           f"> {fmt(got)} sur {fmt(total)} ({fmt(got / total * 100)} sur 100) ; {fmt(reach)} sur {fmt(total)} "
           "atteignable avec les améliorations ci-dessous.", "",
           "| Critère | Poids | Note | Points | Perdus | Atteignable |", "| --- | --- | --- | --- | --- | --- |"]
    ordered = sorted(rows, key=lambda r: -r["lost"])
    out += [f"| {r['id']} {cell(r['label'])} | {r['weight']:g} | {r['score']}/{scale} | {fmt(r['points'])} | "
            f"{fmt(r['lost'])} | {fmt(r['reachable'])} |" for r in ordered]
    todo = [(r, i) for r in ordered for i in r["improvements"]]
    if todo:
        out += ["", "## À améliorer avant l'envoi", "", "> [!todo] Par points à gagner"]
        todo.sort(key=lambda p: -p[1].get("gain", 0) * p[0]["weight"])
        out += [f"> - {r['id']} : {i['text']} (+{fmt(r['weight'] * i.get('gain', 0) / scale)} point(s) au plus)"
                for r, i in todo]
    for r in ordered:
        out += ["", f"## {r['id']} {r['label']} : {r['score']}/{scale}", "", r["why"]]
        if r["strengths"]:
            out += ["", "Forces :"] + [f"- {s['text']} (mémoire, ligne {s['line']} : « {s['quote']} »)" for s in r["strengths"]]
        if r["weaknesses"]:
            out += ["", "Faiblesses :"] + [f"- {w}" for w in r["weaknesses"]]
    return "\n".join(out) + "\n"


def cited(base: Path, path: Path) -> str:
    """Chemin écrit dans la notation : relatif à son dossier, ou à la racine du workflow depuis donnees/."""
    full = Path(path).resolve()
    roots = [base.resolve()] + ([base.resolve().parent] if base.resolve().name == DATA_DIR else [])
    return next((full.relative_to(r).as_posix() for r in roots if full.is_relative_to(r)), str(full))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?", help="notation du jury blanc (jury.json)")
    parser.add_argument("--draft", action="store_true", help="écrit la grille à noter depuis le dépouillement")
    parser.add_argument("--tender", type=Path, help="avec --draft : dépouillement ao.json")
    parser.add_argument("--memoire", type=Path, help="avec --draft : mémoire technique assemblé")
    parser.add_argument("--scale", type=int, default=10, help="avec --draft : note maximale par critère (défaut 10)")
    parser.add_argument("--out", type=Path, help="compte rendu (défaut : jury-blanc.md à côté du .json)")
    parser.add_argument("--schema", action="store_true", help="affiche le schéma de la notation, puis s'arrête")
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("notation attendue (jury.json)")
    report = {"input": str(args.spec), "criteria": 0, "score": None, "total": None, "percent": None,
              "reachable": None, "output": None, "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]

    def done() -> int:
        if len(errors) > MAX_LISTED:
            errors[MAX_LISTED:] = [f"... et {len(errors) - MAX_LISTED} autres"]
        print(json.dumps(report, ensure_ascii=False))
        return 1 if errors else 0

    base = args.spec.parent
    if args.draft:
        if args.spec.exists():
            errors.append(f"{args.spec} existe : --draft ne réécrit pas une notation")
            return done()
        if not args.tender or not args.memoire:
            errors.append("--draft demande --tender ao.json et --memoire memoire-technique.md")
            return done()
        text, raw = read(args.memoire, errors, "mémoire"), read(args.tender, errors, "dépouillement")
        if errors:
            return done()
        tender = json.loads(raw)
        errors += [e.replace("description :", "ao.json :") for e in validate(tender, Path(__file__).with_name("tender_build.py"))]
        if errors:
            return done()
        spec = draft(args.spec, cited(base, args.tender), cited(base, args.memoire), tender, text.splitlines(), args.scale)
        report.update(criteria=len(spec["criteria"]), output=str(args.spec))
        return done()
    raw = read(args.spec, errors, "notation")
    if raw is None:
        return done()
    try:
        spec = json.loads(raw)
    except ValueError as error:
        errors.append(f"{args.spec} illisible : {error}")
        return done()
    errors += validate(spec, __file__)
    if errors:
        return done()
    tender_raw = read(from_data(base, spec["tender"]), errors, "dépouillement")
    text = read(from_data(base, spec["memoire"]), errors, "mémoire")
    if errors:
        return done()
    tender = json.loads(tender_raw)
    rows = evaluate(spec, tender, text.splitlines(), errors, warnings)
    if errors:
        return done()
    total = sum(r["weight"] for r in rows)
    got, reach = sum(r["points"] for r in rows), sum(r["reachable"] for r in rows)
    out = args.out or beside(base / "jury-blanc.md")
    title = re.sub(r"^D[ée]pouillement\s*:\s*", "", tender.get("title") or "offre")
    out.write_text(render(title, rows, total, spec["scale"]), encoding="utf-8", newline="\n")
    report.update(criteria=len(rows), score=round(got, 2), total=total, percent=round(got / total * 100, 1),
                  reachable=round(reach, 2), output=str(out))
    return done()


if __name__ == "__main__":
    sys.exit(main())
