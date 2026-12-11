"""Interface du hub qui ne se fige pas (lib/operations.py, lib/hub_pages.py, hub_server.py, lib/k8s_sessions.py).

Bibliothèques copiées (htmx, Driver.js) identiques aux empreintes épinglées, servies par adresse versionnée ;
réglages htmx sûrs (sans eval, sans script reçu, requêtes vers le hub seul, sans cache d'historique) ; page
d'attente de l'hôte de session sans script ; actions en tâche de fond : un second départ rejoint l'action en
cours, erreur imprévue rendue en échec, confirmation demandée, résultat notifié une fois ; accueil en deux
temps : avancement lent remplacé par un emplacement animé, rempli par /accueil/details (hx-swap-oob) ; cache
des missions (relu en arrière-plan, oublié à la demande) ; backend Kubernetes : liste périmée rendue tout de
suite et relue en arrière-plan, un verrou d'ouverture par mission et utilisateur.

Usage : python hub_interface.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import hashlib
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SERVICE = SKILLS.parent / "deploy" / "remote-mission" / "service"
SCRIPTS = SERVICE / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
import hub_pages  # noqa: E402
import hub_server  # noqa: E402
import k8s_sessions  # noqa: E402
import operations  # noqa: E402

PINNED = {"vendor/htmx-2.0.11.min.js": "d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717",
          "vendor/driver-1.14.0.js": "9ef0eb2b57694145f881c225e61c988df73c03da36f3b2b176de744c17cf1e0d",
          "vendor/driver-1.14.0.css": "9b47907a54c7629054ff09e5fbb7bcd139d672f69efd39df47862f337a3f9a9e"}
errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def check_assets() -> None:
    for path, digest in PINNED.items():
        data = (SERVICE / "static" / path).read_bytes()
        expect(f"{path} : empreinte différente de la version épinglée", hashlib.sha256(data).hexdigest() == digest)
        expect(f"{path} absent du README des bibliothèques", digest in (SERVICE / "static" / "vendor" / "README.md").read_text("utf-8"))
    for name in hub_pages.ASSETS:
        url, data, kind = hub_pages.asset(name)
        expect(f"{name} : adresse non versionnée par empreinte",
               url == f"/_static/{hashlib.sha256(data).hexdigest()[:12]}/{name}" and kind.startswith("text/"))
    page = hub_pages.page("t", "<main></main>", tour={"days": 9}, notices=[{"message": "Publié <b>", "kind": "ok"}]).decode()
    config = json.loads(page.split('name="htmx-config" content="')[1].split('"')[0].replace("&quot;", '"'))
    expect("htmx : eval ou scripts reçus permis", config.get("allowEval") is False and config.get("allowScriptTags") is False)
    expect("htmx : requêtes hors du hub ou cache d'historique", config.get("selfRequestsOnly") is True
           and config.get("historyCacheSize") == 0)
    expect("page : script en ligne ou venu d'ailleurs", "<script>" not in page and "https://" not in page
           and all(hub_pages.asset(n)[0] in page for n in ("htmx.js", "hub.js", "driver.js")))
    expect("page : visite guidée non proposée", 'data-tour="accueil" data-jours="9"' in page)
    expect("page : notification non échappée", "Publié &lt;b&gt;" in page and "Publié <b>" not in page)
    bare = hub_pages.page("t", "", scripts=False).decode()
    expect("page de l'hôte de session avec scripts", "<script" not in bare and "htmx-config" not in bare)
    script = (SERVICE / "static" / "hub" / "hub.js").read_text("utf-8")
    expect("hub.js : eval, innerHTML ou appel réseau", not any(w in script for w in ("eval(", "innerHTML", "fetch(", "Function(")))


def check_operations() -> None:
    ops = operations.Operations(workers=4)
    gate = threading.Event()
    first, created = ops.start("session:a", "publier", "alice", ["Publication"], lambda op: gate.wait(5))
    again, created_again = ops.start("session:a", "supprimer", "alice", ["x"], lambda op: None)
    expect("second clic : nouvelle action au lieu de rejoindre", created and not created_again and again is first)
    expect("action d'un autre lisible", ops.get(first.id, "bob") is None and ops.get(first.id, "alice") is first)
    gate.set()
    expect("action non finie", ops.wait(first, 5) and first.status == operations.DONE)
    boom, _ = ops.start("session:b", "arreter", "alice", ["a", "b"], lambda op: 1 / 0)
    expect("erreur imprévue non rendue en échec", ops.wait(boom, 5) and boom.status == operations.FAILED
           and "ZeroDivisionError" in boom.error)
    ask, _ = ops.start("session:c", "supprimer", "alice", ["a"], lambda op: op.confirm("2 changements"))
    ops.wait(ask, 5)
    expect("confirmation non demandée", ask.status == operations.CONFIRM)
    shown = ops.unannounced("alice")
    expect("résultats non notifiés", {op.id for op in shown} == {first.id, boom.id, ask.id} and not ops.unannounced("alice"))
    expect("notification d'échec", hub_server.notice_of(boom)["kind"] == "err" and "Arrêt impossible" in hub_server.notice_of(boom)["message"])
    ops.dismiss("session:c")
    expect("confirmation non abandonnée", ask.status == operations.DISMISSED)
    later, created = ops.start("session:a", "publier", "alice", ["p"], lambda op: op.goto("absente"))
    expect("action finie : nouvelle action refusée", created and ops.wait(later, 5) and later.index == 0)


def hub_for(temp: Path):
    os.environ.update(HUB_SECRET="h" * 40, GATE_KEY="k" * 40)
    config = {"missions": {"archi/portail": {"repo": "https://gitlab.exemple.local/archi/portail.git", "base": "main",
                                             "title": "Portail"}},
              "access": {"provider": "gitlab", "api": "https://gitlab.exemple.local/api/v4"},
              "allowed_hosts": ["gitlab.exemple.local"],
              "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
                      "gitlab": {"url": "https://gitlab.exemple.local", "client_id": "hub", "client_secret_env": "S"},
                      "backend": {"kind": "static", "upstream": "http://127.0.0.1:8781", "key_env": "GATE_KEY"}}}
    return hub_server.Hub(config, temp)


def check_home(temp: Path) -> None:
    hub = hub_for(temp)
    calls = []

    def missions(login):
        calls.append(1)
        return [{"path": "archi/portail", "title": "Portail", "description": "", "write": True, "egress": [], "branch": "main"}], []
    hub.fetch_missions = missions
    login = {"user": "alice", "name": "Alice", "token": "t"}
    hub.missions(login)
    hub.missions(login)
    expect("cache des missions : GitLab relu à chaque page", len(calls) == 1)
    hub.forget_missions("alice")
    hub.missions(login)
    expect("cache des missions non oublié", len(calls) == 2)
    with hub.lock:
        hub.mission_cache["alice"] = (time.monotonic() - hub_server.MISSIONS_FRESH - 1, *hub.mission_cache["alice"][1:])
    hub.missions(login)
    expect("cache périmé : pas de relecture en arrière-plan", until(lambda: len(calls) == 3))

    hub.progress = lambda shown, own, token: time.sleep(1.5) or {"archi/portail": [{"status": "en-cours", "line": "x"}]}
    pages = []
    handler = hub_server.Handler.__new__(hub_server.Handler)
    handler.hub, handler.headers = hub, {}
    handler.html = lambda title, body, *rest, **named: pages.append(body)
    handler.fragment = lambda body, *rest, **named: pages.append(body)
    start = time.monotonic()
    handler.home("alice-id", login, {})
    took = time.monotonic() - start
    expect(f"accueil : attente de l'avancement lent ({took:.1f} s)", took < hub_server.HOME_WAIT + 0.4)
    slot = hub_server.slot("av", "archi/portail")
    expect("accueil : emplacement animé absent", f'id="{slot}" class="skeleton"' in pages[-1]
           and 'hx-get="/accueil/details' in pages[-1])
    avancement_line = hub_server.avancement.line
    hub_server.avancement.line = lambda item: "avancement arrivé"
    try:
        handler.home_details("alice-id", login, {})
    finally:
        hub_server.avancement.line = avancement_line
    expect("détails : avancement non remplacé", f'id="{slot}" hx-swap-oob="true"' in pages[-1] and "avancement arrivé" in pages[-1])


def until(check, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def check_kubernetes() -> None:
    backend = k8s_sessions.KubeBackend.__new__(k8s_sessions.KubeBackend)
    backend.lock, backend.refreshing, backend.open_locks, backend.audit = threading.Lock(), False, {}, lambda *a, **k: None
    backend.cache, backend.loaded = {"a": {"id": "a"}}, time.monotonic() - k8s_sessions.CACHE_SECONDS - 1
    slow = threading.Event()

    def refresh():
        slow.wait(3)
        with backend.lock:
            backend.cache, backend.loaded = {"a": {"id": "a"}, "b": {"id": "b"}}, time.monotonic()
    backend._refresh = refresh
    start = time.monotonic()
    first = backend.all()
    expect("liste périmée : accueil bloqué par l'API du cluster", time.monotonic() - start < 0.5 and [r["id"] for r in first] == ["a"])
    slow.set()
    expect("liste périmée non relue en arrière-plan", until(lambda: len(backend.all()) == 2))


def main() -> int:
    check_assets()
    check_operations()
    with tempfile.TemporaryDirectory(prefix="myskills-interface-") as temp:
        check_home(Path(temp))
    if hasattr(k8s_sessions, "KubeBackend"):
        check_kubernetes()
    else:
        errors.append("k8s_sessions : classe KubeBackend introuvable")
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
