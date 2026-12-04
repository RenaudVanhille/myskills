"""Page d'attente du réveil d'une session (lib/demarrage.py, hub_server.py, session_entry.py) : étapes réelles.

Étapes faites, en cours et à venir dans l'ordre (conteneur, copie ou reprise, outils, OpenCode, conversation) ;
étape inconnue : la première ; reprise de l'espace nommée comme telle ; hub (session injoignable) : étape du
conteneur en cours, durée depuis la première attente, remise à zéro après une minute sans attente ; porte
(espace pas prêt) : étape courante dans son état et sa page ; pages sans script, rechargées par meta refresh.

Usage : python page_reveil.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import types
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SCRIPTS))
os.environ.setdefault("HUB_SECRET", "h" * 40)
import demarrage  # noqa: E402

errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def states(fragment: str) -> list[str]:
    return re.findall(r'<li class="(\w+)">', fragment)


def check_steps() -> None:
    expect("étapes dans l'ordre", states(demarrage.steps("opencode")) == ["done", "done", "done", "now", "todo"])
    expect("étape inconnue : la première", states(demarrage.steps("<x>")) == ["now", "todo", "todo", "todo", "todo"])
    expect("reprise nommée", "Reprise de l" in demarrage.steps("outils", True)
           and "Copie de la mission" not in demarrage.steps("outils", True))
    expect("durée lisible", demarrage.elapsed(42) == "Depuis 42 s" and demarrage.elapsed(185) == "Depuis 3 min")
    page = demarrage.gate_page("copie", False, 12).decode("utf-8")
    expect("page de la porte sans script, rechargée",
           "<script" not in page and 'http-equiv="refresh"' in page and "Depuis 12 s" in page)


def check_gate(temp: Path) -> None:
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    repo = entry.Repo(temp / "mission", temp / "etat", "session/alice")
    expect("porte : copie attendue au départ", repo.status().get("stage") == "copie")
    repo.stage = "opencode"
    expect("porte : étape dans l'état", repo.status().get("stage") == "opencode")
    sent: list = []
    fake = types.SimpleNamespace(command="GET", headers={"Accept": "text/html"}, repo=repo,
                                 send_response=lambda code: sent.append(code), send_header=lambda *a: None,
                                 end_headers=lambda: None, wfile=types.SimpleNamespace(write=sent.append))
    entry.Gate.waiting(fake)
    body = sent[-1].decode("utf-8")
    expect(f"porte : page d'attente avec l'étape courante ({sent[:1]})",
           sent[0] == 503 and states(body) == ["done", "done", "done", "now", "todo"] and "<script" not in body)


def check_hub(temp: Path) -> None:
    import hub_server
    config = {"missions": {}, "access": {"provider": "gitlab", "api": "https://gitlab.example/api/v4"},
              "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                      "gitlab": {"url": "https://gitlab.example", "client_id": "hub"},
                      "backend": {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K"}}}
    hub = hub_server.Hub(config, temp)
    pages: list = []

    def visit() -> str:
        fake = types.SimpleNamespace(command="GET", headers={"Accept": "text/html"}, hub=hub, record={"id": "s1"},
                                     send=lambda code, body, *rest: pages.append((code, body.decode("utf-8"))))
        hub_server.Handler.unreachable(fake, OSError("refus"))
        return pages[-1][1]
    first = visit()
    expect("hub : étape du conteneur en cours", states(first)[:2] == ["now", "todo"] and pages[-1][0] == 503)
    expect("hub : sans script, rechargée", "<script" not in first and 'http-equiv="refresh"' in first)
    hub.waking["s1"] = (time.time() - 30, time.time() - 5)
    expect("hub : durée depuis la première attente", "Depuis 30 s" in visit())
    hub.waking["s1"] = (time.time() - 900, time.time() - 400)
    expect("hub : nouvelle attente remise à zéro", "Depuis 0 s" in visit())


def main() -> int:
    check_steps()
    with tempfile.TemporaryDirectory(prefix="myskills-reveil-") as temp:
        check_gate(Path(temp))
    with tempfile.TemporaryDirectory(prefix="myskills-reveil-") as temp:
        check_hub(Path(temp))
    print(json.dumps({"checks": "page-reveil", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
