"""Couches des sessions (lib/couches.py) : manifestes myskills et BMAD valides, manifeste fautif refusé avec
le chemin de l'erreur ; texte de démarrage de chaque couche (formulaire, reprise, description bornée) ;
règles shell de la couche à la place de celles de la configuration montée (autres règles gardées), dans
une copie en lecture seule, skills hors périmètre refusés ; skills d'une couche copy copiés dans le dossier
de la porte avec ses consignes ; couche project : rien de global, projet type posé et commité dans une mission
qui n'a pas le marqueur (fichiers de la mission gardés), version du dépôt gardée sinon ; hub : couches et natures proposées à la création, squelette de fichiers de BMAD, couche d'une
mission tirée de son topic (défaut : default_layer, sinon myskills), image et variables de la couche dans le
Deployment Kubernetes, couche inconnue refusée par check.

Usage : python couches.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import base64
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
import couches  # noqa: E402
import creation  # noqa: E402
import hub_server  # noqa: E402
import k8s_sessions  # noqa: E402

errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def check_manifests(temp: Path) -> tuple[dict, dict]:
    myskills, bmad = couches.load("myskills"), couches.load("bmad")
    expect("myskills : démarrage par l'agent d'orientation", myskills["kickoff"].get("agent") == "orientation")
    expect("bmad : agent par défaut d'OpenCode, skills et commandes du dépôt", "agent" not in bmad["kickoff"]
           and bmad["skills"]["mode"] == "project" and bmad["skills"]["marker"] == "_bmad")
    expect("bmad : pas de git ni de npx dans le shell", not any(c.split()[0] in ("git", "npx", "node") for c in bmad["shell"]))
    folder = temp / "layers"
    (folder / "faux").mkdir(parents=True)
    wrong = {**{k: v for k, v in json.loads(json.dumps(bmad)).items() if not k.startswith("_")}, "id": "faux"}
    wrong["shell"] = ["git status; rm -rf /"]
    wrong["skils"] = wrong.pop("skills")
    (folder / "faux" / "layer.json").write_text(json.dumps(wrong), encoding="utf-8")
    try:
        couches.load("faux", folder)
        expect("manifeste fautif accepté", False)
    except couches.LayerError as error:
        text = str(error)
        expect(f"manifeste fautif : erreurs imprécises ({text})", "shell/0" in text and "skills" in text)
    return myskills, bmad


def check_kickoff(myskills: dict, bmad: dict) -> None:
    info = {"title": "Portail  sinistres", "nature": "revue", "project": "archi/portail", "user": "alice",
            "description": "x" * 600}
    text = couches.kickoff_text(myskills, info)
    expect("myskills : formulaire repris (nature en minuscule, titre normalisé)",
           "« Portail sinistres », revue de dossier d'architecture, projet GitLab archi/portail" in text
           and "Oriente-moi" in text and "Déposer" in text)
    expect("description bornée à 500 caractères", "x" * 500 in text and "x" * 501 not in text)
    expect("rythme sans objet pour une autre nature", "Rythme choisi" not in couches.kickoff_text(myskills, {**info, "pace": "semi-auto"}))
    tender = {**info, "nature": "avant-vente", "description": ""}
    text = couches.kickoff_text(myskills, {**tender, "pace": "semi-auto"})
    expect("rythme semi-automatique absent du premier message", "Rythme choisi" in text and "arrêts prévus" in text)
    expect("rythme automatique sans --stops aucun", "--stops aucun" in couches.kickoff_text(myskills, {**tender, "pace": "auto"}))
    expect("rythme pas à pas, inconnu ou repris : rien d'ajouté", all("Rythme choisi" not in couches.kickoff_text(myskills, i) for i in (
        {**tender, "pace": "pas-a-pas"}, {**tender, "pace": "turbo"}, {**tender, "pace": "auto", "resume": True})))
    text = couches.kickoff_text(bmad, {"title": "Appli", "nature": "produit", "project": "produit/appli", "user": "bob"})
    expect("bmad : démarrage par le skill bmad, sans description", "skill bmad :" in text and "projet BMAD" in text and "bmad-help" not in text
           and "produit (brief" in text and "Description donnée" not in text)
    text = couches.kickoff_text(bmad, {"resume": True, "title": "Appli", "nature": "produit"})
    expect("bmad : reprise", text.startswith("Reprise de la mission « Appli »") and "skill bmad " in text)


def check_gate(temp: Path, bmad: dict) -> None:
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    mounted = temp / "opencode.json"
    mounted.write_text(json.dumps({"model": {"providerID": "litellm"}, "permissions": [
        {"action": "edit", "resource": "*", "effect": "allow"}, {"action": "shell", "resource": "*", "effect": "allow"},
        {"action": "shell", "resource": "git *", "effect": "allow"}]}), encoding="utf-8")
    porte = temp / "porte"
    porte.mkdir()
    env = {"OPENCODE_CONFIG": str(mounted)}
    entry.apply_layer(env, porte, bmad)
    copy = json.loads(Path(env["OPENCODE_CONFIG"]).read_text(encoding="utf-8"))
    shell = [(r["resource"], r["effect"]) for r in copy["permissions"] if r["action"] == "shell"]
    expect(f"règles shell de la couche non appliquées ({shell})",
           shell[0] == ("*", "deny") and ("git *", "allow") not in shell and ("uv run *", "allow") in shell
           and {"action": "edit", "resource": "*", "effect": "allow"} in copy["permissions"]
           and copy["model"] == {"providerID": "litellm"})
    last = {}
    for resource, effect in shell:
        last[resource] = effect
    expect(f"commandes de lecture communes absentes ou mal ordonnées ({shell[-3:]})",
           last.get("grep *") == "allow" and last.get("find *") == "allow" and last.get("find * -exec*") == "deny"
           and shell.index(("find * -exec*", "deny")) > shell.index(("find *", "allow")))
    denied = {r["resource"] for r in copy["permissions"] if r["action"] == "skill" and r["effect"] == "deny"}
    expect(f"bmad : skills d'implémentation non refusés ({sorted(denied)[:3]})",
           {"bmad-build", "bmad-agent-dev", "bmad-code-review"} <= denied and "bmad-prd" not in denied)
    expect("configuration copiée hors du fichier monté, en lecture seule pour l'agent",
           Path(env["OPENCODE_CONFIG"]).parent == porte and not Path(env["OPENCODE_CONFIG"]).stat().st_mode & 0o022
           and "git *" in mounted.read_text(encoding="utf-8"))

    source = temp / "bmad-skills"
    (source / "bmad" / "scripts").mkdir(parents=True)
    (source / "bmad" / "SKILL.md").write_text("---\nname: bmad\n---\n", encoding="utf-8")
    (source / "bmad" / "scripts" / "aide.py").write_text("print(1)\n", encoding="utf-8")
    (source / "pas-un-skill").mkdir()
    (source / "bmad-build").mkdir()
    (source / "bmad-build" / "SKILL.md").write_text("---\nname: bmad-build\n---\n", encoding="utf-8")
    layer = {**bmad, "skills": {"mode": "copy", "path": str(source), "exclude": ["bmad-build"]}}
    env = {}
    entry.install_skills(env, porte, layer)
    config = Path(env.get("OPENCODE_CONFIG_DIR", "/absent"))
    expect("bmad : skills copiés dans le dossier de la porte, implémentation exclue",
           (config / "skills" / "bmad" / "scripts" / "aide.py").is_file() and not (config / "skills" / "pas-un-skill").exists()
           and not (config / "skills" / "bmad-build").exists())
    rules = (config / "AGENTS.md").read_text(encoding="utf-8") if (config / "AGENTS.md").is_file() else ""
    expect("bmad : consignes de la couche (pas de git)", "projet BMAD" in rules and "Pas de git" in rules)
    expect("bmad : configuration en lecture seule pour l'agent",
           all(not (p.stat().st_mode & 0o022) for p in [config, *config.rglob("*")]))
    env = {}
    (temp / "porte-projet").mkdir()
    entry.install_skills(env, temp / "porte-projet", bmad)
    config = Path(env.get("OPENCODE_CONFIG_DIR", "/absent"))
    expect("bmad (project) : aucun skill global, qui passerait devant ceux du dépôt",
           (config / "AGENTS.md").is_file() and not (config / "skills").exists())
    check_seed(entry, temp, bmad)


def check_seed(entry, temp: Path, bmad: dict) -> None:
    seed = temp / "projet-type"
    for name, text in {"_bmad/config.toml": '[core]\nproject_name = "{project}"\noutput = "{project-root}/x"\n',
                       ".agents/skills/bmad/SKILL.md": "---\nname: bmad\n---\nimage\n",
                       "skills-lock.json": "{}\n", "README.md": "readme de l'image {project}\n"}.items():
        (seed / name).parent.mkdir(parents=True, exist_ok=True)
        (seed / name).write_text(text, encoding="utf-8")
    layer = {**bmad, "skills": {**bmad["skills"], "seed": str(seed)}}
    work, state = temp / "m" / "mission", temp / "m-etat"
    work.mkdir(parents=True)
    (work / "README.md").write_text("readme de la mission\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "init", "-q"], cwd=work, check=True)
    subprocess.run(["git", "add", "-A"], cwd=work, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], cwd=work, check=True)
    (work / ".git").rename(state)
    repo = entry.Repo(work, state, "session/alice", "")
    previous = os.environ.get("MISSION_REPO")
    os.environ["MISSION_REPO"] = "https://gitlab.exemple/equipe/portail-sinistres.git"
    try:
        seeded = entry.seed_project(repo, layer)
    finally:
        os.environ.pop("MISSION_REPO") if previous is None else os.environ.__setitem__("MISSION_REPO", previous)
    expect("bmad : projet type non posé", seeded is True)
    expect("bmad : {project} non rempli dans _bmad/config.toml (fill)",
           (work / "_bmad" / "config.toml").read_text(encoding="utf-8")
           == '[core]\nproject_name = "portail-sinistres"\noutput = "{project-root}/x"\n')
    expect("bmad : projet type incomplet ou fichier de la mission écrasé",
           (work / ".agents" / "skills" / "bmad" / "SKILL.md").is_file() and (work / "skills-lock.json").is_file()
           and (work / "README.md").read_text(encoding="utf-8") == "readme de la mission\n")
    log = repo.run("log", "--format=%s", "-1").stdout
    status = repo.run("status", "--porcelain").stdout
    expect(f"bmad : projet type non commité ({log.strip()} / {status!r})",
           "méthode BMAD Method 7.1.0 installée" in log and not status.strip())
    (work / ".agents" / "skills" / "bmad" / "SKILL.md").write_text("version du dépôt\n", encoding="utf-8")
    expect("bmad : version du dépôt écrasée", entry.seed_project(repo, layer) is False
           and (work / ".agents" / "skills" / "bmad" / "SKILL.md").read_text(encoding="utf-8") == "version du dépôt\n")


def check_hub(temp: Path) -> None:
    config = {"layers": {"myskills": {}, "bmad": {"image": "registre/bmad:1", "session_env": {"X": "1"}}},
              "discovery": {"topic": "myskills-mission"}}
    groups = creation.choices(config)
    expect(f"création : couches et natures ({groups})", [g[0] for g in groups] == ["myskills", "bmad"]
           and ("bmad/produit", "Produit (brief, PRD, UX, architecture, plan de tests)") in groups[1][2])
    files = {f["file_path"]: base64.b64decode(f["content"]).decode() for f in
             creation.skeleton("produit", "Appli mobile", couches.load("bmad"), "Refonte de l'appli")}
    expect(f"squelette BMAD ({sorted(files)})", sorted(files) == ["README.md", "documents/.gitkeep"]
           and files["README.md"].startswith("# Appli mobile\n\nRefonte de l'appli"))
    expect("couche d'une mission : topic couche-bmad", couches.of_topics(config, ["myskills-mission", "couche-bmad"]) == "bmad")
    expect("couche d'une mission sans topic : la première de layers", couches.of_topics(config, ["myskills-mission"]) == "myskills")
    expect("couche inconnue ignorée", couches.of_topics(config, ["couche-autre"]) == "myskills")
    expect("ordre alphabétique de Helm : myskills reste la couche par défaut",
           couches.of_topics({"layers": {"bmad": {}, "myskills": {}}}, []) == "myskills")
    expect("default_layer : couche des missions sans topic",
           couches.of_topics({"layers": {"bmad": {}, "myskills": {}}, "default_layer": "bmad"}, []) == "bmad")
    expect("sans layers : myskills", couches.of_topics({}, ["couche-bmad"]) == "myskills"
           and list(couches.configured({})) == ["myskills"])

    os.environ["HUB_SECRET"] = "secret-de-test"
    hub_config = json.loads((SKILLS.parent / "deploy" / "remote-mission" / "hub.example.json").read_text(encoding="utf-8"))
    hub_config["hub"]["backend"] = {"kind": "kubernetes", "image": "registre/myskills:1", "namespace": "m",
                                    "session_env": {"OPENCODE_CONFIG": "/etc/myskills/opencode.json"}}
    hub_config["layers"] = config["layers"]
    hub_config.setdefault("missions", {})
    expect(f"configuration à deux couches refusée ({hub_server.check(hub_config, temp)})", hub_server.check(hub_config, temp) == [])
    hub = hub_server.Hub(hub_config, temp)
    backend = hub.backend
    expect("backend kubernetes", isinstance(backend, k8s_sessions.KubeBackend))
    made = dict(backend.resources("produit/appli", "alice", "a" * 32, "https://gitlab.exemple.local/produit/appli.git",
                                  "main", 1, hub.layers["bmad"]))
    pod = made["deployments"]["spec"]["template"]["spec"]["containers"][0]
    env = {v["name"]: v.get("value") for v in pod["env"]}
    expect(f"session BMAD : image et variables de la couche ({pod['image']})",
           pod["image"] == "registre/bmad:1" and env.get("X") == "1" and env.get("OPENCODE_CONFIG") == "/etc/myskills/opencode.json"
           and made["deployments"]["metadata"]["annotations"].get("myskills/layer") == "bmad")
    made = dict(backend.resources("archi/portail", "alice", "b" * 32, "x", "main", 1, hub.layers["myskills"]))
    expect("session myskills : image du backend", made["deployments"]["spec"]["template"]["spec"]["containers"][0]["image"]
           == "registre/myskills:1")
    hub_config["layers"] = {"myskills": {}, "autre": {"image": "x"}}
    hub_config["default_layer"] = "bmad"
    hub_config["missions"] = {"archi/portail": {"repo": "https://gitlab.exemple.local/archi/portail.git", "layer": "bmad"}}
    found = hub_server.check(hub_config, temp)
    expect(f"couche sans manifeste ou absente de layers acceptée ({found})",
           any("layers/autre" in e for e in found) and any("missions/archi/portail/layer" in e for e in found)
           and any(e.startswith("default_layer") for e in found))


def check_images() -> None:
    """Chaque dossier de layers/ : manifeste valide et cible du Dockerfile qui se présente sous ce nom à la porte."""
    docker = (SKILLS.parent / "deploy" / "remote-mission" / "Dockerfile").read_text(encoding="utf-8")
    for path in sorted(couches.LAYERS.glob("*/layer.json")):
        name = path.parent.name
        try:
            couches.load(name)
        except couches.LayerError as error:
            errors.append(str(error))
        target = docker.partition(f"FROM base AS {name}\n")[2].partition("\nFROM ")[0]
        expect(f"couche {name} : cible « FROM base AS {name} » avec SESSION_LAYER={name} absente du Dockerfile", f"SESSION_LAYER={name}" in target)


def check_dev(temp: Path) -> None:
    """Dev local à deux méthodes : hub.json de compose valide, une session par couche (backend static), topics
    de la création gardés par le GitLab simulé."""
    dev = SKILLS.parent / "deploy" / "remote-mission" / "dev"
    config = json.loads((dev / "hub.json").read_text(encoding="utf-8"))
    os.environ.setdefault("HUB_SECRET", "secret-de-test")
    found = [e for e in hub_server.check(config, temp / "dev") if "introuvable" not in e]  # dépôts du volume compose
    expect(f"dev/hub.json refusé ({found})", found == [])
    config["workdir"] = str(temp / "dev" / "hub")  # /home/myskills/hub du conteneur compose : hors d'atteinte en CI
    hub = hub_server.Hub(config, temp / "dev")
    records = {name: hub.backend.open(name, "dev", name.replace("-", "") * 4, mission["repo"], "main",
                                      hub.layers[mission["layer"]]) for name, mission in config["missions"].items()}
    urls = {name: hub.backend.upstream(record)["url"] for name, record in records.items()}
    expect(f"dev : une session par couche ({urls})", urls == {"demo": "http://session:8080", "demo-bmad": "http://session-bmad:8080"})
    compose = (dev / "compose.yaml").read_text(encoding="utf-8")
    expect("compose : session BMAD (cible bmad, mission demo-bmad)", "session-bmad:" in compose and "target: bmad" in compose
           and "/depot/demo-bmad.git" in compose)
    k8s = (dev / "k8s" / "demarrer.sh").read_text(encoding="utf-8")
    expect("dev Kubernetes : image BMAD construite et chargée", "--target $couche" in k8s and "layers.$couche.image=myskills/session-$couche:dev" in k8s)
    depots = temp / "depots"
    os.environ["DEV_DEPOTS"] = str(depots)
    try:
        spec = importlib.util.spec_from_file_location("gitlab_simule", dev / "gitlab_simule.py")
        simule = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(simule)
    finally:
        os.environ.pop("DEV_DEPOTS")
    for name, info in {"archi/ancien": {"name": "ancien"}, "archi/appli": {"name": "appli",
                       "topics": ["myskills-mission", "couche-bmad"]}}.items():
        (depots / f"{name}.git").mkdir(parents=True)
        (depots / f"{name}.git" / simule.META).write_text(json.dumps(info), encoding="utf-8")
    topics = {p["path_with_namespace"]: p["topics"] for p in simule.projects()}
    expect(f"GitLab simulé : topics de la création perdus ({topics})",
           topics == {"archi/ancien": ["myskills-mission"], "archi/appli": ["myskills-mission", "couche-bmad"]})


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-couches-") as temp:
        myskills, bmad = check_manifests(Path(temp))
        check_kickoff(myskills, bmad)
        check_gate(Path(temp), bmad)
        check_hub(Path(temp))
        check_images()
        check_dev(Path(temp))
    print(json.dumps({"checks": "couches", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
