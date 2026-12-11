"""Demande de fusion GitLab à la publication (session_entry.py, hub_server.py) : options de push.

Porte : Publier pousse avec merge_request.create, la cible (branche de base de la mission, gardée à la copie)
et le titre (message de l'utilisateur, sinon « Session de <nom> »), jamais de suppression de la branche source ;
numéro de la demande lu dans la réponse du serveur et gardé pour la branche poussée ; serveur sans options de
push : push simple ; branche de secours : demande vers la branche de la session ; publication sans demande :
aucune option. Hub : demande envoyée par le bouton Publier seulement, coupée par hub.merge_requests: false ;
lien construit par le hub (projet de la mission, numéro revérifié), affiché sur la carte de la session.

Usage : python demande_fusion.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SCRIPTS))
os.environ.setdefault("HUB_SECRET", "h" * 40)

errors: list[str] = []

HOOK = """#!/bin/sh
i=0
while [ "$i" -lt "${GIT_PUSH_OPTION_COUNT:-0}" ]; do
  eval "echo \\"\\$GIT_PUSH_OPTION_$i\\"" >> options.txt
  i=$((i + 1))
done
if [ "${GIT_PUSH_OPTION_COUNT:-0}" -gt 0 ]; then
  echo "View merge request for session/alice:"
  echo "  https://gitlab.example/archi/portail/-/merge_requests/7"
fi
"""


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def options(bare: Path) -> list[str]:
    path = bare / "options.txt"
    found = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    path.unlink(missing_ok=True)
    return found


def check_gate(temp: Path) -> None:
    spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    seed, bare = temp / "graine", temp / "origine.git"
    seed.mkdir()
    git("init", "--quiet", "-b", "principale", cwd=seed)
    (seed / "mission.json").write_text('{"name": "Portail"}', encoding="utf-8")
    git("add", "-A", cwd=seed)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "départ", cwd=seed)
    git("clone", "--quiet", "--bare", str(seed), str(bare), cwd=temp)
    git("config", "receive.advertisePushOptions", "true", cwd=bare)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text(HOOK, encoding="utf-8")
    hook.chmod(0o755)

    repo = entry.Repo(temp / "mission", temp / "etat", "session/alice")
    repo.prepare(str(bare), "principale", "jeton")
    repo.ready.set()
    repo.author = ("Alice Martin", "alice@exemple.fr")
    expect("base de la mission gardée à la copie", repo.setting("base") == "principale")

    (repo.work / "a.md").write_text("a", encoding="utf-8")
    repo.publish("jeton", "Lot 2 relu", merge_request=True)
    sent = options(bare)
    expect(f"options de push de la demande ({sent})", sent == ["merge_request.create", "merge_request.target=principale",
                                                             "merge_request.title=Lot 2 relu"])
    expect("pas de suppression de la branche source", not any("remove_source_branch" in o for o in sent))
    expect(f"numéro de la demande gardé ({repo.status().get('merge_request')})", repo.status().get("merge_request") == 7)
    expect("branche poussée", git("rev-parse", "session/alice", cwd=bare).strip() == repo.head())

    (repo.work / "b.md").write_text("b", encoding="utf-8")
    repo.publish("jeton", "", merge_request=True)
    expect("titre par défaut : Session de <nom>", "merge_request.title=Session de Alice Martin" in options(bare))

    (repo.work / "c.md").write_text("c", encoding="utf-8")
    repo.publish("jeton", "", merge_request=False)
    expect("publication sans demande : aucune option", options(bare) == [])

    git("config", "receive.advertisePushOptions", "false", cwd=bare)
    (repo.work / "d.md").write_text("d", encoding="utf-8")
    repo.publish("jeton", "x", merge_request=True)
    expect("serveur sans options de push : push simple",
           git("rev-parse", "session/alice", cwd=bare).strip() == repo.head() and not repo.last_error)

    repo.setting("target", "session/alice-secours-20261204")
    expect("secours : demande vers la branche de la session",
           "merge_request.target=session/alice" in repo.push_options(""))
    expect("secours : numéro d'une autre branche pas montré", repo.status().get("merge_request") is None)


def check_hub(temp: Path) -> None:
    import hub_server
    config = {"missions": {"portail": {"repo": "https://gitlab.example/archi/portail.git", "title": "Portail"}},
              "access": {"provider": "gitlab", "api": "https://gitlab.example/api/v4"},
              "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                      "gitlab": {"url": "https://gitlab.example/", "client_id": "hub"},
                      "backend": {"kind": "static", "upstream": "http://127.0.0.1:1", "key_env": "K"}}}
    hub = hub_server.Hub(config, temp)
    sent: list[dict] = []
    hub.gate = lambda record, method, path, timeout=150, body=b"": sent.append(json.loads(body)) or {"published": True}
    hub.oauth.logins["l"] = {"user": "alice", "name": "Alice", "email": "a@x", "token": "jeton", "exp": 1e12}
    record = {"id": "s1", "mission": "portail", "owner": "alice", "sealed": False, "created": 0}
    hub.synchro(record)
    hub.synchro(record, message="m", merge_request=True)
    expect(f"demande envoyée par Publier seulement ({sent})", "merge_request" not in sent[0] and sent[1].get("merge_request") is True)
    url = hub.merge_request_url("portail", {"merge_request": 7})
    expect(f"lien vers le projet de la mission ({url})", url == "https://gitlab.example/archi/portail/-/merge_requests/7")
    expect("numéro revérifié", all(hub.merge_request_url("portail", {"merge_request": bad}) == ""
                                   for bad in ("7", True, 0, -1, 10 ** 10, None)))
    hub.saves["s1"] = {"published": True, "ready": True, "merge_request": 7}
    page = hub_server.Handler.session_card(types.SimpleNamespace(hub=hub, simple=lambda: False), record, "Portail", "c")
    expect("lien sur la carte de la session", 'href="https://gitlab.example/archi/portail/-/merge_requests/7"' in page
           and "Demande de fusion !7" in page)
    config["hub"]["merge_requests"] = False
    off = hub_server.Hub(config, temp)
    off.gate, off.oauth = hub.gate, hub.oauth
    off.synchro(record, message="m", merge_request=True)
    expect("hub.merge_requests false", "merge_request" not in sent[-1])


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-fusion-") as temp:
        check_gate(Path(temp))
    with tempfile.TemporaryDirectory(prefix="myskills-fusion-") as temp:
        check_hub(Path(temp))
    print(json.dumps({"checks": "demande-fusion", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
