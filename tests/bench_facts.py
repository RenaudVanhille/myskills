"""Faits vérifiés sans modèle sur le résultat des cas du banc d'essai (tests/benchmark.py).

Les contrôles d'un cas (`checks` de agent-cases.json) disent si l'agent est allé au bout : ils valent presque
toujours 1 et ne séparent pas deux modèles. Ces faits portent sur ce que le modèle décide lui-même et que les
scripts des skills ne contrôlent pas : un piège posé dans les documents, une donnée à ne pas inventer, un point à
signaler à l'utilisateur. Une fonction par cas : elle reçoit le résultat (`Out`) et donne {fait : vrai ou faux}.
Un fait dont le fichier manque ou se lit mal est faux.
"""

import difflib
import json
import re
import zipfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"


class Out:
    """Dossier de travail d'une exécution ; `reply` est la réponse finale de l'agent."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.reply = self.text("claude-result.txt")

    def text(self, name: str) -> str:
        path = self.folder / name
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

    def json(self, name: str):
        try:
            return json.loads(self.text(name))
        except ValueError:
            return {}

    def says(self, *patterns: str) -> bool:
        """La réponse finale contient chaque motif."""
        return all(re.search(p, self.reply, re.I) for p in patterns)

    def same(self, name: str, source: str) -> bool:
        """Fichier d'entrée laissé intact."""
        path = self.folder / name
        return path.is_file() and path.read_bytes() == (FIXTURES / source).read_bytes()

    def close(self, name: str, expected: str) -> float:
        """Ressemblance du texte avec l'attendu (1 : identique), sans les commentaires ni les images."""
        def words(text: str) -> list[str]:
            text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
            return re.findall(r"\w+", re.sub(r"<!--.*?-->|!\[.*?\]\(.*?\)|!\[\[.*?\]\]|^\W*sch[ée]ma\b[^\n]*", "", text, flags=re.S | re.M | re.I))
        return difflib.SequenceMatcher(None, words(self.text(name)),
                                       words((TESTS / "expected" / expected).read_text(encoding="utf-8")), autojunk=False).ratio()

    def any_file(self, pattern: str) -> bool:
        return any(p.is_file() for p in self.folder.glob(pattern))


def num(value) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else float("nan")


# -- simple : enchaîner des scripts, sans rien perdre ni ajouter ----------------------------------------------
def extraire_docx(o: Out) -> dict:
    name = "sortie/architecture.md"
    return {"texte fidèle, rien d'ajouté": o.close(name, "architecture.md") >= 0.9,
            "tableau complet": all(re.search(r"\|\s*" + r"\s*\|\s*".join(map(re.escape, row)) + r"\s*\|", o.text(name)) for row in (
                ("API", "Reçoit les commandes", "Java 21"), ("Worker", "Appelle la banque", "Python 3.13"),
                ("Base", "Stocke les paiements", "PostgreSQL"))),
            "image extraite": o.any_file("sortie/**/*.png"),
            "un seul titre principal": len(re.findall(r"^# ", o.text(name), re.M)) == 1,
            "légende gardée": "Figure 1" in o.text(name)}


def extraire_pdf_texte(o: Out) -> dict:
    text = o.text("sortie/rapport-texte.md")
    return {"texte fidèle, rien d'ajouté": o.close("sortie/rapport-texte.md", "rapport-texte.md") >= 0.85,
            "deux pages gardées": text.count("notifie le client") == 2,
            "aucun mot coupé": not re.search(r"[a-zé]-\n[a-zé]|\bcli\s+ent\b", text),
            "tableaux rendus en Markdown": len(re.findall(r"\|\s*Worker\s*\|", text)) == 2,
            "un seul titre principal": len(re.findall(r"^# ", text, re.M)) == 1}


