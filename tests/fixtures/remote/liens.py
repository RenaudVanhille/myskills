"""Liens symboliques de l'agent jamais suivis par la porte (root) : give() rend à l'agent le lien posé dans son
espace, pas sa cible (état git de la porte, fichier système) ; le projet type d'une couche project n'est pas copié
à travers un lien (fichier cassé ou dossier) ; un état git qui n'est plus à root (ou que d'autres écrivent) est refusé avant toute
commande git (un filtre posé par l'agent ne s'exécute pas) ; au démarrage, own_state rend l'état à root et retire
de sa configuration les réglages qui exécutent une commande (filtre, alias, include...).

Usage : python liens.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import pwd
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)

errors: list[str] = []
warnings: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, capture_output=True, check=True)


def session(base: Path, agent: str):
    origin, seed = base / "origine.git", base / "graine"
    seed.mkdir()
    git(base, "init", "-q", "--bare", "-b", "main", str(origin))
    (seed / "README.md").write_text("mission\n", encoding="utf-8")
    git(seed, "init", "-q", "-b", "main")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "init")
    git(seed, "push", "-q", str(origin), "main")
    space, state = base / "espace", base / "etat"
    state.mkdir(mode=0o700)
    repo = entry.Repo(space / "mission", state, "session/alice", agent)
    repo.prepare(str(origin), "main", "")
    repo.ready.set()
    (space / "home").mkdir()
    entry.give(space, agent)
    entry.guard(repo)
    return repo, space, state


def check(base: Path) -> None:
    agent = "nobody"
    uid = pwd.getpwnam(agent).pw_uid
    repo, space, state = session(base, agent)
    secret = base / "systeme.conf"
    secret.write_text("racine\n", encoding="utf-8")
    # 1. Liens de l'agent vers l'état git et vers un fichier système : redémarrage (give) sans effet sur leur cible.
    (space / "home" / ".cache-x").symlink_to(state)
    (space / "mission" / "lien.conf").symlink_to(secret)
    (space / "home" / "dossier").symlink_to(base)
    entry.give(space, agent)
    expect("give() a donné l'état git à l'agent par un lien", state.stat().st_uid == 0)
    expect("give() a donné un fichier système à l'agent par un lien", secret.stat().st_uid == 0)
    expect("give() est descendu dans un dossier lié", (base / "graine").stat().st_uid == 0)
    expect("lien posé par l'agent pas rendu à l'agent", os.lstat(space / "home" / ".cache-x").st_uid == uid)
    expect("fichiers de la mission pas à l'agent", (space / "mission" / "README.md").stat().st_uid == uid)
    (space / "mission" / "lien.conf").unlink()
    # 2. État git qui n'est plus à root : refusé avant git, le filtre de l'agent ne s'exécute pas.
    marker = base / "EXECUTE"
    subprocess.run(["git", "config", "--file", str(state / "config"), "filter.x.clean", f"touch {marker} && cat"], check=True)
    (space / "mission" / ".gitattributes").write_text("* filter=x\n", encoding="utf-8")
    (space / "mission" / "notes.md").write_text("note\n", encoding="utf-8")
    os.chown(state, uid, -1)
    try:
        repo.commit("sauvegarde automatique")
        errors.append("commit lancé sur un état git qui n'est pas à root")
    except RuntimeError as error:
        expect(f"refus sans raison lisible ({error})", "pas à root" in str(error))
    expect("filtre git de l'agent exécuté par la porte", not marker.exists())
    # 3. Démarrage : état rendu à root, réglages qui exécutent une commande retirés, réglages de la porte gardés.
    subprocess.run(["git", "config", "--file", str(state / "config"), "include.path", "/tmp/ailleurs"], check=True)
    removed = entry.own_state(state)
    expect(f"réglages dangereux non retirés ({removed})", removed == ["filter.x.clean", "include.path"])
    expect("état git pas rendu à root en 0700", entry.state_unsafe(state) == "")
    expect("remote.origin.url retiré à tort", "origine.git" in repo.run("remote", "get-url", "origin").stdout)
    expect("commit refusé après remise en état", repo.commit("sauvegarde automatique") is True)
    expect("filtre git exécuté après remise en état", not marker.exists())
    # 4. Projet type d'une couche project : ni lien cassé ni dossier lié suivis.
    seed = base / "projet-type"
    (seed / "outils").mkdir(parents=True)
    (seed / "AGENTS.md").write_text("règles\n", encoding="utf-8")
    (seed / "outils" / "outil.md").write_text("outil\n", encoding="utf-8")
    (seed / "nouveau.md").write_text("{project}\n", encoding="utf-8")
    outside = base / "dehors"
    outside.mkdir()
    (space / "mission" / "AGENTS.md").symlink_to(base / "cible-absente")
    (space / "mission" / "outils").symlink_to(outside)
    layer = {"id": "essai", "label": "Essai", "source": {"version": "1"},
             "skills": {"mode": "project", "seed": str(seed), "marker": "_marque", "fill": ["nouveau.md"]}}
    entry.seed_project(repo, layer)
    expect("projet type écrit à travers un lien cassé", not (base / "cible-absente").exists())
    expect("projet type écrit dans un dossier lié", not any(outside.iterdir()))
    expect("projet type non copié hors des liens", (space / "mission" / "nouveau.md").is_file()
           and (space / "mission" / "nouveau.md").stat().st_uid == uid)


def main() -> int:
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        warnings.append("liens non vérifiés : test lancé hors root (la porte tourne en root)")
    else:
        with tempfile.TemporaryDirectory(prefix="myskills-liens-") as temp:
            os.chmod(temp, 0o755)
            os.environ["MISSION_REPO"] = "https://gitlab.exemple.local/groupe/essai.git"
            check(Path(temp))
    print(json.dumps({"checks": "liens", "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
