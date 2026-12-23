"""Mesures du hub au format Prometheus, sur un port à part que l'Ingress n'expose pas (hub_server.py --metrics-port).

Des nombres seulement : sessions par état, places, connexions, actions en cours, événements du journal par nom. Ni
utilisateur, ni mission, ni identifiant de session. Bibliothèque standard seulement.
"""

import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_lock = threading.Lock()
_events: Counter = Counter()


def count(event: str) -> None:
    with _lock:
        _events[event] += 1


def line(name: str, value: float, **labels) -> str:
    shown = ",".join(f'{k}="{v}"' for k, v in labels.items())
    return f"{name}{{{shown}}} {value:g}" if shown else f"{name} {value:g}"


def text(hub) -> str:
    """Mesures de l'instant ; plateforme illisible : myskills_plateforme_lisible à 0, sans les sessions."""
    rows = [("myskills_hub_actif", "gauge", "1 si cet exemplaire sert les utilisateurs", [line("myskills_hub_actif", int(hub.active_hub))])]
    with _lock:
        events = [line("myskills_evenements_total", n, evenement=e) for e, n in sorted(_events.items())]
    rows.append(("myskills_evenements_total", "counter", "Événements du journal du hub", events))
    if hub.active_hub:
        try:
            records, readable = hub.backend.all(), 1
        except Exception:  # toute panne de plateforme : la mesure le dit
            records, readable = [], 0
        rows.append(("myskills_plateforme_lisible", "gauge", "1 si la liste des sessions se lit", [line("myskills_plateforme_lisible", readable)]))
        if readable:
            awake = sum(1 for r in records if r.get("awake", True))
            rows.append(("myskills_sessions", "gauge", "Sessions gardées, par état",
                         [line("myskills_sessions", awake, etat="active"), line("myskills_sessions", len(records) - awake, etat="pause")]))
            free = hub.backend.free()
            if free is not None:
                rows.append(("myskills_places_libres", "gauge", "Sessions qui peuvent encore s'éveiller", [line("myskills_places_libres", free)]))
        rows += [("myskills_connexions", "gauge", "Connexions en cours", [line("myskills_connexions", len(hub.oauth.kept()["logins"]))]),
                 ("myskills_actions_en_cours", "gauge", "Actions en tâche de fond", [line("myskills_actions_en_cours", hub.operations.running())]),
                 ("myskills_controle_age_secondes", "gauge", "Temps depuis le dernier contrôle périodique réussi",
                  [line("myskills_controle_age_secondes", int(time.time() - hub.swept))])]
    return "".join(f"# HELP {name} {help_}\n# TYPE {name} {kind}\n" + "".join(v + "\n" for v in values) for name, kind, help_, values in rows)


def serve(hub, host: str, port: int) -> ThreadingHTTPServer:
    class Metrics(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            found = self.path == "/metrics"
            body = text(hub).encode() if found else b""
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    server = ThreadingHTTPServer((host, port), Metrics)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
