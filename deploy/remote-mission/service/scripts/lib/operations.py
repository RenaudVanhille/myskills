"""Actions lourdes du hub en tâche de fond : publier, arrêter, supprimer, ouvrir une session, se déconnecter.

Le formulaire répond tout de suite ; l'action tourne dans un fil du hub et la page suit ses étapes (carte de la
session mise à jour par htmx, page /operations/<id> pour l'ouverture). Une seule action à la fois par clé (la
session, ou la mission et l'utilisateur pour une ouverture) : un second clic rejoint l'action en cours au lieu
d'en lancer une autre. Les actions finies sont gardées KEEP_SECONDS, le temps que la page lise leur résultat.
Bibliothèque standard seulement.
"""

import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

KEEP_SECONDS = 900
RUNNING, DONE, FAILED, CONFIRM, DISMISSED = "en-cours", "ok", "echec", "a-confirmer", "annulee"


class Operation:
    def __init__(self, key: str, kind: str, owner: str, steps: list[str], **meta):
        self.id = secrets.token_hex(12)
        self.key, self.kind, self.owner, self.steps = key, kind, owner, list(steps)
        self.sid: str = meta.get("sid", "")
        self.mission: str = meta.get("mission", "")
        self.ephemeral = bool(meta.get("ephemeral"))
        self.index, self.status = 0, RUNNING
        self.error = self.hint = self.notice = ""
        self.result: dict = {}
        self.started, self.finished = time.time(), 0.0
        self.announced = False  # notification du résultat déjà envoyée à la page

    @property
    def done(self) -> bool:
        return self.status != RUNNING

    def step(self, index: int) -> None:
        self.index = max(0, min(index, len(self.steps) - 1))

    def goto(self, label: str) -> None:
        """Étape suivante par son libellé (absente de la liste : sans effet)."""
        if label in self.steps:
            self.index = self.steps.index(label)

    def fail(self, error: str, hint: str = "") -> None:
        self.status, self.error, self.hint = FAILED, str(error)[:300], hint

    def confirm(self, error: str) -> None:
        """Action suspendue : l'utilisateur doit choisir (suppression d'une session au travail non publié)."""
        self.status, self.error = CONFIRM, str(error)[:300]

    def label(self) -> str:
        return self.steps[self.index] if self.steps else ""


class Operations:
    def __init__(self, workers: int = 16, audit=None):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="operation")
        self.lock = threading.Lock()
        self.items: dict[str, Operation] = {}
        self.by_key: dict[str, str] = {}
        self.audit = audit or (lambda *args, **fields: None)

    def start(self, key: str, kind: str, owner: str, steps: list[str], work, **meta) -> tuple[Operation, bool]:
        """(action, créée) ; une action en cours sur la même clé est rendue telle quelle (créée False)."""
        with self.lock:
            self._purge()
            current = self.items.get(self.by_key.get(key, ""))
            if current and not current.done:
                return current, False
            op = Operation(key, kind, owner, steps, **meta)
            self.items[op.id], self.by_key[key] = op, op.id
        self.pool.submit(self._run, op, work)
        return op, True

    def _run(self, op: Operation, work) -> None:
        try:
            work(op)
        except Exception as error:  # imprévu : action en échec plutôt que page qui attend sans fin
            op.fail(f"erreur inattendue ({type(error).__name__})")
            self.audit("operation_echec", operation=op.kind, session=op.sid or None, erreur=repr(error)[:200])
        finally:
            if op.status == RUNNING:
                op.status = DONE
            op.finished = time.time()

    def running(self) -> int:
        with self.lock:
            return sum(1 for op in self.items.values() if not op.done)

    def drain(self, seconds: float) -> int:
        """Arrêt du hub : attend la fin des actions en cours ; nombre d'actions coupées au bout de seconds."""
        end = time.monotonic() + seconds
        while True:
            left = self.running()
            if not left or time.monotonic() > end:
                return left
            time.sleep(0.2)

    def _purge(self) -> None:
        now = time.time()
        for op_id in [i for i, op in self.items.items() if op.done and now - op.finished > KEEP_SECONDS]:
            op = self.items.pop(op_id)
            if self.by_key.get(op.key) == op_id:
                self.by_key.pop(op.key, None)

    def get(self, op_id: str, owner: str) -> Operation | None:
        with self.lock:
            op = self.items.get(op_id or "")
        return op if op and op.owner == owner else None

    def of_key(self, key: str) -> Operation | None:
        """Dernière action de la clé (en cours ou finie depuis moins de KEEP_SECONDS)."""
        with self.lock:
            return self.items.get(self.by_key.get(key, ""))

    def unannounced(self, owner: str, kinds: tuple[str, ...] = ("publier", "arreter", "supprimer", "quitter", "enregistrer", "suite", "passer")) -> list[Operation]:
        """Actions finies de l'utilisateur dont le résultat n'a pas encore été montré ; marquées montrées."""
        with self.lock:
            found = [op for op in self.items.values()
                     if op.owner == owner and op.done and not op.announced and op.kind in kinds]
            for op in found:
                op.announced = True
        return sorted(found, key=lambda op: op.finished)

    def dismiss(self, key: str) -> None:
        op = self.of_key(key)
        if op and op.status == CONFIRM:
            op.status = DISMISSED

    def wait(self, op: Operation, seconds: float) -> bool:
        """Attente bornée de la fin d'une action (tests, appels internes) ; vrai si elle est finie."""
        end = time.monotonic() + seconds
        while not op.done and time.monotonic() < end:
            time.sleep(0.05)
        return op.done
