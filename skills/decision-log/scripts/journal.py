# /// script
# requires-python = ">=3.10"
# ///
"""Tient l'état d'un workflow à étapes et le journal de ses décisions.

Un seul fichier d'état, `workflow.json`, dans le dossier du workflow : les
étapes dans un ordre fixe, leur statut, l'empreinte (SHA-256) des fichiers
soumis à la revue, et chaque entrée du journal avec son auteur et les
exigences ou options qu'elle concerne : les décisions (D-xxx : choix,
hypothèse, question, réponse, retour, saut, annotation) et les événements
d'étape (E-xxx : soumission, validation, invalidation, passage, rapport),
tracés sans être des décisions. `journal.md` en est la version lisible,
réécrite à chaque commande : tableau des décisions, historique des étapes
replié.

Règles appliquées par le script, pas par le modèle :
- une étape ne démarre que si toutes celles dont elle dépend sont validées
  (ou, facultatives dans la définition, sautées à la demande de
  l'utilisateur, même commencées si elles se révèlent sans objet) : par défaut l'étape précédente, sinon celles de son champ
  `after` dans la définition ; des étapes prêtes en même temps (`ready`)
  peuvent se faire en parallèle ;
- seule une étape en revue peut être validée, et seulement si ses fichiers
  n'ont pas changé depuis la soumission ;
- un retour sur une étape ne remet à reprendre qu'elle ; à sa nouvelle
  validation, chaque étape commencée qui en dépend compare ses entrées
  (empreintes, au démarrage, des fichiers des étapes amont qu'elle lit :
  champ `inputs` de la définition, sinon tous ceux des étapes de `after`)
  à celles du moment : seules celles dont une entrée a changé sont remises
  à reprendre (rapport `impacts`), les autres restent telles quelles, sans
  rien réécrire ;
- les commandes d'un même dossier passent l'une après l'autre (verrou
  workflow.lock), pour que des étapes menées en parallèle ne perdent rien ;
- une étape ne démarre pas si un livrable déjà validé a changé depuis ;
- une validation ou un retour est toujours attribué à l'utilisateur ;
- chaque version validée est gardée : dans une mission qui a son dépôt git
  (mission.py init), par un commit local « valide(ETAPE): mots de
  l'utilisateur » qui prend aussi journal et vault ; sinon dans
  `.historique/ETAPE/DATE/` (dossier masqué dans Obsidian). Une étape
  reprise se refait sur place, sans copie de sauvegarde à côté des
  livrables ;
- quand plus aucune étape n'est en cours, `submit` vide `.myskills-tmp/`
  (fichiers de travail des agents, jamais dans le dossier temporaire du
  système) du dossier et de ses sous-dossiers directs ;
- à une nouvelle soumission, les exigences, options et fichiers ajoutés,
  retirés ou modifiés depuis la version relue sont listés (revue
  différentielle) ;
- à la validation (ou au saut) d'une étape reprise, les entrées de ses
  versions précédentes (choix, hypothèses, soumissions, retours, passages...)
  et ses soumissions remplacées passent du journal actif à `archive` de
  `workflow.json`, avec l'entrée qui les remplace : rien n'est supprimé,
  journal.md les range dans une section repliée et le vault n'en garde pas de
  note ; une question ouverte, ou dont la réponse reste active, reste active.
  Les identifiants ne sont jamais réattribués.

Avec `init --vault VAULT`, chaque commande écrit aussi la mémoire partagée
dans le vault Obsidian (vault_sync.py) : une note par exigence, option et
entrée du journal, reliées par des wikilinks, et une note de revue par étape
soumise, où l'utilisateur valide (propriété `revue`) ; `review --from-vault`
la lit.

Avec `init --definition`, le workflow suit une définition JSON (livrée dans
workflows/ ou fournie) : étapes, skills, livrables attendus et contrôles. Le
rapport donne alors l'étape à produire (`stage`), et `submit` prend les
livrables dans la définition et refuse s'il en manque un.

Avec un champ `run` dans une étape de la définition, `check DOSSIER ETAPE`
lance en un seul appel tous les contrôles mécaniques de l'étape (scripts des
skills, une fois par fichier pour `foreach`, avec le vault du workflow pour
`vault`) depuis le dossier du workflow, et rend leurs erreurs : l'agent écrit
toutes ses descriptions, puis contrôle et exporte tout d'un coup. Avec
`--submit`, une étape dont tous les contrôles passent est soumise dans le même
appel (livrables de la définition) : un tour de moins par étape.
`start DOSSIER ETAPE --submit` fait de même dès le démarrage, pour une étape
que ses scripts produisent entièrement à partir des étapes validées
(support de soutenance) : démarrée, contrôlée et soumise en un appel.

Avec un champ `plan` dans la définition, les étapes facultatives se choisissent
en une seule fois, quand les étapes de `plan.after` sont franchies : `plan
DOSSIER` les liste avec leur règle, `plan --start a,b --skip c,d --text` note
les choix. D'ici là, elles ne sont ni prêtes ni proposées une à une.

`upgrade DOSSIER` remet un workflow ouvert avec une version antérieure au
niveau des scripts actuels, sans rien perdre (les entrées des versions
remplacées des étapes validées passent à l'archive) : la définition gardée dans
`workflow.json` à `init` est remplacée par celle livrée aujourd'hui (étapes
nouvelles « à faire » à leur place, étapes retirées gardées si elles ont
servi, statuts, fichiers et entrées intacts ; `--keep-definition` pour ne
pas y toucher), le vault de la mission est retrouvé si le dossier a été
déplacé, `journal.md` est réécrit, les livrables Markdown reçoivent leurs
liens et la mémoire du vault est refaite. À blanc par défaut : le rapport
(`upgrade`) dit ce qui changerait, `--apply` l'écrit. Rejouable : une
deuxième passe ne change plus rien.

`init --from AUTRE` ouvre un second workflow de la mission sans refaire ce qui
l'est déjà : chaque étape du même identifiant que l'utilisateur a validée dans
l'autre dossier, livrables inchangés, est copiée et reprise comme validée
(rapport `reused`) ; si l'original change ensuite, `status` le signale comme
toute entrée extérieure. `integrate DOSSIER --from EVOLUTION` reporte dans le
dossier validé les livrables complets d'une évolution terminée (champ
`integrates` de ses étapes : exigences, contrat, modèle), à la demande de
l'utilisateur ; refusé si le dossier a changé depuis le début de l'évolution.

Les messages de passage et rapports finaux d'agent sont validés par le
skill `agent-handoff` (check_message.py), qui les note au journal par
`trace()` quand le dossier est celui d'un workflow.

    uv run scripts/journal.py init DOSSIER [--title TITRE] [--stages a,b,c | --definition NOM|DEF.json] [--vault VAULT [--folder F]] [--from AUTRE]
    uv run scripts/journal.py start DOSSIER ETAPE [--submit]
    uv run scripts/journal.py skip DOSSIER ETAPE --text "mots de l'utilisateur"
    uv run scripts/journal.py plan DOSSIER [--start a,b] [--skip c,d] [--text "mots de l'utilisateur"]
    uv run scripts/journal.py log DOSSIER ETAPE --kind choix|hypothese|question|reponse --text T [--why J] [--refs A,B] [--by agent|utilisateur] [--effect prix|solution|engagement]
    uv run scripts/journal.py submit DOSSIER ETAPE [--files F ...]
    uv run scripts/journal.py review DOSSIER ETAPE --decision valide|retour --text "mots de l'utilisateur" [--refs A,B]
    uv run scripts/journal.py review DOSSIER ETAPE --from-vault
    uv run scripts/journal.py mode DOSSIER hypotheses|revue [--stops a,b|aucun] --text "mots de l'utilisateur"
    uv run scripts/journal.py review DOSSIER ETAPE --decision hypothese        (mode hypothèses : validation provisoire)
    uv run scripts/journal.py confirm DOSSIER --text "mots de l'utilisateur"   (revue des hypothèses)
    uv run scripts/journal.py check DOSSIER ETAPE [--submit]
    uv run scripts/journal.py status DOSSIER
    uv run scripts/journal.py upgrade DOSSIER [--apply] [--definition NOM|DEF.json | --keep-definition]
    uv run scripts/journal.py integrate DOSSIER --from EVOLUTION --text "mots de l'utilisateur"
    uv run scripts/journal.py --schema        (schéma de workflow.json)
"""

import argparse
import contextlib
import datetime
import difflib
import fnmatch
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.skill_paths import SKILLS, absent, find_script, require_module  # noqa: E402
from lib.spec_schema import check, input_schema, print_schema, validate  # noqa: E402
from lib import id_renames, source_docs  # noqa: E402
from lib.text_tools import DATA_DIR, data_file, unlink_notes  # noqa: E402
from lib.workflow_chart import EFFECTS, assumptions, assumptions_text, causes, choices_line, effect_of, effect_rank, halted, held, is_stop, label_of, next_steps, optional, phase_errors, plan_due, progress_chart, shown_status, steps_lines, stopped_at, wanted, in_auto as in_hypotheses  # noqa: E402,E501
from lib.workflow_link import copy_files, counterpart, matching, reusable  # noqa: E402
from lib.workflow_upgrade import changed, merge_definition  # noqa: E402
from vault_sync import DEFAULT_MEMORY, EVENTS, KIND_LABELS, STATUS_LABELS, answers, decisions_of, open_hypotheses, open_questions, review_note, safe_folder, safe_name, stage_note, sync, vault_ontology  # noqa: E402,E501

workspace = require_module("mission-workspace", "lib/workspace.py")

WORKFLOWS = Path(__file__).resolve().parent.parent / "workflows"

STAGES = ["documents", "exigences", "architectures", "schemas"]
# Étape franchie : validée par l'utilisateur, ou facultative et sautée à sa demande.
DONE = ("validee", "sautee")
# Valeurs de la propriété `revue` d'une note de revue dans le vault.
VAULT_DECISIONS = {"validée": "valide", "validee": "valide", "valide": "valide", "ok": "valide",
                   "retour": "retour", "à reprendre": "retour", "a reprendre": "retour"}
STATE, JOURNAL, LOCK = "workflow.json", "journal.md", "workflow.lock"
# Dossier des fichiers de travail des agents (jamais le dossier temporaire du système, hors du dossier de travail).
WORK = ".myskills-tmp"
# Erreurs d'un contrôle reprises dans le rapport de check, au plus.
MAX_CHECK_ERRORS = 5
# Entrées qui ferment une version d'étape : ce qui les précède dans l'étape est remplacé par la version suivante.
CLOSING = ("retour", "validation", "invalidation", "saut")
# Mode hypothèses : choisi par l'utilisateur, l'agent avance sans attendre ; chaque question devient une hypothèse à
# valider, chaque porte une validation provisoire, jusqu'à la revue des hypothèses (confirm).
HYPOTHESES = "hypotheses"
EXPERT = "stage-expert"  # agent des étapes complexes sans agent dans la définition
# Attente maximale du verrou, et âge au-delà duquel un verrou est abandonné (commande interrompue).
LOCK_WAIT, LOCK_STALE = 30, 120


@contextlib.contextmanager
def locked(folder: Path):
    """Verrou du dossier du workflow : une commande à la fois, même lancée par des agents en parallèle."""
    if not folder.is_dir():
        yield
        return
    lock, deadline = folder / LOCK, time.monotonic() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            if time.monotonic() > deadline:
                raise TimeoutError(f"{lock} : verrou tenu depuis plus de {LOCK_WAIT} s ; s'il ne reste aucune "
                                   "commande en cours, supprimez-le")
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def digest(path: Path) -> str:
    """Empreinte d'un fichier ; celle d'un Markdown ne dépend pas des liens posés sur ses identifiants d'exigence
    (link_deliverables) : le script qui le régénère sans ces liens ne le fait pas passer pour modifié."""
    data = path.read_bytes()
    if path.suffix.lower() == ".md":
        text = data.decode("utf-8", errors="surrogateescape")
        plain = unlink_notes(text)
        data = plain.encode("utf-8", errors="surrogateescape") if plain != text else data
    return hashlib.sha256(data).hexdigest()


def archive(folder: Path, stage: dict) -> str | None:
    """Garde la version validée des fichiers d'une étape dans .historique/ETAPE/DATE/ (une étape reprise se refait
    sur place) ; rien si la dernière version gardée est la même. Rend le dossier écrit, relatif au workflow."""
    base = folder / workspace.HISTORY / stage["id"]
    last = max((d for d in base.glob("*") if d.is_dir()), default=None, key=lambda d: d.name)
    if last and all((last / f).is_file() and digest(last / f) == sha for f, sha in stage["files"].items()):
        return None
    target = base / datetime.datetime.now().strftime("%Y-%m-%dT%H%M%S")
    for rel in stage["files"]:
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(folder / rel, target / rel)
    return target.relative_to(folder).as_posix()


def mission_git(folder: Path) -> tuple[Path, dict] | None:
    """Racine et description de la mission du workflow, si elle a son dépôt git : la version validée y est
    commitée au lieu d'être copiée dans .historique/."""
    root = workspace.find(folder)
    if root is None or not workspace.has_git(root):
        return None
    mission, invalid = workspace.load(root)
    return (root, mission) if mission and not invalid else None


def split(value: str | None) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def stage_of(state: dict, name: str, errors: list[str]) -> dict | None:
    for stage in state["stages"]:
        if stage["id"] == name:
            return stage
    errors.append(f"étape inconnue « {name} » ({', '.join(s['id'] for s in state['stages'])})")
    return None


