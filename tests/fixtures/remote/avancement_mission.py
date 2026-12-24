"""Avancement des missions sur l'accueil du hub (lib/avancement.py, porte, hub) : résumé d'un workflow (zone,
étape, position, ce qu'elle attend : en revue, à reprendre, en cours, à démarrer, terminé ; étapes sautées hors du
compte ; travaux en parallèle) ; mission sans workflow, fichier illisible, dossier « .. » et fichier trop gros
ignorés ; porte : lu au dernier commit par git (un lien vers un fichier hors de la mission ne donne rien), recalculé
quand HEAD change ; hub : session de l'utilisateur lue par sa porte, autres missions lues dans GitLab simulé avec
son jeton (branche principale, cache), texte borné et échappé, hub.progress: false le coupe.

Usage : python avancement_mission.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse, parse_qs

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SCRIPTS))
os.environ.setdefault("HUB_SECRET", "h" * 40)
import avancement  # noqa: E402

errors: list[str] = []
SEEN: list[tuple[str, str, str]] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


DEFINITION = {"stages": [{"id": "lecture", "label": "Lecture des documents", "phase": "lecture"},
                         {"id": "exigences", "label": "Exigences", "phase": "cadrage"},
                         {"id": "options", "label": "Options d'architecture", "phase": "solutioning", "facultative": True},
                         {"id": "cible", "label": "Architecture <b>cible</b>", "phase": "solutioning"},
                         {"id": "chiffrage", "label": "Chiffrage", "phase": "chiffrage"}]}


def state(*statuses: str, title: str = "Avant-vente") -> dict:
    return {"title": title, "definition": DEFINITION,
            "stages": [{"id": d["id"], "status": s} for d, s in zip(DEFINITION["stages"], statuses)], "entries": []}


FILES = {
    "mission.json": json.dumps({"name": "Portail", "workflows": [{"definition": "avant-vente"},
                                                                 {"definition": "architecture", "folder": "archi"},
                                                                 {"definition": "x", "folder": "../../etc"}]}),
    "workflow.json": json.dumps(state("validee", "validee", "sautee", "en-revue", "a-faire")),
    "archi/workflow.json": json.dumps(state("validee", "en-cours", "en-cours", "a-faire", "a-faire", title="Architecture")),
}


class GitLab(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        parts = url.path.split("/")
        # /api/v4/projects/<projet>/repository/files/<fichier>/raw
        project, path = unquote(parts[4]), unquote(parts[7])
        ref = parse_qs(url.query).get("ref", [""])[0]
        SEEN.append((project, path, self.headers.get("Authorization", "")))
        body = FILES.get(path) if project == "archi/portail" and ref == "principale" else None
        if body is None or self.headers.get("Authorization") != "Bearer jeton-alice":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def check_summary() -> None:
    found = avancement.summary(lambda p: FILES.get(p, "").encode() or None)
    expect(f"deux workflows, le « .. » ignoré ({len(found)})", len(found) == 2)
    first = found[0] if found else {}
    expect(f"avant-vente : étape en revue, sautée hors du compte ({first})",
           first.get("status") == "en-revue" and first.get("position") == 3 and first.get("total") == 4
           and first.get("phase") == "Solutioning" and first.get("done") == 2)
    text = avancement.line(first) if first else ""
    expect(f"ligne lisible ({text})", text == "Avant-vente · Solutioning · étape 3 sur 4, Architecture <b>cible</b> : en attente de validation")
    second = found[1] if len(found) > 1 else {}
    expect(f"architecture : en cours, une étape en parallèle ({second})",
           second.get("status") == "en-cours" and second.get("parallel") == 1 and second.get("stage") == "Exigences")
    expect("à reprendre passe avant en revue", avancement.workflow(state("validee", "a-reprendre", "a-faire", "en-revue", "a-faire"), "w")["status"] == "a-reprendre")
    expect("à démarrer", avancement.workflow(state("validee", "a-faire", "a-faire", "a-faire", "a-faire"), "w")["status"] == "a-faire")
    done = avancement.workflow(state("validee", "validee", "sautee", "validee", "validee"), "w")
    expect(f"terminé ({done})", done["status"] == "termine" and avancement.line(done) == "Avant-vente · terminé (4 étapes validées)")
    expect("mission sans mission.json : workflow.json à la racine",
           len(avancement.summary(lambda p: FILES["workflow.json"].encode() if p == "workflow.json" else None)) == 1)
    expect("fichiers illisibles ignorés", avancement.summary(lambda p: b"{" if p else None) == []
           and avancement.summary(lambda p: b"[1]") == [] and avancement.summary(lambda p: None) == [])
    expect("fichier trop gros ignoré", avancement.summary(lambda p: b" " * (avancement.MAX_FILE + 1)) == [])
    long = avancement.workflow({"title": "t" * 500, "stages": [{"id": "x", "status": "en-cours"}]}, "w")
    expect("titre borné", len(long["workflow"]) <= avancement.MAX_TEXT)
    hostile = avancement.clean([{"status": "en-cours", "workflow": "w" * 900, "total": "99999", "position": -3, "done": 1,
                                 "stage": "<script>", "phase": None, "parallel": 0}, {"status": "pirate"}, "x"] + [{"status": "a-faire"}] * 9)
    expect(f"résumé d'une porte revérifié ({hostile[:1]})", len(hostile) == avancement.MAX_WORKFLOWS
           and hostile[0]["total"] == 999 and hostile[0]["position"] == 0 and len(hostile[0]["workflow"]) <= avancement.MAX_TEXT)


def check_gate(temp: Path) -> None:
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    work, git_state = temp / "mission", temp / "etat"
    (work / "archi").mkdir(parents=True)
    for path, body in FILES.items():
        (work / path).write_text(body, encoding="utf-8")
    repo = entry.Repo(work, git_state, "session/alice")
    repo.run("init", "--quiet")
    repo.run("symbolic-ref", "HEAD", "refs/heads/session/alice")
    repo.ready.set()
    repo.commit("copie")
    status = repo.status()
    expect(f"porte : avancement dans l'état ({status.get('progress')})", len(status.get("progress") or []) == 2
           and status["progress"][0]["status"] == "en-revue")
    (work / "workflow.json").write_text(json.dumps(state("validee", "validee", "sautee", "validee", "en-cours")), encoding="utf-8")
    expect("porte : travail non commité pas encore compté", repo.status()["progress"][0]["status"] == "en-revue")
    repo.commit("sauvegarde")
    expect("porte : recalculé au nouveau commit", repo.status()["progress"][0]["stage"] == "Chiffrage")
    secret = temp / "secret.json"
    secret.write_text(json.dumps(state("en-cours", "a-faire", "a-faire", "a-faire", "a-faire", title="FUITE")), encoding="utf-8")
    (work / "workflow.json").unlink()
    (work / "workflow.json").symlink_to(secret)
    repo.commit("lien")
    shown = json.dumps(repo.status()["progress"], ensure_ascii=False)
    expect(f"porte : lien de l'agent suivi ({shown[:120]})", "FUITE" not in shown)


def check_hub(temp: Path) -> None:
    import hub_pages
    import hub_server
    gitlab = ThreadingHTTPServer(("127.0.0.1", 0), GitLab)
    threading.Thread(target=gitlab.serve_forever, daemon=True).start()
    api = f"http://127.0.0.1:{gitlab.server_port}/api/v4"
    config = {"missions": {}, "access": {"provider": "gitlab", "api": api},
              "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                      "gitlab": {"url": "http://127.0.0.1:1", "client_id": "hub"},
                      "backend": {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K"}}}
    hub = hub_server.Hub(config, temp)
    missions = [{"path": "archi/portail", "title": "Portail", "branch": "principale"},
                {"path": "archi/autre", "title": "Autre", "branch": "main"},
                {"path": "archi/ouverte", "title": "Ouverte", "branch": "main"}]
    hub.saves["s1"] = {"published": True, "progress": [{"status": "en-cours", "workflow": "Revue", "phase": "Cadrage",
                                                        "stage": "Exigences", "total": 6, "position": 2, "done": 1, "parallel": 0}]}
    found = hub.progress(missions, {"archi/ouverte": {"id": "s1"}}, "jeton-alice")
    expect(f"hub : GitLab lu sur la branche principale ({found.get('archi/portail')})",
           len(found.get("archi/portail") or []) == 2 and found.get("archi/autre") == [])
    expect("hub : session de l'utilisateur lue par sa porte, pas dans GitLab",
           (found.get("archi/ouverte") or [{}])[0].get("workflow") == "Revue"
           and not any(p == "archi/ouverte" for p, _, _ in SEEN))
    expect("hub : jeton de l'utilisateur", SEEN and all(token == "Bearer jeton-alice" for _, _, token in SEEN))
    before = len(SEEN)
    hub.progress(missions, {}, "jeton-alice")
    expect("hub : cache", len([s for s in SEEN[before:] if s[0] == "archi/portail"]) == 0)
    html_rows = hub_pages.progress_lines(found["archi/portail"])
    expect("hub : texte échappé", "&lt;b&gt;cible&lt;/b&gt;" in html_rows and "<b>cible" not in html_rows
           and 'class="progress wait"' in html_rows)
    config["hub"]["progress"] = False
    expect("hub : hub.progress false", hub_server.Hub(config, temp).progress(missions, {}, "jeton-alice") == {})
    gitlab.shutdown()


def main() -> int:
    check_summary()
    with tempfile.TemporaryDirectory() as temp:
        check_gate(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        check_hub(Path(temp))
    print(json.dumps({"checks": "avancement", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
