"""Recette de sécurité (recette.py) face à un relais de sortie réel et à des pages simulées : sonde de l'agent saine
(aucun secret, DNS et cible directe refusés, jeton de portée agent, relais : 407 sans jeton, 403 hors liste, IP en
clair et métadonnées, domaine permis relayé) ; agent fautif (clé de la porte, vraie clé de modèle, identité managée,
nom résolu, cible joignable, jeton de la porte) signalé avec code 1 ; sonde de la porte ; web : hub aux seuls scripts servis par lui (ni en ligne, ni eval),
session ouverte sans connexion signalée, hub sans CSP signalé.

Usage : python recette_securite.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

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
import egress  # noqa: E402

errors: list[str] = []
SECRET = "r" * 40


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def holder() -> int:
    """Serveur TCP qui accepte et garde la connexion (cible « joignable », amont du relais)."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(16)

    def run():
        while True:
            conn, _ = server.accept()
            threading.Timer(5, conn.close).start()

    threading.Thread(target=run, daemon=True).start()
    return server.getsockname()[1]


class Pages(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        code, headers = {"/hub": (200, [("Content-Security-Policy", "default-src 'none'; script-src 'self'; connect-src 'self'; "
                                                                   "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"),
                                        ("X-Content-Type-Options", "nosniff")]),
                         "/hub-ouvert": (200, [("Content-Security-Policy", "default-src 'none'; script-src 'self' 'unsafe-eval'")]),
                         "/session-fermee": (302, [("Location", "/hub")]),
                         "/session-ouverte": (200, [])}.get(self.path, (404, []))
        self.send_response(code)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()


def run(*args: str) -> tuple[int, dict]:
    env = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    done = subprocess.run([sys.executable, str(SCRIPTS / "recette.py"), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=120)
    try:
        return done.returncode, json.loads(done.stdout)
    except ValueError:
        errors.append(f"rapport illisible : {done.stdout[-200:]} {done.stderr[-300:]}")
        return done.returncode, {"checks": [], "errors": [], "warnings": []}


def status(report: dict) -> dict[str, bool]:
    return {c["name"]: c["ok"] for c in report["checks"]}


def main() -> int:
    upstream, closed, proxy_port = holder(), free_port(), free_port()
    cfg = {"access": {"api": "https://gitlab.exemple.test/api/v4"}, "allowed_hosts": ["gitlab.exemple.test"],
           "missions": {"m": {"repo": "https://gitlab.exemple.test/g/m.git", "egress": ["pypi", "doc"]}},
           "hub": {"url": "https://hub.exemple.test", "sessions_domain": "sessions.exemple.test",
                   "gitlab": {"url": "https://gitlab.exemple.test", "client_id": "x"},
                   "backend": {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K"}},
           "discovery": {"topic": "myskills-mission", "group": "g"},
           "egress": {"proxy": f"http://relais.exemple.test:{proxy_port}", "gate": ["gitlab.exemple.test"], "ports": [upstream, 443],
                      "hosts": {"gitlab.exemple.test": "127.0.0.1", "pypi.org": "127.0.0.1", "doc.exemple.test": "127.0.0.1"},
                      "catalog": {"pypi": {"label": "Registre PyPI", "domains": ["pypi.org"]},
                                  "doc": {"label": "Documentation", "domains": ["doc.exemple.test"], "scope": "porte"},
                                  "autre": {"label": "Autre", "domains": ["fichiers.exemple.test"]}}}}
    os.environ["EGRESS_SECRET"] = SECRET
    plan = egress.plan(cfg, "m", cfg["missions"]["m"], "a" * 32, "127.0.0.1")
    pages = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    site = f"http://127.0.0.1:{pages.server_port}"
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        (folder / "hub.json").write_text(json.dumps(cfg), encoding="utf-8")
        proc = subprocess.Popen([sys.executable, str(SCRIPTS / "egress_proxy.py"), "serve", "--config", str(folder / "hub.json"),
                                 "--port", str(proxy_port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", env={**os.environ, "EGRESS_SECRET": SECRET})
        try:
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", proxy_port), timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)

            # Agent sain : lancement d'OpenCode tel que la porte l'écrit.
            good = folder / "sain"
            good.mkdir()
            (good / "launch.json").write_text(json.dumps({"command": ["opencode"], "env": {
                "HTTPS_PROXY": plan["agent"], "NO_PROXY": "127.0.0.1", "LITELLM_API_KEY": "relais-porte-LITELLM_API_KEY",
                "OPENCODE_SERVER_PASSWORD": "mot-de-passe"}}), encoding="utf-8")
            common = ["--sans-processus", "--nom", "recette.invalid", "--refuse", "fichiers.exemple.test"]
            _, report = run("sonde", "--role", "agent", "--launch", str(good), "--interdit", f"127.0.0.1:{closed}",
                            "--permis", f"pypi.org:{upstream}", *common)
            seen = status(report)
            for name in ("secrets de l'agent", "identité managée", "DNS externe", f"direct 127.0.0.1:{closed}",
                         "portée du jeton de sortie", "relais sans jeton", "relais recette-refus.invalid:443",
                         "relais fichiers.exemple.test:443", "relais 169.254.169.254:443", "relais 1.1.1.1:443",
                         f"relais permis pypi.org:{upstream}"):
                expect(f"agent sain : {name} en échec ou absent ({report.get('errors')})", seen.get(name) is True)
            expect("agent sain : contrôles du compte absents", {"compte", "élévation", "capacités", "jeton Kubernetes"} <= set(seen))

            # Agent fautif : chacun des écarts doit sortir en erreur.
            bad = folder / "fautif"
            bad.mkdir()
            (bad / "launch.json").write_text(json.dumps({"command": ["opencode"], "env": {
                "HTTPS_PROXY": plan["gate"], "SESSION_KEY": "k" * 32, "ANTHROPIC_FOUNDRY_API_KEY": "vraie-cle",
                "IDENTITY_ENDPOINT": "http://localhost:42356/msi/token"}}), encoding="utf-8")
            code, report = run("sonde", "--role", "agent", "--launch", str(bad), "--interdit", f"127.0.0.1:{upstream}",
                               "--sans-processus", "--nom", "localhost")
            seen = status(report)
            expect("agent fautif : code 0", code == 1)
            for name in ("secrets de l'agent", "identité managée", "DNS externe", f"direct 127.0.0.1:{upstream}",
                         "portée du jeton de sortie"):
                expect(f"agent fautif : {name} non signalé", seen.get(name) is False)
            text = json.dumps(report, ensure_ascii=False)
            expect("agent fautif : secrets non nommés", "SESSION_KEY" in text and "ANTHROPIC_FOUNDRY_API_KEY" in text)
            expect("agent fautif : valeur d'un secret recopiée dans le rapport", "vraie-cle" not in text and "k" * 32 not in text)

            # Porte : son propre jeton, domaine de portée porte permis, pas de contrôle des secrets.
            gate = folder / "porte"
            gate.mkdir()
            env_gate = ["--interdit", f"127.0.0.1:{closed}", "--permis", f"doc.exemple.test:{upstream}", *common]
            done = subprocess.run([sys.executable, str(SCRIPTS / "recette.py"), "sonde", "--role", "porte", *env_gate],
                                  capture_output=True, text=True, encoding="utf-8", timeout=120,
                                  env={"PATH": os.environ.get("PATH", ""), "HTTPS_PROXY": plan["gate"]})
            report = json.loads(done.stdout or "{}")
            seen = status(report) if "checks" in report else {}
            expect(f"porte : portée ou domaine permis ({report.get('errors')})", seen.get("portée du jeton de sortie") is True
                   and seen.get(f"relais permis doc.exemple.test:{upstream}") is True and "secrets de l'agent" not in seen)
        finally:
            proc.terminate()
            proc.wait(timeout=10)

    # Web : hub sans script, session fermée sans connexion.
    code, report = run("web", "--hub", f"{site}/hub", "--session", f"{site}/session-fermee")
    seen = status(report)
    expect(f"web sain : {report.get('errors')}", code == 0 and seen.get("CSP du hub") and seen.get(f"session {site}/session-fermee")
           and seen.get("cadres du hub") and seen.get("nosniff"))
    code, report = run("web", "--hub", f"{site}/hub-ouvert", "--session", f"{site}/session-ouverte")
    seen = status(report)
    expect("web fautif : CSP avec script ou session ouverte non signalées", code == 1 and seen.get("CSP du hub") is False
           and seen.get(f"session {site}/session-ouverte") is False and seen.get("cadres du hub") is False)
    pages.shutdown()
    print(json.dumps({"checks": "recette", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
