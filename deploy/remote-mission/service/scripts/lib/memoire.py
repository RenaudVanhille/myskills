"""État du hub gardé d'un redémarrage à l'autre : connexions, tickets d'entrée, missions à démarrer, derniers usages.

Un fichier du dossier de travail du hub, chiffré et contrôlé (relay.seal) avec une clé dérivée de HUB_SECRET : sans elle,
ni jeton GitLab ni nom d'utilisateur ne se lit, et un fichier modifié est refusé. Une clé changée ou un fichier abîmé
donne un état vide : chacun se reconnecte. hub.keep_logins à false n'y met ni connexion ni jeton. Bibliothèque standard
seulement.
"""

import json
import os
import threading
from pathlib import Path

import relay

EVERY_SECONDS = 5


class Memory:
    def __init__(self, path: Path, key: str, audit):
        self.path, self.key, self.audit = path, key.encode(), audit
        self.lock, self.last = threading.Lock(), ""

    def read(self) -> dict:
        try:
            data = json.loads(relay.unseal(self.key, self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            self.audit("etat_illisible", erreur=type(error).__name__)
            return {}
        return data if isinstance(data, dict) else {}

    def write(self, data: dict) -> None:
        """Écriture atomique, seulement si l'état a changé ; échec noté une fois par changement, jamais bloquant."""
        text = json.dumps(data, ensure_ascii=False, sort_keys=True)
        with self.lock:
            if text == self.last:
                return
            temp = self.path.with_suffix(".tmp")
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(handle, "w", encoding="utf-8") as out:
                    out.write(relay.seal(self.key, text))
                os.replace(temp, self.path)
            except OSError as error:
                self.audit("etat_non_garde", erreur=type(error).__name__)
            self.last = text
