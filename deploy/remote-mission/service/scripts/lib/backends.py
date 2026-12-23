"""Backends de sessions du hub : une interface, plusieurs plateformes.

Le hub ne connaît que Backend : il le crée par make() d'après hub.backend.kind et ne teste que ses
capacités déclarées (can_sleep, can_set_egress), jamais la plateforme. Ajouter une plateforme (Kata,
sessions isolées d'un fournisseur...) = une classe qui hérite de Backend et une ligne dans KINDS, sans toucher
au hub. Le cas mission-distance-backends joue la même conformité sur chaque backend.

    static      StaticBackend (ce module) : interface déjà lancée, poste seul, dev, tests
    kubernetes  KubeBackend (k8s_sessions.py) : un Deployment par session

Un enregistrement de session (record) a au moins id, mission, owner, created ; selon le backend
last_used, app, awake (veille), sealed (jeton chiffré, relay.seal), egress (empreinte des sorties),
ephemeral (mission éphémère, sans projet GitLab : title, group, nature, exits ; creation.ephemeral_mission).
Bibliothèque standard seulement.
"""

import importlib
import json
import os
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlparse


class BackendError(RuntimeError):
    """Échec de la plateforme (API injoignable, refus) : message court, montrable à l'utilisateur."""


class Backend(ABC):
    """Interface commune des backends de sessions.

    can_sleep : sait mettre une session en veille (sleep) sans perdre son espace ; le hub propose alors
    « Arrêter » et endort lui-même une session sans requête depuis backend.idle_minutes. Sans elle, la
    plateforme met à zéro seule (Container Apps) ou la session tourne à part (static).
    can_set_egress : sait remettre les sorties d'une session au choix de la mission (set_egress).
    can_ephemeral : sait lancer une session sans dépôt GitLab (open avec ephemeral).
    """

    kind = ""
    can_sleep = False
    can_set_egress = False
    can_ephemeral = False

    @abstractmethod
    def all(self) -> list[dict]:
        """Toutes les sessions (copies) ; BackendError si la plateforme ne répond pas."""

    @abstractmethod
    def get(self, sid: str) -> dict | None:
        """Session sid (copie) ou None ; jamais d'exception (plateforme injoignable : dernier état connu)."""

    @abstractmethod
    def open(self, mission: str, user: str, sid: str, repo: str = "", base: str = "", layer: dict | None = None,
             exits: dict | None = None, ephemeral: dict | None = None) -> dict:
        """Session de user sur mission : la sienne si elle existe, sinon créée sous l'identifiant sid (couche
        layer, sorties exits = egress.plan, mission éphémère ephemeral). Rien de créé à moitié en cas d'échec."""

    @abstractmethod
    def stop(self, sid: str) -> bool:
        """Supprime la session et son espace ; True si elle existait."""

    @abstractmethod
    def touch(self, sid: str) -> None:
        """Note le dernier usage (last_used) : durée de conservation de l'espace."""

    @abstractmethod
    def upstream(self, record: dict) -> dict:
        """{url, password, key} pour relayer vers la session (réveillée si elle dort) ; key signe les requêtes."""

    def sleep(self, sid: str) -> None:
        """Mise en veille (can_sleep seulement) : l'espace reste, la session redémarre à la prochaine entrée."""
        raise NotImplementedError(f"backend {self.kind} : pas de mise en veille")

    def trouble(self, sid: str) -> str:
        """Ce qui empêche la session de démarrer : « quota » (plafond de sessions atteint), « place » (aucun nœud libre),
        « image » (image introuvable), ou vide (démarrage normal, plateforme muette)."""
        return ""

    def free(self) -> int | None:
        """Sessions qui peuvent encore s'éveiller avant le plafond de la plateforme ; None : sans plafond ou inconnu."""
        return None

    def set_egress(self, sid: str, plan: dict) -> None:
        """Sorties de la session remises au plan egress.plan (can_set_egress seulement) ; redémarre la session."""
        raise NotImplementedError(f"backend {self.kind} : sorties fixées au lancement")

    def attach(self, sid: str, mission: str, repo: str, base: str) -> None:
        """Mission éphémère enregistrée dans GitLab (can_ephemeral seulement) : la session devient celle de mission, clonée
        de repo, et redémarre avec son espace."""
        raise NotImplementedError(f"backend {self.kind} : sans missions éphémères")

    @classmethod
    def problems(cls, config: dict, local: bool) -> list[str]:
        """Contrôles de configuration propres au backend (hub_server.py check) ; local : hub sur la machine."""
        return []