def add_entry(state: dict, stage: str, kind: str, by: str, text: str, why: str = "",
              refs: list[str] | None = None, files: list[str] | None = None, via: str | None = None,
              confirm: bool = False) -> str:
    # Décisions D-xxx, événements d'étape E-xxx (soumission, validation...) : deux numérotations continues, archive
    # comprise ; un identifiant n'est jamais réattribué.
    prefix = "E" if kind in EVENTS else "D"
    entry_id = f"{prefix}-{1 + max((int(e['id'][2:]) for e in state['entries'] + state.get('archive', []) if e['id'][0] == prefix), default=0):03d}"
    entry = {"id": entry_id, "date": now(), "stage": stage, "kind": kind, "by": by, "text": text}
    if why:
        entry["why"] = why
    if refs:
        entry["refs"] = refs
    if files:
        entry["files"] = files
    if via:
        entry["via"] = via
    if confirm:
        entry["confirm"] = True  # posée en mode hypothèses : à valider par l'utilisateur (revue des hypothèses)
    state["entries"].append(entry)
    return entry_id


def supersede(state: dict, stage: str, closing: str) -> list[str]:
    """À la validation (ou au saut) `closing` d'une étape : ses entrées des versions précédentes (jusqu'à la dernière
    entrée qui a fermé une version : retour, validation, invalidation, saut) et ses soumissions remplacées dans la
    version courante passent à `archive`, avec l'entrée qui les remplace. Une question ouverte, ou dont la réponse
    reste active, reste active, comme une réponse dont la question l'est. Rend les identifiants archivés."""
    entries = state["entries"]
    own = [e for e in entries if e["stage"] == stage and e["id"] != closing]
    last = max((i for i, e in enumerate(own) if e["kind"] in CLOSING), default=-1)
    submission = next((e["id"] for e in reversed(own[last + 1:]) if e["kind"] == "soumission"), None)
    chosen = {e["id"] for i, e in enumerate(own)
              if i <= last or (e["kind"] == "soumission" and e["id"] != submission)}
    answered = answers(state)
    # Une question part avec sa réponse, jamais seule : ouverte ou répondue dans la version active, elle reste.
    chosen -= {q for q in chosen if next((e for e in entries if e["id"] == q))["kind"] == "question"
               and answered.get(q) not in chosen}
    chosen -= {r for q, r in answered.items() if q not in chosen}
    if not chosen:
        return []
    moved = [dict(e, superseded_by=closing) for e in entries if e["id"] in chosen]
    state["entries"] = [e for e in entries if e["id"] not in chosen]
    state["archive"] = sorted(state.get("archive", []) + moved, key=lambda e: int(e["id"][2:]))
    return [e["id"] for e in moved]


def denoise(state: dict) -> int:
    """Workflow tenu avant la séparation décisions / événements : retire le bruit (validations, soumissions,
    passages et rapports d'agent d'avant, archives comprises) et ne garde, par étape, que les événements dont le
    moteur a besoin (dernière soumission, dernière validation ou invalidation), renumérotés E-xxx. Les références
    (refs, superseded_by) suivent. Rend le nombre d'entrées retirées."""
    entries, archive = state["entries"], state.get("archive", [])
    keep: set[str] = set()
    for stage in state["stages"]:
        own = [e for e in entries if e["stage"] == stage["id"]]
        for kinds in (("soumission",), ("validation", "invalidation")):
            last = next((e["id"] for e in reversed(own) if e["kind"] in kinds), None)
            if last:
                keep.add(last)
    noise = {e["id"] for e in entries + archive if e["kind"] in EVENTS and e["id"] not in keep}
    closing = {e["stage"]: e["id"] for e in entries if e["id"] in keep and e["kind"] != "soumission"}
    if not noise and not any(e["id"].startswith("D-") for e in entries if e["id"] in keep):
        return 0
    known = [e for e in entries + archive if e["id"] not in noise]
    count = max((int(e["id"][2:]) for e in known if e["id"].startswith("E-")), default=0)
    renamed = {}
    for entry in sorted((e for e in entries if e["id"] in keep and e["id"].startswith("D-")), key=lambda e: e["date"]):
        count += 1
        renamed[entry["id"]] = f"E-{count:03d}"
    state["entries"] = [e for e in entries if e["id"] not in noise]
    if archive:
        state["archive"] = [e for e in archive if e["id"] not in noise]
    for entry in state["entries"] + state.get("archive", []):
        entry["id"] = renamed.get(entry["id"], entry["id"])
        if entry.get("refs"):
            entry["refs"] = [renamed.get(r, r) for r in entry["refs"] if r not in noise] or None
            if entry["refs"] is None:
                del entry["refs"]
        if entry.get("superseded_by"):
            target = entry["superseded_by"]
            target = closing.get(entry["stage"], target) if target in noise else target
            entry["superseded_by"] = renamed.get(target, target)
    return len(noise)


def items_of(path: Path) -> dict[str, str]:
    """Empreinte de chaque élément identifié (exigence, option...) d'un livrable JSON."""
    if path.suffix.lower() != ".json":
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    found = {}
    for value in (data.values() if isinstance(data, dict) else []):
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    canonical = json.dumps(item, ensure_ascii=False, sort_keys=True)
                    found[item["id"]] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return found


def differences(stage: dict, files: dict[str, str], items: dict[str, dict]) -> dict | None:
    """Ce qui a changé depuis la soumission précédente de l'étape (None à la première)."""
    if not stage.get("files"):
        return None
    before, after = stage.get("items", {}), items
    old = {i: h for f in before.values() for i, h in f.items()}
    new = {i: h for f in after.values() for i, h in f.items()}
    return {"added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()),
            "modified": sorted(i for i in new.keys() & old.keys() if new[i] != old[i]),
            "files": sorted(f for f in files.keys() | stage["files"].keys()
                            if files.get(f) != stage["files"].get(f))}


def describe(changes: dict) -> str:
    parts = [f"{label} : {', '.join(changes[key])}" for key, label in
             (("added", "ajoutés"), ("removed", "retirés"), ("modified", "modifiés")) if changes[key]]
    return "; ".join(parts) or ("fichiers modifiés : " + ", ".join(changes["files"]) if changes["files"]
                                else "aucun changement")


