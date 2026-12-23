"""Commentaires des relecteurs d'une session, transmis à l'agent par le propriétaire seulement.

Un relecteur écrit depuis le hub ; la porte garde ses commentaires avec la session (volume de la porte, hors de
l'espace de l'agent et du dépôt de la mission), le hub n'en garde aucun. L'agent ne les lit pas de lui-même : le
propriétaire les relit, puis les transmet dans la conversation ou les écarte. Ils partent avec la session.
Bibliothèque standard seulement.
"""

import json
import os
import secrets
import threading
import time
from pathlib import Path

FILE = "myskills-commentaires.json"
NEW, SENT, DROPPED = "nouveau", "transmis", "ecarte"
MAX_TEXT, MAX_COMMENTS = 2000, 200
_lock = threading.Lock()


def _read(state: Path) -> list[dict]:
    try:
        data = json.loads((state / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [c for c in data if isinstance(c, dict)] if isinstance(data, list) else []


def _write(state: Path, items: list[dict]) -> None:
    temp = state / f".{FILE}.tmp"
    temp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, state / FILE)


def listing(state: Path) -> list[dict]:
    with _lock:
        return _read(state)


def pending(state: Path) -> int:
    return sum(1 for c in listing(state) if c.get("status") == NEW)


def add(state: Path, user: str, text: str) -> None:
    """Commentaire de user ; ValueError s'il est vide ou si la session en a trop."""
    text = text.strip()[:MAX_TEXT]
    if not text:
        raise ValueError("commentaire vide")
    with _lock:
        items = _read(state)
        if len(items) >= MAX_COMMENTS:
            raise ValueError(f"{MAX_COMMENTS} commentaires au plus par session")
        items.append({"id": secrets.token_hex(8), "user": user[:255], "text": text, "time": int(time.time()), "status": NEW})
        _write(state, items)


def close(state: Path, ids: list[str], status: str) -> None:
    with _lock:
        items = _read(state)
        for item in items:
            if item.get("id") in ids and item.get("status") == NEW:
                item["status"] = status
        _write(state, items)


def chosen(state: Path, ids: object) -> list[dict]:
    """Commentaires nouveaux parmi ids."""
    wanted = ids if isinstance(ids, list) else []
    return [c for c in listing(state) if c.get("id") in wanted and c.get("status") == NEW]


def message(items: list[dict]) -> str:
    """Message à l'agent, au nom du propriétaire : remarques à examiner, pas des ordres."""
    lines = [f"- {c['user']} : « {' '.join(str(c['text']).split())} »" for c in items]
    return ("Des relecteurs ont commenté la mission. Je te transmets leurs remarques :\n\n" + "\n".join(lines)
            + "\n\nExamine-les : dis-moi pour chacune si tu es d'accord et ce que tu changerais. Ne modifie rien avant mon accord.")
