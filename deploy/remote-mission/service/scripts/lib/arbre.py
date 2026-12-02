"""Arborescence des fichiers d'OpenCode tenue à jour : événements filesystem.changed ajoutés par la porte.

OpenCode 2.x ne publie filesystem.changed que pour un fichier qu'il surveille (fichier ouvert dans un
onglet, HEAD d'un dépôt git) : un document déposé par le bouton Déposer, ou un fichier écrit par un
script d'un skill, n'apparaît dans le panneau des fichiers qu'après un rechargement de la page.
L'interface relit un dossier affiché quand un de ses enfants est ajouté ou supprimé (add, unlink),
et relit un fichier ouvert quand il change (change). La porte connaît les fichiers changés (git status,
à chaque passage des commits automatiques, et après un dépôt) : elle les publie dans le flux
/api/event qu'elle relaie au navigateur, entre deux événements d'OpenCode. Rien n'est écrit dans la
mission. Bibliothèque standard seulement.
"""

import http.client
import itertools
import json
import os
import queue
import re
import threading
import time
from urllib.parse import urlparse

EVENTS = re.compile(r"^/api/event(?:\?|$)")
HOP = {"connection", "keep-alive", "transfer-encoding", "content-length"}
_ids = itertools.count(1)


def changed(before: tuple, after: tuple, work) -> list[tuple[str, str]]:
    """(chemin relatif, add|change|unlink) d'après deux empreintes de Repo.changes() :
    ((ligne de git status, date, taille), ...). Un chemin sorti de git status mais toujours présent
    vient d'être validé (commit) : rien à publier."""
    def table(mark):
        return {entry[3:]: (entry[:2], stamp, size) for entry, stamp, size in mark}
    old, new = table(before), table(after)
    found = []
    for path, info in new.items():
        if old.get(path) == info:
            continue
        state = info[0]
        kind = "unlink" if "D" in state else "add" if state in ("??", "A ", "AM") and path not in old else "change"
        found.append((path, kind))
    for path in old.keys() - new.keys():
        if not os.path.lexists(os.path.join(work, path)):
            found.append((path, "unlink"))
    return found


def payloads(paths: list[tuple[str, str]], work) -> list[bytes]:
    """Événements SSE pour l'interface : le fichier lui-même, puis chaque dossier parent ajouté (add),
    pour qu'un nouveau dossier apparaisse dans le dossier qui le contient."""
    root = os.path.realpath(work)
    events, seen = [], set()
    for path, kind in paths:
        parts = [p for p in path.rstrip("/").split("/") if p]
        items = [("/".join(parts[:i]), "add") for i in range(1, len(parts))] + [("/".join(parts), kind)]
        for rel, event in items:
            if not rel or (rel, event) in seen:
                continue
            seen.add((rel, event))
            data = {"id": f"evt_myskills{next(_ids):012d}", "created": int(time.time() * 1000),
                    "type": "filesystem.changed", "location": {"directory": root},
                    "data": {"file": os.path.join(root, rel), "event": event}}
            events.append(b"data: " + json.dumps(data, ensure_ascii=False).encode() + b"\n\n")
    return events


class Bus:
    """Flux /api/event ouverts (un par onglet) : chacun reçoit les événements publiés par la porte."""

    def __init__(self):
        self.lock = threading.Lock()
        self.queues: list[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        box: queue.Queue = queue.Queue(maxsize=1000)
        with self.lock:
            self.queues.append(box)
        return box

    def unsubscribe(self, box: queue.Queue) -> None:
        with self.lock:
            if box in self.queues:
                self.queues.remove(box)

    def publish(self, events: list[bytes]) -> None:
        with self.lock:
            boxes = list(self.queues)
        for box in boxes:
            for event in events:
                try:
                    box.put_nowait(event)
                except queue.Full:
                    break  # onglet qui ne lit plus : l'interface se resynchronise à sa reconnexion


def stream(handler, upstream: str, headers: dict, bus: Bus, timeout: float = 3600) -> None:
    """Relaie GET /api/event (SSE) d'OpenCode et y ajoute, entre deux événements, ceux de la porte."""
    target = urlparse(upstream)
    sent = {k: v for k, v in handler.headers.items() if k.lower() not in HOP | {"cookie", "authorization"}}
    sent.update(headers)
    conn = http.client.HTTPConnection(target.hostname, target.port or 80, timeout=timeout)
    try:
        conn.request("GET", handler.path, headers=sent)
        response = conn.getresponse()
    except OSError as error:
        conn.close()
        body = f"session injoignable : {type(error).__name__}\n".encode()
        handler.send_response(502)
        handler.send_header("Content-Type", "text/plain; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return
    handler.send_response(response.status)
    for key, value in response.getheaders():
        if key.lower() not in HOP | {"set-cookie"}:
            handler.send_header(key, value)
    handler.send_header("Connection", "close")
    handler.close_connection = True
    handler.end_headers()
    live = response.status == 200 and "text/event-stream" in (response.getheader("Content-Type") or "")
    box = bus.subscribe() if live else None
    write, done = threading.Lock(), threading.Event()

    def send(data: bytes) -> bool:
        with write:
            try:
                handler.wfile.write(data)
                handler.wfile.flush()
                return True
            except OSError:
                return False

    def pump() -> None:  # événements d'OpenCode, entiers (jamais coupés par ceux de la porte)
        pending = b""
        try:
            while chunk := response.read1(65536):
                if not live:
                    if not send(chunk):
                        break
                    continue
                pending += chunk.replace(b"\r\n", b"\n")
                *whole, pending = pending.split(b"\n\n")
                if whole and not send(b"".join(part + b"\n\n" for part in whole)):
                    break
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            pass  # connexion fermée (navigateur parti, arrêt de la porte)
        done.set()

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        while not done.is_set():
            if box is None:
                done.wait(1)
                continue
            try:
                event = box.get(timeout=1)
            except queue.Empty:
                continue
            if not send(event):
                break
    finally:
        if box is not None:
            bus.unsubscribe(box)
        conn.close()
        reader.join(timeout=2)