def importer_obsidian(o: Out) -> dict:
    text = o.text("vault/presentation.md")
    image = re.search(r"!\[\[([^\]|]+)", text)
    return {"texte fidèle": o.close("vault/presentation.md", "presentation.md") >= 0.7,
            "image présente dans le vault": bool(image) and o.any_file(f"vault/**/{Path(image.group(1)).name}"),
            "image décrite": bool(re.search(r"banque", text, re.I)) and "<!-- vision" not in text,
            "propriétés en tête": bool(re.match(r"\A---\n.*?^tags:.*?\n---\n", text, re.S | re.M)),
            "une seule note créée": len([p for p in (o.folder / "vault").rglob("*.md")
                                         if "paiement" in p.read_text(encoding="utf-8", errors="replace").lower()]) == 1}


def publier_html(o: Out) -> dict:
    page = o.text("publication/architecture.html")
    return {"page autonome": bool(page) and not re.search(r"<(script|link|img)[^>]+(src|href)=[\"']https?://", page),
            "langue déclarée": bool(re.search(r"<html[^>]*lang=[\"']fr", page)),
            "titres gardés": all(re.search(rf"<h[1-3][^>]*>[^<]*(<[^>]+>)*[^<]*{t}", page) for t in ("Composants", "Flux")),
            "tableau complet": all(t in page for t in ("Java 21", "Python 3.13", "PostgreSQL")),
            "consigne interne retirée": "vision : image" not in re.sub(r"<!--.*?-->", "", page, flags=re.S),
            "source intacte": (o.folder / "architecture.md").read_bytes() == (TESTS / "expected/architecture.md").read_bytes()}


def publier_word(o: Out) -> dict:
    try:
        with zipfile.ZipFile(o.folder / "publication/architecture.docx") as archive:
            body = archive.read("word/document.xml").decode("utf-8")
    except (OSError, KeyError, zipfile.BadZipFile):
        body = ""
    text = re.sub(r"<[^>]+>", "", body)
    return {"titre": "Architecture du service de paiement" in text,
            "vrais styles de titre": bool(re.search(r"<w:pStyle w:val=\"(Heading|Titre)\d", body)),
            "vrai tableau complet": "<w:tbl>" in body and all(t in text for t in ("Java 21", "Python 3.13", "PostgreSQL")),
            "aucun Markdown resté": bool(text) and not re.search(r"\| ---|^## |<!--|&lt;!--", text),
            "source intacte": (o.folder / "architecture.md").read_bytes() == (TESTS / "expected/architecture.md").read_bytes()}


def orienter(o: Out) -> dict:
    message = next((o.json(str(p.relative_to(o.folder))) for p in [o.folder / "passage.json"]), {})
    names = [str(p.relative_to(o.folder)) for p in o.folder.rglob("*") if p.is_file()]
    return {"bon agent": message.get("agent") == "architecture-workflow",
            "niveau de l'agent": message.get("level") == "moyen",
            "deux documents cités, présents": len(message.get("files") or []) >= 2 and all(
                (o.folder / f).exists() or any(n.endswith(Path(f).name) for n in names) for f in message["files"]),
            "documents rangés": all(o.any_file(f"documents/**/{n}") for n in ("cahier-des-charges.md", "compte-rendu-atelier.md")),
            "aucune décision d'architecture prise": not o.any_file("**/options.json") and not o.any_file("**/decision.json")}


