"""Relecteurs invités d'une session : suivre le travail en lecture seule, sans écrire au modèle.

Le propriétaire d'une session invite un utilisateur GitLab qui a le droit de voir la mission (rôle de lecture,
access.read_level) ; il le retire quand il veut, et la session supprimée emporte ses invitations. Le relecteur
entre par le hub avec un cookie de rôle « lecteur » : le hub ne relaie que des lectures (GET) vers une liste
fermée de pages de la porte (conversation en lecture, fichiers et leurs API de lecture) et pose l'en-tête de
rôle, que la porte vérifie à son tour. Ni l'interface d'OpenCode, ni dépôt, ni photo, ni publication.

Invitations gardées par le hub dans un fichier JSON de son dossier de travail. Bibliothèque standard seulement.
"""

import json
import os
import re
import threading
from pathlib import Path

ROLE_HEADER = "X-Myskills-Role"
READER = "lecteur"
OWNER = "proprietaire"
MAX_READERS = 10
USER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,254}$")
# Lectures permises à un relecteur (GET seulement) : page de lecture de la conversation, fichiers de la mission,
# archive des livrables validés.
PATHS = re.compile(r"^/_myskills/(?:lecture|fichiers|static/[\w.-]+|api/(?:arbre|fichier|retroliens|tableau|photos|livrables))$")


def allowed(method: str, path: str) -> bool:
    """Requête permise à un relecteur : lecture d'une page de la liste fermée."""
    return method in ("GET", "HEAD") and bool(PATHS.match(path.split("?", 1)[0]))


class StoreError(RuntimeError):
    """Invitations impossibles à enregistrer (dossier de travail du hub absent ou en lecture seule)."""


class Store:
    def __init__(self, path: Path):
        self.path, self.lock = path, threading.Lock()

    def _read(self) -> dict[str, list[str]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: [u for u in v if isinstance(u, str)] for k, v in data.items() if isinstance(v, list)} \
            if isinstance(data, dict) else {}

    def _write(self, data: dict) -> None:
        temp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.path)
        except OSError as error:
            raise StoreError(f"invitations non enregistrées ({type(error).__name__} sur {self.path.parent}) : "
                             "workdir de hub.json inscriptible attendu") from None

    def writable(self) -> str:
        """Problème du dossier des invitations (vide : inscriptible), vérifié au démarrage du hub."""
        probe = self.path.parent / ".ecriture"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            probe.write_text("", encoding="utf-8")
            probe.unlink()
        except OSError as error:
            return f"workdir : dossier « {self.path.parent} » non inscriptible ({type(error).__name__}) ; invitations de relecteurs impossibles"
        return ""

    def of(self, sid: str) -> list[str]:
        with self.lock:
            return list(self._read().get(sid, []))

    def sessions_for(self, user: str) -> list[str]:
        with self.lock:
            return [sid for sid, users in self._read().items() if user.lower() in users]

    def add(self, sid: str, user: str) -> None:
        with self.lock:
            data = self._read()
            users = data.setdefault(sid, [])
            if user.lower() not in users:
                if len(users) >= MAX_READERS:
                    raise ValueError(f"{MAX_READERS} relecteurs au plus par session")
                users.append(user.lower())
            self._write(data)

    def remove(self, sid: str, user: str) -> None:
        with self.lock:
            data = self._read()
            data[sid] = [u for u in data.get(sid, []) if u != user.lower()]
            if not data[sid]:
                data.pop(sid)
            self._write(data)

    def drop(self, sid: str) -> None:
        with self.lock:
            data = self._read()
            if data.pop(sid, None) is not None:
                try:
                    self._write(data)
                except StoreError:
                    pass  # la session part quand même ; ses invitations ne servent plus (session absente)
