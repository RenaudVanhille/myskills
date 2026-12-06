"""Sorties des sessions par nom de domaine, réglées par mission (lib/egress.py, egress_proxy.py) : configuration
contrôlée (joker trop large, adresse au lieu d'un nom, entrée inconnue refusés ; domaine où l'on écrit signalé) ;
jetons signés, falsification refusée ; porte avec GitLab, modèles et tout le choix de la mission, agent avec ses
seules entrées, aucune par défaut ; choix lu dans les topics sortie-<id> ; relais face à un serveur simulé :
domaine permis relayé et journalisé, sans jeton (407), domaine hors liste, adresse IP en clair, port refusé, adresse
privée sans egress.hosts, nom TLS différent du nom demandé, ECH, portée agent sans le domaine de la porte refusés ;
porte : relais de la porte jamais transmis à l'agent ; relais LLM de la porte par le tunnel ; backends Kubernetes
et Container Apps : jetons dans la session, renouvelés par set_egress, session sans DNS ; hub : sorties remises au
choix de la mission à l'entrée (une fois), choix d'un mainteneur écrit en topics GitLab (Developer refusé).

Usage : python sortie.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import base64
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

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SCRIPTS))
import egress  # noqa: E402

errors: list[str] = []
SECRET = "s" * 40


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def hello(name: str, ech: bool = False) -> bytes:
    """ClientHello TLS minimal avec SNI (et extension ECH si demandé)."""
    sni = name.encode()
    entry = b"\x00" + len(sni).to_bytes(2, "big") + sni
    ext = b"\x00\x00" + (len(entry) + 2).to_bytes(2, "big") + len(entry).to_bytes(2, "big") + entry
    if ech:
        ext += b"\xfe\x0d\x00\x01\x00"
    body = b"\x03\x03" + b"\x00" * 32 + b"\x00" + b"\x00\x02\x13\x01" + b"\x01\x00" + len(ext).to_bytes(2, "big") + ext
    message = b"\x01" + len(body).to_bytes(3, "big") + body
    return b"\x16\x03\x01" + len(message).to_bytes(2, "big") + message


def echo_server() -> int:
    """Serveur « distant » : renvoie ce qu'il reçoit, précédé de OK."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()

    def run():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            def answer(c=conn):
                data = c.recv(65536)
                c.sendall(b"OK" + data)
                c.close()
            threading.Thread(target=answer, daemon=True).start()
    threading.Thread(target=run, daemon=True).start()
    return server.getsockname()[1]


