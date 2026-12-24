"""Relecture d'une étape par boutons, depuis la page des fichiers : étapes en revue, avis transmis à l'agent.

Étape en revue : statut « en-revue » dans un workflow.json de la mission (skill decision-log), avec les fichiers soumis
et leur empreinte. Lecture seule : l'avis part à l'agent comme un message de l'utilisateur, et c'est l'agent qui
l'inscrit au journal (journal.py review). L'avis porte sur ce que la page a montré : l'empreinte de la revue
(digest) change si l'étape est soumise à nouveau ou si un fichier bouge. Bibliothèque standard seulement.
"""

import hashlib
import json

import avancement
import livrables
from fichiers import FilesError

HEADER = "X-Myskills-Revue"
MAX_REVIEWS = 10
MAX_FILES = 100
MAX_TEXT = 4000
APPROVE, CORRECT = "valider", "corriger"


def _reader(files):
    """Lecture d'un fichier de la mission (Files : aucun lien suivi) ; None s'il est absent ou refusé."""
    def read(path: str) -> bytes | None:
        try:
            return files.read(path)[0]
        except (FilesError, OSError):  # chemin refusé, absent, trop gros
            return None
    return read


def pending(files) -> list[dict]:
    """Étapes en revue : id, étape, workflow, position, fichiers (chemin, changed : modifié depuis la soumission), digest."""
    read, found = _reader(files), []
    for state_path in avancement.workflow_paths(read):
        state = avancement._json(read, state_path)
        if not isinstance(state, dict) or not isinstance(state.get("stages"), list):
            continue
        folder = state_path.rpartition("/")[0]
        definition = state.get("definition") if isinstance(state.get("definition"), dict) else {}
        labels = {d.get("id"): d.get("label") for d in definition.get("stages") or [] if isinstance(d, dict)}
        for stage in state["stages"]:
            if not isinstance(stage, dict) or stage.get("status") != "en-revue" or not isinstance(stage.get("id"), str):
                continue
            submitted = stage["files"] if isinstance(stage.get("files"), dict) else {}
            listed, seal = [], hashlib.sha256(f"{folder}\0{stage['id']}".encode())
            for rel, sha in sorted(submitted.items())[:MAX_FILES]:
                path = livrables._safe(f"{folder}/{rel}" if folder else rel)
                data = read(path) if path else None
                actual = livrables.digest(path, data) if data is not None else ""
                seal.update(f"\0{rel}\0{sha}\0{actual}".encode("utf-8", errors="replace"))
                if path:
                    listed.append({"p": path, "changed": actual != sha})
            found.append({"id": f"{folder}/{stage['id']}", "stage": avancement._text(labels.get(stage["id"]) or stage["id"]),
                          "workflow": avancement._text(state.get("title") or folder or "workflow"), "folder": folder,
                          "files": listed, "more": max(0, len(submitted) - MAX_FILES), "digest": seal.hexdigest()})
            if len(found) >= MAX_REVIEWS:
                return found
    return found


class Stale(ValueError):
    """L'étape a changé depuis que la page l'a montrée."""


def message(body: bytes, reviews: list[dict]) -> tuple[str, str]:
    """(texte pour l'agent, avis) d'une demande de la page ; ValueError si elle ne tient pas, Stale si l'étape a changé."""
    data = json.loads(body)
    if not isinstance(data, dict) or data.get("decision") not in (APPROVE, CORRECT):
        raise ValueError("avis attendu : valider ou corriger")
    review = next((r for r in reviews if r["id"] == data.get("id")), None)
    if review is None or review["digest"] != data.get("digest"):
        raise Stale("l’étape a changé depuis l’affichage : relisez-la avant de donner votre avis")
    where = f"« {review['stage']} » (parcours « {review['workflow']} »" + (f", dossier {review['folder']})" if review["folder"] else ")")
    text = str(data.get("text") or "").strip()[:MAX_TEXT]
    if data["decision"] == APPROVE:
        if any(f["changed"] for f in review["files"]):
            raise ValueError("des fichiers ont changé depuis leur soumission : demandez à l’agent de les soumettre à nouveau")
        return f"Je valide l’étape {where}.", APPROVE
    if not text:
        raise ValueError("dites ce qu’il faut corriger")
    return f"Je demande une correction de l’étape {where} :\n\n{text}", CORRECT
