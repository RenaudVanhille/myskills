"""Photos d'étape d'une session (lib/photos.py, session_entry.py) : historique de la porte, demandes de l'agent.

Photo prise avec ou sans changement (commit vide), marquée et listée la plus récente d'abord ; demandes
déposées par workspace.photo_request (validation, photo) lues puis retirées, lien symbolique, fichier trop
gros, JSON invalide et type inconnu ignorés, sans lire leur cible ; retour à une photo : état courant
gardé, fichiers ajoutés depuis retirés, fichiers changés ou retirés remis, commit « retour », photo
inconnue refusée ; consignes de la session : shell sans rm ni python, photo par mission.py.

Usage : python photos.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(0, str(SKILLS / "mission-workspace" / "scripts" / "lib"))
import photos  # noqa: E402
import workspace  # noqa: E402

errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def gate_module():
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(temp: Path) -> None:
    entry = gate_module()
    work, state = temp / "mission", temp / "etat"
    work.mkdir()
    (work / "mission.json").write_text('{"name": "M"}', encoding="utf-8")
    (work / "a.md").write_text("a1", encoding="utf-8")
    (work / "b.md").write_text("b1", encoding="utf-8")
    repo = entry.Repo(work, state, "session/test")
    repo.run("init", "--quiet")
    repo.run("symbolic-ref", "HEAD", "refs/heads/session/test")
    repo.ready.set()
    repo.commit("copie")

    first = photos.take(repo, "photo : avant architecture", "photo")
    expect("photo sans changement : commit vide pris", first == repo.head())
    (work / "a.md").write_text("a2", encoding="utf-8")
    (work / "c.md").write_text("c", encoding="utf-8")
    (work / "b.md").unlink()

    inbox = temp / "home" / ".myskills-photos"
    inbox.mkdir(parents=True)
    os.environ[workspace.PHOTO_INBOX] = str(inbox)
    expect("demande de validation déposée", workspace.photo_request("valide(exigences): exigences relues", "validation"))
    expect("type de demande inconnu refusé", not workspace.photo_request("x", "retour"))
    secret = temp / "secret.json"
    secret.write_text(json.dumps({"kind": "photo", "label": "fuite"}), encoding="utf-8")
    (inbox / "1-1.json").symlink_to(secret)
    (inbox / "2-1.json").write_text("{", encoding="utf-8")
    (inbox / "3-1.json").write_text(json.dumps({"kind": "photo", "label": "x" * 3000}), encoding="utf-8")
    (inbox / "4-1.json").write_text(json.dumps({"kind": "retour", "label": "y"}), encoding="utf-8")
    found = photos.requests(inbox)
    expect(f"demandes lues : validation seule ({found})", found == [("validation", "valide(exigences): exigences relues")])
    expect("demandes retirées une fois lues, cible du lien intacte", not list(inbox.iterdir()) and secret.is_file())
    expect("dossier de demandes en lien symbolique ignoré",
           (temp / "lien").symlink_to(inbox) or photos.requests(temp / "lien") == [])
    for kind, message in found:
        photos.take(repo, message, kind)

    listed = photos.listing(repo)
    expect(f"photos listées, la plus récente d'abord ({listed})",
           [(p["kind"], p["label"]) for p in listed] == [("validation", "Étape exigences validée : exigences relues"),
                                                          ("photo", "avant architecture")])
    expect("commit de sauvegarde automatique hors des photos", all(p["label"] != "session : copie" for p in listed))

    try:
        photos.restore(repo, "0" * 40)
        errors.append("photo inconnue acceptée")
    except ValueError:
        pass
    (work / "d.md").write_text("d", encoding="utf-8")  # changement pas encore validé : gardé avant le retour
    photo, changed = photos.restore(repo, first)
    expect("retour : fichiers remis comme dans la photo",
           (work / "a.md").read_text(encoding="utf-8") == "a1" and (work / "b.md").is_file()
           and not (work / "c.md").exists() and not (work / "d.md").exists())
    expect(f"retour : fichiers changés signalés ({changed})",
           dict(changed) == {"a.md": "change", "b.md": "add", "c.md": "unlink", "d.md": "unlink"})
    listed = photos.listing(repo)
    expect("retour : commit marqué, état d'avant gardé dans l'historique",
           listed[0]["kind"] == "retour" and listed[0]["label"] == "retour à la photo « avant architecture »"
           and "d.md" in repo.run("show", "--name-only", "--format=", "HEAD~1").stdout)
    expect("retour : rien à valider ensuite", not repo.run("status", "--porcelain").stdout.strip())

    rules = entry.couches.rules(entry.current_layer())
    expect("consignes : photo par mission.py, retour par le bouton",
           "mission.py photo" in rules and "bouton Photos" in rules)
    expect("consignes : rm et python refusés, format non couvert par la bibliothèque standard",
           "`rm`" in rules and "`python`" in rules and "bibliothèque standard" in rules)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-photos-") as temp:
        check(Path(temp))
    print(json.dumps({"checks": "photos", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
