"""Vault Obsidian navigable dans l'aperçu des fichiers d'une session (lib/vault_nav.py, session_entry.py).

Rétroliens : wikilink, alias, intégration ![[...]], lien Markdown relatif, chemin dans le wikilink ; ni la note
elle-même, ni une note cachée ou en lien symbolique ; titre # de la note qui lie. Tableaux : Tableaux.base écrit
par vault_ontology.base_text (ontologie réelle) calculé sur les notes de son dossier : filtre de type, égalité de
propriété (statut ouvert), tri par rang d'énumération, colonnes libellées, wikilinks rendus en texte ;
forme non prise en charge refusée ; gate : routes /_myskills/api/retroliens et /_myskills/api/tableau.
Notes (lib/vault_notes.py) : rangées par type dans l'ordre de l'ontologie, sans type à la fin ; recherche sans accents
ni majuscules, tous les mots, titre d'abord, extrait en morceaux, mots trouvés marqués ; tube nommé jamais ouvert.
Liens (lib/vault_graphe.py) : notes avant et après, relation de l'ontologie, côté borné ; Carte.canvas écrite par
vault_ontology lue avec titres et chemins de la mission ; carte invalide ou hostile refusée, sans chemin hors mission.

Usage : python vault_navigation.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SKILLS / "markdown-to-obsidian" / "scripts" / "lib"))
import relecteurs  # noqa: E402
import vault_graphe  # noqa: E402
import vault_nav  # noqa: E402
import vault_notes  # noqa: E402
import vault_ontology  # noqa: E402
from fichiers import Files  # noqa: E402

errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def note(path: Path, kind: str, title: str, body: str = "", **props) -> None:
    lines = ["---", "tags:", f"  - type/{kind}"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in props.items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines + ["---", f"# {title}", "", body, ""]), encoding="utf-8")


def check(temp: Path) -> None:
    work = temp / "mission"
    req = work / "vault" / "Exigences"
    note(req / "EX-1.md", "exigence", "Connexion unique", priorite="souhaitable", statut="validee", **{"extrait-de": "[[cahier|Cahier des charges]]"})
    note(req / "EX-2.md", "exigence", "Journal d'audit", "Voir [[EX-1]].", priorite="indispensable")
    note(req / "CO-1.md", "constat", "Mot de passe en clair", "Lié à [[EX-1|la connexion]].", gravite="moyenne", statut="ouvert")
    note(req / "CO-2.md", "constat", "Constat clos", "![[EX-1]]", gravite="haute", statut="clos")
    note(req / "CO-3.md", "constat", "Constat grave", "", gravite="haute", statut="ouvert")
    note(work / "vault" / "index.md", "hub", "Index", "[Connexion](Exigences/EX-1.md) et [[Exigences/EX-1]]")
    note(work / ".cache" / "cache.md", "hub", "Caché", "[[EX-1]]")
    (work / "vault" / "lien.md").symlink_to(req / "EX-2.md")
    onto = vault_ontology.load()
    (req / "Tableaux.base").write_text(vault_ontology.base_text(onto, "Exigences", ["exigence", "constat"]), encoding="utf-8")
    files = Files(work)

    found = vault_nav.backlinks(files, "vault/Exigences/EX-1.md")
    titles = [r["title"] for r in found]
    expect(f"rétroliens : wikilink, alias, intégration, lien relatif, chemin ({titles})",
           titles == ["Constat clos", "Index", "Journal d'audit", "Mot de passe en clair"])
    expect("rétroliens : ni note cachée, ni lien symbolique, ni elle-même",
           not any(r["p"] in ("vault/lien.md", ".cache/cache.md", "vault/Exigences/EX-1.md") for r in found))
    expect("rétroliens : aucun", vault_nav.backlinks(files, "vault/index.md") == [])

    views = vault_nav.table(files, "vault/Exigences/Tableaux.base")["views"]
    first = views[0] if views else {}
    expect(f"tableau des exigences trié par priorité ({first.get('rows')})",
           [r["title"] for r in first.get("rows", [])] == ["Journal d'audit", "Connexion unique"])
    expect(f"colonnes libellées ({first.get('columns')})", first.get("columns", [])[:3] == ["Note", "Priorité", "Nature"])
    expect("wikilink d'une cellule : libellé, note absente sans lien",
           [["Cahier des charges", ""]] in (first.get("rows") or [{}])[-1].get("cells", []))
    second = views[1] if len(views) > 1 else {}
    expect(f"constats ouverts seuls, triés par gravité ({second.get('rows')})",
           second.get("name") == "Constats ouverts"
           and [r["title"] for r in second.get("rows", [])] == ["Constat grave", "Mot de passe en clair"])

    (req / "Autre.base").write_text("views:\n  - type: cards\n", encoding="utf-8")
    try:
        vault_nav.table(files, "vault/Exigences/Autre.base")
        errors.append("vue non prise en charge acceptée")
    except vault_nav.Unsupported:
        pass
    (req / "Formule.base").write_text("filters:\n  and:\n    - 'file.mtime > now()'\nviews:\n  - type: table\n    name: x\n",
                                      encoding="utf-8")
    try:
        vault_nav.table(files, "vault/Exigences/Formule.base")
        errors.append("filtre inconnu accepté")
    except vault_nav.Unsupported:
        pass

    os.mkfifo(work / "vault" / "tube.md")  # posé par l'agent : l'ouvrir bloquerait la porte
    (work / "vault" / "libre.md").write_text("Un texte sans titre ni type.\n", encoding="utf-8")
    note(work / "vault" / "Risques" / "R-1.md", "risque", "Perte d'accès",
         "# Contexte\n\nLe **référentiel** des [[EX-1|connexions]] n'est pas répliqué.\n" + "Suite. " * 200, id="R-1")
    source = vault_notes.ontology(SKILLS.parent)
    labels = vault_notes.labels(source)
    groups = vault_notes.listing(files, labels)["groups"]
    expect(f"notes par type, ordre de l'ontologie, sans type à la fin ({[g['label'] for g in groups]})",
           [g["label"] for g in groups] == ["Exigence", "Constat", "Risque", "Hub", "Autres notes"])
    expect("titres triés dans un type", [n["title"] for n in groups[0]["notes"]] == ["Connexion unique", "Journal d'audit"])
    expect("sans ontologie : nom du type", vault_notes.ontology(temp) == {}
           and vault_notes.label("option-architecture", {}) == "Option architecture")

    def search(query: str) -> list[str]:
        return ["".join(t for t, _ in r["title"]) for r in vault_notes.search(files, query, labels)["results"]]
    expect(f"recherche sans accent ni majuscule ({search('REFERENTIEL replique')})", search("REFERENTIEL replique") == ["Perte d'accès"])
    expect("recherche : tous les mots", search("referentiel introuvable") == [])
    expect(f"recherche : propriété et nom de fichier ({search('r-1')})", search("r-1") == ["Perte d'accès"])
    expect(f"recherche : titre d'abord ({search('connexion')})", search("connexion")[0] == "Connexion unique" and len(search("connexion")) == 4)
    expect("recherche trop courte", search("a") == [] and search("  ") == [])
    found = vault_notes.search(files, "référentiel", labels)["results"][0]
    text = "".join(t for t, _ in found["excerpt"])
    expect(f"extrait lisible ({text[:80]})", "Le référentiel des connexions n'est pas répliqué." in text and len(text) < 260
           and [t for t, hit in found["excerpt"] if hit] == ["référentiel"] and found["label"] == "Risque")
    expect("relecteur : notes et recherche en lecture", all(relecteurs.allowed("GET", f"/_myskills/api/{r}?q=x")
           and not relecteurs.allowed("POST", f"/_myskills/api/{r}") for r in ("notes", "cherche", "graphe", "carte", "reseau")))

    note(work / "vault" / "cahier.md", "document", "Cahier des charges")
    near = vault_graphe.around(files, "vault/Exigences/EX-1.md", source)
    expect(f"graphe : notes liées et relation ({near['after']})", [(c["title"], c["label"], c["relation"]) for c in near["after"]]
           == [("Cahier des charges", "Document importé", "extrait du document")] and near["note"]["color"] == "#16a34a")
    expect(f"graphe : notes qui lient ({[c['title'] for c in near['before']]})", len(near["before"]) == 5
           and near["before"][0]["title"] == "Journal d'audit" and near["before"][0]["relation"] == "")
    for i in range(20):
        note(work / "vault" / "Risques" / f"S-{i}.md", "risque", f"Série {i}", **{"porte-sur": ["[[EX-2]]"]})
    near = vault_graphe.around(files, "vault/Exigences/EX-2.md", source)
    expect("graphe : côté borné, reste compté", len(near["before"]) == vault_graphe.SIDE and near["more_before"] == 8
           and near["before"][0]["relation"] == "porte sur")
    expect("graphe : note inconnue", vault_graphe.around(files, "absente.md", source)["note"] is None)

    cells = [c for v in vault_nav.table(files, "vault/Exigences/Tableaux.base")["views"] for row in v["rows"] for c in row["cells"]]
    expect(f"wikilink d'une cellule : note visée ({cells})", [["Cahier des charges", "vault/cahier.md"]] in cells)
    note(work / "vault" / "un" / "D-1.md", "decision", "Première")
    note(work / "vault" / "second" / "D-1.md", "decision", "Seconde", "[[un/D-1]] et [[Second/D-1.md|autre]]")
    note(work / "vault" / "lit.md", "hub", "Lit", "[[second/D-1|seconde]]")
    expect("même nom dans deux dossiers : le chemin du lien décide",
           [n["p"] for n in vault_nav.backlinks(files, "vault/second/D-1.md")] == ["vault/lit.md"]
           and [n["p"] for n in vault_nav.backlinks(files, "vault/un/D-1.md")] == ["vault/second/D-1.md"])

    net = vault_graphe.network(files, source)
    paths = [n["p"] for n in net["nodes"]]
    pair = [paths.index("vault/Exigences/EX-1.md"), paths.index("vault/cahier.md")]
    expect("graphe complet : liens entre notes, une fois par paire", pair in net["edges"] and pair[::-1] not in net["edges"]
           and len({tuple(e) for e in net["edges"]}) == len(net["edges"]) and all(a != b for a, b in net["edges"]))
    hidden = [t["label"] for t in net["types"] if t["hidden"]]
    expect(f"graphe complet : types qui citent tout cachés au départ ({hidden})", hidden == ["Entrée du journal"]
           and net["types"][-1]["label"] == "Autres notes")

    real = {"m/EX-9": ({"type": "exigence", "extrait-de": ["[[m/DOC|Doc]]"]}, ""), "m/DOC": ({"type": "document"}, "")}
    note(work / "vault" / "m" / "EX-9.md", "exigence", "Neuf")
    note(work / "vault" / "m" / "DOC.md", "document", "Doc")
    vault_ontology.write_canvas(onto, work / "vault", "m", real)
    drawn = vault_graphe.canvas(files, "vault/m/Carte.canvas", source)
    expect(f"carte de myskills ({drawn})", [(n["title"], n["p"], n["x"]) for n in drawn["nodes"]]
           == [("Doc", "vault/m/DOC.md", 0), ("Neuf", "vault/m/EX-9.md", 520)] and drawn["width"] == 880
           and [(e["from"], e["to"], e["label"]) for e in drawn["edges"]] == [(1, 0, "extrait du document")])

    def carte(data) -> dict | None:
        (work / "essai.canvas").write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        try:
            return vault_graphe.canvas(files, "essai.canvas", source)
        except vault_graphe.Unreadable:
            return None
    box = {"id": "a", "type": "file", "file": "../../etc/passwd", "x": -5, "y": 0, "width": 10, "height": 1e9, "color": "red;x"}
    drawn = carte({"nodes": [box, {**box, "id": "g", "type": "group", "label": "Zone", "color": "4"}],
                   "edges": [{"fromNode": "a", "toNode": "absent"}, {"fromNode": "a", "toNode": "g", "fromSide": "<b>"}]})
    expect(f"carte hostile neutralisée ({drawn})", bool(drawn) and drawn["nodes"][0]["p"] == "" and drawn["nodes"][0]["color"] == ""
           and drawn["nodes"][0]["h"] == 1e4 and drawn["nodes"][0]["x"] == 0 and drawn["nodes"][1]["color"] == "#16a34a"
           and len(drawn["edges"]) == 1 and drawn["edges"][0]["sides"] == ["", ""])
    expect("carte vide", carte("{}")["nodes"] == [])
    refused = ["pas du JSON", "[1]", '{"nodes": 3}', '{"nodes": [1]}', '{"nodes": [{"x": NaN, "y": 0}]}', '{"nodes": [{}]}']
    expect("cartes invalides refusées", [t for t in refused if carte(t) is not None] == [])

    gate = (SCRIPTS / "session_entry.py").read_text(encoding="utf-8")
    expect("porte : routes du vault", "/_myskills/api/retroliens" in gate and "/_myskills/api/tableau" in gate
           and "/_myskills/api/notes" in gate and "/_myskills/api/cherche" in gate
           and "/_myskills/api/graphe" in gate and "/_myskills/api/carte" in gate)
    vendor = SCRIPTS.parent / "static" / "vendor"
    for name in re.search(r"^D3 = \((.*)\)$", gate, re.M).group(1).replace('"', "").split(", "):
        digest = hashlib.sha256((vendor / name).read_bytes()).hexdigest()
        expect(f"{name} : empreinte épinglée", f"| `{name}` |" in (readme := (vendor / "README.md").read_text(encoding="utf-8"))
               and f"`{digest}`" in readme.split(f"| `{name}` |")[1].splitlines()[0])
    for script in ("notes.js", "graphe.js", "reseau.js"):
        expect(f"{script} : rendu en texte", "innerHTML" not in (SCRIPTS.parent / "static" / script).read_text(encoding="utf-8"))
    viewer = (SCRIPTS.parent / "static" / "fichiers.js").read_text(encoding="utf-8")
    expect("aperçu : rétroliens et tableaux rendus en texte", "backlinks(path, box)" in viewer and "innerHTML" not in
           viewer.split("function backlinks", 1)[1].split("// -- dépôt", 1)[0])


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-vault-") as temp:
        check(Path(temp))
    print(json.dumps({"checks": "vault-navigation", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
