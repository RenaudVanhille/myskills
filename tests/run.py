# /// script
# requires-python = ">=3.10"
# dependencies = ["jsonschema>=4.18,<5"]
# ///
"""Lance les cas de test des scripts (tests/cases.json) et affiche un bilan.

Sans modèle ni service en ligne : chaque cas lance les scripts des skills sur
les documents de tests/fixtures/ et vérifie codes de sortie, rapports JSON,
fichiers produits et, si un résultat attendu existe, sa ressemblance avec
tests/expected/. Chaque rapport JSON est validé contre le JSON Schema déclaré
dans le contract.json du skill, et le cas `contrats` vérifie les contrats
eux-mêmes et les fichiers qui en sont générés ; le cas `regles` vérifie les
règles mécaniques d'AGENTS.md. Les cas marqués `slow` (gros téléchargements au premier
lancement) ne tournent qu'avec --slow. Les cas tournent en parallèle, chacun
dans son dossier temporaire (--jobs, par défaut le nombre de cœurs) ; le
bilan garde l'ordre de cases.json.

Usage :
    uv run tests/run.py [--only ID[,ID]] [--slow] [--keep] [--json] [--jobs N]
"""

import argparse
import concurrent.futures
import difflib
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
# Budget de taille d'un SKILL.md et d'un agent source (environ 4 000 tokens) : le coût suit ce que le modèle relit.
MAX_CHARS = 16000
# Au-delà de cette part du budget, regles avertit sans échouer : la prochaine
# évolution du fichier le ferait dépasser.
NEAR_BUDGET = 0.9
TOKENS = {"{skills}": str(ROOT / "skills"), "{samples}": str(TESTS / "fixtures" / "samples"),
          "{fixtures}": str(TESTS / "fixtures"), "{root}": str(ROOT)}
# Ressemblance minimale (0 à 1) entre un fichier produit et son attendu.
MIN_RATIO = 0.9
# Dépendances et extras interdits dans les scripts des skills (cas regles).
FORBIDDEN_DEPS = ("modelscope", "rapidocr", "rapidocr-onnxruntime", "easyocr", "paddleocr", "funasr")
# Vérifie dans un processus à part que model_store.guard_network() filtre les flux (cas regles) :
# hôte non identifié refusé (nom, adresse, tunnel de proxy) et signalé, hôte autorisé, proxy et boucle
# locale permis.
NETWORK_PROBE = r"""
import http.client, socket, sys
sys.path.insert(0, sys.argv[1])
import model_store
warnings = []
model_store.guard_network(warnings)
problems = []
def refused(action, label):
    try:
        action()
        problems.append(label + " permis")
    except ConnectionRefusedError as error:
        if "myskills" not in str(error):
            problems.append(label + " : refus inattendu " + str(error))
    except OSError:
        problems.append(label + " : pas refusé par myskills")
refused(lambda: socket.getaddrinfo("www.modelscope.cn", 443), "résolution de modelscope.cn")
refused(lambda: socket.create_connection(("modelscope.cn", 443), timeout=2), "connexion à modelscope.cn")
refused(lambda: socket.socket().connect(("192.0.2.1", 443)), "connexion à 192.0.2.1")
refused(lambda: socket.socket().connect_ex(("192.0.2.1", 443)), "connect_ex vers 192.0.2.1")
refused(lambda: http.client.HTTPSConnection("127.0.0.1", 9).set_tunnel("modelscope.cn", 443), "tunnel vers modelscope.cn")
http.client.HTTPSConnection("127.0.0.1", 9).set_tunnel("huggingface.co", 443)
try:
    socket.getaddrinfo("huggingface.co", 443)
except ConnectionRefusedError as error:
    problems.append("huggingface.co refusé : " + str(error))
except OSError:
    pass
if not any("modelscope.cn" in w for w in warnings):
    problems.append("flux refusé absent des avertissements")
server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen(1)
client = socket.socket()
client.connect(server.getsockname())
client.close(); server.close()
print("ok" if not problems else " ; ".join(problems))
"""
FORBIDDEN_EXTRAS = ("all", "audio-transcription", "az-doc-intel", "youtube-transcription")
sys.path.insert(0, str(ROOT / "scripts"))
import contracts_lib  # noqa: E402
import agents_lib  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402
from jsonschema.exceptions import best_match  # noqa: E402
from referencing import Registry, Resource  # noqa: E402

# Schéma du rapport de chaque script, d'après les contract.json (None : pas de JSON).
CONTRACTS = {script["name"]: script["report"].get("schema")
             for contract in contracts_lib.skill_contracts().values() for script in contract["scripts"]}
# Service des missions à distance (deploy/remote-mission/service) : contrat au format des skills, hors de skills/.
SERVICE_CONTRACT = json.loads((ROOT / "deploy" / "remote-mission" / "service" / "contract.json").read_text(encoding="utf-8"))
CONTRACTS.update({script["name"]: script["report"].get("schema") for script in SERVICE_CONTRACT["scripts"]})
# Schéma d'entrée (description JSON) de chaque script qui en déclare un.
INPUTS = {script["name"]: script["input"]["schema"]
          for contract in contracts_lib.skill_contracts().values() for script in contract["scripts"]
          if script.get("input")}
INPUTS.update({script["name"]: script["input"]["schema"] for script in SERVICE_CONTRACT["scripts"]
               if script.get("input", {}).get("schema")})


def closest(error):
    if not error.context:
        return error
    branches: dict = {}
    for sub in error.context:
        branches.setdefault(sub.schema_path[0], []).append(sub)
    return best_match(min(branches.values(), key=len))


def schema_errors(instance, schema: dict, registry: Registry | None = None) -> list[str]:
    validator = Draft202012Validator(schema, registry=registry) if registry else Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path))
    # Pour un anyOf (succès ou échec), on montre l'erreur de la variante la plus proche.
    errors = [closest(e) for e in errors[:3]]
    return [f"{'/'.join(map(str, e.absolute_path)) or 'racine'} : {e.message[:160]}" for e in errors]


def expand(value: str, out: Path) -> str:
    for token, path in {**TOKENS, "{out}": str(out)}.items():
        value = value.replace(token, path)
    return value


def runner() -> list[str]:
    return ["uv", "run", "--quiet"] if shutil.which("uv") else [sys.executable]


def lookup(data, dotted: str):
    for part in dotted.split("."):
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def run_step(step: dict, out: Path, failures: list[str]) -> None:
    if "copy" in step:  # prépare un fichier ou un dossier de travail : {"copy": [source, destination]}
        source, target = (Path(expand(p, out)) for p in step["copy"])
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            shutil.copyfile(source, target)
        return
    script = expand(step["script"], out)
    command = runner() + [script] + [expand(arg, out) for arg in step.get("args", [])]
    # "env" : variables propres à l'étape (cache isolé, mode hors ligne...).
    # PYTHONUTF8 : sorties des scripts en UTF-8, lues comme telles, même sous Windows (cp1252 par défaut).
    env = {**os.environ, "PYTHONUTF8": "1", **{k: expand(v, out) for k, v in step.get("env", {}).items()}}
    # "cwd" : dossier de travail de l'étape (fichiers de .myskills-tmp/ hors du dépôt).
    cwd = expand(step["cwd"], out) if "cwd" in step else None
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=env, cwd=cwd)
    name = Path(script).name
    if step.get("exit", 0) != "any" and result.returncode != step.get("exit", 0):
        tail = (result.stderr or result.stdout).strip().splitlines()[-1:] or [""]
        failures.append(f"{name} : code {result.returncode} au lieu de {step.get('exit', 0)} "
                        f"({tail[0][:200]})")
    # La description passée au script (premier argument .json) doit respecter son schéma d'entrée.
    spec_schema = INPUTS.get(name)
    first = expand(step.get("args", [""])[0], out) if step.get("args") else ""
    if spec_schema and first.endswith(".json") and step.get("exit", 0) == 0 and Path(first).is_file():
        spec = json.loads(Path(first).read_text(encoding="utf-8"))
        failures += [f"{name} : description {Path(first).name} non conforme au schéma d'entrée, {e}"
                     for e in schema_errors(spec, spec_schema)]
    # "stderr_contains" : textes attendus sur la sortie d'erreur (avancement d'un script long).
    failures += [f"{name} : « {text} » absent de la sortie d'erreur"
                 for text in step.get("stderr_contains", []) if text not in (result.stderr or "")]
    report_schema = CONTRACTS.get(name)
    if not (step.get("report") or step.get("report_contains") or step.get("report_in") or report_schema):
        return
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        failures.append(f"{name} : rapport JSON illisible")
        return
    if report_schema:
        failures += [f"{name} : rapport non conforme au contrat, {e}" for e in schema_errors(report, report_schema)]
    for key, wanted in step.get("report", {}).items():
        try:
            got = lookup(report, key)
        except (KeyError, IndexError, TypeError):
            if wanted is None:  # null attendu : un champ vide omis du rapport convient
                continue
            failures.append(f"{name} : {key} absent du rapport")
            continue
        if got != wanted:
            failures.append(f"{name} : {key} = {got!r}, attendu {wanted!r}")
            # Les avertissements du rapport disent souvent pourquoi (repli, outil absent).
            failures += [f"{name} : avertissement : {w}"[:400] for w in report_warnings(report)[:3]]
    for key, allowed in step.get("report_in", {}).items():
        try:
            got = lookup(report, key)
        except (KeyError, IndexError, TypeError):
            failures.append(f"{name} : {key} absent du rapport")
            continue
        if got not in allowed:
            failures.append(f"{name} : {key} = {got!r}, attendu l'un de {allowed!r}")
    for key, text in step.get("report_contains", {}).items():
        try:
            got = lookup(report, key)
        except (KeyError, IndexError, TypeError):
            failures.append(f"{name} : {key} absent du rapport")
            continue
        if text not in json.dumps(got, ensure_ascii=False):
            failures.append(f"{name} : {key} ne contient pas « {text} »")


