"""Messages que l'utilisateur envoie à l'agent par un bouton de la page des fichiers, sans rien copier.

La page dit seulement de quoi il s'agit (documents déposés, retour à une photo, résultat d'une recherche) ; la porte
vérifie que c'est vrai et écrit le texte, le même que celui affiché. Bibliothèque standard seulement.
"""

import json

HEADER = "X-Myskills-Message"
MAX_BODY = 64 * 1024
MAX_PATHS = 100


def deposit(paths: list[str]) -> str:
    many = len(paths) > 1
    return (f"J’ai déposé {'ces documents' if many else 'ce document'} : {', '.join(paths)}. "
            f"{'Prends-les' if many else 'Prends-le'} en compte pour la mission.")


def restored(label: str) -> str:
    return f"Je suis revenu à la photo « {label} ». Refais le point sur la mission avant de continuer."


def read(body: bytes) -> dict:
    """Demande de la page ; ValueError si elle est illisible."""
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("objet attendu")
    return data


def text(data: dict, files, photos: list[dict], found: str) -> str:
    """Texte à envoyer pour la demande de la page ; ValueError si elle ne correspond à rien de la mission.

    files : fichiers de la mission (Files.resolve refuse un chemin absent ou hors de la mission) ; photos : photos de
    la session ; found : phrase de la dernière recherche web, vide s'il n'y en a pas."""
    kind = data.get("type")
    if kind == "depot":
        paths = data.get("paths")
        if not isinstance(paths, list) or not 0 < len(paths) <= MAX_PATHS or not all(isinstance(p, str) for p in paths):
            raise ValueError("documents attendus")
        for path in paths:
            files.resolve(path)
        return deposit(paths)
    if kind == "retour":
        label = next((p["label"] for p in photos if p["id"] == data.get("id")), "")
        if not label:
            raise ValueError("photo inconnue")
        return restored(label)
    if kind == "recherche" and found:
        return found
    raise ValueError("message inconnu")