def load_definition(value: str, errors: list[str]) -> dict | None:
    """Définition d'un workflow : nom d'un workflow livré (workflows/<nom>.json) ou fichier JSON."""
    path = Path(value)
    if not path.is_file():
        known = sorted(p.stem for p in WORKFLOWS.glob("*.json"))
        if value not in known:
            close = difflib.get_close_matches(value, known, n=1)
            errors.append(f"définition introuvable « {value} » : fichier JSON ou workflow livré ("
                          f"{', '.join(known)})" + (f" ; vouliez-vous « {close[0]} » ?" if close else ""))
            return None
        path = WORKFLOWS / f"{value}.json"
    try:
        definition = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{path.name} illisible : {error}")
        return None
    schema = input_schema(__file__)
    invalid = check(definition, schema["$defs"]["definition"], schema)
    ids = [s.get("id") for s in definition.get("stages", []) if isinstance(s, dict)]
    invalid += [f"stages : étape « {i} » en double" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for index, stage in enumerate(s for s in definition.get("stages", []) if isinstance(s, dict)):
        if stage.get("on_request") and not stage.get("facultative"):
            invalid.append(f"stages/{index}/on_request : étape sur demande {stage.get('id')} qui n'est pas facultative")
        if "auto" in stage and not stage.get("facultative"):
            invalid.append(f"stages/{index}/auto : règle du mode hypothèses sur l'étape {stage.get('id')}, qui n'est "
                           "pas facultative (une étape obligatoire se fait toujours)")
        for need in stage.get("after", []) if isinstance(stage.get("after"), list) else []:
            if need not in ids[:index]:
                invalid.append(f"stages/{index}/after : « {need} » n'est pas une étape placée avant "
                               f"{stage.get('id')} ({', '.join(map(str, ids[:index])) or 'aucune'})")
        for number, entry in enumerate(stage.get("run", []) if isinstance(stage.get("run"), list) else []):
            if isinstance(entry, dict) and entry.get("skill") and entry.get("script"):
                if entry["skill"] not in stage.get("skills", []):
                    invalid.append(f"stages/{index}/run/{number} : skill « {entry['skill']} » absent des skills "
                                   f"de l'étape {stage.get('id')}")
                elif find_script(entry["skill"], entry["script"]) is None:
                    known = sorted(p.name for p in (SKILLS / entry["skill"] / "scripts").glob("*.py"))
                    close = difflib.get_close_matches(entry["script"], known, n=1)
                    invalid.append(f"stages/{index}/run/{number} : " + (
                        f"script inconnu « {entry['script']} » du skill {entry['skill']} ({', '.join(known)})"
                        + (f" ; vouliez-vous « {close[0]} » ?" if close else "") if known
                        else absent(entry["skill"], entry["script"])))
    plan = definition.get("plan")
    for number, need in enumerate(plan.get("after") or [] if isinstance(plan, dict) else []):
        if need not in ids:
            invalid.append(f"plan/after/{number} : « {need} » n'est pas une étape ({', '.join(map(str, ids))})")
    for number, name in enumerate(definition.get("stops") or [] if isinstance(definition.get("stops"), list) else []):
        if name not in ids:
            invalid.append(f"stops/{number} : « {name} » n'est pas une étape ({', '.join(map(str, ids))})")
    if not invalid:
        invalid += [f"stages : {e}" for e in phase_errors(definition["stages"])]
    errors += [f"{path.name} : {e}" for e in invalid]
    return None if invalid else {k: v for k, v in definition.items() if not k.startswith("_")}


def stage_definition(state: dict, name: str | None) -> dict | None:
    for stage in (state.get("definition") or {}).get("stages", []):
        if stage["id"] == name:
            return {k: v for k, v in stage.items() if not k.startswith("_")}
    return None


def delegate(state: dict, name: str) -> dict | None:
    """À qui confier une étape : son agent, sinon stage-expert si elle est complexe. Le modèle suit l'agent dans tous
    les outils ; un sous-agent sans fichier garderait celui de la session, souvent d'un autre niveau."""
    definition = stage_definition(state, name) or {}
    agent = definition.get("agent") or (EXPERT if definition.get("level") == "complexe" else None)
    return {"agent": agent, "level": definition.get("level", "complexe")} if agent else None


def requires(state: dict, name: str) -> list[str]:
    """Étapes dont dépend directement une étape : son champ `after`, sinon l'étape précédente."""
    definition = stage_definition(state, name)
    if definition is not None and "after" in definition:
        return list(definition["after"])
    ids = [s["id"] for s in state["stages"]]
    index = ids.index(name)
    return ids[index - 1:index]


def ancestors(state: dict, name: str) -> list[str]:
    """Toutes les étapes dont une étape dépend, directement ou non, dans l'ordre du workflow."""
    found, todo = set(), requires(state, name)
    while todo:
        current = todo.pop()
        if current not in found:
            found.add(current)
            todo += requires(state, current)
    return [s["id"] for s in state["stages"] if s["id"] in found]


def dependents(state: dict, name: str) -> list[str]:
    """Étapes qui dépendent, directement ou non, d'une étape."""
    return [s["id"] for s in state["stages"] if name in ancestors(state, s["id"])]


def consumed(state: dict, name: str) -> dict[str, str]:
    """Entrées d'une étape : fichiers des étapes amont qu'elle lit, avec leur empreinte enregistrée. Avec un champ
    `inputs` dans la définition, ceux des étapes amont qui y correspondent (une étape de `after` dont aucun
    fichier n'y correspond compte en entier) ; sans, tous ceux des étapes dont elle dépend directement."""
    records = {s["id"]: s for s in state["stages"]}
    patterns = (stage_definition(state, name) or {}).get("inputs")
    direct, own = requires(state, name), records[name].get("files", {})
    found = {}
    for up in (ancestors(state, name) if patterns else direct):
        files = records[up].get("files", {})
        hit = {f: h for f, h in files.items() if any(fnmatch.fnmatch(f, p) for p in patterns)} if patterns else {}
        found.update(hit or (files if up in direct else {}))
    return {f: found[f] for f in sorted(found) if f not in own}


def external(folder: Path, state: dict, name: str) -> dict[str, str]:
    """Entrées d'une étape prises hors du dossier du workflow (motifs `../` du champ `inputs` : livrables d'un
    workflow parent, d'un autre workflow de la mission) -> empreinte, lues au démarrage. Le suivi des `inputs` ne
    les voit pas : aucune étape du workflow ne les produit."""
    found = {}
    for pattern in (stage_definition(state, name) or {}).get("inputs") or []:
        if pattern.startswith("../"):
            for match in sorted(glob.glob(str(folder / pattern))):
                if Path(match).is_file():
                    found[Path(os.path.relpath(match, folder)).as_posix()] = digest(Path(match))
    return found


def received(folder: Path, state: dict, name: str) -> dict[str, str] | None:
    """Documents reçus (motifs `documents/` du champ `inputs`) d'une étape -> empreinte ; None si elle n'en lit pas."""
    patterns = [p for p in (stage_definition(state, name) or {}).get("inputs") or [] if p.startswith("documents/")]
    if not patterns:
        return None
    return {path.relative_to(folder).as_posix(): digest(path)
            for path in sorted({m for p in patterns for m in folder.glob(p)}) if path.is_file()}


def received_changes(folder: Path, state: dict, stage: dict) -> list[str]:
    """Documents ajoutés, modifiés ou retirés depuis le démarrage d'une étape qui les lit : rectificatif, réponses
    de l'acheteur... Rien pour une étape commencée avant ce suivi (upgrade --apply en prend le point de départ)."""
    before = stage.get("received")
    if before is None:
        return []
    found = received(folder, state, stage["id"]) or {}
    return ([f"{f} (ajouté)" for f in found if f not in before]
            + [f"{f} (modifié)" for f in found if f in before and found[f] != before[f]]
            + [f"{f} (retiré)" for f in before if f not in found])


def external_changes(folder: Path, stage: dict) -> list[str]:
    """Entrées extérieures d'une étape modifiées ou disparues depuis son démarrage."""
    return [f for f, sha in stage.get("external", {}).items()
            if not (folder / f).is_file() or digest(folder / f) != sha]


def impacts(state: dict, stage: dict, entry: str) -> dict:
    """À la validation d'une étape reprise : remet à reprendre les étapes commencées qui en dépendent et dont une
    entrée a changé depuis leur démarrage ; les autres restent telles quelles."""
    result = {"redo": [], "kept": []}
    for later in (s for s in state["stages"] if s["id"] in dependents(state, stage["id"])):
        if later["status"] not in ("en-cours", "en-revue", "validee"):
            continue
        now, before = consumed(state, later["id"]), later.get("inputs")
        moved = sorted(f for f in now.keys() | (before or {}).keys() if now.get(f) != (before or {}).get(f))
        if before is not None and not moved:
            result["kept"].append(later["id"])
            continue
        later["status"] = "a-reprendre"
        result["redo"].append(later["id"])
        add_entry(state, later["id"], "invalidation", "agent",
                  f"à reprendre après la validation {entry} de {stage['id']} : entrées modifiées : "
                  + (", ".join(moved) or "inconnues (étape commencée avant le suivi des entrées)"),
                  refs=[entry], files=moved or None)
    return result


def ready(state: dict) -> list[str]:
    """Étapes qui peuvent démarrer maintenant : toutes celles dont elles dépendent sont franchies, et une étape
    facultative n'attend plus le choix groupé (held). Aucune étape nouvelle tant qu'un arrêt du mode hypothèses attend
    l'utilisateur, ni après une décision qui arrête le workflow."""
    if halted(state):
        return []
    waiting, stops = held(state), stopped_at(state)
    status = {s["id"]: s["status"] for s in state["stages"]}
    return [s["id"] for s in state["stages"] if s["status"] in ("a-faire", "a-reprendre")
            and s["id"] not in waiting and not (stops and s["status"] == "a-faire")
            and all(status[a] in DONE for a in ancestors(state, s["id"]))]


def deliverables(folder: Path, definition: dict, errors: list[str]) -> list[str]:
    """Fichiers qui correspondent aux livrables de l'étape ; une erreur par livrable attendu absent."""
    files = []
    for pattern in definition["deliverables"] + definition.get("optional", []):
        found = sorted(p.relative_to(folder).as_posix() for p in folder.glob(pattern) if p.is_file())
        if not found and pattern in definition["deliverables"]:
            errors.append(f"livrable attendu introuvable : {pattern} (étape {definition['id']})")
        files += [f for f in found if f not in files]
    return files


def uncovered(files: list[str], definition: dict) -> list[str]:
    """Livrables attendus qu'aucun fichier soumis ne couvre."""
    return [p for p in definition["deliverables"] if not any(fnmatch.fnmatch(f, p) for f in files)]


def changed_files(folder: Path, stage: dict) -> list[str]:
    """Fichiers soumis ou validés qui ont changé ou disparu depuis."""
    changed = []
    for rel, sha in stage.get("files", {}).items():
        path = folder / rel
        if not path.exists() or digest(path) != sha:
            changed.append(rel)
    return changed


def run_checks(folder: Path, state: dict, stage: dict, errors: list[str]) -> list[dict]:
    """Lance les contrôles `run` de l'étape depuis le dossier du workflow ; une ligne par commande lancée
    ou sautée, et une erreur par commande en échec (ses premières erreurs)."""
    definition = stage_definition(state, stage["id"]) or {}
    if not definition.get("run"):
        errors.append(f"{stage['id']} : pas de champ run dans la définition ; lancez les checks un par un")
        return []
    if stage["status"] not in ("en-cours", "en-revue"):
        errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]} : check se lance sur une étape "
                      "démarrée (start d'abord)")
        return []
    memory = state.get("memory")
    runner = ["uv", "run", "--quiet"] if shutil.which("uv") else [sys.executable]
    results = []
    for entry in definition["run"]:
        script = find_script(entry["skill"], entry["script"])
        label = f"{entry['script']} {' '.join(entry.get('args', []))}".strip()
        if entry.get("if") and not any(folder.glob(entry["if"])):
            results.append({"command": label, "status": "saute", "why": f"aucun fichier {entry['if']}"})
            continue
        files = sorted(p.relative_to(folder).as_posix() for p in folder.glob(entry["foreach"])) \
            if entry.get("foreach") else [None]
        if not files:
            results.append({"command": label, "status": "saute", "why": f"aucun fichier {entry['foreach']}"})
            continue
        for rel in files:
            name = Path(rel).name.split(".")[0] if rel else ""
            args = [a.replace("{file}", rel or "").replace("{name}", name) for a in entry.get("args", [])]
            # Un argument à motif (pages/*.json) devient la liste triée de ses fichiers.
            args = [x for a in args for x in (sorted(q.relative_to(folder).as_posix() for q in folder.glob(a))
                                              or [a] if any(c in a for c in "*?[") else [a])]
            if entry.get("vault") and memory:
                args += ["--vault", memory["vault"], "--folder", memory["folder"]]
            command = f"{entry['script']} {' '.join(args)}".strip()
            if script is None:
                errors.append(f"{command} : {absent(entry['skill'], entry['script'])}")
                results.append({"command": command, "status": "echec", "errors": 1, "warnings": 0})
                continue
            before = {s["id"]: set(changed_files(folder, s)) for s in state["stages"]
                      if s["status"] == "validee" and s is not stage}
            done = subprocess.run(runner + [str(script)] + args, cwd=folder, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
            # Un contrôle ne réécrit jamais le livrable d'une étape validée : il bloquerait les suivantes.
            for other in state["stages"]:
                if other["id"] in before:
                    for rel in sorted(set(changed_files(folder, other)) - before[other["id"]]):
                        errors.append(f"{command} : a modifié {rel}, livrable validé de l'étape {other['id']} ; "
                                      "écrire dans un autre fichier (--out), ou revenir sur l'étape (review --decision retour)")
            try:
                report = json.loads(done.stdout)
                found, warned = list(report.get("errors", [])), len(report.get("warnings", []))
            except ValueError:
                tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["sans sortie"]
                found, warned = [f"rapport illisible ({tail[0][:200]})"], 0
            if done.returncode and not found:
                found = [f"code de sortie {done.returncode}"]
            errors += [f"{command} : {e}" for e in found[:MAX_CHECK_ERRORS]]
            if len(found) > MAX_CHECK_ERRORS:
                errors.append(f"{command} : et {len(found) - MAX_CHECK_ERRORS} autre(s) erreur(s)")
            results.append({"command": command, "status": "echec" if found else "ok",
                            "errors": len(found), "warnings": warned})
    return results


def elsewhere(folder: Path) -> list[dict]:
    """Étapes en cours ou en revue des autres workflows de la mission : « je valide » peut les viser."""
    root = workspace.find(folder)
    mission = workspace.load(root)[0] if root else None
    found = []
    for flow in workspace.workflows(mission) if mission else []:
        other = root / flow["folder"]
        if other.resolve() == folder.resolve() or not (other / STATE).is_file():
            continue
        try:
            stages = json.loads((other / STATE).read_text(encoding="utf-8"))["stages"]
        except (ValueError, KeyError, TypeError):
            continue  # signalé par journal.py status sur ce dossier
        found += [{"folder": other.as_posix(), "definition": flow["definition"], "stage": s["id"], "status": s["status"]}
                  for s in stages if s.get("status") in ("en-cours", "en-revue")]
    return found


def next_action(state: dict) -> tuple[str | None, str]:
    """Étape courante et prochaine action attendue, déduites de l'état seul."""
    auto = in_hypotheses(state)
    if stop := halted(state):
        return None, (f"workflow arrêté par la décision de l'utilisateur à l'étape {stop} : ne rien démarrer, rendre le "
                      f"rapport final ; pour reprendre, review {stop} --decision retour avec ses mots")
    waiting, stops = held(state), stopped_at(state)
    if plan_due(state) and not any(s["status"] in ("en-cours", "en-revue") for s in state["stages"]):
        return waiting[0], ("proposer en une seule question toutes les étapes facultatives, avec votre avis sur chacune "
                            "(plan DOSSIER les liste avec leur règle), puis noter ses choix : plan DOSSIER --start a,b "
                            "--skip c,d --text \"<ses mots>\"")
    for stage in state["stages"]:
        status, name = stage["status"], stage["id"]
        if status in DONE:
            continue
        if name in waiting or name in stops or (stops and status == "a-faire"):
            continue
        if status == "a-faire" and wanted(state, name):
            return name, f"démarrer l'étape {name} (start), retenue par l'utilisateur au choix groupé"
        if status in ("a-faire", "a-reprendre"):
            definition = stage_definition(state, name) or {}
            if definition.get("facultative") and auto and status == "a-faire":
                rule = definition.get("auto") or {"choice": "agent"}
                how = {"start": f"la démarrer (start {name})", "skip": f"la sauter (skip {name} --text <raison>)",
                       "agent": f"la démarrer (start {name}) ou la sauter (skip {name} --text <raison>)"}[rule["choice"]]
                return name, (f"mode hypothèses : décider seul de l'étape facultative {name}, {how}"
                              + (f" ; règle : {rule['why']}" if rule.get("why") else "")
                              + " ; ce choix devient une hypothèse à valider")
            if definition.get("on_request") and not auto:
                return name, (f"étape sur demande {name} : la démarrer (start) seulement si l'utilisateur l'a demandée ; "
                              f"sinon la sauter sans poser la question (skip {name} --text \"non demandée\")")
            if definition.get("facultative") and not auto:
                return name, (f"demander à l'utilisateur s'il veut l'étape facultative {name} : la démarrer (start) "
                              "ou la sauter (skip, avec ses mots)")
            return name, f"démarrer l'étape {name} (start)"
        if status == "en-cours":
            return name, (f"produire les livrables de {name}, puis les soumettre (submit)"
                          + (" ; mode hypothèses : aucune question à l'utilisateur, chaque réponse manquante devient "
                             "une hypothèse (log --kind hypothese)" if auto else ""))
        if auto:
            return name, f"mode hypothèses : valider provisoirement {name} (review --decision hypothese)"
        return name, f"présenter {name} à l'utilisateur et attendre sa revue (review)"
    if stops:
        why = ("la décision proposée arrête le workflow, elle revient à l'utilisateur"
               if any(s.get("halt") for s in state["stages"] if s["id"] in stops) else "arrêt choisi par l'utilisateur")
        return stops[0], (f"mode hypothèses, arrêt à {', '.join(stops)} ({why}) : ne rien démarrer d'autre, présenter ses "
                          "livrables et les hypothèses à valider (champ hypotheses, les plus lourdes d'abord), attendre "
                          "sa réponse, puis review --decision valide|retour --text \"<ses mots>\" ; s'il valide aussi les "
                          "hypothèses des étapes précédentes : confirm --text \"<ses mots>\"")
    if pending(state):
        found, choices = assumptions(open_hypotheses(state))
        return None, (f"revue des hypothèses : présenter à l'utilisateur {assumptions_text(len(found), len(choices)) or 'les validations provisoires'} "
                      "(champ hypotheses, les plus lourdes d'abord ; champ choices, en une ligne) ; une confirmation ou correction ponctuelle se note "
                      "log --kind reponse --refs D-xxx --by utilisateur, une correction qui change un livrable par "
                      "review --decision retour sur son étape ; puis confirm --text \"<ses mots>\" ; aucun export "
                      "avant")
    return None, "workflow terminé : toutes les étapes sont validées"


def fresh_session(state: dict, reviewed: str, decision: str, redo: list[str]) -> dict | None:
    """Indice éphémère, jamais écrit : après une revue, une session neuve peut reprendre par status sans rien
    perdre (état, retours et invalidations sur disque), sauf si une étape est en cours. Conseillée après un retour
    ou des invalidations, dont la reprise relit l'ancienne version, quand la zone de l'étape validée est terminée,
    ou après une étape complexe."""
    if any(s["status"] == "en-cours" for s in state["stages"]) or next_action(state)[0] is None:
        return None
    label = label_of(state, reviewed)
    if decision == "retour":
        return {"advice": "conseillee", "why": f"retour noté sur {label}"}
    if redo:
        return {"advice": "conseillee", "why": f"{len(redo)} étape(s) à reprendre après {label}"}
    definition = stage_definition(state, reviewed) or {}
    phase = definition.get("phase")
    if phase and all(s["status"] in DONE for s in state["stages"]
                     if (stage_definition(state, s["id"]) or {}).get("phase") == phase):
        return {"advice": "conseillee", "why": f"zone {phase} terminée"}
    if definition.get("level") == "complexe":
        return {"advice": "conseillee", "why": f"étape complexe {label} validée"}
    return {"advice": "possible", "why": f"étape {label} validée"}


def rework(state: dict, stage_id: str) -> dict | None:
    """Ce qui a remis l'étape à reprendre (dernier retour ou invalidation), pour qu'une session neuve le sache
    sans relire le journal."""
    for entry in reversed(state["entries"]):
        if entry["stage"] == stage_id and entry["kind"] in CLOSING:
            return ({"entry": entry["id"], "kind": entry["kind"], "text": entry["text"]}
                    if entry["kind"] in ("retour", "invalidation") else None)
    return None


def pending(state: dict | None) -> bool:
    """Reste-t-il à faire la revue des hypothèses : étape validée provisoirement ou hypothèse à valider ?"""
    return bool(state) and (any(s.get("provisional") for s in state["stages"]) or bool(open_hypotheses(state)))


def hypotheses_by_impact(state: dict) -> list[dict]:
    """Hypothèses à valider, les plus lourdes d'abord : effet sur l'offre (EFFECTS), puis impact = nombre d'étapes qui dépendent, même de loin, de
    l'étape qui l'a posée (une correction les remettrait à reprendre)."""
    reach: dict[str, int] = {}

    def downstream(name: str) -> set[str]:
        found: set[str] = set()
        todo = [name]
        while todo:
            for later in dependents(state, todo.pop()):
                if later not in found:
                    found.add(later)
                    todo.append(later)
        return found
    rows = []
    for entry in assumptions(open_hypotheses(state))[0]:
        if entry["stage"] not in reach:
            reach[entry["stage"]] = len(downstream(entry["stage"]))
        effect = effect_of(state, entry)
        rows.append({"id": entry["id"], "stage": entry["stage"], "text": entry["text"], "impact": reach[entry["stage"]],
                     **({"effect": effect} if effect else {})})
    return sorted(rows, key=lambda r: (effect_rank(r.get("effect")), -r["impact"], int(r["id"][2:])))


def open_choices(state: dict) -> dict | None:
    """Étapes facultatives décidées sans l'utilisateur et pas encore confirmées : faites et sautées."""
    found = assumptions(open_hypotheses(state))[1]
    return {"done": [e["stage"] for e in found if e["kind"] != "saut"],
            "skipped": [e["stage"] for e in found if e["kind"] == "saut"]} if found else None


def chosen_stops(args, state: dict, errors: list[str]) -> list[str]:
    """Arrêts du mode hypothèses : --stops (étapes, ou « aucun »), sinon ceux que propose la définition (`stops`)."""
    ids = [s["id"] for s in state["stages"]]
    if args.stops is None:
        return [s for s in (state.get("definition") or {}).get("stops", []) if s in ids]
    if args.stops.strip().lower() == "aucun":
        return []
    asked = split(args.stops)
    for name in (n for n in asked if n not in ids):
        close = difflib.get_close_matches(name, ids, n=1)
        errors.append(f"mode --stops : étape inconnue « {name} » ({', '.join(ids)}, ou aucun)"
                      + (f" ; vouliez-vous « {close[0]} » ?" if close else ""))
    if not asked:
        errors.append("mode --stops : étapes séparées par des virgules, ou aucun")
    if errors:
        raise Refused
    return [i for i in ids if i in asked]


def set_mode(args, state: dict, errors: list[str]) -> str | None:
    """Mode choisi par l'utilisateur, avec ses mots : hypotheses (avancer seul) ou revue (une porte par étape)."""
    if not args.text:
        errors.append("mode : --text (les mots de l'utilisateur qui choisit le mode)")
        raise Refused
    current = (state.get("mode") or {}).get("name", "revue")
    if args.stops is not None and args.mode != HYPOTHESES:
        errors.append("mode revue : pas de --stops, chaque étape attend déjà la revue de l'utilisateur")
        raise Refused
    if args.mode == current and args.stops is None:
        errors.append(f"le workflow est déjà en mode {args.mode}")
        raise Refused
    stage = next((s["id"] for s in state["stages"] if s["status"] not in DONE), state["stages"][-1]["id"])
    stops = chosen_stops(args, state, errors) if args.mode == HYPOTHESES else []
    detail = "" if args.mode != HYPOTHESES else (
        f" (arrêts : {', '.join(label_of(state, s) for s in stops)})" if stops else " (sans arrêt avant la revue finale)")
    entry = add_entry(state, stage, "choix", "utilisateur", f"mode {args.mode}{detail} : {args.text}")
    if args.mode == HYPOTHESES:
        state["mode"] = {"name": HYPOTHESES, "text": args.text, "date": now(), "entry": entry,
                         **({"stops": stops} if stops else {})}
    else:
        state.pop("mode", None)
    return entry


def confirm(args, folder: Path, state: dict, errors: list[str]) -> str | None:
    """Revue des hypothèses par l'utilisateur, à la fin ou en cours de route : ses mots confirment les hypothèses
    encore ouvertes (celles qu'il a corrigées ont déjà leur réponse ou leur retour ; celles d'une étape en cours, pas
    encore présentée, attendent) et rendent définitives les validations provisoires. Le mode hypothèses s'arrête quand
    tout le workflow est mené, il continue sinon."""
    if not args.text:
        errors.append("confirm : --text (les mots de l'utilisateur qui valide les hypothèses)")
        raise Refused
    if not pending(state):
        errors.append("rien à confirmer : aucune étape validée provisoirement ni hypothèse à valider")
        raise Refused
    stale = [f"{s['id']} ({', '.join(changed_files(folder, s))})" for s in state["stages"]
             if s.get("provisional") and changed_files(folder, s)]
    if stale:
        errors.append(f"livrable(s) modifié(s) depuis leur validation provisoire : {'; '.join(stale)} ; "
                      "faites-les revoir (review --decision retour)")
        raise Refused
    running = {s["id"] for s in state["stages"] if s["status"] in ("en-cours", "a-reprendre")}
    opened = [e["id"] for e in open_hypotheses(state) if e["stage"] not in running]
    if not opened and not any(s.get("provisional") for s in state["stages"]):
        errors.append(f"rien à confirmer pour l'instant : les hypothèses ouvertes sont celles d'étapes en cours "
                      f"({', '.join(sorted(running))}), à présenter une fois soumises")
        raise Refused
    entry = add_entry(state, (next((s["id"] for s in reversed(state["stages"]) if s.get("provisional")), None)
                              or state["stages"][-1]["id"]), "reponse", "utilisateur", args.text, refs=opened)
    args.confirmed = {"hypotheses": len(opened), "stages": [s["id"] for s in state["stages"] if s.pop("provisional", None)]}
    if all(s["status"] in DONE for s in state["stages"]):
        state.pop("mode", None)
    return entry


def chart(state: dict) -> list[str]:
    """Schéma Mermaid des étapes : obligatoire ou facultative, statut, dépendances."""
    stages = [stage_definition(state, s["id"]) or {"id": s["id"]} for s in state["stages"]]
    return progress_chart(stages, {s["id"]: s["status"] for s in state["stages"]}, state["title"], causes(state))


def md_link(text: str, target: Path, folder: Path) -> str:
    """Lien Markdown standard vers un fichier, relatif au dossier du journal (lisible dans Obsidian ouvert à la
    racine du projet comme à l'export) ; le texte seul si le fichier n'est pas joignable par un chemin relatif."""
    try:
        # Chemins résolus tous les deux : sous macOS, /var mène à /private/var et fausserait le chemin relatif.
        relative = Path(os.path.relpath(Path(target).resolve(), Path(folder).resolve())).as_posix()
    except ValueError:  # autre lecteur sous Windows
        return text
    return f"[{text}]({urllib.parse.quote(relative)})"


def linker(folder: Path, state: dict):
    """Fonction qui lie une référence du journal : un fichier du dossier vers lui-même, une entrée, une exigence
    ou une option vers sa note du vault quand le workflow en a un."""
    memory = state.get("memory") or {}
    base = Path(memory["vault"]) / safe_folder(memory["folder"]) if memory.get("vault") else None
    entries = {e["id"]: e["stage"] for e in decisions_of(state)}  # décisions : dans la note de leur étape
    labels = {s["id"]: label_of(state, s["id"]) for s in state["stages"]}

    def link(ref: str, code: bool = False) -> str:
        shown = f"`{ref}`" if code else ref.replace("|", "\\|")
        if (folder / ref).is_file():
            return md_link(shown, folder / ref, folder)
        if not base or ref != safe_name(ref):
            return shown
        if ref in entries:  # section « D-001 » de la note de son étape, écrite par la synchronisation qui suit
            note = Path(memory["vault"]) / (stage_note(safe_folder(memory["folder"]), labels, entries[ref]) + ".md")
            linked = md_link(shown, note, folder)
            return linked[:-1] + f"#{ref})" if linked.endswith(")") else linked
        notes = [n for n in (base / "Exigences" / f"{ref}.md", base / "Options" / f"Option {ref}.md") if n.is_file()]
        return md_link(shown, notes[0], folder) if notes else shown
    return link


def decision_tables(state: dict, link) -> list[str]:
    """Décisions groupées par étape, dans l'ordre du workflow : un tableau par étape, sans les colonnes vides
    (justification, éléments concernés) ; « Par » seulement quand l'utilisateur y a écrit."""
    found = decisions_of(state)
    if not found:
        return ["Aucune décision pour l'instant."]
    numbers = {s["id"]: i for i, s in enumerate(state["stages"], 1)}
    lines: list[str] = []
    for stage in sorted({e["stage"] for e in found}, key=lambda s: numbers.get(s, 10 ** 6)):
        rows = [e for e in found if e["stage"] == stage]
        columns = [("ID", lambda e: link(e["id"])), ("Date", lambda e: e["date"][:10]),
                   ("Type", lambda e: KIND_LABELS[e["kind"]]), ("Texte", lambda e: e["text"])]
        if any(e["by"] != "agent" for e in rows):
            columns.insert(3, ("Par", lambda e: e["by"]))
        if any(e.get("why") for e in rows):
            columns.append(("Justification", lambda e: e.get("why", "")))
        if any(e.get("refs") for e in rows):
            columns.append(("Concerne", lambda e: ", ".join(link(ref) for ref in e.get("refs", []))))
        title = f"{numbers[stage]}. {label_of(state, stage)}" if stage in numbers else stage
        lines += [f"### {title}", "", "| " + " | ".join(c for c, _ in columns) + " |",
                  "|" + " --- |" * len(columns)]
        lines += ["| " + " | ".join(" ".join(str(get(e)).split()).replace("|", "\\|") if name != "ID" and name != "Concerne"
                                    else get(e) for name, get in columns) + " |" for e in rows]
        lines.append("")
    return lines[:-1]


def render(state: dict, folder: Path | None = None) -> str:
    link = linker(folder, state) if folder else (lambda ref, code=False: f"`{ref}`" if code else ref)
    lines = [f"# Journal : {state['title']}", "",
             "Fichier généré par `journal.py` depuis `workflow.json`, qui fait foi.", "",
             "## À faire maintenant", ""]
    files_of = {s["id"]: ", ".join(link(f, code=True) for f in s.get("files", {})) for s in state["stages"]}
    lines += steps_lines(next_steps(state), lambda step: f"{step['text']} : {files_of[step['stage']]}"
                         if step["stage"] and files_of[step["stage"]] and step["who"] == "vous" else None)
    assumed = hypotheses_by_impact(state)
    if in_hypotheses(state) or pending(state):
        lines += ["", "## Hypothèses à valider", ""]
        choices = assumptions(open_hypotheses(state))[1]
        if in_hypotheses(state):
            stops = [label_of(state, s) for s in state["mode"].get("stops", [])]
            lines += [f"> [!warning] Mode hypothèses, choisi par l'utilisateur ({link(state['mode']['entry'])}) : "
                      "l'agent avance sans poser de question. Les livrables sont des brouillons jusqu'à la revue des "
                      "hypothèses : rien ne part au client avant."
                      + (f" Elle s'arrête pour votre revue à : {', '.join(stops)}." if stops else ""), ""]
        lines += [f"- **{link(h['id'])}** ({label_of(state, h['stage'])}, "
                  + (f"effet : {h['effect']}, " if h.get("effect") else "")
                  + f"{h['impact']} étape{'s' if h['impact'] > 1 else ''} en aval) : {h['text']}" for h in assumed]
        lines += [f"- **{', '.join(link(e['id']) for e in choices)}** : {choices_line(state, choices)}"] if choices else []
        lines += ["- Aucune hypothèse ouverte pour l'instant."] if not assumed and not choices else []
    lines += ["", "## Étapes", "", "| N° | Étape | Statut | Fichiers soumis |", "| --- | --- | --- | --- |"]
    aside = []  # étapes facultatives pas choisies ou sautées : repliées, hors du tableau
    for number, stage in enumerate(state["stages"], 1):
        label, status = label_of(state, stage["id"]).replace("|", "\\|"), shown_status(state, stage)
        if optional(state, stage["id"]) and stage["status"] in ("a-faire", "sautee"):
            aside.append(f"> - {number}. {label} : {status}")
            continue
        lines.append(f"| {number} | {label} | {status} | {files_of[stage['id']] or '-'} |")
    if aside:
        lines += ["", f"> [!note]- {len(aside)} étape{'s' if len(aside) > 1 else ''} facultative"
                  f"{'s' if len(aside) > 1 else ''} à décider ou sautée{'s' if len(aside) > 1 else ''}", ">"] + aside
    lines += ["", "## Avancement", ""] + chart(state)
    lines += ["", "## Décisions", ""] + decision_tables(state, link)
    waiting = open_questions(state)
    if waiting:
        lines += ["", "## Questions ouvertes", ""]
        lines += [f"- **{link(e['id'])}** ({e['stage']}) : {e['text']}" for e in waiting]
    texts = {e["id"]: e for e in state["entries"]}
    answered = {q: r for q, r in answers(state).items() if texts[q]["kind"] == "question"}
    confirmed = {q: r for q, r in answers(state).items() if texts[q]["kind"] != "question"}
    if confirmed:
        lines += ["", "## Hypothèses confirmées ou corrigées", ""]
        lines += [f"- **{link(q)}** ({texts[q]['stage']}) : {texts[q]['text']} ; {link(r)} : {texts[r]['text']}"
                  for q, r in confirmed.items()]
    if answered:
        lines += ["", "## Questions répondues", ""]
        lines += [f"- **{link(q)}** ({texts[q]['stage']}) : {texts[q]['text']} ; réponse {link(r)} : "
                  f"{texts[r]['text']}" for q, r in answered.items()]
    events = [e for e in state["entries"] if e["kind"] in EVENTS]
    if events:
        # Soumissions, validations, passages... : la trace des étapes, repliée, hors des décisions.
        lines += ["", "## Historique des étapes", "",
                  f"> [!note]- {len(events)} événement{'s' if len(events) > 1 else ''} (soumissions, validations, "
                  "passages de main, rapports d'agent)", ">"]
        lines += [f"> - {e['id']} {e['date'][:16].replace('T', ' ')} ({e['stage']}, {KIND_LABELS[e['kind']].lower()}"
                  f", {e['by']}) : {' '.join(e['text'].split())}" for e in events]
    archived = state.get("archive", [])
    if archived:
        # Section repliée dans Obsidian (callout « - ») : traçabilité gardée, journal actif compact.
        lines += ["", "## Archives", "",
                  f"> [!note]- {len(archived)} entrée{'s' if len(archived) > 1 else ''} des versions remplacées des "
                  "étapes", "> Gardées pour la traçabilité, remplacées par la validation citée.", ">"]
        lines += [f"> - {e['id']} ({e['stage']}, {KIND_LABELS[e['kind']].lower()}, {e['by']}) : "
                  f"{' '.join(e['text'].split())} ; remplacée par {link(e['superseded_by'])}" for e in archived]
    return "\n".join(lines) + "\n"


def save(folder: Path, state: dict) -> None:
    with open(folder / STATE, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    with open(folder / JOURNAL, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render(state, folder))


def read_review(note: Path) -> tuple[str | None, str]:
    """Propriété `revue` et texte sous « Votre retour » d'une note de revue du vault."""
    if not note.is_file():
        return None, ""
    text = note.read_text(encoding="utf-8", errors="replace")
    head = text.split("\n---", 1)[0] if text.startswith("---") else ""
    value = next((line.split(":", 1)[1].strip().strip('"').strip("'").lower() for line in head.splitlines()
                  if line.startswith("revue:")), "")
    feedback = text.split("## Votre retour", 1)[1] if "## Votre retour" in text else ""
    feedback = feedback.split(vault_ontology.USER_TITLE, 1)[0].split(vault_ontology.HUB, 1)[0].strip()
    return value or None, " ".join(feedback.split())


def pick_annotations(state: dict) -> list[dict]:
    """Callouts [!question] et [!retour] écrits par l'utilisateur sous « Mes notes » dans les notes du
    workflow : chacun, pas encore tracé, devient une entrée du journal (question ou annotation, via obsidian)
    de l'étape courante. Rend les entrées ajoutées : [{id, kind, note, text}]."""
    memory = state.get("memory")
    if not memory or not Path(memory["vault"]).is_dir():
        return []
    seen = {((e.get("refs") or [""])[0], e["text"]) for e in state["entries"] + state.get("archive", [])
            if e.get("via") == "obsidian"}
    stage = next_action(state)[0] or state["stages"][-1]["id"]
    added = []
    for found in vault_ontology.vault_annotations(Path(memory["vault"]), memory["folder"]):
        if (found["note"], found["text"]) in seen:
            continue
        seen.add((found["note"], found["text"]))
        kind = "question" if found["kind"] == "question" else "annotation"
        entry = add_entry(state, stage, kind, "utilisateur", found["text"], refs=[found["note"]], via="obsidian")
        added.append({"id": entry, "kind": kind, "note": found["note"], "text": found["text"]})
    return added


def load_state(folder: Path, errors: list[str]) -> dict | None:
    """workflow.json du dossier, validé contre son schéma ; None et les erreurs sinon."""
    try:
        state = json.loads((folder / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{folder / STATE} illisible ({error}) : lancez init d'abord")
        return None
    invalid = validate(state, __file__)
    if invalid:
        errors += [e.replace("description :", f"{STATE} :", 1) for e in invalid]
        return None
    relocate_vault(folder, state)
    return state


def relocate_vault(folder: Path, state: dict) -> None:
    """Mission copiée ailleurs (clone d'une session distante, autre poste, création dans un dossier temporaire) :
    le chemin absolu du vault noté à l'init ne vaut plus ; dans une mission, c'est son vault qui compte."""
    memory = state.get("memory")
    root = workspace.find(folder) if memory and memory.get("vault") else None
    if root is None:
        return
    mission, problems = workspace.load(root)
    own = workspace.path_of(root, mission, "vault") if not problems else None
    if own is not None and own.is_dir() and Path(memory["vault"]).resolve() != own.resolve():
        memory["vault"] = str(own.resolve())


def link_deliverables(folder: Path, state: dict, write: bool = True) -> int:
    """Pose, dans les livrables Markdown soumis, un lien Markdown standard de chaque identifiant d'exigence vers
    sa note du vault (`write` faux : compte seulement) : les fichiers du dossier du workflow se lisent liés dans Obsidian ouvert à la racine du
    projet. Les documents sources et le texte ne changent pas ; l'empreinte des fichiers non plus (digest) et
    l'export les retire (markdown-publish). Rend le nombre de fichiers réécrits."""
    memory = state.get("memory")
    if not memory:
        return 0  # sans vault, pas de note à lier
    definition = state.get("definition")
    names = (definition.get("memory", {}) if definition else DEFAULT_MEMORY).get("requirements")
    try:
        catalog = json.loads(data_file(folder, names).read_text(encoding="utf-8")) if names else {}
        notes = Path(memory["vault"]) / safe_folder(memory["folder"]) / "Exigences"
        ids = {r["id"]: notes / f"{r['id']}.md" for r in catalog.get("requirements", [])}
        sources = (folder / catalog.get("sources", "sources")).resolve()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return 0
    written = 0
    for rel in dict.fromkeys(f for stage in state["stages"] for f in stage.get("files", {})) if ids else []:
        path = folder / rel
        if path.suffix.lower() != ".md" or not path.is_file() or sources in path.resolve().parents:
            continue
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            text = handle.read()
        linked = source_docs.linker(ids, {}, "", lambda target, _, shown, bar: md_link(shown, target, path.parent),
                                    relink=False)(text)
        if linked != text:
            if write:
                with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
                    handle.write(linked)
            written += 1
    return written


def synchronize(folder: Path, state: dict, warnings: list[str]) -> dict | None:
    """Mémoire partagée dans le vault, s'il y en a un ; avertissements en cas d'échec."""
    if not state.get("memory"):
        return None
    link_deliverables(folder, state)
    synced = sync(folder, Path(state["memory"]["vault"]), state["memory"]["folder"])
    warnings += [f"vault : {e}" for e in synced["errors"]]
    warnings += [f"vault : {w}" for w in synced["warnings"]]
    return {"folder": synced["folder"], "notes": synced["notes"]}


def trace(folder: Path, kind: str, message: dict) -> dict:
    """Note au journal un message de passage (handoff) ou un rapport final d'agent (report) déjà
    validé par le skill agent-handoff, à l'étape courante. Renvoie l'entrée, les erreurs et
    les avertissements."""
    errors: list[str] = []
    warnings: list[str] = []
    with locked(folder):
        return _trace(folder, kind, message, errors, warnings)


def _trace(folder: Path, kind: str, message: dict, errors: list[str], warnings: list[str]) -> dict:
    state = load_state(folder, errors)
    if state is None:
        return {"entry": None, "errors": errors, "warnings": warnings}
    # Avec des étapes en parallèle, le message va à l'étape en cours dont il cite un livrable, sinon à la
    # première étape en cours ou à l'étape courante.
    running = [s["id"] for s in state["stages"] if s["status"] == "en-cours"]
    named = [s for s in running if any(fnmatch.fnmatch(f, pattern) for f in message.get("files", [])
                                       for pattern in (lambda d: d["deliverables"] + d.get("optional", []))(
                                           stage_definition(state, s) or {"deliverables": []}))]
    current = (named or running or [next_action(state)[0] or state["stages"][-1]["id"]])[0]
    if kind == "handoff":
        text = f"vers {message['agent']} : {message['objective']}"
    else:
        text = f"{message['agent']} : {message['status']}, {len(message['files'])} fichier{'s' if len(message['files']) > 1 else ''}" + (
            f", à faire : {'; '.join(message['todo'])}" if message["todo"] else "")
    entry = add_entry(state, current, "passage" if kind == "handoff" else "rapport", "agent", text,
                      files=message["files"])
    save(folder, state)
    synchronize(folder, state, warnings)
    return {"entry": entry, "errors": errors, "warnings": warnings}


class Refused(Exception):
    """La commande s'arrête là : l'erreur est déjà dans errors, l'état n'est pas enregistré."""


def init_workflow(args, folder: Path, errors: list[str]) -> dict:
    if (folder / STATE).exists():
        errors.append(f"{folder / STATE} existe déjà : utilisez status pour reprendre le workflow")
        raise Refused
    definition = None
    if args.definition:
        definition = load_definition(args.definition, errors)
        if not definition:
            raise Refused
        stages = [s["id"] for s in definition["stages"]]
    else:
        stages = split(args.stages) or STAGES
    if len(set(stages)) != len(stages):
        errors.append("étapes en double dans --stages")
        raise Refused
    source = None
    if args.source:
        if not definition:
            errors.append("init --from : --definition attendu (les étapes reprises sont celles de la définition)")
            raise Refused
        source = load_state(args.source, errors)
        if source is None:
            raise Refused
        if definition.get("parent"):
            source = None  # evolution, restitution : le dossier validé se lit par ../, rien à reprendre
    folder.mkdir(parents=True, exist_ok=True)
    state = {"title": args.title or (definition or {}).get("title") or folder.resolve().name, "created": now(),
             "stages": [{"id": s, "status": "a-faire"} for s in stages], "entries": []}
    if definition:
        state["definition"] = definition
        if DATA_DIR + "/" in json.dumps(definition, ensure_ascii=False):
            (folder / DATA_DIR).mkdir(exist_ok=True)
    # Dans une mission (mission.json au-dessus du dossier), son vault par défaut, et aucun autre.
    args.vault, _, scoped = workspace.vault_target(args.vault, None, [folder], default_folder=None)
    if scoped:
        errors += scoped
        raise Refused
    if args.vault:
        if not args.vault.is_dir():
            errors.append(f"vault introuvable : {args.vault}")
            raise Refused
        state["memory"] = {"vault": str(args.vault.resolve()),
                           "folder": safe_folder(args.folder_in_vault or f"Workflows/{safe_name(state['title'])}")}
    if source:
        args.reused = reuse(folder, state, args.source, source)
    return state


def reuse(folder: Path, state: dict, origin: Path, source: dict) -> list[str]:
    """Étapes déjà validées dans un autre workflow de la mission, reprises dans celui-ci : fichiers copiés, étape
    validée, empreinte des originaux gardée (`external`) pour signaler leur changement."""
    def intact(record: dict) -> bool:  # ni l'original, ni un fichier déjà présent dans le nouveau dossier, ne diffère
        return not changed_files(origin, record) and all(
            digest(folder / f) == h for f, h in record["files"].items() if (folder / f).exists())

    names = reusable(state["definition"], source, intact)
    records = {s["id"]: s for s in source["stages"]}
    taken = {}
    for name, given in names.items():
        wanted = stage_definition(state, name)
        taken[name] = sorted(matching(records[given]["files"], wanted["deliverables"] + wanted.get("optional", [])))
    copy_files([(origin / f, folder / f) for f in sorted({f for files in taken.values() for f in files})
                if not (folder / f).exists()])
    for name, files in taken.items():
        stage = next(s for s in state["stages"] if s["id"] == name)
        stage["status"], stage["files"] = "validee", {f: digest(folder / f) for f in files}
        if items := {f: found for f in files if (found := items_of(folder / f))}:
            stage["items"] = items
        stage["inputs"] = consumed(state, name)
        stage["external"] = {Path(os.path.relpath(origin / f, folder)).as_posix(): digest(origin / f) for f in files}
        if (documents := received(folder, state, name)) is not None:
            stage["received"] = documents
        add_entry(state, name, "validation", "agent", f"reprise de l'étape validée dans « {source['title']} » "
                  f"({Path(os.path.relpath(origin, folder)).as_posix()})", files=files)
    return list(names)


def integrate(args, folder: Path, state: dict, errors: list[str], warnings: list[str]) -> str | None:
    """Report d'une évolution terminée dans le dossier validé dont elle est partie : ses livrables complets
    (`integrates` de ses étapes) remplacent ceux du dossier, qui restent validés ; l'ancienne version est gardée."""
    if not args.text:
        errors.append("integrate : --text (les mots de l'utilisateur qui demande le report)")
        return None
    change = load_state(args.source, errors)
    if change is None:
        return None
    where = Path(os.path.relpath(args.source, folder)).as_posix()
    pending = [s["id"] for s in change["stages"] if s["status"] not in DONE or s.get("provisional")]
    if pending:
        errors.append(f"{where} : étape(s) pas encore validée(s) : {', '.join(pending)}")
    pairs, added, targets = [], [], {}
    for stage in change["stages"]:
        patterns = (stage_definition(change, stage["id"]) or {}).get("integrates") or []
        if not patterns or stage["status"] != "validee":
            continue
        if moved := changed_files(args.source, stage):
            errors.append(f"{where} : livrable(s) validé(s) modifié(s) depuis : {', '.join(moved)}")
        for rel in matching(stage["files"], patterns):
            owner, target = counterpart(state, rel)
            if owner is None:
                if not (folder / rel).exists():
                    pairs.append((args.source / rel, folder / rel))
                    added.append(rel)
                    near = [s["id"] for s in state["stages"] if s["status"] == "validee"
                            and any(Path(f).parent == Path(rel).parent for f in s.get("files", {}))]
                    if len(near) == 1:  # une source de plus appartient à l'étape qui tient les autres
                        targets.setdefault(near[0], []).append(rel)
                elif digest(folder / rel) != stage["files"][rel]:
                    warnings.append(f"{rel} : déjà dans le dossier sans étape qui l'ait validé, laissé tel quel")
                continue
            if digest(folder / target) == stage["files"][rel]:
                continue
            if rel.startswith("sources/"):
                warnings.append(f"{target} : document du même nom déjà dans le dossier, celui de l'évolution reste dans {where}")
                continue
            if owner["status"] != "validee" or changed_files(folder, owner):
                errors.append(f"{owner['id']} : étape {STATUS_LABELS[owner['status']]} ou modifiée depuis sa validation : "
                              "à faire revoir avant le report")
            key = Path(os.path.relpath(folder / target, args.source)).as_posix()
            read = {h for s in change["stages"] for f, h in s.get("external", {}).items() if f == key}
            if read and digest(folder / target) not in read:
                errors.append(f"{target} a changé depuis le début de l'évolution : refaites l'écart dans {where} "
                              "(review --decision retour) avant le report")
            pairs.append((args.source / rel, folder / target))
            targets.setdefault(owner["id"], []).append(target)
    if not errors and not targets and not added:
        errors.append(f"{where} : rien à reporter (déjà fait, ou aucun livrable complet changé)")
    if errors:
        return None
    owners = [s for s in state["stages"] if s["id"] in targets]
    if not mission_git(folder):
        for owner in owners:
            archive(folder, owner)
    copy_files(pairs)
    fresh = {f: digest(folder / f) for files in targets.values() for f in files}
    entry = None
    for owner in owners:
        owner["files"].update({f: fresh[f] for f in targets[owner["id"]]})
        owner["items"] = {f: found for f in owner["files"] if (found := items_of(folder / f))}
        if not owner["items"]:
            del owner["items"]
        entry = add_entry(state, owner["id"], "validation", "utilisateur",
                          f"évolution « {change['title']} » ({where}) reportée : {args.text}", files=targets[owner["id"]])
    # L'évolution a déjà traité l'effet du changement en aval : les étapes suivantes restent validées.
    for later in state["stages"]:
        if later.get("inputs"):
            later["inputs"] = {f: fresh.get(f, h) for f, h in later["inputs"].items()}
    for stage in change["stages"]:
        if stage.get("external"):
            stage["external"] = {f: digest(args.source / f) if (args.source / f).is_file() else h
                                 for f, h in stage["external"].items()}
    save(args.source, change)
    args.integrated = {"updated": sorted(set(fresh) - set(added)), "added": sorted(added)}
    return entry


def start_or_skip(args, folder: Path, state: dict, stage: dict, errors: list[str]) -> str | None:
    """Démarre ou saute une étape dont les étapes amont sont validées et inchangées."""
    before = [s for s in state["stages"] if s["id"] in ancestors(state, stage["id"])]
    blocking = [s["id"] for s in before if s["status"] not in DONE]
    stale = [f"{s['id']} ({', '.join(changed_files(folder, s))})" for s in before
             if s["status"] == "validee" and changed_files(folder, s)]
    if stop := halted(state):
        errors.append(f"workflow arrêté par la décision de l'utilisateur à l'étape {stop} ; pour le reprendre : "
                      f"review {stop} --decision retour --text \"<ses mots>\"")
    elif args.command == "start" and stage["status"] == "a-faire" and (stops := stopped_at(state)):
        errors.append(f"arrêt du mode hypothèses à {', '.join(stops)} : {stage['id']} ne démarre pas avant la revue de "
                      "l'utilisateur (review --decision valide|retour)")
    elif blocking:
        errors.append(f"{stage['id']} ne peut pas démarrer : étape(s) dont elle dépend non validée(s) : "
                      f"{', '.join(blocking)}")
    elif stale:
        errors.append(f"{stage['id']} ne peut pas démarrer : livrable(s) validé(s) modifié(s) depuis : "
                      f"{'; '.join(stale)} ; faites-les revoir (review --decision retour)")
    elif args.command == "skip" and not (stage_definition(state, stage["id"]) or {}).get("facultative"):
        errors.append(f"{stage['id']} n'est pas facultative dans la définition du workflow : elle ne se saute pas")
    elif args.command == "skip" and not args.text:
        errors.append("skip : --text (les mots de l'utilisateur qui renonce à l'étape"
                      + (", ou en mode hypothèses la raison du saut)" if in_hypotheses(state) else ")"))
    elif stage["status"] not in ("a-faire", "a-reprendre") + (("sautee",) if args.command == "start" else ("en-cours",)):
        errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]}, pas à "
                      + ("démarrer" if args.command == "start" else "sauter"))
    elif args.command == "skip":
        stage["status"] = "sautee"
        auto = in_hypotheses(state)
        alone = auto or (stage_definition(state, stage["id"]) or {}).get("on_request")
        entry = add_entry(state, stage["id"], "saut", "agent" if alone else "utilisateur", args.text, confirm=auto)
        args.superseded = len(supersede(state, stage["id"], entry)) or None
        return entry
    else:
        definition = stage_definition(state, stage["id"]) or {}
        if in_hypotheses(state) and definition.get("facultative") and stage["status"] in ("a-faire", "sautee") \
                and not wanted(state, stage["id"]):
            # Étape facultative choisie sans l'utilisateur : son choix est une hypothèse à valider.
            add_entry(state, stage["id"], "hypothese", "agent",
                      f"étape facultative {label_of(state, stage['id'])} menée sans demande de l'utilisateur",
                      (definition.get("auto") or {}).get("why", ""), confirm=True)
        stage["status"] = "en-cours"
        stage["inputs"] = consumed(state, stage["id"])
        stage.pop("external", None)
        if found := external(folder, state, stage["id"]):
            stage["external"] = found
        stage.pop("received", None)
        if (documents := received(folder, state, stage["id"])) is not None:
            stage["received"] = documents
    return None


def plan_stages(args, state: dict, errors: list[str]) -> str | None:
    """Choix groupé des étapes facultatives. Sans --start ni --skip : liste celles qui restent à décider, avec leur
    règle, sans rien écrire. Sinon note les choix de l'utilisateur : une étape refusée est sautée tout de suite, une
    étape retenue démarrera sans nouvelle question, une étape non citée se décidera à son tour."""
    left = [s for s in state["stages"] if s["status"] == "a-faire" and optional(state, s["id"])
            and not wanted(state, s["id"])]
    start, skip = split(args.start), split(args.skip)
    if not start and not skip:
        if args.text:
            errors.append("plan : --text accompagne --start ou --skip (étapes facultatives, séparées par des virgules)")
            raise Refused
        args.plan = {"choices": []}
        for stage in left:
            definition = stage_definition(state, stage["id"])
            rule = definition.get("auto") or {}
            args.plan["choices"].append({"id": stage["id"], "label": label_of(state, stage["id"]),
                                         **({"rule": rule["why"]} if rule.get("why") else {}),
                                         **({"on_request": True} if definition.get("on_request") else {})})
        return None
    open_ = {s["id"]: s for s in state["stages"] if s["status"] == "a-faire" and optional(state, s["id"])}
    for option, names in (("--start", start), ("--skip", skip)):
        for name in names:
            if name not in open_:
                close = difflib.get_close_matches(name, open_, n=1)
                errors.append(f"plan {option} : « {name} » n'est pas une étape facultative à décider "
                              f"({', '.join(open_) or 'aucune'})" + (f" ; vouliez-vous « {close[0]} » ?" if close else ""))
    if both := sorted(set(start) & set(skip)):
        errors.append(f"plan : étape(s) à la fois dans --start et --skip : {', '.join(both)}")
    if not args.text:
        errors.append("plan : --text (les mots de l'utilisateur qui choisit)")
    if errors:
        raise Refused
    kept = [s["id"] for s in state["stages"]
            if s["id"] in start or (wanted(state, s["id"]) and s["id"] not in skip)]
    where = ((state.get("definition") or {}).get("plan") or {}).get("after") or [(start + skip)[0]]
    entry = add_entry(state, where[-1], "choix", "utilisateur", "étapes facultatives retenues : "
                      + (", ".join(label_of(state, s) for s in kept) or "aucune") + f" ; {args.text}")
    state["plan"] = {"start": kept, "text": args.text, "date": now(), "entry": entry}
    for name in skip:
        open_[name]["status"] = "sautee"
        # Les mots de l'utilisateur ne sont écrits qu'une fois, dans le choix groupé.
        supersede(state, name, add_entry(state, name, "saut", "utilisateur", f"écartée au choix groupé des étapes facultatives ({entry})"))
    args.plan = {"start": kept, "skip": skip, "later": [
        s["id"] for s in left if s["status"] == "a-faire" and s["id"] not in kept
        and not optional(state, s["id"], "on_request")]}
    return entry


def stops_workflow(folder: Path, definition: dict | None) -> bool:
    """La décision soumise arrête-t-elle le workflow ? Champ `halt` de l'étape : la valeur `equals` au chemin `field`
    d'un livrable JSON (un no-go dans donnees/qualification.json)."""
    rule = (definition or {}).get("halt")
    if not rule:
        return False
    try:
        value = json.loads((folder / rule["file"]).read_text(encoding="utf-8"))
        for key in rule["field"].split("."):
            value = value[key]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return value == rule["equals"]


def submit(args, folder: Path, state: dict, stage: dict, errors: list[str]) -> str | None:
    """Soumet les livrables de l'étape à la revue, avec leurs empreintes et l'écart à la version relue."""
    if stage["status"] not in ("en-cours", "en-revue"):
        errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]} : seule une étape en cours "
                      "ou en revue se soumet")
    expected = stage_definition(state, stage["id"])
    if not args.files and not expected:
        errors.append("submit : --files (pas de définition de workflow qui donne les livrables)")
        raise Refused
    if args.files:
        missing = [f for f in args.files if not (folder / f).is_file()]
        errors += [f"fichier introuvable : {f} (chemin relatif au dossier du workflow)" for f in missing]
        submitted = [Path(f).as_posix() for f in args.files]
        if expected:
            errors += [f"livrable attendu non soumis : {p} (étape {stage['id']})"
                       for p in uncovered(submitted, expected)]
    else:
        submitted = deliverables(folder, expected, errors)
    if errors:
        return None
    files = sorted(dict.fromkeys(submitted))
    hashes = {f: digest(folder / f) for f in files}
    items = {f: found for f in files if (found := items_of(folder / f))}
    changes = differences(stage, hashes, items)
    stage["files"], stage["status"] = hashes, "en-revue"
    if stops_workflow(folder, expected):
        stage["halt"] = True
    else:
        stage.pop("halt", None)
    if items:
        stage["items"] = items
    else:
        stage.pop("items", None)
    text = f"{len(files)} fichier{'s soumis' if len(files) > 1 else ' soumis'} à la revue"
    if changes is not None:
        text += f" ; depuis la version relue : {describe(changes)}"
        args.changes = changes
    entry = add_entry(state, stage["id"], "soumission", "agent", text, files=files,
                      refs=(changes["added"] + changes["modified"]) if changes else None)
    if changes and any(changes.values()):
        state["entries"][-1]["changes"] = changes  # repris par la note de revue du vault : relire l'écart d'abord
    return entry