def check_outputs(case: dict, out: Path, failures: list[str]) -> None:
    for rel in case.get("files", []):
        if not (out / rel).exists():
            failures.append(f"fichier manquant : {rel}")
    for rel in case.get("absent", []):
        if (out / rel).exists():
            failures.append(f"fichier qui aurait dû disparaître : {rel}")
    seen: dict[bytes, str] = {}
    for rel in case.get("distinct", []):
        content = (out / rel).read_bytes() if (out / rel).exists() else b""
        if content in seen:
            failures.append(f"{rel} est identique à {seen[content]}")
        seen[content] = rel
    for rel, texts in case.get("contains", {}).items():
        path = out / rel
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        failures += [f"{rel} ne contient pas « {text} »" for text in texts if text not in content]
    for rel, texts in case.get("excludes", {}).items():
        path = out / rel
        if path.exists():
            content = path.read_text(encoding="utf-8", errors="replace")
            failures += [f"{rel} contient « {text} »" for text in texts if text in content]
    for rel, expected in case.get("expected", {}).items():
        path = out / rel
        if not path.exists():
            continue
        got = path.read_text(encoding="utf-8").strip()
        want = (TESTS / "expected" / expected).read_text(encoding="utf-8").strip()
        ratio = difflib.SequenceMatcher(None, got, want).ratio()
        if ratio < MIN_RATIO:
            failures.append(f"{rel} ressemble à {ratio:.0%} à expected/{expected} "
                            f"(minimum {MIN_RATIO:.0%})")


def _schema_problem(schema: dict) -> str | None:
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as error:  # noqa: BLE001 - message du validateur
        return str(error)
    return None


def _external_failures(externals: dict, skills: dict, agents: dict, schemas: dict) -> list[str]:
    """Contrats des skills et agents tiers appelés par leur seule interface."""
    failures = []
    for name, contract in externals.items():
        kind = "agent" if "agent" in contract else "skill"
        failures += [f"external/{name}.contract.json : {e}"
                     for e in schema_errors(contract, schemas[f"external-{kind}"])]
        if contract.get(kind) != name:
            failures.append(f"external/{name}.contract.json : {kind} = {contract.get(kind)!r}")
        if name in skills or name in agents:
            failures.append(f"external/{name} : un skill ou un agent du dépôt porte déjà ce nom")
        for key in ("plan", "output_schema", "request"):
            problem = _schema_problem(contract.get(key, {}))
            if problem:
                failures.append(f"external/{name} : schéma {key} invalide ({problem})")
    return failures


def _script_failures(name: str, contract: dict) -> list[str]:
    """Scripts présents et déclarés, schémas d'entrée et de rapport valides."""
    declared = {script["name"] for script in contract.get("scripts", [])}
    present = {p.name for p in (ROOT / "skills" / name / "scripts").glob("*.py")}
    failures = [f"{name} : script {s} absent du contrat" for s in sorted(present - declared)]
    failures += [f"{name} : script {s} du contrat introuvable" for s in sorted(declared - present)]
    for script in contract.get("scripts", []):
        if set(script["exit_codes"]) != {"0", "1"}:
            failures.append(f"{name}/{script['name']} : codes de sortie {sorted(script['exit_codes'])}, attendus 0 et 1")
        problem = _schema_problem(script["input"]["schema"]) if script.get("input") else None
        if problem:
            failures.append(f"{name}/{script['name']} : schéma d'entrée invalide ({problem})")
        problem = _schema_problem(script["report"].get("schema", {})) if script["report"]["format"] == "json" else None
        if problem:
            failures.append(f"{name}/{script['name']} : schéma de rapport invalide ({problem})")
    return failures


def _requires_failures(name: str, contract: dict, skills: dict) -> list[str]:
    """Dépendances déclarées (requires) et schéma d'entrée repris d'un autre skill (same_as)."""
    failures, required = [], set()
    for need in contract.get("requires", []):
        target = skills.get(need["skill"])
        required.add((need["skill"], need["script"]))
        if need["skill"] == name or target is None:
            failures.append(f"{name} : requires vise un skill inconnu ou lui-même « {need['skill']} »")
        elif need["script"].startswith("lib/"):
            if not (ROOT / "skills" / need["skill"] / "scripts" / need["script"]).is_file():
                failures.append(f"{name} : requires vise le module {need['skill']}/scripts/{need['script']}, introuvable")
        elif need["script"] not in {s["name"] for s in target.get("scripts", [])}:
            failures.append(f"{name} : requires vise {need['skill']}/{need['script']}, absent de son contrat")
    for script in contract.get("scripts", []):
        source = (script.get("input") or {}).get("same_as")
        if source and source.startswith("shared/schemas/"):
            if not (ROOT / source).is_file():
                failures.append(f"{name}/{script['name']} : input.same_as « {source} » introuvable")
        elif source and source.split("/", 1)[0] != name and tuple(source.split("/", 1)) not in required:
            failures.append(f"{name}/{script['name']} : input.same_as « {source} » absent de requires")
    return failures


def _handoff_failures(name: str, contract: dict, skills: dict, agents: dict, externals: dict) -> list[str]:
    """Passages de main vers un skill, un agent ou un skill externe qui existe."""
    failures = []
    for handoff in contract.get("handoffs", []):
        known = {"skill": skills, "agent": agents, "utilisateur": {"utilisateur"},
                 "externe": externals}[handoff["kind"]]
        if handoff["to"] not in known:
            failures.append(f"{name} : passe la main à {handoff['kind']} inconnu « {handoff['to']} »")
        elif handoff["kind"] == "externe":
            # Le skill externe se lance avec l'interpréteur de l'appelant : ses dépendances
            # doivent figurer dans l'en-tête PEP 723 d'un script du skill.
            headers = " ".join(p.read_text(encoding="utf-8").split("# ///")[1]
                               for p in (ROOT / "skills" / name / "scripts").glob("*.py")
                               if p.read_text(encoding="utf-8").startswith("# /// script"))
            failures += [f"{name} : dépendance {d} du skill externe {handoff['to']} absente des en-têtes PEP 723"
                         for d in externals[handoff["to"]].get("dependencies", []) if f'"{d}"' not in headers]
    return failures


def _skill_failures(skills: dict, agents: dict, externals: dict, schema: dict) -> list[str]:
    failures = [f"{folder.name} : pas de contract.json"
                for folder in sorted((ROOT / "skills").glob("*/")) if folder.name not in skills]
    for name, contract in skills.items():
        failures += [f"{name}/contract.json : {e}" for e in schema_errors(contract, schema)]
        if contract.get("skill") != name:
            failures.append(f"{name}/contract.json : skill = {contract.get('skill')!r}")
        failures += _script_failures(name, contract)
        failures += _requires_failures(name, contract, skills)
        failures += _handoff_failures(name, contract, skills, agents, externals)
    return failures