def connect(port: int, host: str, target_port: int, token: str | None, sni: str | None = None, ech: bool = False):
    """(code de réponse du relais, octets reçus après le tunnel)."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
        auth = ""
        if token is not None:
            auth = "Proxy-Authorization: Basic " + base64.b64encode(f"jeton:{token}".encode()).decode() + "\r\n"
        s.sendall(f"CONNECT {host}:{target_port} HTTP/1.1\r\nHost: {host}:{target_port}\r\n{auth}\r\n".encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = s.recv(4096)
            if not chunk:
                break
            head += chunk
        code = int(head.split(b" ")[1]) if head.startswith(b"HTTP/") else 0
        if code != 200:
            return code, b""
        record = hello(sni or host, ech)
        s.sendall(record)
        data = b""
        try:
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
        except OSError:
            pass
        return code, data


def config(port: int, proxy_port: int) -> dict:
    return {"access": {"api": "https://gitlab.exemple.test/api/v4"}, "allowed_hosts": ["gitlab.exemple.test"],
            "missions": {"m": {"repo": "https://gitlab.exemple.test/g/m.git", "egress": ["pypi", "doc"]}},
            "hub": {"url": "https://hub.exemple.test", "sessions_domain": "sessions.exemple.test",
                    "gitlab": {"url": "https://gitlab.exemple.test", "client_id": "x"},
                    "backend": {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K"}},
            "egress": {"proxy": f"http://relais.exemple.test:{proxy_port}", "gate": ["gitlab.exemple.test"],
                       "direct": ["litellm.interne"], "ports": [port],
                       "hosts": {"gitlab.exemple.test": "127.0.0.1", "pypi.org": "127.0.0.1", "doc.exemple.test": "127.0.0.1",
                                 "fichiers.exemple.test": "127.0.0.1"},
                       "catalog": {"pypi": {"label": "Registre PyPI", "domains": ["pypi.org"]},
                                   "doc": {"label": "Documentation", "domains": ["doc.exemple.test"], "scope": "porte"},
                                   "autre": {"label": "Autre", "domains": ["fichiers.exemple.test"]}}}}


def main() -> int:
    os.environ["EGRESS_SECRET"] = SECRET
    upstream = echo_server()
    proxy_port = free_port()
    cfg = config(upstream, proxy_port)

    # -- configuration ----------------------------------------------------------------------------
    bad = json.loads(json.dumps(cfg))
    bad["egress"]["gate"] += ["*.com", "10.0.0.1", "github.com"]
    bad["missions"]["m"]["egress"].append("inconnue")
    errs, warns = egress.problems(bad)
    expect("joker trop large accepté", any("*.com" in e for e in errs))
    expect("adresse au lieu d'un nom acceptée", any("10.0.0.1" in e for e in errs))
    expect("entrée de mission inconnue acceptée", any("inconnue" in e for e in errs))
    expect("domaine où l'on écrit non signalé", any("github.com" in w for w in warns))
    expect("configuration valide refusée", egress.problems(cfg) == ([], []))
    expect("matches : joker", egress.matches("a.b.exemple.com", ["*.exemple.com"]) and not egress.matches("exemple.com", ["*.exemple.com"]))
    expect("topics : choix", egress.of_topics(cfg, ["myskills-mission", "sortie-pypi", "sortie-absente"]) == ["pypi"])

    # -- jetons et plan ---------------------------------------------------------------------------
    plan = egress.plan(cfg, "m", cfg["missions"]["m"], "a" * 32, "10.1.2.3")
    gate, agent = plan["domains"]["porte"], plan["domains"]["agent"]
    expect("porte : GitLab et tout le choix", {"gitlab.exemple.test", "pypi.org", "doc.exemple.test"} <= set(gate))
    expect("agent : seules ses entrées", "pypi.org" in agent and "doc.exemple.test" not in agent and "gitlab.exemple.test" not in agent)
    expect("relais par adresse IP", "@10.1.2.3:" in plan["gate"])
    none = egress.plan(cfg, "m", {"repo": "x"}, "b" * 32, "10.1.2.3")
    expect("agent ouvert sans choix", none["agent"] == "" and none["domains"]["porte"] == ["gitlab.exemple.test"])
    token = plan["gate"].split(":")[2].split("@")[0]
    from urllib.parse import unquote
    token = unquote(token)
    expect("jeton illisible", (egress.read(SECRET.encode(), token) or {}).get("p") == "porte")
    forged = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
    expect("jeton falsifié accepté", egress.read(SECRET.encode(), forged) is None)
    expect("jeton d'une autre clé accepté", egress.read(b"x" * 40, token) is None)
    agent_token = unquote(plan["agent"].split(":")[2].split("@")[0])

    # -- environnement de l'agent -----------------------------------------------------------------
    env = {"PATH": "/bin", **egress.gate_env(plan)}
    egress.agent_env(env)
    expect("agent : relais de la porte transmis", token not in json.dumps(env))
    expect("agent : son relais absent", env.get("HTTPS_PROXY") == plan["agent"] and egress.AGENT_VAR not in env)
    expect("agent : appels locaux par le relais", "127.0.0.1" in env["NO_PROXY"] and "litellm.interne" in env["NO_PROXY"])
    env = {"PATH": "/bin", **egress.gate_env(none)}
    egress.agent_env(env)
    expect("agent sans choix : relais présent", not any(k in env for k in egress.PROXY_VARS))

    # -- relais -----------------------------------------------------------------------------------
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "hub.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        check = subprocess.run([sys.executable, str(SCRIPTS / "egress_proxy.py"), "check", "--config", str(path)],
                               capture_output=True, text=True, encoding="utf-8")
        expect(f"check refusé : {check.stdout[-300:]}", check.returncode == 0)
        hub_check = subprocess.run([sys.executable, str(SCRIPTS / "hub_server.py"), "check", "--config", str(path)],
                                   capture_output=True, text=True, encoding="utf-8")
        expect(f"hub check refusé : {hub_check.stdout[-300:]}", hub_check.returncode == 0)
        bad_path = Path(folder) / "mauvais.json"
        bad_path.write_text(json.dumps(bad), encoding="utf-8")
        bad_check = subprocess.run([sys.executable, str(SCRIPTS / "hub_server.py"), "check", "--config", str(bad_path)],
                                   capture_output=True, text=True, encoding="utf-8")
        expect("hub check : configuration fautive acceptée", bad_check.returncode == 1 and "*.com" in bad_check.stdout)
        proc = subprocess.Popen([sys.executable, str(SCRIPTS / "egress_proxy.py"), "serve", "--config", str(path),
                                 "--port", str(proxy_port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", env={**os.environ, "EGRESS_SECRET": SECRET})
        try:
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", proxy_port), timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            code, data = connect(proxy_port, "pypi.org", upstream, token)
            expect(f"domaine permis non relayé ({code})", code == 200 and data.startswith(b"OK\x16\x03"))
            code, _ = connect(proxy_port, "pypi.org", upstream, None)
            expect(f"sans jeton : {code}", code == 407)
            code, _ = connect(proxy_port, "pypi.org", upstream, forged)
            expect(f"jeton falsifié : {code}", code == 407)
            code, _ = connect(proxy_port, "fichiers.exemple.test", upstream, token)
            expect(f"domaine hors liste : {code}", code == 403)
            code, _ = connect(proxy_port, "127.0.0.1", upstream, token)
            expect(f"adresse IP en clair : {code}", code == 403)
            code, _ = connect(proxy_port, "pypi.org", upstream + 1 if upstream < 65535 else upstream - 1, token)
            expect(f"port refusé : {code}", code == 403)
            code, data = connect(proxy_port, "pypi.org", upstream, token, sni="fichiers.exemple.test")
            expect("nom TLS différent relayé", data == b"")
            code, data = connect(proxy_port, "pypi.org", upstream, token, ech=True)
            expect("ECH relayé", data == b"")
            code, _ = connect(proxy_port, "doc.exemple.test", upstream, agent_token)
            expect(f"agent : domaine de la porte : {code}", code == 403)
            code, data = connect(proxy_port, "pypi.org", upstream, agent_token)
            expect(f"agent : son domaine non relayé ({code})", code == 200 and data.startswith(b"OK"))
        finally:
            proc.terminate()
            out, err = proc.communicate(timeout=10)
        events = [json.loads(line) for line in err.splitlines() if line.startswith("{")]
        done = [e for e in events if e.get("evenement") == "sortie"]
        expect("sortie non journalisée", any(e.get("domaine") == "pypi.org" and e.get("session") == "a" * 32
                                             and e.get("mission") == "m" for e in done))
        expect("contenu journalisé", "OK" not in err and "\\u0016" not in err)
        reasons = {e.get("raison") for e in events if e.get("evenement") == "sortie_refusee"}
        for reason in ("jeton absent ou invalide", "domaine hors de la liste", "adresse IP en clair", "port refusé",
                       "nom TLS différent du nom demandé", "ECH"):
            expect(f"refus non journalisé : {reason}", reason in reasons)
        expect(f"rapport du relais : {out[-200:]}", json.loads(out.strip().splitlines()[-1])["errors"] == [])

    # -- résolution du relais : adresses internes refusées hors egress.hosts --------------------------
    import egress_proxy
    real = socket.getaddrinfo
    answers = {"interne.test": ["10.0.0.5"], "meta.test": ["169.254.169.254"], "mixte.test": ["93.184.216.34", "192.168.1.2"],
               "public.test": ["93.184.216.34"], "v6.test": ["::ffff:10.0.0.7"]}
    socket.getaddrinfo = lambda host, port, **kw: [(2, 1, 6, "", (a, port)) for a in answers.get(host, [])]
    try:
        probe = type("Probe", (egress_proxy.Proxy,), {"rules": {"hosts": {"fixe.test": "10.9.9.9"}}})
        resolve = lambda host: egress_proxy.Proxy.resolve(probe.__new__(probe), host, 443)  # noqa: E731
        for host in ("interne.test", "meta.test", "mixte.test", "v6.test"):
            expect(f"adresse interne admise : {host}", resolve(host) == (None, "adresse non publique"))
        expect("adresse publique refusée", resolve("public.test") == ("93.184.216.34", ""))
        expect("egress.hosts ignoré", resolve("fixe.test") == ("10.9.9.9", ""))
        expect("nom inconnu admis", resolve("absent.test")[0] is None)
    finally:
        socket.getaddrinfo = real

    # -- relais LLM de la porte par le tunnel -----------------------------------------------------
    class Seen(BaseHTTPRequestHandler):
        def do_CONNECT(self):
            Seen.lines.append((self.path, self.headers.get("Proxy-Authorization", "")))
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass
    Seen.lines = []
    fake = ThreadingHTTPServer(("127.0.0.1", 0), Seen)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    saved = {k: os.environ.get(k) for k in (*egress.PROXY_VARS, *egress.NO_PROXY_VARS)}
    try:
        for k in saved:
            os.environ.pop(k, None)
        os.environ["HTTPS_PROXY"] = f"http://jeton:abc@127.0.0.1:{fake.server_port}"
        os.environ["NO_PROXY"] = "litellm.interne,127.0.0.1"
        conn = egress.connection("https://modele.exemple.test/v1", 5)
        try:
            conn.request("GET", "/v1")
        except OSError:
            pass
        expect("relais LLM : tunnel absent", Seen.lines and Seen.lines[0][0] == "modele.exemple.test:443"
               and Seen.lines[0][1] == "Basic " + base64.b64encode(b"jeton:abc").decode())
        direct = egress.connection("https://litellm.interne/v1", 5)
        expect("relais LLM : NO_PROXY ignoré", direct.host == "litellm.interne" and not getattr(direct, "_tunnel_host", None))
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        fake.shutdown()

    # -- backends ---------------------------------------------------------------------------------
    import k8s_sessions
    import aca_sessions
    kcfg = {"hub": {"backend": {"kind": "kubernetes", "image": "img", "namespace": "ns", "api": "https://127.0.0.1:1"}}}
    kube = k8s_sessions.KubeBackend(kcfg, lambda p, v: "k" * 40, lambda *a, **k: None)
    items = dict((kind, body) for kind, body in kube.resources("m", "u", "c" * 32, "https://g/m.git", "main", 1, None, plan))
    deployment = items["deployments"]
    pod = deployment["spec"]["template"]
    gate_env = {e["name"]: e for e in pod["spec"]["containers"][0]["env"]}
    agent_env = {e["name"] for e in pod["spec"]["containers"][1]["env"]}
    expect("k8s : jeton de la porte absent", pod["metadata"]["annotations"]["myskills/egress-gate"] == plan["gate"]
           and "fieldRef" in gate_env["HTTPS_PROXY"]["valueFrom"])
    expect("k8s : jeton de l'agent dans son conteneur", not agent_env & {"HTTPS_PROXY", "EGRESS_AGENT_PROXY"})
    expect("k8s : session avec DNS", pod["spec"].get("dnsPolicy") == "None")
    expect("k8s : empreinte absente", deployment["metadata"]["annotations"]["myskills/egress"] == plan["fp"])
    patches = []
    kube.call = lambda method, path, body=None, ok=(), patch=False: patches.append((method, path, body))
    kube.set_egress("c" * 32, none)
    expect("k8s : set_egress", patches and patches[0][2]["spec"]["template"]["metadata"]["annotations"]["myskills/egress-gate"] == none["gate"]
           and patches[0][2]["metadata"]["annotations"]["myskills/egress"] == none["fp"])

    acfg = {"hub": {"backend": {"kind": "aca", "image": "img", "gate_image": "porte", "subscription": "s", "resource_group": "g",
                                "environment": "e", "storage_account": "a"}}}
    aca = aca_sessions.AcaBackend(acfg, lambda p, v: "k" * 40, lambda *a, **k: None)
    body = aca.app_body("s-x", {"mission": "m"}, "u", "d" * 32, "https://g/m.git", "main", None, plan)
    containers = body["properties"]["template"]["containers"]
    gate_vars = {e["name"]: e.get("value") for e in containers[0]["env"]}
    expect("aca : relais de la porte absent", gate_vars.get("HTTPS_PROXY") == plan["gate"] and gate_vars.get("EGRESS_AGENT_PROXY") == plan["agent"])
    expect("aca : relais dans le conteneur de l'agent", not any(e["name"] in ("HTTPS_PROXY", "EGRESS_AGENT_PROXY") for e in containers[1]["env"]))
    calls = []

    def arm(method, url, api, body=None, ok=()):
        calls.append((method, url, body))
        return 200, {"properties": {"template": {"containers": [{"name": "session", "env": containers[0]["env"]}, containers[1]]}}}
    aca.arm.call = arm
    aca.set_egress("d" * 32, none)
    patched = [c for c in calls if c[0] == "PATCH" and "tags" not in c[1]]
    new_env = {e["name"]: e.get("value") for e in patched[0][2]["properties"]["template"]["containers"][0]["env"]}
    expect("aca : set_egress", new_env.get("HTTPS_PROXY") == none["gate"] and new_env.get("EGRESS_AGENT_PROXY") == ""
           and sum(1 for e in patched[0][2]["properties"]["template"]["containers"][0]["env"] if e["name"] == "HTTPS_PROXY") == 1)
    expect("aca : étiquette egress", any("tags" in c[1] and c[2]["properties"]["tags"]["egress"] == none["fp"] for c in calls))

    # -- hub : sorties appliquées à l'entrée, choix d'un mainteneur ------------------------------------
    import hub_server
    import creation
    import access
    hcfg = json.loads(json.dumps(cfg))
    hcfg["egress"]["proxy"] = "http://10.1.2.3:3128"
    hub_server.audit = lambda *args, **fields: None
    with tempfile.TemporaryDirectory() as temp:
        hub = hub_server.Hub(hcfg, Path(temp))
        applied = []

        class Backend:
            can_set_egress = True

            def set_egress(self, sid, plan):
                applied.append((sid, plan["fp"]))
        hub.backend = Backend()
        record = {"id": "e" * 32, "mission": "m", "owner": "u", "egress": ""}
        expect("hub : entrée refusée", hub.apply_egress(record, "u") == "")
        expected = egress.plan(hcfg, "m", hcfg["missions"]["m"], "e" * 32, "10.1.2.3")["fp"]
        expect("hub : sorties non appliquées", applied == [("e" * 32, expected)])
        record["egress"] = expected
        hub.apply_egress(record, "u")
        expect("hub : session redémarrée sans changement", len(applied) == 1)
        hcfg["egress"]["proxy"] = "http://relais.invalid:3128"
        record["egress"] = ""
        expect("hub : relais introuvable ignoré", "relais de sortie relais.invalid introuvable" in hub.apply_egress(record, "u"))
        hcfg["egress"]["proxy"] = "http://10.1.2.3:3128"
        expect("hub : cases", hub_server.picked(hcfg, {"sortie-pypi": "1", "sortie-x": "1", "sortie-doc": "0"}) == ["pypi"])
        expect("création : topics", creation.topics_of(hcfg, ["autre", "pypi"]) == ["sortie-pypi", "sortie-autre"])
        hcfg["missions"]["g/m"] = {"repo": "https://gitlab.exemple.test/g/m.git", "_discovered": True, "_seen": time.monotonic(),
                                   "egress": []}
        calls = []

        def gitlab(config, method, path, body=None):
            calls.append((method, path, body))
            return (200, {"id": 7, "topics": ["myskills-mission", "couche-bmad", "sortie-doc"]}) if method == "GET" else (200, {})
        real_call, real_level = creation._call, access.level
        creation._call = gitlab
        try:
            access.level = lambda config, name, user: 30
            try:
                creation.set_exits(hcfg, "g/m", "dev", ["pypi"])
                expect("sorties : Developer accepté", False)
            except creation.CreationError as error:
                expect("sorties : refus du Developer", "Maintainer" in str(error))
            access.level = lambda config, name, user: 40
            saved = creation.set_exits(hcfg, "g/m", "chef", ["pypi"])
            put = [c for c in calls if c[0] == "PUT"]
            expect("sorties : topics", saved == ["pypi"] and put and put[0][2]["topics"] == ["myskills-mission", "couche-bmad", "sortie-pypi"])
            expect("sorties : mission à jour", hcfg["missions"]["g/m"]["egress"] == ["pypi"])
            try:
                creation.set_exits(hcfg, "g/m", "chef", ["absente"])
                expect("sorties : entrée inconnue acceptée", False)
            except creation.CreationError:
                pass
        finally:
            creation._call, access.level = real_call, real_level

    print(json.dumps({"checks": "sortie", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