def https_problem(field: str, url: str) -> list[str]:
    """API de plateforme en http hors de la machine : refusée."""
    api = urlparse(url)
    if api.scheme != "https" and api.hostname not in ("localhost", "127.0.0.1"):
        return [f"hub/backend/{field} : https attendu hors de la machine"]
    return []


class StaticBackend(Backend):
    """Sessions servies par une interface déjà lancée (hub.backend.upstream, ou upstream de la couche) : poste seul,
    dev, tests.

    Les sessions (identifiant, mission, propriétaire) sont gardées dans un fichier JSON pour survivre
    à un redémarrage du hub.
    """

    kind = "static"

    def __init__(self, config: dict, state: Path):
        self.backend = config["hub"]["backend"]
        self.state = state
        self.lock = threading.Lock()

    def _read(self) -> dict:
        try:
            return json.loads(self.state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.state.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state)

    def all(self) -> list[dict]:
        with self.lock:
            return list(self._read().values())

    def get(self, sid: str) -> dict | None:
        with self.lock:
            return self._read().get(sid)

    def open(self, mission: str, user: str, sid: str, repo: str = "", base: str = "", layer: dict | None = None,
             exits: dict | None = None, ephemeral: dict | None = None) -> dict:
        """exits (sorties par domaine, egress.plan) : sans effet, la session est lancée à part (dev) ; ephemeral : jamais donné
        (can_ephemeral)."""
        with self.lock:
            data = self._read()
            for record in data.values():
                if record["mission"] == mission and record["owner"] == user:
                    return record
            record = {"id": sid, "mission": mission, "owner": user, "created": int(time.time())}
            if (layer or {}).get("upstream"):  # dev : une session déjà lancée par couche
                record["upstream"] = layer["upstream"]
            data[record["id"]] = record
            self._write(data)
            return record

    def stop(self, sid: str) -> bool:
        with self.lock:
            data = self._read()
            found = data.pop(sid, None)
            self._write(data)
            return found is not None

    def touch(self, sid: str) -> None:
        with self.lock:
            data = self._read()
            if sid in data:
                data[sid]["last_used"] = int(time.time())
                self._write(data)

    def upstream(self, record: dict) -> dict:
        """Adresse de la session, mot de passe de l'interface (sans porte) ou clé de signature (avec porte)."""
        return {"url": record.get("upstream") or self.backend["upstream"],
                "password": os.environ.get(self.backend.get("password_env", ""), ""),
                "key": os.environ.get(self.backend.get("key_env", ""), "").encode()}

    @classmethod
    def problems(cls, config: dict, local: bool) -> list[str]:
        if config["hub"]["backend"].get("key_env") is None and not local:
            return ["hub/backend/key_env : clé de signature attendue hors de la machine (porte de la session)"]
        return []


# kind -> (module, classe) ; import à la demande : un hub de dev ne charge pas le backend Kubernetes.
KINDS = {"static": ("backends", "StaticBackend"), "kubernetes": ("k8s_sessions", "KubeBackend")}


def backend_class(kind: str) -> type[Backend]:
    module, name = KINDS[kind]
    return getattr(importlib.import_module(module), name)


def make(config: dict, base: Path, derive, audit) -> Backend:
    """Backend de hub.backend.kind. derive(purpose, value) : secret dérivé de la clé du hub ; audit(event, **champs)."""
    kind = config["hub"]["backend"]["kind"]
    if kind == "static":
        return StaticBackend(config, base / config.get("workdir", "clones") / "_hub_sessions.json")
    return backend_class(kind)(config, derive, audit)
