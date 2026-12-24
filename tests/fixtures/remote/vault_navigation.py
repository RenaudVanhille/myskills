"""Vault Obsidian navigable dans l'aperçu des fichiers d'une session (lib/vault_nav.py, session_entry.py).

Rétroliens : wikilink, alias, intégration ![[...]], lien Markdown relatif, chemin dans le wikilink ; ni la note
elle-même, ni une note cachée ou en lien symbolique ; titre # de la note qui lie. Tableaux : Tableaux.base écrit
par vault_ontology.base_text (ontologie réelle) calculé sur les notes de son dossier : filtre de type, égalité de
propriété (statut ouvert), tri par rang d'énumération, colonnes libellées, wikilinks rendus en texte ;
forme non prise en charge refusée ; gate : routes /_myskills/api/retroliens et /_myskills/api/tableau.
Notes (lib/vault_notes.py) : rangées par type dans l'ordre de l'ontologie, sans type à la fin ; recherche sans accents
ni majuscules, tous les mots, titre d'abord, extrait en morceaux, mots trouvés marqués ; tube nommé jamais ouvert.

Usage : python vault_navigation.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SKILLS / "markdown-to-obsidian" / "scripts" / "lib"))
import relecteurs  # noqa: E402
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
    expect("wikilink rendu en texte", "Cahier des charges" in (first.get("rows") or [{}])[-1].get("cells", []))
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
    labels = vault_notes.ontology(SKILLS.parent)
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
           and not relecteurs.allowed("POST", f"/_myskills/api/{r}") for r in ("notes", "cherche")))

    gate = (SCRIPTS / "session_entry.py").read_text(encoding="utf-8")
    expect("porte : routes du vault", "/_myskills/api/retroliens" in gate and "/_myskills/api/tableau" in gate
           and "/_myskills/api/notes" in gate and "/_myskills/api/cherche" in gate)
    expect("notes rendues en texte", "innerHTML" not in (SCRIPTS.parent / "static" / "notes.js").read_text(encoding="utf-8"))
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