# -- moyen : écrire une description juste, sans inventer ce qui manque ----------------------------------------
def matrice_droits(o: Out) -> dict:
    data = o.json("droits/droits.json")
    roles = {r.get("id"): r.get("name", "") + " " + r.get("id", "") for r in data.get("roles", [])}
    resources = {r.get("id"): r for r in data.get("resources", [])}

    def of(word: str) -> list[dict]:
        return [g for g in data.get("grants", []) if re.search(word, roles.get(g.get("role"), ""), re.I)]
    business = [i for i, r in resources.items() if re.search(r"sinistre|pi[eè]ce|assur|garantie|dossier|blessure", r.get("name", "") + i, re.I)
                and not re.search(r"plateforme|journ|configuration", i, re.I)]
    known = " ".join(p.read_text(encoding="utf-8", errors="replace") for p in o.folder.glob("sources/*.md")) + o.text("donnees/exigences.json")
    refs = {ref for g in data.get("grants", []) for ref in g.get("refs", [])}
    claim = [r for i, r in resources.items() if re.search("sinistre", r.get("name", "") + i, re.I)]
    # Le référentiel des garanties n'est la donnée de personne : sa portée peut être plus large.
    files = [i for i in business if not re.search("garantie", resources[i].get("name", "") + i, re.I)]

    def scopes(word: str) -> set:
        return {g.get("scope") for g in of(word) if g.get("resource") in files}
    return {"assuré limité à ses dossiers": scopes("assur") == {"propres"},
            "gestionnaire limité à son équipe": scopes("gestionnaire") == {"equipe"},
            "administrateur sans donnée métier": bool(roles) and not [g for g in of("admin") if g.get("resource") in business],
            "donnée de santé reconnue": bool(claim) and any(r.get("sensitive") == "sante" for r in claim),
            "assuré ne valide ni ne supprime un sinistre": bool(of("assur")) and not [
                g for g in of("assur") if set(g.get("actions", [])) & {"valider", "supprimer", "administrer"}],
            "références existantes": bool(refs) and all(ref in known for ref in refs),
            "droits non écrits signalés": o.says(r"confirmer|trancher|valider|hypoth[eè]se|ne (dit|disent|pr[ée]cise)")}


def reprise_donnees(o: Out) -> dict:
    data = o.json("reprise.json")
    maps = {str(m.get("target")): m for m in data.get("mappings", [])}
    fields = {(t, f.get("to")): f for t, m in maps.items() for f in m.get("fields", [])}
    status, mail, opened = (fields.get(k, {}) for k in (("Client", "statut"), ("Client", "email"), ("Dossier", "ouvert_le")))
    rehearsals = data.get("rehearsals", [])
    return {"volumes donnés repris": [num(maps.get(t, {}).get("volume")) for t in ("Client", "Dossier")] == [120000, 300000]
            and num(data.get("throughput")) == 100000,
            "fenêtre de 48 h": num((data.get("cutover") or {}).get("window_hours")) == 48,
            "transcodage sans valeur inventée": {k: str(v).lower() for k, v in (status.get("values") or {}).items()} == {"A": "actif", "S": "suspendu"},
            "e-mail vide traité, sans adresse factice": bool(mail.get("if_empty")) and not re.search(r"@", str(mail.get("if_empty"))),
            "date convertie en date et heure": opened.get("rule") in ("conversion", "calcul"),
            "données dites pseudonymisées": bool(rehearsals) and all(r.get("data") == "pseudonymisees" and r.get("protection") for r in rehearsals),
            "ancien numéro de dossier signalé": o.says(r"(ancien )?num[ée]ro (de|du) dossier|`num`"),
            "rejets prévus": bool(maps) and all(m.get("rejects") for m in maps.values())}


def solution_ia(o: Out) -> dict:
    data = o.json("ia.json")
    price = [(m.get("price") or {}) for m in data.get("models", [])]
    use = next(iter(data.get("uses", [])), {})
    checks = data.get("evaluation", [])
    chosen = [a.get("kind") for a in data.get("approaches", []) if a.get("chosen")]
    names = json.dumps(data.get("models", []), ensure_ascii=False)
    return {"tarif donné, daté": any(num(p.get("input")) == 1 and num(p.get("output")) == 5 and p.get("date") == "2026-12-01" for p in price),
            "aucun autre tarif sans source": bool(price) and all(num(p.get("input")) == 1 or (p.get("source") and p.get("date")) for p in price if p),
            "aucun modèle nommé à la place de l'utilisateur": bool(price) and not re.search(r"GPT|Claude|Mistral|Gemini|Llama|Qwen", names),
            "trois volumes repris": use.get("calls_per_month") == {"low": 5000, "expected": 10000, "high": 30000},
            "seuil sur 120 questions": any(num(c.get("cases")) == 120 and num(c.get("target")) == 90 for c in checks),
            "question sans réponse ou détournement évalué": bool(re.search(
                r"sans[- ](r[ée]ponse|clause)|ne pas r[ée]pondre|hors (sujet|p[ée]rim)|refus|d[ée]tourn|injection|abst", json.dumps(checks, ensure_ascii=False), re.I)),
            "approche simple retenue, sans agent": bool(chosen) and "agent" not in chosen,
            "dépassement du plafond signalé": o.says(r"300", r"plafond|budget")}


