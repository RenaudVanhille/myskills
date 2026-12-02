"""Photos d'étape d'une session : états nommés de la mission, pour y revenir en cas de problème.

Une photo est un commit de l'historique de la porte (GIT_STATE, hors de portée de l'agent) marqué par le
pied « Myskills-Photo: photo|validation|retour » : vide si rien n'a changé, publié vers GitLab comme les
autres commits. Elle est prise par le bouton « Prendre une photo » de la page des fichiers, ou demandée
par un script de l'agent (journal.py à chaque validation d'étape, mission.py photo à la demande de
l'utilisateur) : la mission n'a pas de .git dans une session, le script dépose une demande dans le
dossier INBOX_ENV (workspace.photo_request, skill mission-workspace), que la porte lit sans suivre de lien.
« Revenir à cette photo » remet les fichiers suivis de la mission dans l'état de la photo, par un nouveau
commit (l'historique n'est jamais réécrit : un retour se défait), refusé tant que l'agent travaille.
Bibliothèque standard seulement.
"""

import json
import os
import re
import stat

TRAILER = "Myskills-Photo"
KINDS = ("photo", "validation", "retour")
INBOX_ENV = "MYSKILLS_PHOTO_INBOX"  # même nom que workspace.PHOTO_INBOX
REQUEST = re.compile(r"^\d{1,25}-\d{1,10}\.json$")
SHA = re.compile(r"^[0-9a-f]{40}$")
MAX_REQUEST = 2048
MAX_PER_PASS = 20
LIMIT = 200


def clean(text: str, size: int = 120) -> str:
    """Une ligne, sans caractère de contrôle, bornée."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:size]


def shown(message: str) -> str:
    """Nom lisible d'une photo d'après son message de commit : « photo : X » donne X, « valide(étape): X »
    donne « Étape ÉTAPE validée : X »."""
    text = clean(message, 200)
    step = re.match(r"^valide\(([^)]{1,60})\):\s*(.*)$", text)
    if step:
        return f"Étape {step.group(1)} validée" + (f" : {step.group(2)}" if step.group(2) else "")
    return re.sub(r"^photo\s?:\s*", "", text) or text


def take(repo, message: str, kind: str = "photo") -> str:
    """Prend une photo (commit de tout ce qui a changé, vide sinon) sous le verrou du dépôt ; rend son identifiant."""
    if kind not in KINDS:
        raise ValueError(f"type de photo inconnu : {kind}")
    with repo.lock:
        return _take(repo, message, kind)


def _take(repo, message: str, kind: str) -> str:
    name, email = repo.author
    repo.run("add", "-A")
    repo.run("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "--quiet", "--allow-empty",
             "-m", clean(message, 200) or "photo", "--trailer", f"{TRAILER}: {kind}")
    return repo.head()


def listing(repo, limit: int = LIMIT) -> list[dict]:
    """Photos de la branche de la session, la plus récente d'abord : id, date (s), nom, type."""
    out = repo.run("log", "-n", "2000", f"--format=%H%x1f%ct%x1f%s%x1f%(trailers:key={TRAILER},valueonly,separator=,)%x1e",
                   "HEAD", check=False).stdout
    found = []
    for record in out.split("\x1e"):
        parts = record.strip("\n").split("\x1f")
        if len(parts) != 4 or parts[3].strip() not in KINDS:
            continue
        found.append({"id": parts[0], "at": int(parts[1]) if parts[1].isdigit() else 0, "label": shown(parts[2]),
                      "kind": parts[3].strip()})
        if len(found) >= limit:
            break
    return found


def restore(repo, photo_id: str) -> tuple[dict, list[tuple[str, str]]]:
    """Revient à une photo : sauvegarde de l'état courant, fichiers suivis remis comme dans la photo, commit
    « retour ». Rend (la photo, les fichiers changés (chemin, add|change|unlink)) ; ValueError si la photo est
    inconnue."""
    if not SHA.match(photo_id or ""):
        raise ValueError("photo inconnue")
    with repo.lock:
        photo = next((p for p in listing(repo) if p["id"] == photo_id), None)
        if photo is None:
            raise ValueError("photo inconnue")
        repo._commit("avant retour à une photo")  # rien ne se perd : l'état courant reste dans l'historique
        before = repo.head()
        repo.run("read-tree", "--reset", "-u", photo_id)
        _take(repo, f"retour à la photo « {photo['label'][:100]} »", "retour")
        out = repo.run("diff", "--name-status", "--no-renames", "-z", before, "HEAD", check=False).stdout.split("\0")
    kinds = {"A": "add", "D": "unlink"}
    changed = [(out[i + 1], kinds.get(out[i][:1], "change")) for i in range(0, len(out) - 1, 2) if out[i]]
    return photo, changed


def requests(inbox) -> list[tuple[str, str]]:
    """Demandes déposées par les scripts de l'agent : (type, nom), retirées une fois lues. Le dossier et les
    fichiers appartiennent à l'agent : aucun lien suivi, fichiers ordinaires et courts seulement."""
    try:
        folder = os.open(inbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return []
    found = []
    try:
        for name in sorted(n for n in os.listdir(folder) if REQUEST.match(n))[:MAX_PER_PASS]:
            data = b""
            try:
                handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
                try:
                    if stat.S_ISREG(os.fstat(handle).st_mode):
                        data = os.read(handle, MAX_REQUEST + 1)
                finally:
                    os.close(handle)
            except OSError:
                pass
            try:
                os.unlink(name, dir_fd=folder)
            except OSError:
                pass
            try:
                request = json.loads(data) if 0 < len(data) <= MAX_REQUEST else None
            except ValueError:
                request = None
            if isinstance(request, dict) and request.get("kind") in ("photo", "validation") and clean(request.get("label")):
                found.append((request["kind"], clean(request["label"])))
    finally:
        os.close(folder)
    return found