def review_from_vault(args, state: dict, stage: dict, errors: list[str]) -> None:
    """Lit la revue écrite dans la note Obsidian de l'étape : décision et texte passent dans args."""
    memory = state.get("memory")
    if not memory:
        errors.append("pas de vault pour ce workflow : review --decision ... --text ...")
        raise Refused
    if stage["status"] != "en-revue":
        errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]} : pas de revue en attente")
        raise Refused
    note = Path(memory["vault"]) / f"{review_note(memory['folder'], stage['id'])}.md"
    value, text = read_review(note)
    if value is None:
        errors.append(f"pas encore de revue dans {note} : propriété revue à « validée » ou « retour »")
        raise Refused
    args.decision = VAULT_DECISIONS.get(value)
    if not args.decision:
        errors.append(f"{note.name} : revue « {value} » non permise (validée, retour)")
        raise Refused
    args.text = text or ("validé dans Obsidian" if args.decision == "valide" else "")
    if not args.text:
        errors.append(f"{note.name} : retour sans texte sous « Votre retour »")
        raise Refused


def review(args, folder: Path, state: dict, stage: dict, errors: list[str]) -> str | None:
    """Validation ou retour de l'utilisateur ; un retour remet à reprendre les étapes qui en dépendent."""
    via = None
    if args.decision == "hypothese":
        if not in_hypotheses(state):
            errors.append("review --decision hypothese : seulement en mode hypothèses, choisi par l'utilisateur "
                          "(mode DOSSIER hypotheses --text \"<ses mots>\") ; sinon, sa réponse : valide ou retour")
            raise Refused
        if is_stop(state, stage):
            errors.append(f"{stage['id']} attend la revue de l'utilisateur : " + (
                "sa décision arrêterait le workflow" if stage.get("halt") else "arrêt choisi (mode --stops)")
                + " ; présentez-la, puis review --decision valide|retour --text \"<ses mots>\"")
            raise Refused
        args.text = args.text or "validée provisoirement (mode hypothèses)"
    if not args.from_vault and not (args.decision and args.text):
        errors.append("review : --decision et --text (les mots de l'utilisateur), ou --from-vault")
        raise Refused
    if args.from_vault:
        review_from_vault(args, state, stage, errors)
        via = "obsidian"
    if args.decision in ("valide", "hypothese"):
        if stage["status"] != "en-revue":
            errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]} : seule une étape en revue "
                          "se valide")
            return None
        changed = changed_files(folder, stage)
        if changed:
            errors.append(f"fichiers modifiés depuis la soumission : {', '.join(changed)} ; "
                          "soumettez-les à nouveau")
            return None
        stage["status"] = "validee"
        provisional = args.decision == "hypothese"
        # L'utilisateur valide l'étape avec ses hypothèses, qui lui ont été présentées : elles ne lui sont plus demandées.
        seen = [] if provisional else [e["id"] for e in open_hypotheses(state) if e["stage"] == stage["id"]]
        if seen:
            add_entry(state, stage["id"], "reponse", "utilisateur", args.text, refs=seen)
            args.confirmed = {"hypotheses": len(seen), "stages": []}
        if provisional:
            stage["provisional"] = True
        else:
            stage.pop("provisional", None)
        args.archived = None if mission_git(folder) else archive(folder, stage)
        entry = add_entry(state, stage["id"], "validation", "agent" if provisional else "utilisateur", args.text,
                          refs=split(args.refs), files=list(stage["files"]), via=via)
        args.superseded = len(supersede(state, stage["id"], entry)) or None
        found = impacts(state, stage, entry)
        args.impacts = found if found["redo"] or found["kept"] else None
        return entry
    if stage["status"] not in ("en-revue", "validee", "en-cours"):
        errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]} : rien à reprendre")
        return None
    stage["status"] = "a-reprendre"
    # Les étapes qui en dépendent ne bougent pas : à la nouvelle validation, seules celles dont une entrée a
    # changé sont remises à reprendre (impacts). Une étape commencée avant le suivi des entrées les reçoit ici,
    # telles qu'elle les a lues (les fichiers de l'étape reprise n'ont pas encore été soumis à nouveau).
    for later in (s for s in state["stages"] if s["id"] in dependents(state, stage["id"])):
        if later["status"] in ("en-cours", "en-revue", "validee") and "inputs" not in later:
            later["inputs"] = consumed(state, later["id"])
    return add_entry(state, stage["id"], "retour", "utilisateur", args.text, refs=split(args.refs), via=via)


