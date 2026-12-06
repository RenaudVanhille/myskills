"""Interface des backends de sessions (lib/backends.py) : forme des trois classes (héritage, signatures,
capacités déclarées cohérentes avec sleep et set_egress), choix par hub.backend.kind, conformité du backend
static (cycle d'une session) ; le hub ne connaît plus les plateformes (ni aca_sessions, ni k8s_sessions,
ni hasattr) ; contrôles de configuration propres au backend (clé de la porte du backend static hors de la
machine). Les backends aca et kubernetes jouent la même conformité dans leurs cas, plateforme simulée.

Usage : python backends_sessions.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
import backends  # noqa: E402
import conformite_backend  # noqa: E402
import hub_server  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-backends-"))
errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def main() -> int:
    for kind in backends.KINDS:
        errors.extend(conformite_backend.shape(backends.backend_class(kind)))

    os.environ.update(HUB_SECRET="h" * 40, GATE_KEY="k" * 40)
    config = {"missions": {"archi/portail": {"repo": "https://gitlab.exemple.local/archi/portail.git", "base": "main"}},
              "access": {"provider": "gitlab", "api": "https://gitlab.exemple.local/api/v4"},
              "allowed_hosts": ["gitlab.exemple.local"],
              "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                      "gitlab": {"url": "https://gitlab.exemple.local", "client_id": "hub", "client_secret_env": "S"},
                      "backend": {"kind": "static", "upstream": "http://127.0.0.1:8781", "key_env": "GATE_KEY"}}}
    hub = hub_server.Hub(config, OUT)
    expect("backend static non choisi", isinstance(hub.backend, backends.StaticBackend))
    errors.extend(conformite_backend.behaviour(hub.backend, "archi/portail", "alice", "a" * 32, "b" * 32))
    expect("hub_server connaît encore une plateforme",
           not any(word in (SCRIPTS / "hub_server.py").read_text(encoding="utf-8")
                   for word in ("aca_sessions", "k8s_sessions", "hasattr(", "StaticBackend")))

    exposed = json.loads(json.dumps(config))
    exposed["hub"].update(url="https://hub.exemple.local", secure_cookies=True)
    exposed["hub"]["backend"].pop("key_env")
    expect("static sans clé de la porte accepté hors de la machine",
           any("backend/key_env" in e for e in hub_server.check(exposed, OUT)))
    expect(f"configuration static refusée : {hub_server.check(config, OUT)}", hub_server.check(config, OUT) == [])

    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