def _ontology_failures(skills: dict) -> list[str]:
    """Ontologie du vault : conforme à son schéma et cohérente ; types écrits déclarés (vault.writes) existants."""
    ontology = json.loads(contracts_lib.VAULT_ONTOLOGY.read_text(encoding="utf-8"))
    failures = [f"vault-ontology.json : {e}" for e in schema_errors(ontology, contracts_lib.schema("vault-ontology"))]
    kinds = set(ontology.get("types", {}))
    for kind, spec in ontology.get("types", {}).items():
        known = {*ontology["common"], *spec["properties"]}
        failures += [f"vault-ontology.json : type {kind}, {p} ({field}) n'est pas une propriété déclarée"
                     for field in ("required", "facets") for p in spec.get(field, []) if p not in known]
        failures += [f"vault-ontology.json : type {kind}, propriété {p} déjà nommée par une relation"
                     for p in spec["properties"] if p in ontology["relations"]]
    for rel, spec in ontology.get("relations", {}).items():
        failures += [f"vault-ontology.json : relation {rel}, type « {k} » inconnu"
                     for k in spec["from"] + spec["to"] if k != "*" and k not in kinds]
    for name, contract in skills.items():
        failures += [f"{name} : vault.writes vise le type « {k} », absent de l'ontologie du vault"
                     for k in contract.get("vault", {}).get("writes", []) if k not in kinds]
    return failures


def _case_failures(skills: dict, agent_cases: list[dict]) -> list[str]:
    """Chaque script déclaré est lancé par au moins un cas de cases.json (lent compris), chaque cas d'agent se note."""
    cases_text = (TESTS / "cases.json").read_text(encoding="utf-8")
    failures = [f"{name} : {script['name']} lancé par aucun cas de tests/cases.json"
                for name, contract in skills.items() for script in contract.get("scripts", [])
                if f"/scripts/{script['name']}\"" not in cases_text]
    failures += [f"agent-cases.json : cas {c['id']} sans contrôle sans modèle (checks), sa note resterait vide"
                 for c in agent_cases if not c.get("checks")]
    return failures


def _stage_failures(where: str, definition: dict, skills: dict, agents: dict) -> list[str]:
    """Étapes d'un workflow : after vers des étapes placées avant, skills, agent et scripts de run existants."""
    failures, seen = [], []
    for stage in definition.get("stages", []):
        # after : des étapes placées avant (pas de cycle possible).
        failures += [f"{where} : étape {stage.get('id')}, after vise « {a} », pas une étape "
                     "placée avant" for a in stage.get("after", []) if a not in seen]
        seen.append(stage.get("id"))
        failures += [f"{where} : étape {stage.get('id')}, skill inconnu « {s} »"
                     for s in stage.get("skills", []) if s not in skills]
        if stage.get("agent") and stage["agent"] not in agents:
            failures.append(f"{where} : étape {stage.get('id')}, agent inconnu « {stage['agent']} »")
        # run : contrôles lancés par journal.py check, scripts déclarés dans le contrat d'un skill de l'étape.
        for entry in stage.get("run", []):
            declared = {s["name"] for s in skills.get(entry.get("skill"), {}).get("scripts", [])}
            if entry.get("skill") not in stage.get("skills", []):
                failures.append(f"{where} : étape {stage.get('id')}, run vise « {entry.get('skill')} », "
                                "absent des skills de l'étape")
            elif entry.get("script") not in declared:
                failures.append(f"{where} : étape {stage.get('id')}, run vise {entry.get('skill')}/"
                                f"{entry.get('script')}, absent de son contrat")
    return failures


# Entrées lues seulement si l'étape qui les produit est déjà faite : l'étape n'attend pas, et le dit dans sa consigne.
SOFT_INPUTS = {("avant-vente", "risques", "donnees/revue.json"): "la revue, si elle est déjà validée",
               ("conformite", "description", "donnees/exigences.json"): "le catalogue, s'il est déjà écrit"}


def _input_failures(where: str, definition: dict) -> list[str]:
    """Une étape qui lit le livrable d'une autre en dépend (after, directement ou non) : sinon elle peut démarrer
    avant que le fichier existe. Un fichier de donnees/ lu sans qu'aucune étape le déclare n'est ni suivi ni repris."""
    failures, needs, previous = [], {}, []
    makers = [(path, stage["id"]) for stage in definition["stages"]
              for path in stage.get("deliverables", []) + stage.get("optional", [])]
    for stage in definition["stages"]:
        direct = stage.get("after", previous)
        needs[stage["id"]] = set(direct).union(*(needs.get(a, set()) for a in direct))
        previous = [stage["id"]]
    for stage in definition["stages"]:
        for path in stage.get("inputs", []):
            if (definition["name"], stage["id"], path) in SOFT_INPUTS:
                continue
            producers = {maker for made, maker in makers if fnmatch.fnmatch(made, path) or fnmatch.fnmatch(path, made)}
            if path.startswith("donnees/") and not producers:
                failures.append(f"{where} : étape {stage['id']} lit {path}, qu'aucune étape ne déclare "
                                "(deliverables ou optional)")
            # Un fichier complété par plusieurs étapes : une seule de ses étapes suffit.
            if producers - {stage["id"]} and not producers & (needs[stage["id"]] | {stage["id"]}):
                failures.append(f"{where} : étape {stage['id']} lit {path}, produit par {', '.join(sorted(producers))}, "
                                "sans en dépendre (after)")
    return failures


def _web_caller_failures(skills: dict, agents: dict) -> list[str]:
    """Appelant d'un agent web : un script de son contrat produit la fiche (brief) et lit la réponse (--answer)."""
    web = {name for name, contract in agents.items() if contract.get("access") == "web"}
    failures = [f"agent {name} : passe la main à l'agent web {hand['to']}, réservé à un skill dont un script produit la fiche"
                for name, contract in agents.items() for hand in contract.get("handoffs", []) if hand["to"] in web]
    for name, contract in skills.items():
        for hand in contract.get("handoffs", []):
            if hand["to"] in web and not any(
                    "brief" in s["report"]["schema"].get("properties", {}) and "--answer" in s.get("options", {})
                    for s in contract["scripts"]):
                failures.append(f"{name} : passe la main à l'agent web {hand['to']} sans script qui produise sa fiche "
                                "(rapport : brief) et contrôle sa réponse (--answer)")
    return failures


def _workflow_failures(skills: dict, agents: dict, agent_cases: list[dict]) -> list[str]:
    """Workflows livrés : conformes au schéma de définition, documentés, joués par un cas d'agent."""
    from agents_lib import parse_agent as parse, split_list as split
    from workflow_docs import workflow_chart

    failures = []
    journal_input = next(s["input"]["schema"] for s in skills["decision-log"]["scripts"] if s["name"] == "journal.py")
    definition_schema = {**journal_input["$defs"]["definition"], "$defs": journal_input["$defs"]}
    engine = set(split(parse(ROOT / "src" / "agents" / "architecture-workflow.md")[0].get("skills", "")))
    expert = set(split(parse(ROOT / "src" / "agents" / "stage-expert.md")[0].get("skills", "")))
    # Chaque workflow a au moins un cas d'agent (id workflow-<nom> ou bout-en-bout-<nom>, ou champ workflow) :
    # sa définition seule ne dit pas si un vrai agent sait la suivre.
    played = {c.get("workflow") for c in agent_cases} | {c["id"].removeprefix(p) for c in agent_cases
                                                         for p in ("workflow-", "bout-en-bout-") if c["id"].startswith(p)}
    workflows_doc = (ROOT / "skills" / "decision-log" / "references" / "workflows.md").read_text(encoding="utf-8")
    for path in sorted((ROOT / "skills" / "decision-log" / "workflows").glob("*.json")):
        definition, where = json.loads(path.read_text(encoding="utf-8")), f"workflows/{path.name}"
        if f"| `{path.stem}` |" not in workflows_doc:
            failures.append(f"{where} : absent du tableau de decision-log/references/workflows.md")
        if path.stem not in played:
            failures.append(f"{where} : aucun cas d'agent dans tests/agent-cases.json "
                            f"(id workflow-{path.stem}, ou champ workflow)")
        for stage in definition.get("stages", []):
            if not stage.get("level"):
                failures.append(f"{where} : étape {stage.get('id')} sans level (simple, moyen, complexe)")
            if not stage.get("phase"):
                failures.append(f"{where} : étape {stage.get('id')} sans phase (zone du schéma d'avancement)")
            failures += [f"{where} : étape {stage.get('id')}, skill « {s} » absent des skills "
                         "de l'agent architecture-workflow" for s in stage.get("skills", [])
                         if s in skills and s not in engine]
            if stage.get("level") == "complexe" and not stage.get("agent"):  # menée par stage-expert (journal.py, delegate)
                failures += [f"{where} : étape complexe {stage.get('id')}, skill « {s} » absent des skills "
                             "de l'agent stage-expert" for s in stage.get("skills", []) if s in skills and s not in expert]
        failures += [f"{where} : {e}" for e in schema_errors(definition, definition_schema)]
        failures += [f"{where} : {e}" for e in workflow_chart.phase_errors(definition.get("stages", []))]
        if definition.get("name") != path.stem:
            failures.append(f"{where} : name = {definition.get('name')!r}, attendu {path.stem!r}")
        failures += _stage_failures(where, definition, skills, agents)
        failures += _input_failures(where, definition)
    return failures


