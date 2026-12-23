"""Fichiers d'état du hub et de la porte : écrits d'un coup (fichier voisin, puis remplacement), relus sans exception.

Un arrêt en pleine écriture laisse l'ancien fichier entier. Le dossier est créé s'il manque ; une écriture impossible
lève OSError, que l'appelant explique. Bibliothèque standard seulement.
"""

import json
import os
from pathlib import Path


def write_text(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(text)
    if mode & 0o077:  # lu par un autre compte (launch.json) : droits exacts, malgré le masque du processus
        temp.chmod(mode)
    os.replace(temp, path)


def write_json(path: Path, data: object, mode: int = 0o600) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False), mode)


def read_json(path: Path, empty: list | dict) -> list | dict:
    """Contenu du fichier ; empty s'il manque, s'il est abîmé ou si ce n'est pas le même type (liste ou objet)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    return data if isinstance(data, type(empty)) else empty