def upgrade(args, folder: Path, errors: list[str], warnings: list[str]) -> tuple[dict | None, dict | None]:
    """Remet un workflow ouvert avec une version antérieure au niveau des scripts d'aujourd'hui : définition
    livrée reprise sans perdre l'avancement, vault de la mission retrouvé si le dossier a bougé, puis ce qui
    reste à réécrire (journal.md, liens des livrables). N'écrit rien : main enregistre avec --apply."""
    try:
        state = json.loads((folder / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        errors.append(f"{folder / STATE} illisible ({error}) : lancez init d'abord")
        return None, None
    info = {"applied": False, "definition": None, "vault": None, "journal": False, "links": 0, "superseded": 0,
            "noise": 0, "external": 0, "moved": [], "renamed": {}}
    old = state.get("definition") if isinstance(state, dict) else None
    name = args.definition or (old.get("name") if isinstance(old, dict) else None)
    if name and not args.keep_definition:
        new = load_definition(name, errors)
        if not new:
            errors.append("upgrade : donnez la définition à suivre (--definition NOM|DEF.json) ou gardez celle du "
                          "workflow (--keep-definition)")
            return None, None
        keys = input_schema(__file__)["$defs"]["definition"]["properties"]["stages"]["items"]["properties"]
        try:
            state, info["definition"] = merge_definition(state, new, keys)
        except (KeyError, TypeError, AttributeError):
            pass  # état trop abîmé pour être fusionné : la validation ci-dessous dit où
    invalid = validate(state, __file__)
    if invalid:
        errors += [e.replace("description :", f"{STATE} :", 1) for e in invalid]
        return None, None
    # Workflow rejoué avant l'archivage : chaque étape validée ne garde active que sa dernière version.
    for stage in state["stages"]:
        closing = next((e["id"] for e in reversed(state["entries"]) if e["stage"] == stage["id"]
                        and e["kind"] == ("validation" if stage["status"] == "validee" else "saut")), None)
        if stage["status"] in DONE and closing:
            info["superseded"] += len(supersede(state, stage["id"], closing))
    info["noise"] = denoise(state)
    memory = state.get("memory")
    if memory and not Path(memory["vault"]).is_dir():
        vault = workspace.vault_target(None, None, [folder], default_folder=None)[0]
        if vault and Path(vault).is_dir():
            memory["vault"] = info["vault"] = str(Path(vault).resolve())
        else:
            warnings.append(f"vault introuvable : {memory['vault']} ; mémoire partagée non resynchronisée")
    try:
        written = (folder / JOURNAL).read_text(encoding="utf-8")
    except OSError:
        written = None
    info["moved"] = to_data(folder, state)
    for stage in state["stages"]:  # étapes commencées avant le suivi des entrées extérieures : point de départ
        if stage["status"] in ("en-cours", "en-revue", "validee") and "external" not in stage \
                and (found := external(folder, state, stage["id"])):
            stage["external"] = found
            info["external"] += 1
        if stage["status"] in ("en-cours", "en-revue", "validee") and "received" not in stage \
                and (documents := received(folder, state, stage["id"])) is not None:
            stage["received"] = documents
            info["external"] += 1
    state, info["renamed"] = renumber(folder, state, write=False)
    info["journal"] = render(state, folder) != written
    info["links"] = link_deliverables(folder, state, write=False)
    return state, info


def renumber(folder: Path, state: dict, write: bool) -> tuple[dict, dict[str, str]]:
    """Exigences non fonctionnelles numérotées ENF- avant les préfixes de catégorie : renommées partout (lib/
    id_renames.py) ; write faux : état renommé en mémoire seulement. Rend l'état et la correspondance appliquée."""
    definition = state.get("definition")
    names = (definition.get("memory", {}) if definition else DEFAULT_MEMORY).get("requirements")
    catalog = id_renames.catalog_path(folder, state, names)
    mapping, sources = id_renames.mapping_of(catalog) if catalog else ({}, None)
    if not mapping:
        return state, {}
    memory = state.get("memory") or {}
    vault = Path(memory["vault"]) if memory.get("vault") else None
    base = vault / safe_folder(memory["folder"]) if vault and vault.is_dir() else None
    with (vault_ontology.vault_lock(vault) if base and write else contextlib.nullcontext()):
        state, touched = id_renames.apply(folder, state, mapping, catalog, sources, base, digest, items_of, write)
    return state, mapping if touched else {}


MACHINE = (".json", ".csv", ".mmd", ".sql", ".yaml")
KEEP_AT_ROOT = (STATE, "mission.json")


def to_data(folder: Path, state: dict) -> list[str]:
    """Workflow ouvert avant donnees/ : fichiers machine de la racine (JSON, CSV...) à ranger dans donnees/, avec
    les chemins de workflow.json qui les citent (fichiers des étapes, entrées extérieures ../, entrées du journal).
    Seulement si la définition suivie range ses fichiers dans donnees/. Rend les noms ; main les déplace."""
    if f"{DATA_DIR}/" not in json.dumps(state.get("definition") or {}, ensure_ascii=False):
        return []
    names = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MACHINE
                   and p.name not in KEEP_AT_ROOT and not p.name.startswith("design-system."))

    def moved(path: str) -> str:
        head, _, name = path.rpartition("/")
        if head in ("", "..") and name in names or head == ".." and Path(name).suffix.lower() in MACHINE \
                and name not in KEEP_AT_ROOT and not name.startswith("design-system."):
            return f"{head + '/' if head else ''}{DATA_DIR}/{name}"
        return path
    for stage in state["stages"]:
        for key in ("files", "external", "inputs"):
            if isinstance(stage.get(key), dict):
                stage[key] = {moved(k): v for k, v in stage[key].items()}
    for entry in state.get("entries", []) + state.get("archive", []):
        if entry.get("files"):
            entry["files"] = [moved(f) for f in entry["files"]]
    return names


def run(args, errors: list[str], warnings: list[str]) -> tuple[dict | None, str | None]:
    try:
        return _run(args, errors, warnings)
    except Refused:
        return None, None


def clear_work(folder: Path) -> int:
    """Vide les dossiers de travail des agents (`.myskills-tmp/` du dossier et de ses sous-dossiers directs) une fois
    toutes les étapes en cours soumises : l'agent n'a rien à supprimer lui-même. Rend le nombre de fichiers retirés."""
    count = 0
    for work in [folder / WORK] + [d / WORK for d in folder.iterdir() if d.is_dir() and not d.name.startswith(".")]:
        if work.is_dir():
            count += sum(1 for f in work.rglob("*") if f.is_file())
            shutil.rmtree(work, ignore_errors=True)
    return count


def _run(args, errors: list[str], warnings: list[str]) -> tuple[dict | None, str | None]:
    folder: Path = args.folder
    if args.command == "init":
        return init_workflow(args, folder, errors), None

    state = load_state(folder, errors)
    if state is None:
        return None, None
    # Ce que l'utilisateur a écrit dans Obsidian depuis le dernier passage, tracé avant toute commande.
    args.annotations = (getattr(args, "annotations", None) or []) + pick_annotations(state)
    for stage in state["stages"]:
        if stage["status"] == "validee":
            changed = changed_files(folder, stage)
            if changed:
                warnings.append(f"{stage['id']} : fichiers modifiés après validation : {', '.join(changed)} ; "
                                "faites-les revoir (review --decision retour)")
        moved = external_changes(folder, stage) if stage["status"] in ("en-revue", "validee") else []
        if moved:
            warnings.append(f"{stage['id']} : fichiers extérieurs modifiés après validation : {', '.join(moved)} "
                            "(entrées d'un autre workflow, lues au démarrage) ; faites revoir l'étape "
                            "(review --decision retour)" if stage["status"] == "validee" else
                            f"{stage['id']} : entrées extérieures modifiées depuis le démarrage : {', '.join(moved)} ; "
                            "dites-le à l'utilisateur avant sa revue")
    if args.command == "status":
        # Au seul status : les documents reçus peuvent être lourds (vidéos), inutile d'en refaire l'empreinte à
        # chaque commande.
        for stage in state["stages"]:
            if stage["status"] in ("en-cours", "en-revue", "validee") \
                    and (moved := received_changes(folder, state, stage)):
                warnings.append(f"{stage['id']} : documents reçus changés depuis le démarrage : {', '.join(moved)} ; "
                                "dites-le à l'utilisateur, puis reprenez l'étape s'il le veut "
                                "(review --decision retour)")
        return state, None
    if args.command == "mode":
        return state, set_mode(args, state, errors)
    if args.command == "confirm":
        return state, confirm(args, folder, state, errors)
    if args.command == "integrate":
        return state, integrate(args, folder, state, errors, warnings)
    if args.command == "plan":
        return state, plan_stages(args, state, errors)

    stage = stage_of(state, args.stage, errors)
    if not stage:
        return None, None
    entry = None
    if args.command in ("start", "skip"):
        entry = start_or_skip(args, folder, state, stage, errors)
    elif args.command == "log":
        waiting = {e["id"] for e in open_questions(state) + open_hypotheses(state)}
        if args.kind == "reponse" and not waiting & set(split(args.refs)):
            errors.append("log --kind reponse : --refs doit citer une hypothèse à valider ou une question ouverte"
                          + (f" ({', '.join(sorted(waiting))})" if waiting else " (aucune question ouverte)"))
        elif args.kind == "question" and in_hypotheses(state) and args.by == "agent":
            errors.append("mode hypothèses : pas de question à l'utilisateur ; notez l'hypothèse retenue à la place "
                          "(log --kind hypothese --text <hypothèse> --why <raison>), elle sera à valider à la revue "
                          "des hypothèses")
        elif args.kind not in ("question", "reponse") and stage["status"] != "en-cours":
            errors.append(f"{stage['id']} est {STATUS_LABELS[stage['status']]} : un {args.kind} se note "
                          "pendant l'étape (start d'abord)")
        else:
            entry = add_entry(state, stage["id"], args.kind, args.by, args.text, args.why or "", split(args.refs),
                              confirm=args.kind == "hypothese" and args.by == "agent" and in_hypotheses(state))
            if args.effect:
                state["entries"][-1]["effect"] = args.effect
    elif args.command == "submit":
        entry = submit(args, folder, state, stage, errors)
        if entry and not any(s["status"] == "en-cours" for s in state["stages"]):
            args.cleaned = clear_work(folder)
    elif args.command == "review":
        entry = review(args, folder, state, stage, errors)
        waiting = [e["id"] for e in open_questions(state) if e["stage"] == stage["id"]]
        if entry and args.decision in ("valide", "hypothese") and waiting:
            warnings.append(f"{stage['id']} validée avec {len(waiting)} question(s) ouverte(s) : {', '.join(waiting)} ; "
                            "notez la réponse de l'utilisateur (log --kind reponse --refs)")
    return state, entry


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["--schema"]:
        print_schema(__file__)
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="crée workflow.json")
    init.add_argument("folder", type=Path)
    init.add_argument("--title", help="titre du workflow (défaut : nom du dossier)")
    shape = init.add_mutually_exclusive_group()
    shape.add_argument("--stages", help=f"étapes dans l'ordre (défaut : {','.join(STAGES)})")
    shape.add_argument("--definition", help="workflow livré (" + ", ".join(sorted(p.stem for p in WORKFLOWS.glob("*.json")))
                       + ") ou fichier JSON de définition")
    init.add_argument("--vault", type=Path, help="vault Obsidian où écrire la mémoire partagée")
    init.add_argument("--folder", dest="folder_in_vault", help="dossier des notes dans le vault "
                                                                "(défaut : Workflows/<titre>)")
    init.add_argument("--from", dest="source", type=Path, help="autre workflow de la mission dont les étapes "
                                                               "validées du même nom sont reprises sans être refaites")
    report_back = sub.add_parser("integrate", help="reporte une évolution terminée dans le dossier validé")
    report_back.add_argument("folder", type=Path, help="dossier validé dont l'évolution est partie")
    report_back.add_argument("--from", dest="source", type=Path, required=True, help="dossier de l'évolution")
    report_back.add_argument("--text", help="les mots de l'utilisateur qui demande le report")
    status = sub.add_parser("status", help="état, prochaine action, fichiers validés modifiés")
    status.add_argument("folder", type=Path)
    up = sub.add_parser("upgrade", help="remet un workflow existant au niveau des scripts actuels (à blanc sans --apply)")
    up.add_argument("folder", type=Path)
    up.add_argument("--apply", action="store_true", help="écrire les changements (défaut : à blanc, rien n'est écrit)")
    choice = up.add_mutually_exclusive_group()
    choice.add_argument("--definition", help="définition à suivre désormais (défaut : celle livrée du même nom)")
    choice.add_argument("--keep-definition", action="store_true",
                        help="garder les étapes et consignes d'origine du workflow")
    mode = sub.add_parser("mode", help="mode choisi par l'utilisateur : hypotheses (avancer seul, hypothèses à valider "
                                       "à la fin) ou revue (une porte par étape)")
    mode.add_argument("folder", type=Path)
    mode.add_argument("mode", choices=[HYPOTHESES, "revue"])
    mode.add_argument("--stops", metavar="ETAPES", help="avec hypotheses : étapes dont l'agent attend la revue avant de "
                                                         "continuer, séparées par des virgules, ou aucun (défaut : "
                                                         "champ stops de la définition)")
    mode.add_argument("--text", help="les mots de l'utilisateur qui choisit le mode")
    final = sub.add_parser("confirm", help="revue des hypothèses : l'utilisateur confirme les hypothèses encore "
                                           "ouvertes et rend définitives les validations provisoires")
    final.add_argument("folder", type=Path)
    final.add_argument("--text", help="les mots de l'utilisateur")
    plan = sub.add_parser("plan", help="choix groupé des étapes facultatives : sans option, les liste avec leur règle")
    plan.add_argument("folder", type=Path)
    plan.add_argument("--start", help="étapes retenues, séparées par des virgules")
    plan.add_argument("--skip", help="étapes refusées, sautées tout de suite")
    plan.add_argument("--text", help="les mots de l'utilisateur")
    for name in ("start", "skip", "log", "submit", "review", "check"):
        command = sub.add_parser(name)
        command.add_argument("folder", type=Path)
        command.add_argument("stage")
        if name == "skip":
            command.add_argument("--text", help="les mots de l'utilisateur qui renonce à l'étape")
        if name == "log":
            command.add_argument("--kind", required=True, choices=["choix", "hypothese", "question", "reponse"])
            command.add_argument("--text", required=True)
            command.add_argument("--why", help="justification")
            command.add_argument("--refs", help="exigences, options ou entrées concernées, séparées par des virgules")
            command.add_argument("--by", choices=["agent", "utilisateur"], default="agent")
            command.add_argument("--effect", choices=EFFECTS, help="hypothèse : ce qu'elle change dans l'offre (défaut : "
                                                                   "celui de l'étape), pour l'ordre de la revue")
        if name in ("check", "start"):
            command.add_argument("--submit", action="store_true",
                                 help="soumettre l'étape dans le même appel si tous ses contrôles passent"
                                      + (" (start : démarrer, lancer les contrôles run, puis soumettre ; pour une "
                                         "étape dont le script produit tout)" if name == "start" else ""))
        if name == "submit":
            command.add_argument("--files", nargs="+", help="chemins relatifs au dossier (défaut : livrables de la "
                                                              "définition du workflow)")
        if name == "review":
            command.add_argument("--decision", choices=["valide", "retour", "hypothese"],
                                 help="hypothese : validation provisoire, en mode hypothèses seulement")
            command.add_argument("--text", help="les mots de l'utilisateur")
            command.add_argument("--refs", help="exigences, options ou fichiers concernés")
            command.add_argument("--from-vault", action="store_true",
                                 help="lire la décision dans la note de revue du vault (propriété revue)")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []
    checks, memory, upgraded = None, None, None
    try:
        if args.command == "upgrade":
            with locked(args.folder):
                state, upgraded = upgrade(args, args.folder, errors, warnings)
                entry = None
                if state and args.apply:
                    if upgraded["moved"]:
                        (args.folder / DATA_DIR).mkdir(exist_ok=True)
                        for name in upgraded["moved"]:
                            (args.folder / name).replace(args.folder / DATA_DIR / name)
                    if upgraded["renamed"]:
                        state, _ = renumber(args.folder, state, write=True)
                    save(args.folder, state)
                    upgraded["links"] = link_deliverables(args.folder, state)
                    if state.get("memory") and Path(state["memory"]["vault"]).is_dir():
                        memory = synchronize(args.folder, state, warnings)
                        save(args.folder, state)  # journal.md lié aux notes que la synchronisation vient d'écrire
                    upgraded["applied"] = True
        elif args.command == "check":
            # Hors verrou : les contrôles peuvent durer, et des étapes en parallèle continuent d'écrire le journal.
            state, entry = load_state(args.folder, errors), None
            stage = stage_of(state, args.stage, errors) if state else None
            checks = run_checks(args.folder, state, stage, errors) if stage else []
            if args.submit and checks and not errors:
                args.command, args.files = "submit", None
        if args.command not in ("check", "upgrade"):
            with locked(args.folder):
                state, entry = run(args, errors, warnings)
                listing = args.command == "status" or (args.command == "plan" and entry is None)
                if state and not errors and (not listing or getattr(args, "annotations", None)):
                    save(args.folder, state)
                memory = synchronize(args.folder, state, warnings) if state and not errors else None
                final = args.command in ("confirm", "integrate") or (args.command == "review" and args.decision in ("valide", "hypothese"))
                if final and entry and not errors:
                    # Après journal et vault : le commit prend la version validée et sa trace, jamais poussé. Dans une
                    # session à distance, la porte le fait (photo d'étape de la validation).
                    message = (f"valide(hypotheses): {args.text}" if args.command == "confirm" else
                               f"evolution({args.source.resolve().name}): {args.text}" if args.command == "integrate" else
                               f"{'provisoire' if args.decision == 'hypothese' else 'valide'}({args.stage}): {args.text}")
                    if found := mission_git(args.folder):
                        args.commit = workspace.git_commit(*found, message, "validation")
                    else:
                        workspace.photo_request(message, "validation")
        if args.command == "start" and getattr(args, "submit", False) and state and not errors:
            # Étape produite par ses seuls scripts : démarrage, contrôles et soumission en un appel.
            stage = stage_of(state, args.stage, errors)
            checks = run_checks(args.folder, state, stage, errors) if stage else []
            if checks and not errors:
                args.command, args.files = "submit", None
                with locked(args.folder):
                    state, entry = run(args, errors, warnings)
                    if state and not errors:
                        save(args.folder, state)
                    memory = synchronize(args.folder, state, warnings) if state and not errors else None
    except TimeoutError as error:
        state, entry, memory = None, None, None
        errors.append(str(error))
    current, action = next_action(state) if state else (None, "corriger l'erreur")
    if upgraded and not upgraded["applied"] and (changed(upgraded["definition"]) or upgraded["vault"]
                                                 or upgraded["journal"] or upgraded["links"]
                                                 or upgraded["superseded"] or upgraded["noise"]
                                                 or upgraded["moved"] or upgraded["renamed"]):
        action = f"montrer ces changements à l'utilisateur, puis relancer upgrade {args.folder} --apply"
    if checks and (errors or args.command == "check"):
        action = (f"corriger les descriptions en erreur, puis relancer check {args.stage}" if errors
                  else f"soumettre {args.stage} (submit)")
    startable = ready(state) if state and not errors else []
    others = [s for s in startable if s != current]
    if state and plan_due(state) and current not in held(state):
        action += " ; demander aussi le choix groupé des étapes facultatives (plan DOSSIER)"
    if others:
        action += f" ; en parallèle, étape(s) prête(s) : {', '.join(others)}"
    if state and pending(state) and not in_hypotheses(state) and current:
        action += " ; rappeler à l'utilisateur les hypothèses encore à valider (status, puis confirm)"
    # L'étape à produire, seulement quand l'agent en a besoin : au démarrage (celle démarrée) ou à la reprise.
    if args.command == "start" and not errors:
        current_stage = args.stage
    else:
        current_stage = current if state and current and args.command in ("init", "status") and \
            current not in held(state) and \
            next(s for s in state["stages"] if s["id"] == current)["status"] != "en-revue" else None
    todo = bool(current_stage)
    given = delegate(state, current_stage) if todo else None
    if given and args.command == "start":
        action = (f"confier l'étape {current_stage} entière à l'agent {given['agent']} (delegate ; son fichier fixe son modèle, "
                  "n'en demandez pas d'autre), avec le champ stage, "
                  "le dossier et les chemins des scripts, sauf si vous êtes cet agent ou sans sous-agents ; ensuite : "
                  + action)
    # Rapport court, lu à chaque commande : statut par étape (dans l'ordre), champs vides omis.
    optional = {"entry": entry, "changes": getattr(args, "changes", None),
                "stage": stage_definition(state, current_stage) if todo else None,
                "delegate": given,
                "ask": ((state.get("definition") or {}).get("ask") or None) if state and args.command == "init" else None,
                "plan": getattr(args, "plan", None),
                "reused": getattr(args, "reused", None) or None,
                "integrated": getattr(args, "integrated", None),
                "memory": memory, "checks": checks, "upgrade": upgraded, "archived": getattr(args, "archived", None),
                "commit": getattr(args, "commit", None),
                "session": fresh_session(state, args.stage, args.decision, (getattr(args, "impacts", None) or {})
                                         .get("redo", [])) if state and entry and not errors
                and args.command == "review" else None,
                "rework": rework(state, current_stage) if todo and next(
                    s for s in state["stages"] if s["id"] == current_stage)["status"] in ("a-reprendre", "en-cours")
                else None,
                "cleaned": getattr(args, "cleaned", None) or None,
                "superseded": getattr(args, "superseded", None),
                "impacts": getattr(args, "impacts", None),
                "annotations": getattr(args, "annotations", None) or None,
                "mode": HYPOTHESES if in_hypotheses(state) else None,
                "provisional": [s["id"] for s in state["stages"] if s.get("provisional")] or None if state else None,
                "hypotheses": (hypotheses_by_impact(state) or None) if state and (
                    args.command in ("status", "mode") or next_action(state)[0] is None or stopped_at(state)) else None,
                "choices": open_choices(state) if state and (
                    args.command in ("status", "mode") or next_action(state)[0] is None or stopped_at(state)) else None,
                "stops": [s["id"] for s in state["stages"] if s["id"] in state["mode"].get("stops", [])
                          and s["status"] not in DONE] or None if in_hypotheses(state) else None,
                "confirmed": getattr(args, "confirmed", None),
                # Pour l'utilisateur (Mission.md, réponse de l'agent) : qui fait quoi maintenant, avec les libellés.
                "todo": [line[2:] for line in steps_lines(next_steps(state))]
                if state and args.command == "status" else None}
    others = elsewhere(args.folder) if state and args.command == "status" else []
    if others:
        optional["elsewhere"] = others
        action = ("autre workflow de la mission en attente : "
                  + ", ".join(f"{o['definition']}, étape {o['stage']} {o['status']} (status {o['folder']})" for o in others)
                  + f" ; si la demande ou la validation de l'utilisateur le vise, reprendre là. Sinon, ici : {action}")
    report = {"workflow": str(args.folder / STATE), "command": args.command,
              "stages": {s["id"]: s["status"] for s in state["stages"]} if state else {},
              "current": current, "next": action, "ready": startable,
              "questions": len(open_questions(state)) if state else 0,
              **{key: value for key, value in optional.items() if value is not None},
              "errors": errors, "warnings": warnings}
    print(json.dumps(report, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