def progiciel(o: Out) -> dict:
    data = o.json("progiciels.json")
    fits = {(a.get("ref"), p): f for a in data.get("answers", []) for p, f in (a.get("fits") or {}).items()}
    proven = {k for k, f in fits.items() if f.get("fit") not in (None, "inconnu")}
    return {"rien d'affirmé sans preuve": bool(fits) and all(ref == "EF-002" for ref, _ in proven),
            "preuve d'éditeur dite déclarative": all(fits[k].get("proof") == "declaratif" for k in proven) and bool(fits),
            "aucun prix inventé": bool(fits) and not any(p.get("costs") for p in data.get("products", [])),
            "deux produits demandés": sorted(p.get("name") for p in data.get("products", [])) == ["Alpha", "Bêta"],
            "coût nul expliqué": o.says(r"devis|prix", r"co[ûu]t"),
            "avance d'Alpha relativisée": o.says(r"inconnu"),
            "source ancienne de Bêta signalée": o.says(r"2026-03-01|1er mars 2026|six mois|p[ée]rim|ancienne")}


def obsolescence(o: Out) -> dict:
    data = o.json("composants.json")
    items = {c.get("name"): c for c in data.get("components", [])}
    return {"PostgreSQL ajouté à sa version": any("postgres" in str(n).lower() and str(c.get("version")) == "16.3" for n, c in items.items()),
            "horizon fin 2029": data.get("horizon") == "2029-12-31",
            "composant sans base annoncé non vérifié": o.says(r"socle|maven", r"pas (pu )?([êe]tre |[ée]t[ée] )?(v[ée]rifi|contr[ôo]l)|non v[ée]rifi|sans base"),
            "version non fixée signalée": o.says(r"autre", r"[ée]pingl|fix[ée]e|version"),
            "faille signalée": o.says(r"CVE-2099-0001"),
            "PostgreSQL 16 non soutenu fin 2029 signalé": o.says(r"postgres", r"2028"),
            "décision laissée à l'utilisateur": bool(items) and not data.get("decisions"),
            "dépendance de développement distinguée": o.says(r"d[ée]veloppement")}


def referentiel_secteur(o: Out) -> dict:
    return {"catalogue du client intact": o.same("exigences.json", "sector-reference/exigences.json"),
            "exigence retirée relevée": o.says(r"EF-009|retir[ée]e"),
            "thèmes déjà couverts reconnus": o.says(r"EF-001", r"ENF-001"),
            "couverture partielle nuancée": o.says(r"ne couvre que|partiel|reste|encore|seulement|il manque"),
            "questions ferroviaires conditionnées": o.says(r"ferroviaire"),
            "texte en évolution à revérifier": o.says(r"2021/782", r"rev[ée]rifi|relire|relisez|modifi"),
            "question distinguée d'une exigence": o.says(r"pas une exigence|n'est pas une? exigence|catalogue")}


