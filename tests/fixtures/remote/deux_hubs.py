"""Deux exemplaires du hub (hub_server.py, lib/bail.py) face à une API de cluster simulée.

Vrais processus : un seul actif, l'autre répond à la sonde et refuse le reste ; à l'arrêt de l'actif, le second prend le
bail et l'étiquette que vise le Service en quelques secondes, avec l'état gardé. Bail seul : pris une fois expiré à
l'horloge d'ici, jamais à deux (resourceVersion), rendu à l'arrêt, abandonné quand l'API ne répond plus. Mesures Prometheus sans nom.

Usage : python deux_hubs.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
os.environ.update(HUB_SECRET="h" * 40, HUB_GITLAB_SECRET="s", NO_PROXY="127.0.0.1,localhost")
import bail  # noqa: E402
import hub_server  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-deux-"))
LEASE = "/apis/coordination.k8s.io/v1/namespaces/m/leases/hub"
errors: list[str] = []
STORE: dict[str, dict] = {f"/api/v1/namespaces/m/pods/hub-{n}": {"metadata": {"name": f"hub-{n}", "labels": {"app": "myskills-hub"}}}
                          for n in "ab"}
STORE["/apis/apps/v1/namespaces/m/deployments/s-1"] = {
    "metadata": {"name": "s-1", "labels": {"app": "myskills-session", "myskills/sid": "a" * 32},
                 "annotations": {"myskills/mission": "client/secrete", "myskills/owner": "alice", "myskills/created": str(int(time.time()))}},
    "spec": {"replicas": 1}}
STORE["/api/v1/namespaces/m/resourcequotas/q"] = {"metadata": {"name": "q"}, "status": {"hard": {"pods": "9"}, "used": {"pods": "5"}}}
lock = threading.Lock()


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class Refused(RuntimeError):
    pass


def merge(target: dict, patch: dict) -> None:
    for key, value in patch.items():
        if value is None:
            target.pop(key, None)
        elif isinstance(value, dict):
            merge(target.setdefault(key, {}), value)
        else:
            target[key] = value


def api(method: str, path: str, body: dict | None = None, patch: bool = False):
    """API du cluster réduite aux objets, avec resourceVersion ; None : absent."""
    path = urlparse(path).path
    with lock:
        if method == "POST":
            key = f"{path}/{body['metadata']['name']}"
            if key in STORE:
                raise Refused("code 409")
            STORE[key] = json.loads(json.dumps(body))
            STORE[key]["metadata"]["resourceVersion"] = "1"
            return STORE[key]
        if method == "GET" and path.endswith(("/pods", "/deployments", "/resourcequotas")):
            return json.loads(json.dumps({"items": [v for k, v in STORE.items() if k.rsplit("/", 1)[0] == path]}))
        if path not in STORE:
            return None
        if method == "PATCH":
            wanted = (body.get("metadata") or {}).pop("resourceVersion", None)
            version = STORE[path]["metadata"].get("resourceVersion", "1")
            if wanted and wanted != version:
                raise Refused("code 409")
            merge(STORE[path], body)
            STORE[path]["metadata"]["resourceVersion"] = str(int(version) + 1)
        return json.loads(json.dumps(STORE[path]))


class Kube(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_any(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        try:
            found = api(self.command, self.path, json.loads(self.rfile.read(size)) if size else None)
            code = 200 if found is not None else 404
        except Refused:
            code, found = 409, {}
        data = json.dumps(found or {}).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    do_GET = do_POST = do_PATCH = handle_any


def make(pod: str, call=api) -> bail.Lease:
    return bail.Lease(call, Refused, "m", "hub", pod, "app%3Dmyskills-hub", lambda *args, **fields: None)


def check_lease() -> None:
    first, second = make("hub-a"), make("hub-b")
    expect("bail non pris", first.hold() and first.hold())
    expect("deux titulaires", not second.hold())
    kept, bail.DURATION = bail.DURATION, 0.3
    time.sleep(0.2)
    first.hold()
    expect("bail renouvelé pris à l'autre", not second.hold())
    time.sleep(0.35)
    expect("bail expiré non repris", second.hold() and STORE[LEASE]["spec"]["holderIdentity"] == "hub-b")
    bail.DURATION = kept
    expect("ancien titulaire toujours actif", not first.hold())
    first.release()
    expect("bail de l'autre rendu", STORE[LEASE]["spec"]["holderIdentity"] == "hub-b")
    second.release()

    def raced(method, path, body=None, patch=False):  # un autre passe entre la lecture et l'écriture
        if method == "PATCH":
            api("PATCH", path, {"spec": {"holderIdentity": "hub-b"}})
        return api(method, path, body, patch)
    expect("course gagnée par les deux", not make("hub-a", raced).hold() and STORE[LEASE]["spec"]["holderIdentity"] == "hub-b")
    second.release()

    def dead(*args, **options):
        raise Refused("injoignable")
    lost, alone = threading.Event(), make("hub-a")
    expect("bail rendu non repris", alone.hold())
    alone.call = dead
    saved = bail.RENEW_SECONDS, bail.GIVE_UP
    bail.RENEW_SECONDS, bail.GIVE_UP = 0.1, 0.5
    alone.keep(threading.Event(), lost.set)
    bail.RENEW_SECONDS, bail.GIVE_UP = saved
    expect("API injoignable : exemplaire resté actif", lost.is_set())
    expect("délais : deux actifs possibles", bail.GIVE_UP + 1 + 2 * bail.CALL_SECONDS < bail.DURATION)
    with lock:
        del STORE[LEASE]


def config(port: int) -> dict:
    return {"missions": {}, "discovery": {"topic": "m", "group": "g"}, "workdir": str(OUT / "partage"),
            "access": {"provider": "gitlab", "api": "http://127.0.0.1:1/api/v4"}, "allowed_hosts": ["127.0.0.1"],
            "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False, "lease": "hub",
                    "gitlab": {"url": "http://127.0.0.1:1", "client_id": "hub"},
                    "backend": {"kind": "kubernetes", "image": "r/s:1", "namespace": "m", "api": f"http://127.0.0.1:{port}",
                                "token_file": str(OUT / "jeton")}}}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


MEASURES = {"hub-a": free_port(), "hub-b": free_port()}


def measures(pod: str) -> str:
    conn = http.client.HTTPConnection("127.0.0.1", MEASURES[pod], timeout=10)
    conn.request("GET", "/metrics")
    text = conn.getresponse().read().decode()
    conn.close()
    return text


def start(pod: str) -> tuple[subprocess.Popen, int]:
    process = subprocess.Popen([sys.executable, str(SCRIPTS / "hub_server.py"), "serve", "--config", str(OUT / "hub.json"), "--port", "0",
                                "--metrics-port", str(MEASURES[pod])],
                               env={**os.environ, "HOSTNAME": pod}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    line = ""
    while "listening" not in line:
        line = process.stderr.readline()
        if not line:
            raise RuntimeError(f"{pod} arrêté au démarrage : {process.stdout.read()[-500:]}")
    threading.Thread(target=process.stderr.read, daemon=True).start()  # journal lu : le tube ne bloque pas le hub
    return process, int(json.loads(line)["listening"].rsplit(":", 1)[1])


def ask(port: int, path: str) -> int:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", path, headers={"Host": "hub.localhost"})
    code = conn.getresponse().status
    conn.close()
    return code


def active() -> list[str]:
    with lock:
        return [v["metadata"]["name"] for k, v in STORE.items() if bail.ACTIVE in (v["metadata"].get("labels") or {})]


def until(check, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return False


def check_processes(settings: dict) -> None:
    first, port_a = start("hub-a")
    second = None
    try:
        expect("premier exemplaire non actif", until(lambda: active() == ["hub-a"], 10) and ask(port_a, "/aide") != 503)
        second, port_b = start("hub-b")
        time.sleep(1)
        expect("second exemplaire : sonde ou attente", ask(port_b, "/sante") == 200 and ask(port_b, "/connexion") == 503)
        expect("connexion ouverte sur l'actif", ask(port_a, "/connexion") in (302, 303))
        text = measures("hub-a")
        lines = [row for row in text.splitlines() if not row.startswith("#")]
        expect(f"mesures de l'actif : {text}", "myskills_hub_actif 1" in lines and "myskills_plateforme_lisible 1" in lines
               and 'myskills_sessions{etat="active"} 1' in lines and "myskills_places_libres 4" in lines
               and 'myskills_evenements_total{evenement="hub_actif"} 1' in lines)
        expect("nom de mission ou d'utilisateur dans les mesures", "secrete" not in text and "alice" not in text)
        expect("mesures de l'exemplaire en attente", "myskills_hub_actif 0" in measures("hub-b") and "myskills_sessions" not in measures("hub-b"))
        first.terminate()
        begun = time.monotonic()
        taken = until(lambda: active() == ["hub-b"], 15)
        expect(f"relais non pris ({time.monotonic() - begun:.1f} s, {active()})", taken and time.monotonic() - begun < 8)
        expect("arrêt de l'actif", first.wait(timeout=20) == 0)
        expect("second exemplaire inactif", ask(port_b, "/connexion") in (302, 303))
        other = hub_server.Hub(settings, OUT)
        until(lambda: len(other.memory.read().get("states") or {}) >= 2, 8)
        expect("état du premier perdu", len(other.memory.read().get("states") or {}) == 2)
    finally:
        for process in (first, second):
            if process and process.poll() is None:
                process.terminate()
                process.wait(timeout=20)


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Kube)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (OUT / "jeton").write_text("jeton-sa", encoding="utf-8")
    settings = config(server.server_port)
    (OUT / "hub.json").write_text(json.dumps(settings), encoding="utf-8")
    expect(f"configuration refusée : {hub_server.check(settings, OUT)}", not hub_server.check(settings, OUT))
    alone = json.loads(json.dumps(settings))
    alone["hub"]["backend"] = {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K"}
    expect("bail accepté sans Kubernetes", any("hub/lease" in e for e in hub_server.check(alone, OUT)))
    check_lease()
    check_processes(settings)
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