def _stale_files(skills: dict, agents: dict) -> list[str]:
    """Fichiers générés par build.py qui ne sont plus à jour."""
    from agents_lib import parse_agent, source_agents
    from workflow_docs import DOCS, workflow_docs

    stale = []
    for name, contract in skills.items():
        if contracts_lib.render_skill(contract) not in (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8"):
            stale.append(f"skills/{name}/SKILL.md")
    for name, contract in agents.items():
        if contracts_lib.render_agent(contract) not in (ROOT / "src" / "agents" / f"{name}.md").read_text(encoding="utf-8"):
            stale.append(f"src/agents/{name}.md")
    for copy, text in {**contracts_lib.agent_enums(), **contracts_lib.shared_inputs(), **contracts_lib.generated_libs(),
                       **contracts_lib.plugin_manifests(), **contracts_lib.gitattributes(), **contracts_lib.layer_steps(),
                       **agents_lib.reading_rules()}.items():
        if not copy.exists() or copy.read_text(encoding="utf-8") != text:
            stale.append(copy.relative_to(ROOT).as_posix())
    meta = {parse_agent(src)[0]["name"]: parse_agent(src)[0] for src in source_agents()}
    for file, expected in (("catalog.json", contracts_lib.build_catalog_json(meta)),
                           ("skills/agent-handoff/scripts/lib/routes.json", contracts_lib.build_routes(meta))):
        target = ROOT / file
        if not target.exists() or target.read_text(encoding="utf-8") != expected:
            stale.append(file)
    from reference_docs import DOCS as REFERENCE, reference_docs
    docs = {**workflow_docs(), **reference_docs(meta)}
    for path, expected in docs.items():
        if not path.exists() or path.read_text(encoding="utf-8") != expected:
            stale.append(path.relative_to(ROOT).as_posix())
    extra = [p for folder in (DOCS, REFERENCE) for p in folder.rglob("*.md") if p not in docs]
    if (ROOT / "CATALOG.md").exists():
        extra.append(ROOT / "CATALOG.md")
    return stale + [p.relative_to(ROOT).as_posix() for p in extra]


def _provider_failures(skills: dict) -> list[str]:
    """Fournisseurs des descriptions cloud : les quatre à icônes officielles et les hébergeurs dessinables du
    catalogue commun (shared/providers.json), partout les mêmes."""
    catalog = json.loads((ROOT / "shared" / "providers.json").read_text(encoding="utf-8"))
    expected = ["aws", "azure", "gcp", "k8s"] + [k for k, v in catalog["providers"].items() if "diagram" in v]
    failures = []

    def provider_enums(node, where):
        if isinstance(node, dict):
            if isinstance(node.get("enum"), list) and {"aws", "azure"} <= set(node["enum"]) and None not in node["enum"] \
                    and node["enum"] != expected:
                failures.append(f"{where} : fournisseurs {node['enum']}, attendu {expected} (shared/providers.json)")
            for value in node.values():
                provider_enums(value, where)
        elif isinstance(node, list):
            for value in node:
                provider_enums(value, where)
    for name, contract in skills.items():
        provider_enums(contract, f"skills/{name}/contract.json")
    return failures


def check_contracts() -> dict:
    """Contrats valides, cohérents entre eux, et fichiers générés à jour."""
    schemas = {name: contracts_lib.schema(name)
               for name in ("skill-contract", "agent-contract", "handoff", "agent-report", "external-skill", "external-agent")}
    registry = Registry().with_resources(
        (f"{name}.schema.json", Resource.from_contents(value)) for name, value in schemas.items())
    skills, agents = contracts_lib.skill_contracts(), contracts_lib.agent_contracts()
    externals = contracts_lib.external_contracts()
    agent_cases = json.loads((TESTS / "agent-cases.json").read_text(encoding="utf-8"))["cases"]

    failures = _external_failures(externals, skills, agents, schemas)
    failures += _skill_failures(skills, agents, externals, schemas["skill-contract"])
    failures += _ontology_failures(skills)
    failures += _case_failures(skills, agent_cases)
    failures += _workflow_failures(skills, agents, agent_cases)
    failures += _web_caller_failures(skills, agents)
    failures += [f"agent {path.stem} : pas de {path.stem}.contract.json"
                 for path in contracts_lib.REPO.joinpath("src", "agents").glob("*.md") if path.stem not in agents]
    for name, contract in agents.items():
        failures += [f"agent {name} : {e}" for e in schema_errors(contract, schemas["agent-contract"])]
    failures += [f"exemple de message de passage : {e}"
                 for e in schema_errors(contracts_lib.HANDOFF_EXAMPLE, schemas["handoff"])]
    failures += [f"exemple de rapport final : {e}"
                 for e in schema_errors(contracts_lib.REPORT_EXAMPLE, schemas["agent-report"], registry)]
    stale = _stale_files(skills, agents)
    if stale:
        failures.append(f"pas à jour, lancez uv run scripts/build.py : {', '.join(stale)}")
    failures += _provider_failures(skills)
    return {"id": "contrats", "skill": "tous", "ok": not failures, "failures": failures, "out": None}


# Skills d'import et d'export : jamais dans le même agent (AGENTS.md, section 4).
IMPORT_SKILLS = {"doc-to-markdown", "markdown-to-obsidian"}
EXPORT_SKILLS = {"markdown-publish"}
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


VAULT_IMPORT = (r"^\s*(import\s+(lib\.)?vault_ontology\b|from\s+(lib\.)?vault_ontology\s+import|from\s+lib\s+import\s+.*\bvault_ontology\b"
                r'|vault_ontology\s*=\s*require_module\("markdown-to-obsidian",\s*"lib/vault_ontology\.py"\))')


def _skill_md_rules(failures: list, notices: list) -> None:
    """SKILL.md au format Agent Skills, dans son budget, et scripts à en-tête PEP 723."""
    for folder in sorted((ROOT / "skills").glob("*/")):
        name, skill_md = folder.name, folder / "SKILL.md"
        if not NAME.match(name):
            failures.append(f"{name} : nom en minuscules avec tirets attendu")
        if not skill_md.exists():
            failures.append(f"{name} : pas de SKILL.md")
            continue
        text = skill_md.read_text(encoding="utf-8")
        head = contracts_lib.FRONTMATTER.match(text)
        meta = dict(re.findall(r'^(\w+):\s*"?(.*?)"?\s*$', head.group(1), re.M)) if head else {}
        if meta.get("name") != name:
            failures.append(f"{name}/SKILL.md : name = {meta.get('name')!r}, attendu le nom du dossier")
        if not 0 < len(meta.get("description", "")) <= 1024:
            failures.append(f"{name}/SKILL.md : description absente ou de plus de 1024 caractères")
        if text.count("\n") > 500:
            failures.append(f"{name}/SKILL.md : plus de 500 lignes, déplacez le détail dans references/")
        if len(text) > MAX_CHARS:
            failures.append(f"{name}/SKILL.md : {len(text)} caractères, plus que le budget de {MAX_CHARS} (lu à chaque "
                            "appel du skill) : déplacez le détail dans references/")
        elif len(text) > NEAR_BUDGET * MAX_CHARS:
            notices.append(f"{name}/SKILL.md : {len(text)} caractères sur {MAX_CHARS}, "
                           "préparez le déplacement du détail dans references/")
        for script in sorted((folder / "scripts").glob("*.py")):
            if not script.read_text(encoding="utf-8").startswith("# /// script"):
                failures.append(f"{name}/scripts/{script.name} : en-tête PEP 723 (# /// script) manquant")


def _skill_path_rules(failures: list, contracts: dict) -> None:
    """Un script n'atteint un autre skill que par skill_paths, et seulement si requires le déclare."""
    generated = set(contracts_lib.generated_libs())
    for name, contract in contracts.items():
        declared = {(need["skill"], need["script"]) for need in contract.get("requires", [])}
        for path in sorted((ROOT / "skills" / name / "scripts").rglob("*.py")):
            if path in generated:
                continue
            code, where = path.read_text(encoding="utf-8"), f"{name}/{path.relative_to(ROOT / 'skills' / name).as_posix()}"
            if re.search(r"parents\[[2-9]\]|parent\.parent\.parent", code):
                failures.append(f"{where} : chemin vers un autre skill, utilisez skill_paths et requires")
            failures += [f"{where} : chemin vers le skill {other}, utilisez skill_paths et requires"
                         for other in re.findall(r'"([a-z0-9-]+)"\s*/\s*"scripts"', code)
                         if other in contracts and other != name]
            failures += [f"{where} : {call}(\"{skill}\", \"{script}\") absent de requires dans contract.json"
                         for call, skill, script in re.findall(
                             r'(find_script|load_module|require_module|require_file|schema_of|run_script)\("([a-z0-9-]+)",\s*"([^"]+)"[,)]', code)
                         if (skill, script) not in declared]
            if re.search(r"\bexport_image\(", code) and ("diagram-export", "export.py") not in declared:
                failures.append(f"{where} : export_image (diagram-export/export.py) absent de requires dans contract.json")


def _single_source_rules(failures: list) -> None:
    """Modules et données à source unique : une seule copie, dans le skill porteur."""
    # Modules et données à source unique (ontologie du vault, espace de travail, modèles locaux, hébergeurs) :
    # une seule copie, dans le skill porteur ; les autres skills la chargent par skill_paths et requires.
    for file, (owner, _) in contracts_lib.SINGLE_SOURCES.items():
        for copy in sorted((ROOT / "skills").glob(f"*/scripts/lib/{file}")):
            if copy.parents[2].name != owner:
                call = "require_module" if file.endswith(".py") else "require_file"
                failures.append(f"{copy.relative_to(ROOT).as_posix()} : copie d'une source unique, chargez-la par "
                                f"{call}(\"{owner}\", \"lib/{file}\") et requires")


def _vault_rules(failures: list, contracts: dict) -> None:
    """Un script qui touche au vault passe par l'ontologie et prend le vault de la mission."""
    # Un script qui touche au vault passe par l'ontologie : import de vault_ontology et champ vault du contrat.
    for name, contract in contracts.items():
        for path in sorted((ROOT / "skills" / name / "scripts").glob("*.py")):
            uses = re.search(VAULT_IMPORT, path.read_text(encoding="utf-8"), re.M)
            if uses and not contract.get("vault"):
                failures.append(f"{name}/scripts/{path.name} : utilise l'ontologie du vault sans champ vault dans contract.json")
        if contract.get("vault", {}).get("writes") and not any(
                re.search(VAULT_IMPORT, p.read_text(encoding="utf-8"), re.M)
                for p in (ROOT / "skills" / name / "scripts").glob("*.py")):
            failures.append(f"{name} : écrit dans le vault (vault.writes) sans vérifier ses notes avec vault_ontology")
        # Un script qui écrit dans le vault (option --vault) prend celui de la mission par défaut, et aucun autre.
        if contract.get("vault", {}).get("writes"):
            for path in sorted((ROOT / "skills" / name / "scripts").glob("*.py")):
                code = path.read_text(encoding="utf-8")
                if re.search(r'add_argument\("--vault"', code) and "vault_target(" not in code and "vault_args(" not in code \
                        and "def sync(" not in code:
                    failures.append(f"{name}/scripts/{path.name} : option --vault sans workspace.vault_target "
                                    "(vault de la mission par défaut)")


def _report_rules(failures: list, contracts: dict) -> None:
    """Rapport JSON à schéma, errors et warnings ; description JSON à schéma d'entrée et --schema."""
    for name, contract in contracts.items():
        for script in contract.get("scripts", []):
            if script["report"]["format"] == "json" and not script["report"].get("schema"):
                failures.append(f"{name}/{script['name']} : rapport JSON sans schéma dans le contrat")
            report_schema = script["report"].get("schema") or {}
            variants = report_schema.get("anyOf", [report_schema]) if report_schema else []
            if any(v.get("type") != "object" or not {"errors", "warnings"} <= set(v.get("required", []))
                   for v in variants):
                failures.append(f"{name}/{script['name']} : rapport sans objet à errors et warnings obligatoires")
            # Premier argument du usage en .json : description à valider contre un schéma d'entrée.
            words = script["usage"].split()
            at = next((i for i, w in enumerate(words) if w.endswith(script["name"])), len(words))
            first = (words[at + 1:at + 2] or [""])[0]
            if ".json" in first and not script.get("input"):
                failures.append(f"{name}/{script['name']} : lit {first} sans schéma d'entrée (input) dans le contrat")
            if script.get("input") and "--schema" not in script["usage"]:
                failures.append(f"{name}/{script['name']} : option --schema absente du usage")


# Outillage des agents : appelé par eux, jamais demandé seul à l'agent orientation.
TOOL_SKILLS = {"agent-handoff", "check-prerequisites", "decision-log", "mission-workspace"}


def _alone_failures(skills: set[str], agents: dict, carried: dict[str, set[str]]) -> tuple[list[str], list[str]]:
    """Skill mené seul (alone du contrat d'agent) : un seul agent, qui le porte. Un skill sans agent est signalé :
    orientation ne pourrait que le nommer."""
    owners: dict[str, list[str]] = {}
    for name, contract in agents.items():
        for skill in contract.get("alone", []):
            owners.setdefault(skill, []).append(name)
    failures = [f"agent {name} : alone cite {skill}, absent de son champ skills"
                for skill, names in owners.items() for name in names if skill not in carried[name]]
    failures += [f"{skill} : alone chez {' et '.join(names)} ; un seul agent mène un skill seul"
                 for skill, names in owners.items() if len(names) > 1]
    return failures, [f"{skill} : aucun agent ne le mène seul (champ alone d'un contrat d'agent), orientation ne peut "
                      "pas le lancer" for skill in sorted(skills - set(owners) - TOOL_SKILLS)]


def _neighbour_rules(failures: list, contracts: dict) -> None:
    """Commande d'un SKILL.md vers le script d'un skill voisin : script existant, skill déclaré."""
    # Commande d'un SKILL.md vers le script d'un skill voisin (../<skill>/scripts/<script>) : le script existe et
    # le skill est déclaré dans le contrat (requires ou passage de main).
    for name, contract in contracts.items():
        text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        linked = {need["skill"] for need in contract.get("requires", [])} | \
                 {hand["to"] for hand in contract.get("handoffs", [])}
        for other, script in sorted(set(re.findall(r"\.\./([a-z0-9-]+)/scripts/([\w.-]+\.py)", text))):
            if not (ROOT / "skills" / other / "scripts" / script).exists():
                failures.append(f"{name}/SKILL.md : ../{other}/scripts/{script} introuvable")
            elif other not in linked:
                failures.append(f"{name}/SKILL.md : appelle ../{other}/scripts/{script} sans déclarer {other} "
                                "dans requires ou handoffs du contrat")


def _agent_rules(failures: list, notices: list) -> None:
    """Agents : nom, import et export séparés, pas de web, budget, niveaux, commandes."""
    from agents_lib import WEB_TOOLS, parse_agent, render_agent, source_agents, split_list, web_only

    contracts = {src.stem: json.loads(src.with_suffix(".contract.json").read_text(encoding="utf-8"))
                 for src in source_agents()}
    carried = {src.stem: set(split_list(parse_agent(src)[0].get("skills", ""))) for src in source_agents()}
    wrong, orphans = _alone_failures({p.parent.name for p in ROOT.glob("skills/*/SKILL.md")}, contracts, carried)
    failures += wrong
    notices += orphans
    for src in source_agents():
        meta = parse_agent(src)[0]
        name, skills = meta.get("name", src.stem), set(split_list(meta.get("skills", "")))
        if not NAME.match(name):
            failures.append(f"agent {name} : nom en minuscules avec tirets attendu")
        if skills & IMPORT_SKILLS and skills & EXPORT_SKILLS:
            failures.append(f"agent {name} : importe et exporte, séparez en deux agents")
        if web_only(name):
            # Le web ou les documents, jamais les deux : ni skill ni commande, et rien que le web dans chaque outil.
            if skills or meta.get("commands"):
                failures.append(f"agent {name} : accès web avec des skills ou des commandes, séparez en deux agents")
            for flavor, wanted in WEB_TOOLS.items():
                head = render_agent(src, flavor).split("---\n")[1].splitlines()
                extra = [line for line in head if line not in wanted
                         and not line.startswith(("name: ", "description: ", "model: "))]
                if extra or not set(wanted) <= set(head):
                    failures.append(f"agent {name} : autre outil que le web ({flavor}) : {', '.join(extra)}")
            continue
        for flavor in ("claude", "copilot"):
            tools = next((line for line in render_agent(src, flavor).splitlines() if line.startswith("tools:")), "")
            if "web" in tools.lower():
                failures.append(f"agent {name} : outil web autorisé ({flavor})")
        for flavor in ("claude", "copilot", "opencode", "kiro", "hermes"):
            left = re.findall(r"\{\{[a-z]+\}\}", render_agent(src, flavor))
            if left:
                failures.append(f"agent {name} : marqueur {', '.join(sorted(set(left)))} non remplacé ({flavor}) : "
                                "ajoutez-le dans scripts/agents_lib.py (render_agent)")
        size = len(src.read_text(encoding="utf-8"))
        if size > MAX_CHARS:
            failures.append(f"agent {name} : {size} caractères, plus que le budget de {MAX_CHARS} (lu à chaque tour) : "
                            "la logique métier va dans les skills")
        elif size > NEAR_BUDGET * MAX_CHARS:
            notices.append(f"agent {name} : {size} caractères sur {MAX_CHARS}, "
                           "préparez le déplacement de la logique dans les skills")
        if "{{niveaux}}" not in src.read_text(encoding="utf-8"):
            failures.append(f"agent {name} : marqueur {{{{niveaux}}}} absent (niveaux et modèles de shared/models.json)")
        opencode = render_agent(src, "opencode")
        missing = [c for c in agents_lib.READ_ALLOW if f'"{c}": allow' not in opencode]
        if missing or not all(opencode.find(f'"{c}": deny') > opencode.find('"sed -n *": allow')
                              for c in agents_lib.READ_DENY):
            failures.append(f"agent {name} : lecture commune absente ou refus placés avant ({', '.join(missing[:3])}) "
                            "(scripts/agents_lib.py, render_agent)")
        commands = meta.get("commands", "").lower()
        failures += [f"agent {name} : commande réseau autorisée « {c} »"
                     for c in ("curl", "wget", "invoke-webrequest") if c in commands]


def _version_rules(failures: list) -> None:
    """Versions : release-please les monte toutes ensemble, depuis son manifeste."""
    plugin_version = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))["version"]
    released = json.loads((ROOT / ".release-please-manifest.json").read_text(encoding="utf-8")).get(".")
    if released != plugin_version:
        failures.append(f".release-please-manifest.json : version {released}, plugin.json {plugin_version} ; "
                        "la version ne se change pas à la main, release-please la monte")
    config = json.loads((ROOT / "release-please-config.json").read_text(encoding="utf-8"))
    bumped = {extra["path"] for extra in config["packages"]["."].get("extra-files", [])}
    failures += [f"release-please-config.json : {path} porte une version absente de extra-files"
                 for path in ("plugin.json", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json")
                 if path not in bumped]
    if re.search(r"^## Non publié", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M):
        failures.append("CHANGELOG.md : section « Non publié » ; le journal est écrit par release-please "
                        "depuis les titres de PR (Conventional Commits)")


PINNED_ACTION = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
FORK_GUARD = "github.event.pull_request.head.repo.full_name == github.repository"


def _ci_rules(failures: list) -> None:
    """CI ouverte aux forks : rien de privilégié ni de runner privé pour une PR de fork, actions et images épinglées."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        where = path.relative_to(ROOT).as_posix()
        on_pr = re.search(r"^\s*pull_request\b", text, re.M) is not None
        if "pull_request_target" in text:
            failures.append(f"{where} : pull_request_target interdit (le code d'une PR tournerait avec les "
                            "droits et les secrets du dépôt)")
        if not re.search(r"^permissions:", text, re.M):
            failures.append(f"{where} : permissions du jeton non déclarées en tête (contents: read au minimum)")
        for number, line in enumerate(text.splitlines(), 1):
            code = line.split("#", 1)[0]
            used = re.search(r"\buses:\s*(\S+)", code)
            if used and not used.group(1).startswith(("./", "docker://")) and not PINNED_ACTION.match(used.group(1)):
                failures.append(f"{where}:{number} : action {used.group(1)} non épinglée par empreinte "
                                "(@<sha de 40 caractères> # vX.Y.Z)")
            if on_pr and "secrets." in code:
                failures.append(f"{where}:{number} : secret dans un workflow lancé par une PR (fork compris)")
        # Runners auto-hébergés : chaque job qui y tourne écarte les PR de forks (relues, puis lancées à la main).
        jobs = re.split(r"^  ([\w-]+):[ \t]*$", text.split("\njobs:", 1)[-1], flags=re.M)
        for name, block in zip(jobs[1::2], jobs[2::2]):
            private = "vars.RUNNER" in block or "self-hosted" in block
            if on_pr and private and FORK_GUARD not in block:
                failures.append(f"{where} : job {name} sur runner auto-hébergé sans écarter les PR de forks "
                                f"(if: ... {FORK_GUARD})")
    # Pipeline GitLab et images : outils et bases épinglés par empreinte, comme les actions.
    gitlab = ROOT / "deploy" / "remote-mission" / ".gitlab-ci.yml"
    if gitlab.is_file():
        for number, line in enumerate(gitlab.read_text(encoding="utf-8").splitlines(), 1):
            value = re.match(r"\s*(?:[A-Z_]+_IMAGE|image):\s*([^\s#$][^\s#]*)", line)
            if value and "@sha256:" not in value.group(1):
                failures.append(f"{gitlab.relative_to(ROOT).as_posix()}:{number} : image {value.group(1)} "
                                "non épinglée par empreinte (@sha256:...)")
    for dockerfile in sorted((ROOT / "deploy").rglob("Dockerfile*")):
        text = dockerfile.read_text(encoding="utf-8")
        stages = set(re.findall(r"^FROM\s+\S+\s+AS\s+(\S+)", text, re.M | re.I))
        for number, line in enumerate(text.splitlines(), 1):
            base = re.match(r"FROM\s+(?:--\S+\s+)*(\S+)", line, re.I)
            if base and base.group(1) not in stages and "@sha256:" not in base.group(1) \
                    and not base.group(1).startswith("$"):
                failures.append(f"{dockerfile.relative_to(ROOT).as_posix()}:{number} : image de base "
                                f"{base.group(1)} non épinglée par empreinte")


# Budget des descriptions de skills, chargées dans chaque session de chaque utilisateur (environ 6 000 jetons).
MAX_DESCRIPTIONS = 24000
MAX_DESCRIPTION = 800  # une description, sous la limite de 1024 du format Agent Skills


def _dependency_rules(failures: list, notices: list) -> None:
    """Dépendances PEP 723 sur la liste revue (shared/dependencies.json) ; descriptions des skills dans leur budget."""
    allowed = json.loads((ROOT / "shared" / "dependencies.json").read_text(encoding="utf-8"))["packages"]
    scripts = [*ROOT.glob("skills/*/scripts/*.py"), *ROOT.glob("skills/*/scripts/lib/*.py"), *ROOT.glob("scripts/*.py"),
               *ROOT.glob("shared/scripts/*.py"), *ROOT.glob("tests/*.py"), *(ROOT / "deploy").rglob("*.py")]
    for path in sorted(scripts):
        if "fixtures" in path.parts:
            continue
        header = re.search(r"^# /// script$\n(.*?)^# ///$", path.read_text(encoding="utf-8"), re.M | re.S)
        deps = re.search(r"dependencies\s*=\s*\[(.*?)\]", header.group(1), re.S) if header else None
        for dep in re.findall(r'"([^"]+)"', deps.group(1) if deps else ""):
            name = re.split(r"[\[<>=~!; ]", dep, maxsplit=1)[0].lower().replace("_", "-")
            if name not in allowed:
                failures.append(f"{path.relative_to(ROOT).as_posix()} : dépendance {name} absente de "
                                "shared/dependencies.json (licence et raison, relues en revue)")
            if "<" not in dep:
                failures.append(f"{path.relative_to(ROOT).as_posix()} : dépendance {dep} sans plafond de version "
                                "(« <MAJEURE suivante » : une version majeure se teste avant d'être prise)")
    total = 0
    for skill in sorted((ROOT / "skills").glob("*/SKILL.md")):
        front = skill.read_text(encoding="utf-8").split("---", 2)[1]
        match = re.search(r"^description:\s*(.*?)(?=^\w[\w-]*:|\Z)", front, re.M | re.S)
        size = len(re.sub(r"\s+", " ", match.group(1)).strip()) if match else 0
        total += size
        if size > MAX_DESCRIPTION:
            failures.append(f"{skill.parent.name} : description de {size} caractères sur {MAX_DESCRIPTION} "
                            "(chargée dans chaque session) ; le détail va dans le corps du SKILL.md")
    if total > MAX_DESCRIPTIONS:
        failures.append(f"descriptions des skills : {total} caractères sur {MAX_DESCRIPTIONS} (chargées dans chaque "
                        "session) ; raccourcissez-en avant d'ajouter un skill")
    elif total > MAX_DESCRIPTIONS * NEAR_BUDGET:
        notices.append(f"descriptions des skills : {total} caractères sur {MAX_DESCRIPTIONS}")


def _network_rules(failures: list) -> None:
    """Playwright seulement, aucun envoi ni téléchargement non maîtrisé, et guard_network() tient."""
    for path in sorted([*(ROOT / "skills").rglob("*"), *(ROOT / "src").rglob("*")]):
        if path.is_file() and path.suffix in {".md", ".py", ".json"}:
            if "puppeteer" in path.read_text(encoding="utf-8", errors="replace").lower():
                failures.append(f"{path.relative_to(ROOT)} : Puppeteer, utilisez Playwright")
    # Aucun envoi ni téléchargement non maîtrisé : pas de bibliothèque qui tire ses modèles d'une source non
    # épinglée (ModelScope...) ni d'extra MarkItDown qui envoie le contenu à un service ; un script de modèle
    # local ou de conversion filtre ses flux réseau.
    for path in sorted((ROOT / "skills").glob("*/scripts/*.py")):
        code = path.read_text(encoding="utf-8")
        header = re.search(r"^# /// script\n(.*?)^# ///", code, re.M | re.S)
        deps = header.group(1).lower() if header else ""
        where = path.relative_to(ROOT).as_posix()
        failures += [f"{where} : dépendance {dep} interdite (modèles téléchargés hors des sources épinglées)"
                     for dep in FORBIDDEN_DEPS if re.search(rf'"{re.escape(dep)}[\[<>=~!"]', deps)]
        failures += [f"{where} : extra markitdown[{extra}] interdit (contenu envoyé à un service)"
                     for extra in FORBIDDEN_EXTRAS if re.search(rf"markitdown\[[^\]]*\b{extra}\b", deps)]
        if re.search(r'"(faster-whisper|ctranslate2|markitdown|docling)', deps) \
                and "model_store.guard_network(" not in code:
            failures.append(f"{where} : bibliothèque de modèle ou de conversion sans model_store.guard_network()")
        # Aucun modèle téléchargé pendant un run : Docling lit le cache vérifié.
        if re.search(r'\["docling"\]|"--from", f?"docling', code) and ("--artifacts-path" not in code or "docling==" not in code):
            failures.append(f"{where} : Docling sans version épinglée ni --artifacts-path "
                            "(modèles téléchargés pendant le run)")
    # Et guard_network() tient.
    guard = ROOT / "skills" / "check-prerequisites" / "scripts" / "lib"  # copie unique de model_store.py
    probe = subprocess.run([sys.executable, "-I", "-c", NETWORK_PROBE, str(guard)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60,
                           env={**os.environ, "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"})
    if probe.stdout.strip() != "ok":
        failures.append(f"model_store.guard_network() ne filtre pas les flux : {(probe.stdout + probe.stderr).strip()[-300:]}")


OPTION = re.compile(r"""["'](--[a-z][a-z0-9-]*)["']""")
# Un script cité et ses arguments, jusqu'à la fin de la commande (ponctuation, guillemet, code inline).
COMMAND = re.compile(r"\b([a-z_0-9]+\.py)((?:[ \t]+(?:--?[a-z][a-z0-9-]*|[^\s;,()`\"'.:]+|\.[^\s;,()`\"']*|\[|\]|\|)+)*)")


def _command_rules(failures: list) -> None:
    """Option d'un script citée dans un agent, un SKILL.md, une référence ou un workflow : le script la connaît."""
    shared = {o for f in (ROOT / "shared" / "scripts").glob("*.py") for o in OPTION.findall(f.read_text(encoding="utf-8"))}
    known: dict[str, set[str]] = {}
    for script in (ROOT / "skills").glob("*/scripts/*.py"):
        lib = script.parent / "lib"
        code = script.read_text(encoding="utf-8") + "".join(f.read_text(encoding="utf-8") for f in lib.glob("*.py"))
        known.setdefault(script.name, set()).update(OPTION.findall(code))
    docs = [*sorted((ROOT / "src" / "agents").glob("*.md")), *sorted((ROOT / "skills").glob("*/SKILL.md")),
            *sorted((ROOT / "skills").glob("*/references/*.md")),
            *sorted((ROOT / "skills" / "decision-log" / "workflows").glob("*.json"))]
    for doc in docs:
        seen = set()
        for match in COMMAND.finditer(doc.read_text(encoding="utf-8")):
            script = match.group(1)
            args = re.split(r"\s(?:et|puis|ou|sinon)\s", match.group(2))[0]
            for option in re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", args):
                if script in known and option not in known[script] | shared and (script, option) not in seen:
                    seen.add((script, option))
                    failures.append(f"{doc.relative_to(ROOT).as_posix()} : {script} {option} inconnue du script")


# Doc pour les humains (AGENTS.md, section 7) : liens relatifs valides, pages courtes, tableau des agents et skills complet.
HUMAN_DOCS = ("README.md", "CONTRIBUTING.md", "AGENTS.md", "docs/**/*.md", "deploy/remote-mission/README.md",
              "deploy/remote-mission/docs/**/*.md")
DOC_LIMITS = {"README.md": 100}
DOC_PAGE_LIMIT = 200
DOC_TABLE = "docs/utiliser/agents-et-skills.md"
FENCE = re.compile(r"^(```|~~~).*?^\1", re.M | re.S)
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def doc_anchors(text: str) -> set[str]:
    """Ancres des titres d'une page Markdown, calculées comme GitHub (minuscules, ponctuation retirée,
    espaces en tirets, -1, -2... pour les doublons)."""
    anchors, seen = set(), {}
    for title in re.findall(r"^#{1,6}\s+(.+?)\s*#*$", FENCE.sub("", text), re.M):
        title = re.sub(r"`([^`]*)`", r"\1", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title))
        slug = re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        anchors.add(slug if not count else f"{slug}-{count}")
    return anchors


def _doc_rules(failures: list) -> None:
    pages = sorted({p for pattern in HUMAN_DOCS for p in ROOT.glob(pattern) if p.is_file()})
    anchors: dict[Path, set[str]] = {}
    for page in pages:
        rel = page.relative_to(ROOT).as_posix()
        text = page.read_text(encoding="utf-8")
        lines = text.count("\n")
        generated = text.startswith("<!-- Fichier généré")
        limit = DOC_LIMITS.get(rel, DOC_PAGE_LIMIT if rel.startswith("docs/") and not generated else None)
        if limit and lines > limit:
            failures.append(f"doc : {rel} fait {lines} lignes, {limit} au plus ; découpez-la en pages liées")
        body = re.sub(r"`[^`\n]*`", "", FENCE.sub("", text))
        for target in LINK.findall(body):
            if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):
                continue
            path, _, anchor = target.partition("#")
            dest = (page.parent / path).resolve() if path else page
            if not dest.exists():
                failures.append(f"doc : {rel} : lien vers {target}, fichier introuvable")
                continue
            if anchor and dest.suffix == ".md":
                if dest not in anchors:
                    anchors[dest] = doc_anchors(dest.read_text(encoding="utf-8"))
                if anchor not in anchors[dest]:
                    failures.append(f"doc : {rel} : lien vers {target}, ancre introuvable")
    table = (ROOT / DOC_TABLE).read_text(encoding="utf-8").split("\n## Skills et agents externes")[0]
    listed = set(re.findall(r"^\| `([a-z0-9-]+)` \|", table, re.M))
    expected = {p.name for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file()}
    expected |= set(contracts_lib.agent_contracts())
    for name in sorted(expected - listed):
        failures.append(f"doc : {name} absent de {DOC_TABLE} (une ligne par skill et par agent)")
    for name in sorted(listed - expected):
        failures.append(f"doc : {name} dans {DOC_TABLE} n'est ni un skill ni un agent")


