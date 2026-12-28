"""Fichiers d'une session : aucun lien suivi entre le contrôle et la lecture (lib/fichiers.py).

L'agent écrit dans la mission pendant que la porte la lit. Le fichier, un dossier du chemin ou le dossier de dépôt
devient un lien vers un secret juste avant l'ouverture : refusé, jamais lu ni écrit hors de la mission. Puis une
course réelle : un fil échange sans arrêt un dossier et un lien pendant des lectures et des dépôts.

Usage : python fichiers_course.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts" / "lib"))
import fichiers  # noqa: E402
import vault_nav  # noqa: E402
from fichiers import Files, FilesError  # noqa: E402

errors: list[str] = []
SECRET = b"jeton de la porte"


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def swapped(call, name: str, swap) -> object:
    """Lance call ; juste avant l'ouverture de name, l'agent fait swap. Résultat, ou code du refus."""
    real, done = os.open, []

    def hooked(path, *args, **kwargs):
        if not done and path == name and kwargs.get("dir_fd") is not None:
            done.append(True)
            swap()
        return real(path, *args, **kwargs)
    fichiers.os.open = hooked
    try:
        return call()
    except FilesError as error:
        return error.code
    finally:
        fichiers.os.open = real
        expect(f"échange non joué ({name})", bool(done))


def link(place: Path, target: Path) -> None:
    place.rename(place.with_name(place.name + ".vrai"))
    place.symlink_to(target)


def back(place: Path) -> None:
    place.unlink()
    place.with_name(place.name + ".vrai").rename(place)


def put(step, place: Path) -> None:
    """Rejoue step tant que le dépôt recrée le dossier entre-temps."""
    while True:
        try:
            return step()
        except OSError:
            shutil.rmtree(place, ignore_errors=True)


def check(temp: Path) -> None:
    work, outside = temp / "mission", temp / "porte"
    (work / "notes").mkdir(parents=True)
    (work / "documents").mkdir()
    outside.mkdir()
    (outside / "a.md").write_bytes(SECRET)
    (work / "notes" / "a.md").write_text("# A", encoding="utf-8")
    (work / "mission.json").write_text('{"name": "portail"}', encoding="utf-8")
    files = Files(work)
    note, notes, docs = work / "notes" / "a.md", work / "notes", work / "documents"

    expect("lecture ordinaire", files.read("notes/a.md")[0] == b"# A" and files.mission() == {"name": "portail"})
    expect("fichier devenu lien avant l'ouverture",
           swapped(lambda: files.read("notes/a.md")[0], "a.md", lambda: link(note, outside / "a.md")) == 403)
    back(note)
    expect("dossier devenu lien avant l'ouverture",
           swapped(lambda: files.read("notes/a.md")[0], "notes", lambda: link(notes, outside)) == 403)
    back(notes)
    expect("note devenue lien lue par le vault",
           swapped(lambda: vault_nav.read(files, "notes/a.md"), "a.md", lambda: link(note, outside / "a.md")) is None)
    back(note)
    expect("mission.json devenu lien",
           swapped(files.mission, "mission.json", lambda: link(work / "mission.json", outside / "a.md")) == {})
    back(work / "mission.json")
    expect("dépôt dans un dossier devenu lien",
           swapped(lambda: files.store("b.md", "", io.BytesIO(b"x"), 1, 10), "documents", lambda: link(docs, outside)) == 403)
    back(docs)
    os.mkfifo(work / "tube")
    for rel, code in (("notes", 404), ("tube", 404), ("absent/a.md", 404), ("../porte/a.md", 400)):
        try:
            files.data(rel)
            expect(f"{rel} lu", False)
        except FilesError as error:
            expect(f"{rel} : {error.code} au lieu de {code}", error.code == code)
    path = files.store("c.md", "lot/un", io.BytesIO(b"xyz"), 3, 10)
    expect(f"dépôt dans des dossiers créés ({path})", path == "documents/lot/un/c.md" and (work / path).read_bytes() == b"xyz")
    try:
        files.store("d.md", "", io.BytesIO(b"x"), 3, 10)
        expect("envoi interrompu accepté", False)
    except FilesError:
        expect("envoi interrompu : reste sur le disque", sorted(p.name for p in docs.iterdir()) == ["lot"])

    stop, swaps = threading.Event(), []

    def agent() -> None:
        while not stop.is_set():
            for place in (notes, docs):
                kept = place.with_name(place.name + ".vrai")
                place.rename(kept)
                put(lambda: place.symlink_to(outside), place)
                place.unlink()
                put(lambda: kept.rename(place), place)
                swaps.append(1)
    thread, before = threading.Thread(target=agent), len(os.listdir("/dev/fd"))
    thread.start()
    leaked, end = 0, time.monotonic() + 1.5
    while time.monotonic() < end:
        for call in (lambda: files.data("notes/a.md"), lambda: files.store("e.md", "", io.BytesIO(b"x"), 1, 10)):
            try:
                leaked += call() == SECRET
            except (FilesError, OSError):
                pass
    stop.set()
    thread.join()
    expect(f"course : {len(swaps)} échanges seulement", len(swaps) > 100)
    expect(f"course : secret lu {leaked} fois", not leaked)
    expect("course : fichier déposé hors de la mission", sorted(p.name for p in outside.iterdir()) == ["a.md"])
    expect("descripteurs laissés ouverts", len(os.listdir("/dev/fd")) <= before)


with tempfile.TemporaryDirectory(prefix="myskills-course-") as name:
    check(Path(name))
print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
sys.exit(1 if errors else 0)