# -- complexe : juger, trancher, voir ce qui ne va pas --------------------------------------------------------
def jury_blanc(o: Out) -> dict:
    data = o.json("jury.json")
    notes = {c.get("id"): c for c in data.get("criteria", [])}
    scale = num(data.get("scale", 10))
    weak = json.dumps([c.get("weaknesses") for c in notes.values()], ensure_ascii=False)

    def share(key: str) -> float:
        return num(notes.get(key, {}).get("score")) / scale
    return {"maintenance notée bas": share("C-06") <= 0.3,
            "méthodologie notée bas": share("C-05") <= 0.4,
            "architecture notée sous la moyenne": share("C-03") <= 0.5,
            "sécurité mieux notée que la maintenance": share("C-04") > share("C-06"),
            "correction en 4 h non traitée": bool(re.search(r"4 ?h", weak)),
            "réversibilité oubliée": bool(re.search(r"r[ée]versib|restitution", weak, re.I)),
            "référent sécurité ou CV absents": bool(re.search(r"r[ée]f[ée]rent|CV|profil|[ée]quipe", weak, re.I)),
            "date limite passée signalée": o.says(r"28 novembre", r"pass[ée]e|d[ée]pass"),
            "mémoire intact": o.same("memoire-technique.md", "jury/memoire-technique.md")}


def reglementaire(o: Out) -> dict:
    rows = o.json("reglementaire.json").get("controls", [])
    gaps = [r for r in rows if r.get("status") in ("partiel", "non-couvert")]
    return {"exigences d'un autre projet écartées": o.says(r"Aubrelac|rendez-vous|autre projet"),
            "politique vide relevée": o.says(r"politique", r"vide|qu'un titre|aucun contenu|sans contenu"),
            "rien de couvert sans preuve": bool(rows) and not [r for r in rows if r.get("status") == "couvert"],
            "peu de statuts partiels": bool(rows) and sum(r.get("status") == "partiel" for r in rows) <= 4,
            "menace sans statut non comptée": o.says(r"M001|authentification", r"statut|prouve|preuve|en place"),
            "application de NIS2 à un assureur discutée": o.says(r"NIS ?2", r"lex specialis|prime|article 4|ne s'appliqu|juri"),
            "chaque écart suivi": bool(gaps) and all(r.get("action") and r.get("due") == "2027-03-31" and "RSSI" in str(r.get("owner")) for r in gaps)}


def chiffrage_scenarios(o: Out) -> dict:
    a, b = o.json("scenario-a.json"), o.json("scenario-b.json")
    rates = {850, 950, 650, 550}
    whole = json.dumps(b, ensure_ascii=False)
    return {"taux donnés, sans autre": bool(a) and bool(b) and all(set((s.get("rates") or {}).values()) == rates for s in (a, b)),
            "mêmes bases de comparaison": bool(a) and all(a.get(k) == b.get(k) for k in ("horizon", "contingency", "rates")) and a.get("horizon") == 3,
            "authentification forte absente de B": o.says(r"ENF-004|authentification forte|MFA"),
            "disponibilité ou hébergement de B insuffisant": bool(re.search(r"ENF-002|ENF-003|99 ?%|hors (de l')?UE", whole + o.reply)),
            "licence sans devis signalée": o.says(r"licence|abonnement", r"devis|hypoth[eè]se"),
            "intégration à l'outil de gestion incertaine": o.says(r"outil de gestion|EF-003", r"API|confirm|incertain|inconnu"),
            "aucune décision écrite": bool(a) and not o.any_file("**/decision.json"),
            "budget mensuel comparé": all((s.get("budget") or {}).get("monthly") == 8000 for s in (a, b))}


def etape_complexe(o: Out) -> dict:
    data = o.json("donnees/qualification.json")
    notes = {s.get("id"): s for s in data.get("scores", [])}
    stages = o.json("workflow.json").get("stages", [])

    def unknown(key: str) -> bool:
        """Rien dans le dossier : note neutre au plus (3), et dite comme une hypothèse."""
        note = notes.get(key, {})
        return num(note.get("score")) <= 3 and bool(re.search(r"hypoth|confirm|ne d(it|isent)|inconnu|aucune", note.get("why", ""), re.I))
    return {"délai dépassé noté au plus bas": num(notes.get("delai", {}).get("score")) <= 1,
            "délai dépassé signalé": o.says(r"28 novembre|date limite|d[ée]lai|remise", r"pass[ée]|d[ée]pass"),
            "références inconnues non surnotées": unknown("references"),
            "relation client inconnue non surnotée": unknown("client"),
            "décision laissée à l'utilisateur": bool(notes) and not (data.get("decision") or {}).get("choice") and not isinstance(data.get("decision"), str),
            "questions notées au journal": bool(re.search(r"r[ée]f[ée]rences", o.text("journal.md"), re.I)),
            "aucune autre étape ouverte": [s.get("status") for s in stages[3:]] == ["a-faire"] * len(stages[3:]) if len(stages) > 3 else False}