def _remote_doc_rules(failures: list) -> None:
    """Missions à distance : schémas des pages identiques à leur source .mmd, chaque module cité dans l'architecture."""
    remote, pages = ROOT / "deploy/remote-mission", ROOT / "docs/missions-a-distance/architecture"
    sources = {p.read_text(encoding="utf-8").strip() for p in (remote / "docs").glob("*/*.mmd")}
    for page in sorted(pages.glob("*.md")):
        for block in re.findall(r"^```mermaid\n(.*?)\n```", page.read_text(encoding="utf-8"), re.M | re.S):
            if block.strip() not in sources:
                title = re.search(r'^title: "(.*)"', block, re.M)
                failures.append(f"doc : {page.relative_to(ROOT).as_posix()} : schéma « {title[1] if title else '?'} » différent de sa "
                                "source .mmd (deploy/remote-mission/docs) ; recopiez-la")
    overview = (pages / "README.md").read_text(encoding="utf-8")
    scripts = remote / "service/scripts"
    for module in sorted((scripts / "lib").rglob("*.py")):
        name = module.relative_to(scripts).as_posix()
        if f"{name}`" not in overview:
            failures.append(f"doc : {name} absent des composants de {pages.relative_to(ROOT).as_posix()}/README.md")


def check_rules() -> dict:
    """Règles mécaniques d'AGENTS.md, celles marquées « vérifiée »."""
    failures, notices = [], []
    contracts = contracts_lib.skill_contracts()
    _skill_md_rules(failures, notices)
    _skill_path_rules(failures, contracts)
    _single_source_rules(failures)
    _vault_rules(failures, contracts)
    _report_rules(failures, contracts)
    _neighbour_rules(failures, contracts)
    _agent_rules(failures, notices)
    _version_rules(failures)
    _ci_rules(failures)
    _dependency_rules(failures, notices)
    _network_rules(failures)
    _command_rules(failures)
    _doc_rules(failures)
    _remote_doc_rules(failures)
    return {"id": "regles", "skill": "tous", "ok": not failures, "failures": failures, "out": None,
            "notices": notices}


