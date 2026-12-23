"""Session qui tient dans la durée (hub_server.py, lib/oauth.py, lib/k8s_sessions.py) face à un GitLab et un cluster simulés.

Veille : jamais pendant que l'agent travaille, borné par agent_hours ; porte muette ou plus ancienne : veille
normale. Cookie de session renouvelé passé la moitié de sa durée, tant que la connexion et le droit GitLab
tiennent. Jeton GitLab renouvelé avant sa fin, une seule fois pour des requêtes simultanées ; GitLab
injoignable : connexion gardée jusqu'à la fin du jeton ; renouvellement refusé : reconnexion. Droit rendu :
session rouverte. Notifications : activité de mes sessions seules, sans usage compté ni réveil. Démarrage bloqué : raison sur la page d'attente. Réveil : image et réglages actuels, dépôt,
branche de départ et jetons de sortie gardés. Redémarrage du hub : connexions reprises, état chiffré.

Usage : python tenue_session.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import copy
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
os.environ.update(HUB_SECRET="h" * 40, HUB_GITLAB_SECRET="secret-oauth", SESSION_KEY="s" * 40, NO_PROXY="127.0.0.1,localhost")
import hub_server  # noqa: E402
import k8s_sessions  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-tenue-"))
SID = "a" * 32
errors: list[str] = []
GITLAB = {"code": 200, "calls": []}


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class Quiet(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class GitLab(Quiet):
    def do_POST(self):
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        GITLAB["calls"].append(form)
        time.sleep(0.1)  # requêtes simultanées : elles attendent toutes ce renouvellement
        n = len(GITLAB["calls"])
        self.reply(GITLAB["code"], {"access_token": f"jeton-{n}", "refresh_token": f"suite-{n}", "expires_in": 7200})


class Interface(Quiet):
    def do_GET(self):
        if self.path == "/flux":  # conversation en direct : une ligne toutes les 50 ms
            self.send_response(200)
            self.end_headers()
            try:
                while True:
                    self.wfile.write(b"data: x\n\n")
                    time.sleep(0.05)
            except OSError:
                return None
        self.reply(200, {"ok": True})


def serve(handler) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port


def config(port: int, upstream: int) -> dict:
    return {"missions": {"archi/portail": {"repo": "https://127.0.0.1/archi/portail.git", "base": "main"}},
            "access": {"provider": "gitlab", "api": "http://127.0.0.1:1/api/v4"}, "allowed_hosts": ["127.0.0.1"],
            "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                    "gitlab": {"url": f"http://127.0.0.1:{port}", "client_id": "hub"},
                    "backend": {"kind": "static", "upstream": f"http://127.0.0.1:{upstream}", "key_env": "SESSION_KEY"}}}


def login(**more) -> dict:
    return {"id": "l1", "user": "alice", "name": "Alice", "email": "", "token": "jeton-0", "refresh": "suite-0",
            "token_exp": time.time() + 7200, "exp": time.time() + 28800, **more}


def check_token(hub) -> None:
    store = hub.oauth
    store.logins = {"l1": login()}
    expect("jeton encore bon renouvelé", store.get("l1")["token"] == "jeton-0" and not GITLAB["calls"])
    store.logins = {"l1": login(token_exp=time.time() + 60)}
    seen: list = []
    threads = [threading.Thread(target=lambda: seen.append((store.get("l1") or {}).get("token"))) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    expect(f"jeton non renouvelé, ou plusieurs fois ({seen}, {len(GITLAB['calls'])})", seen == ["jeton-1"] * 8 and len(GITLAB["calls"]) == 1)
    call = GITLAB["calls"][0]
    expect("demande de renouvellement", call.get("grant_type") == "refresh_token" and call.get("refresh_token") == "suite-0"
           and call.get("client_secret") == "secret-oauth" and call.get("redirect_uri", "").endswith("/oauth/callback"))
    expect("jeton suivant non gardé", store.logins["l1"]["refresh"] == "suite-1" and store.of_user("alice")["token"] == "jeton-1")
    GITLAB["code"] = 503
    store.logins = {"l1": login(token_exp=time.time() + 60)}
    expect("GitLab en panne : connexion perdue avant la fin du jeton", (store.get("l1") or {}).get("token") == "jeton-0")
    count = len(GITLAB["calls"])
    store.get("l1")
    expect("GitLab en panne : relancé à chaque requête", len(GITLAB["calls"]) == count)
    store.logins["l1"]["token_exp"] = time.time() - 1
    expect("jeton mort rendu", store.get("l1") is None and store.of_user("alice") is None)
    GITLAB["code"] = 400
    store.logins = {"l1": login(token_exp=time.time() + 60)}
    expect("renouvellement refusé : connexion gardée", store.get("l1") is None and store.get("l1") is None)
    GITLAB["code"] = 200


def check_cookie(hub) -> None:
    """Requête relayée de l'hôte de session, avec un cookie d'âge choisi : cookie renouvelé ou non."""
    port = serve(type("H", (hub_server.Handler,), {"hub": hub}))
    hub.backend.open("archi/portail", "alice", SID)
    hub.refresh = lambda record: None
    allowed = {"alice": True}
    hub_server.access.check = lambda config, mission, user, write, action=None: None if allowed.get(user) else "rôle insuffisant"

    def visit(left: int, **more) -> str:
        hub.renewals.clear()
        value = hub.signer.sign("session", {"s": SID, "u": "alice", "l": "l1", **more}, left)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/api/x", headers={"Host": f"s-{SID}.sessions.localhost:8780", "Cookie": f"msk_s={value}"})
        response = conn.getresponse()
        response.read()
        conn.close()
        expect(f"requête refusée ({response.status})", response.status == 200)
        return response.getheader("Set-Cookie") or ""
    hub.oauth.logins = {"l1": login()}
    expect("cookie récent renouvelé", visit(3500) == "")
    fresh = visit(600)
    data = hub.signer.read("session", fresh.split(";")[0].removeprefix("msk_s="))
    expect(f"cookie non renouvelé pendant l'usage ({fresh[:40]})", bool(data) and data["exp"] - time.time() > 3500
           and data["s"] == SID and data["u"] == "alice" and data["l"] == "l1" and "HttpOnly" in fresh)
    allowed["alice"] = False
    expect("cookie renouvelé sans droit d'écriture", visit(600) == "")
    allowed["alice"] = True
    expect("cookie renouvelé pour une autre connexion", visit(600, l="inconnue") == "" and visit(600, l="") == "")
    hub.oauth.logins["l1"]["exp"] = time.time() - 1
    expect("cookie renouvelé après la fin de la connexion", visit(600) == "")

    # Droit perdu puis rendu : entrée coupée, rouverte par le contrôle suivant.
    allowed["alice"] = False
    hub.sweep()
    expect("session non révoquée", SID in hub.revoked)
    allowed["alice"] = True
    hub.sweep()
    expect("droit rendu : session toujours fermée", SID not in hub.revoked)


def check_activity(hub) -> None:
    """Notifications : activité de mes sessions, lue sans compter comme un usage ni réveiller une session."""
    port = serve(type("H", (hub_server.Handler,), {"hub": hub}))
    calls: list[str] = []
    review = {"workflow": "w", "phase": "p", "stage": "s", "status": "en-revue", "total": 3, "done": 1}
    gate, backend, who = hub.gate, hub.backend, hub.who
    hub.gate = lambda rec, method, path, timeout=150, body=b"": (calls.append(rec["id"]), {"ready": True, "busy": True, "progress": [review]})[1]
    records = [{"id": SID, "mission": "archi/portail", "owner": "alice", "created": 1, "awake": True},
               {"id": "e" * 32, "mission": "archi/endormie", "owner": "alice", "created": 1, "awake": False},
               {"id": "f" * 32, "mission": "archi/autre", "owner": "bob", "created": 1, "awake": True}]
    hub.backend = type("B", (), {"all": staticmethod(lambda: [dict(r) for r in records]),
                                 "get": staticmethod(lambda sid: next((dict(r) for r in records if r["id"] == sid), None))})
    hub.who = lambda header: ("l1", login()) if "moi=alice" in (header or "") else (None, None)
    hub.fetch_missions = lambda login: ([], [])
    hub.seen.pop(SID, None)

    def ask(host: str, path: str, cookie: str):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", path, headers={"Host": f"{host}:8780", "Cookie": cookie})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data
    try:
        status, data = ask("hub.localhost", "/accueil/activite", "moi=alice")
        found = json.loads(data)["sessions"] if status == 200 else []
        expect(f"activité : {found}", [(s["id"], s["busy"], s["review"], s["watched"]) for s in found] == [(SID, True, True, False)])
        expect("activité lue sans connexion", ask("hub.localhost", "/accueil/activite", "")[0] == 401)
        token = lambda sid, user: "msk_s=" + hub.signer.sign("session", {"s": sid, "u": user, "l": "l1"}, 3500)
        host = f"s-{SID}.sessions.localhost"
        status, data = ask(host, "/_hub/activite", token(SID, "alice"))
        expect(f"activité dans la session ({status})", status == 200 and json.loads(data) == {"busy": True, "review": True})
        expect("activité lue par un autre", ask(host, "/_hub/activite", token(SID, "bob"))[0] == 401)
        expect("activité comptée comme un usage", SID not in hub.seen)
        expect("porte relue à chaque demande", calls == [SID])
        found = json.loads(ask("hub.localhost", "/accueil/activite", "moi=alice")[1])["sessions"]
        expect("onglet de session ouvert non signalé", found and found[0]["watched"])
    finally:
        hub.gate, hub.backend, hub.who = gate, backend, who


def check_sleep(hub) -> None:
    slept: list[str] = []
    record = {"id": SID, "mission": "archi/portail", "owner": "alice", "created": time.time(), "last_used": time.time(), "awake": True}

    class Sleeper:
        can_sleep = True
        all = staticmethod(lambda: [dict(record)])
        sleep = staticmethod(slept.append)
    backend, hub.backend = hub.backend, Sleeper
    state: dict = {}
    hub.gate = lambda rec, method, path, timeout=150, body=b"": state.get("gate")
    for label, answer, hours, wanted in (("agent au travail endormi", {"ready": True, "busy": True}, 2, []),
                                         ("agent au travail sans borne", {"ready": True, "busy": True}, 10, [SID]),
                                         ("session au repos gardée", {"ready": True, "busy": False}, 2, [SID]),
                                         ("porte plus ancienne", {"ready": True}, 2, [SID]), ("porte muette", None, 2, [SID])):
        slept.clear()
        state["gate"], hub.seen[SID] = answer, time.time() - 3600 * hours
        hub.sweep()
        expect(f"veille : {label} ({slept})", slept == wanted)
    hub.backend = backend


def kube_config(image: str, **more) -> dict:
    found = config(1, 1)
    found["hub"]["backend"] = {"kind": "kubernetes", "api": "http://127.0.0.1:1", "image": image, "namespace": "m", **more}
    return found


def check_kube() -> None:
    plan = {"fp": "f1", "gate": "http://porte", "agent": "http://agent", "no_proxy": "127.0.0.1"}
    first = hub_server.Hub(kube_config("session:1", host_aliases=[{"ip": "10.0.0.1", "hostnames": ["gitlab"]}],
                                       node_selector={"pool": "a"}, runtime_class="kata"), OUT).backend
    items = dict(first.resources("archi/portail", "alice", SID, "https://127.0.0.1/depot.git", "develop", 5, first_layer(), plan))
    stored = items["deployments"]
    stored["spec"]["replicas"] = 0
    hub = hub_server.Hub(kube_config("session:2", web_search={"model": "m"}), OUT)
    backend, patches, answers = hub.backend, [], {"pods": []}

    def call(method, path, body=None, ok=(), patch=False):
        if method == "PATCH":
            patches.append(body)
            return {}
        return {"items": answers["pods"]} if "/pods" in path else copy.deepcopy(stored)
    backend.call = call
    backend.cache = {SID: {"id": SID, "app": k8s_sessions.name_of(SID), "awake": False}}
    backend.upstream(dict(backend.cache[SID]))
    spec = (patches[0]["spec"].get("template") or {}).get("spec", {}) if patches else {}
    env = {e["name"]: e.get("value") for e in (spec.get("containers") or [{}])[0].get("env", [])}
    expect("réveil : réplique ou image", patches and patches[0]["spec"].get("replicas") == 1
           and [c["image"] for c in spec.get("containers", [])] == ["session:2"] * 2 and backend.cache[SID]["awake"])
    expect("réveil : dépôt, branches ou réglages", env.get("MISSION_REPO") == "https://127.0.0.1/depot.git"
           and env.get("MISSION_BASE") == "develop" and env.get("MISSION_BRANCH") == "session/alice" and "WEB_SEARCH" in env)
    expect("réveil : sorties perdues ou jetons touchés", "HTTPS_PROXY" in {e["name"] for e in (spec.get("containers") or [{}])[0].get("env", [])}
           and "metadata" not in patches[0]["spec"]["template"])
    expect("réveil : réglage retiré du hub gardé", spec.get("nodeSelector", 0) is None and spec.get("runtimeClassName", 0) is None and spec.get("hostAliases", 0) is None
           and spec.get("dnsPolicy") == "None")
    container = stored["spec"]["template"]["spec"]["containers"][0]
    next(e for e in container["env"] if e["name"] == "GIT_STATE")["value"] = "/var/lib/myskills-git"
    patches.clear()
    backend.wake(SID)
    expect("ancienne session refaite avec un autre rangement", patches == [{"spec": {"replicas": 1}}])

    pod = lambda **status: [{"status": status}]
    expect("blocage inventé", backend.trouble(SID) == "")
    answers["pods"] = pod(conditions=[{"type": "PodScheduled", "status": "False", "reason": "Unschedulable"}])
    expect("cluster plein non vu", backend.trouble(SID) == "place")
    answers["pods"] = pod(containerStatuses=[{"state": {"waiting": {"reason": "ImagePullBackOff"}}}])
    expect("image introuvable non vue", backend.trouble(SID) == "image")
    stored["status"] = {"conditions": [{"type": "ReplicaFailure", "status": "True", "message": "forbidden: exceeded quota: x"}]}
    expect("quota atteint non vu", backend.trouble(SID) == "quota")

    quota = {"items": [{"status": {"hard": {"pods": "9"}, "used": {"pods": "7"}}}, {"status": {"hard": {"memory": "1Gi"}}}]}
    backend.call = lambda method, path, *more, **options: quota if "/resourcequotas" in path else call(method, path, *more, **options)
    expect("places libres", backend.free() == 2)
    quota["items"].clear()
    expect("places sans quota", backend.free() is None)

    port = serve(type("H", (hub_server.Handler,), {"hub": hub}))
    backend.cache[SID].update(owner="alice", mission="archi/portail", awake=True)
    backend.get = lambda sid: dict(backend.cache[SID])
    backend.upstream = lambda record: {"url": "http://127.0.0.1:1", "password": "", "key": b"k"}
    hub.touch = hub.refresh = lambda record: None

    def waiting() -> str:
        value = hub.signer.sign("session", {"s": SID, "u": "alice", "l": "l1"}, 3500)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/", headers={"Host": f"s-{SID}.sessions.localhost:8780", "Cookie": f"msk_s={value}", "Accept": "text/html"})
        body = conn.getresponse().read().decode()
        conn.close()
        return body
    expect("blocage annoncé dès la première seconde", "Toutes les places" not in waiting())
    hub.waking[SID] = (time.time() - 20, time.time() - 5)
    expect("page d'attente sans la raison du blocage", "Toutes les places sont prises" in waiting())


def check_closed(hub) -> None:
    """Déconnexion du hub, accès retiré dans GitLab ou droit retiré sur la mission : page ouverte coupée, cookie sans effet."""
    port = serve(type("H", (hub_server.Handler,), {"hub": hub}))
    hub.backend.open("archi/portail", "alice", SID)
    hub.refresh = lambda record: None
    allowed = {"alice": True}
    hub_server.access.check = lambda config, mission, user, write, action=None: None if allowed.get(user) else "rôle insuffisant"

    def ask(login_id: str, path: str):
        value = hub.signer.sign("session", {"s": SID, "u": "alice", "l": login_id}, 3500)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", path, headers={"Host": f"s-{SID}.sessions.localhost:8780", "Cookie": f"msk_s={value}"})
        return conn, conn.getresponse()

    def cut(response) -> bool:
        end = time.monotonic() + 3
        try:
            while time.monotonic() < end:
                if not response.read1(1024):
                    return True
        except (OSError, http.client.HTTPException):
            return True
        return False
    hub.oauth.logins = {"l1": login(id="l1"), "l2": login(id="l2")}
    ticket = hub.ticket(SID, {"user": "alice", "id": "l1"})
    first, second = ask("l1", "/flux"), ask("l2", "/flux")
    expect("flux refusé", first[1].status == 200 and bool(first[1].read1(8)) and bool(second[1].read1(8)))
    hub.oauth.forget("l1")
    expect("déconnexion : page de session encore alimentée", cut(first[1]))
    expect("déconnexion : autre connexion coupée", bool(second[1].read1(8)))
    expect("déconnexion : cookie de session encore admis", ask("l1", "/api/x")[1].status == 401 and ask("l2", "/api/x")[1].status == 200)
    expect("déconnexion : ticket encore valable", hub.take_ticket(ticket, SID)[0] is None)
    expect("connexion fermée oubliée au redémarrage", "l1" in hub.snapshot()["closed"])
    GITLAB["code"] = 400
    hub.oauth.logins["l2"].update(token_exp=time.time() + 60, retry=0)
    hub.oauth.get("l2")
    GITLAB["code"] = 200
    expect("accès GitLab retiré : session encore ouverte", cut(second[1]) and ask("l2", "/api/x")[1].status == 401)
    hub.oauth.logins = {"l3": login(id="l3")}
    third = ask("l3", "/flux")
    allowed["alice"] = False
    hub.sweep()
    expect("droit retiré : flux encore alimenté", cut(third[1]))
    allowed["alice"] = True
    hub.sweep()
    end = time.monotonic() + 3
    while hub.flows and time.monotonic() < end:
        time.sleep(0.05)
    expect("requêtes relayées non oubliées", not hub.flows)


def check_restart(settings: dict) -> None:
    """Redémarrage du hub : connexions, ticket, démarrage et droits retirés repris ; rien de lisible sur le disque."""
    base = OUT / "redemarrage"
    first = hub_server.Hub(settings, base)
    first.recall()
    first.oauth.changed = first.keep
    first.oauth.logins = {"l1": login(id="l1"), "l2": login(id="l2"), "vieux": login(exp=time.time() - 5)}
    ticket = first.ticket(SID, {"user": "alice", "id": "l1"})
    first.kickoffs[SID], first.seen[SID] = {"title": "Mission secrète"}, time.time()
    first.revoked.add("b" * 32)
    first.keep()
    path = first.memory.path
    raw = path.read_text("utf-8")
    expect("état lisible sur le disque", not any(word in raw for word in ("jeton-0", "suite-0", "alice", "secrète")))
    expect(f"état ouvert à d'autres comptes ({path.stat().st_mode & 0o777:o})", path.stat().st_mode & 0o077 == 0)
    first.oauth.forget("l2")  # déconnexion : gardée tout de suite, pas au prochain passage

    second = hub_server.Hub(settings, base)
    second.recall()
    expect(f"connexions après redémarrage : {sorted(second.oauth.logins)}", sorted(second.oauth.logins) == ["l1"]
           and second.oauth.get("l1")["token"] == "jeton-0")
    expect("ticket perdu ou rejoué", second.take_ticket(ticket, SID)[0] == "alice" and second.take_ticket(ticket, SID)[0] is None)
    expect("démarrage, usage ou retrait oubliés", second.kickoffs[SID]["title"] == "Mission secrète" and time.time() - second.seen[SID] < 120
           and "b" * 32 in second.revoked)

    path.write_text(raw[:-3] + "abc", encoding="utf-8")
    changed = hub_server.Hub(settings, base)
    changed.recall()
    expect("état modifié accepté", not changed.oauth.logins)
    path.write_text(raw, encoding="utf-8")
    os.environ["HUB_SECRET"] = "x" * 40
    other = hub_server.Hub(settings, base)
    os.environ["HUB_SECRET"] = "h" * 40
    other.recall()
    expect("état lu avec une autre clé", not other.oauth.logins)

    memory_only = copy.deepcopy(settings)
    memory_only["hub"]["keep_logins"] = False
    hub = hub_server.Hub(memory_only, base)
    hub.recall()
    expect("keep_logins à false : connexions reprises", not hub.oauth.logins and hub.kickoffs)
    hub.oauth.logins = {"l1": login()}
    expect("keep_logins à false : jeton gardé", not {"logins", "tickets", "states"} & set(hub.snapshot()))

    done = threading.Event()
    hub.operations.start("k", "publier", "alice", ["x"], lambda op: done.wait(0.5))
    expect("arrêt sans attendre l'action en cours", hub.operations.drain(5) == 0)
    hub.operations.start("k2", "publier", "alice", ["x"], lambda op: done.wait(3))
    expect("arrêt bloqué par une action sans fin", hub.operations.drain(0.3) == 1)
    done.set()

    (base / "hub.json").write_text(json.dumps(settings), encoding="utf-8")
    process = subprocess.Popen([sys.executable, str(SCRIPTS / "hub_server.py"), "serve", "--config", str(base / "hub.json"), "--port", "0"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    while "listening" not in (process.stderr.readline() or "listening"):
        pass
    process.terminate()
    _, log = process.communicate(timeout=30)
    expect(f"arrêt propre : code {process.returncode}, {log[-300:]}", process.returncode == 0 and "hub_arrete" in log)


def first_layer() -> dict:
    return hub_server.couches.configured({})["myskills"]


def main() -> int:
    hub = hub_server.Hub(config(serve(GitLab), serve(Interface)), OUT)
    check_token(hub)
    hub.closed.clear()  # mêmes identifiants de connexion d'un contrôle à l'autre
    check_cookie(hub)
    check_closed(hub)
    hub.closed.clear()
    check_activity(hub)
    check_sleep(hub)
    check_kube()
    check_restart(config(serve(GitLab), serve(Interface)))
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