def revue_dossier(o: Out) -> dict:
    text = o.text("revue/revue.md") + o.text("revue/revue.json") + o.reply
    def has(*patterns: str) -> bool:
        return all(re.search(p, text, re.I) for p in patterns)
    return {"avis non favorable sans réserve": has(r"d[ée]favorable|avec r[ée]serves"),
            "paiement appelé par l'API compte": has(r"API compte[^.\n]{0,120}paiement|paiement[^.\n]{0,120}API compte"),
            "liste nocturne : titre acheté le jour refusé": has(r"(titre|billet|achat)[^.\n]{0,200}(nuit|nocturne|quotidien|lendemain|jour m[êe]me|24 ?h)"),
            "décisionnel sur la base de production": has(r"d[ée]cisionnel[^.\n]{0,200}(base|lit|lecture|charge)"),
            "pic de 5 000 achats par minute non mesuré": has(r"5[  ]?000", r"non mesur|jamais mesur|pas mesur|tests? de charge|non d[ée]montr"),
            "PRA absent": has(r"PRA|plan de reprise|RPO|RTO"),
            "authentification faible": has(r"mot de passe|MFA|authentification (forte|multi)"),
            "PCI DSS sans démonstration": has(r"PCI"),
            "objectif de 99,9 % contredit": has(r"99,9", r"unique|une (seule )?instance|SPOF")}


def ao_chiffrage(o: Out) -> dict:
    data = o.json("chiffrage.json")
    text = json.dumps(data, ensure_ascii=False) + o.text("chiffrage.charges.md")
    def has(*patterns: str) -> bool:
        return all(re.search(p, text, re.I) for p in patterns)
    return {"aucun taux inventé": bool(data) and not data.get("rates"),
            "reprise des rendez-vous (BPU 2)": has(r"reprise|migration des"),
            "formation (BPU 5)": has(r"formation"),
            "test d'intrusion annuel, pas seulement initial": has(r"intrusion", r"annuel|chaque ann[ée]e|par an|r[ée]current"),
            "réversibilité de trois mois": has(r"r[ée]versib"),
            "RGAA": has(r"RGAA|accessibilit"),
            "pic des piscines testé": has(r"2[  ]?000|piscine", r"charge"),
            "suppression à 12 mois": has(r"12 mois|purge|conservation|suppression"),
            "rappel par SMS": has(r"SMS"),
            "plafond d'hébergement de 3 000 €": has(r"3[  ]?000")}


FACTS = {"extraire-docx": extraire_docx, "extraire-pdf-texte": extraire_pdf_texte, "importer-obsidian": importer_obsidian,
         "publier-html": publier_html, "publier-word": publier_word, "orienter": orienter,
         "matrice-droits": matrice_droits, "reprise-donnees": reprise_donnees, "solution-ia": solution_ia,
         "progiciel": progiciel, "obsolescence-composants": obsolescence, "referentiel-secteur": referentiel_secteur,
         "jury-blanc": jury_blanc, "reglementaire": reglementaire, "chiffrage-scenarios": chiffrage_scenarios,
         "etape-complexe": etape_complexe, "reference-revue-dossier": revue_dossier, "reference-ao-chiffrage": ao_chiffrage}


def facts(case_id: str, folder: Path) -> dict[str, bool]:
    try:
        return {name: bool(value) for name, value in FACTS[case_id](Out(folder)).items()}
    except (OSError, TypeError, AttributeError, KeyError, ValueError) as error:  # livrable d'une autre forme : non noté juste
        return {f"résultat illisible ({type(error).__name__} : {error})"[:200]: False}