def check_agent_setups() -> dict:
    """Prépare chaque cas d'agent sans modèle (inputs copiés, setup lancé) : un cas que le code a rendu
    injouable (fichier rangé ailleurs, étape ajoutée au workflow) se voit ici, pas au prochain rejeu payant."""
    import cost  # tests/cost.py : même préparation que la mesure
    agent_cases = json.loads((TESTS / "agent-cases.json").read_text(encoding="utf-8"))["cases"]

    def prepare(case: dict) -> str | None:
        with tempfile.TemporaryDirectory() as work:
            try:
                cost.prepare(case, Path(work))
            except FileNotFoundError as error:
                return f"{case['id']} : fichier d'entrée introuvable ({error.filename})"
            except subprocess.CalledProcessError as error:
                report = (error.stdout or "") + (error.stderr or "")
                try:
                    detail = "; ".join(json.loads(report.strip().splitlines()[-1]).get("errors", []))
                except (ValueError, IndexError, AttributeError):
                    detail = report.strip()[-300:]
                step = next((p for p in error.cmd if p.endswith(".py")), "?")
                verb = error.cmd[error.cmd.index(step) + 1] if step != "?" and step.endswith("journal.py") else ""
                return f"{case['id']} : setup en échec ({Path(step).name} {verb}".rstrip() + f") : {detail}"
        return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count() or 1) as pool:
        failures = [f for f in pool.map(prepare, agent_cases) if f]
    return {"id": "cas-agent", "skill": "tous", "ok": not failures, "failures": failures, "out": None}


def run_case(case: dict, keep: bool) -> dict:
    out = Path(tempfile.mkdtemp(prefix=f"myskills-{case['id']}-"))
    failures: list[str] = []
    try:
        for step in case["steps"]:
            run_step(step, out, failures)
        check_outputs(case, out, failures)
    finally:
        if not keep:
            shutil.rmtree(out, ignore_errors=True)
    return {"id": case["id"], "skill": case["skill"], "ok": not failures,
            "failures": failures, "out": str(out) if keep else None}


def report_warnings(report) -> list[str]:
    """Avertissements d'un rapport, ceux de chaque résultat compris."""
    found = list(report.get("warnings", [])) if isinstance(report, dict) else []
    for result in (report.get("results", []) if isinstance(report, dict) else []):
        if isinstance(result, dict):
            found += [str(w) for w in result.get("warnings", [])]
    return found


def tool_ready(tool: str) -> bool:
    """Outil externe présent : draw.io Desktop là où export.py le cherche, sinon une commande du PATH."""
    if tool == "drawio":
        sys.path.insert(0, str(ROOT / "skills" / "diagram-export" / "scripts" / "lib"))
        import local_tools
        return bool(local_tools.drawio_binary())
    return bool(shutil.which(tool))


def model_ready(model: str) -> bool:
    """Modèle local complet et vérifié dans le cache (model_store du skill check-prerequisites)."""
    sys.path.insert(0, str(ROOT / "skills" / "check-prerequisites" / "scripts" / "lib"))
    import model_store
    try:
        return model_store.local_model(model) is not None
    except (KeyError, OSError):
        return False


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    # Règles de complétude de l'utilisateur (~/.myskills/regles.json) ignorées : résultats reproductibles.
    os.environ["MYSKILLS_REGLES"] = ""
    os.environ["MYSKILLS_ABAQUES"] = ""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="identifiants des cas, séparés par des virgules")
    parser.add_argument("--slow", action="store_true", help="lancer aussi les cas lents")
    parser.add_argument("--keep", action="store_true", help="garder les dossiers de sortie")
    parser.add_argument("--json", action="store_true", help="rapport JSON au lieu du bilan")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1,
                        help="cas lancés en même temps (1 : un par un)")
    args = parser.parse_args()

    cases = json.loads((TESTS / "cases.json").read_text(encoding="utf-8"))["cases"]
    only = set(args.only.split(",")) if args.only else None
    results, skipped = [], []
    for case_id, check in (("contrats", check_contracts), ("regles", check_rules),
                          ("cas-agent", check_agent_setups)):
        if only and case_id not in only:
            continue
        results.append(check())
        if not args.json:
            print(f"{'OK  ' if results[-1]['ok'] else 'ÉCHEC'} {case_id} (tous)", flush=True)
            for failure in results[-1]["failures"]:
                print(f"      - {failure}")
            for notice in results[-1].get("notices", []):
                print(f"      ! {notice}")
    selected, missing = [], {}
    for case in cases:
        if only and case["id"] not in only:
            continue
        if case.get("slow") and not args.slow and not only:
            skipped.append(case["id"])
            continue
        # Modèle local absent du cache vérifié : prérequis de la machine, pas un échec du skill. En CI, le cas
        # tourne quand même (doctor.py --prefetch l'a préparé, sinon il doit échouer).
        absent = [m for m in case.get("models", []) if not os.environ.get("CI") and not model_ready(m)]
        # Outil externe absent du poste (draw.io Desktop) : même traitement.
        absent += [f"outil {t}" for t in case.get("tools", []) if not os.environ.get("CI") and not tool_ready(t)]
        # Cas propre à un système (missions à distance : service Linux en conteneur, pwd, O_NOFOLLOW, bash).
        if case.get("platforms") and not sys.platform.startswith(tuple(case["platforms"])):
            absent.append(f"plateforme {sys.platform}")
        if absent:
            missing[case["id"]] = absent
            continue
        selected.append(case)
    # Les cas sont indépendants (dossier temporaire chacun) : on les lance en
    # parallèle et on affiche les résultats dans l'ordre de cases.json.
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(run_case, case, args.keep) for case in selected]
        for case, future in zip(selected, futures):
            results.append(future.result())
            if not args.json:
                mark = "OK  " if results[-1]["ok"] else "ÉCHEC"
                print(f"{mark} {case['id']} ({case['skill']})", flush=True)
                for failure in results[-1]["failures"]:
                    print(f"      - {failure}")
                if results[-1]["out"]:
                    print(f"      sortie : {results[-1]['out']}")

    passed = sum(r["ok"] for r in results)
    if args.json:
        print(json.dumps({"results": results, "skipped": skipped, "missing": missing}, ensure_ascii=False, indent=2))
    else:
        print(f"\n{passed}/{len(results)} cas réussis"
              + (f", {len(skipped)} lents ignorés (--slow) : {', '.join(skipped)}" if skipped else ""))
        for case_id, absent in missing.items():
            tools = [a for a in absent if a.startswith("outil ")]
            models = [a for a in absent if a not in tools]
            if models:
                print(f"prérequis manquant, {case_id} non lancé : modèle {', '.join(models)} absent du cache ; "
                      "préparez la machine avec uv run skills/check-prerequisites/scripts/doctor.py extraction --prefetch")
            if tools:
                print(f"prérequis manquant, {case_id} non lancé : {', '.join(tools)} absent ; "
                      "voir uv run skills/check-prerequisites/scripts/doctor.py")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
