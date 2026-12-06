"""Backend Container Apps du hub (lib/aca_sessions.py) face à Azure Resource Manager simulé en local.

Jeton de l'identité managée (en-tête vérifié), création d'une session (partage, stockage de
l'environnement avec la clé du compte, app interne étiquetée, secrets dérivés de la clé du hub et
jamais en clair dans les variables, branche propre à l'utilisateur, agent sous son compte, sonde de
la porte), session reprise au lieu d'être dupliquée, sessions retrouvées par leurs étiquettes après
un redémarrage du hub (apps étrangères ignorées, pages suivies), adresse et clé de la porte,
arrêt puis nettoyage du stockage et du partage, réouverture refusée pendant l'arrêt, identité absente
et page hors d'Azure refusées, contrôle des droits : session d'un utilisateur révoqué arrêtée.

Usage : python aca_sessions.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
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
import aca_sessions  # noqa: E402
import conformite_backend  # noqa: E402
import hub_server  # noqa: E402
import oauth  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-aca-"))
SUB, RG, ENVNAME = "11111111-2222-3333-4444-555555555555", "rg-missions", "msk-env"
GROUP = f"/subscriptions/{SUB}/resourceGroups/{RG}"
ENV_ID = f"{GROUP}/providers/Microsoft.App/managedEnvironments/{ENVNAME}"
APPS = f"{GROUP}/providers/Microsoft.App/containerApps"
errors: list[str] = []
RESOURCES: dict[str, dict] = {}
STATE = {"deleting_gets": 0, "bad_token": 0, "next_host": ""}


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class Identity(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        ok = self.headers.get("X-IDENTITY-HEADER") == "entete-identite" and \
            parse_qs(urlparse(self.path).query).get("resource") == ["https://management.azure.com/"]
        body = json.dumps({"access_token": "jeton-arm", "expires_on": "9999999999"} if ok else {}).encode()
        self.send_response(200 if ok else 400)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Arm(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code: int, body=None) -> None:
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def target(self) -> str:
        return urlparse(self.path).path

    def authorized(self) -> bool:
        if self.headers.get("Authorization") != "Bearer jeton-arm":
            STATE["bad_token"] += 1
            self.reply(401, {"error": {"code": "InvalidAuthenticationToken"}})
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        path, query = self.target(), parse_qs(urlparse(self.path).query)
        if path == APPS:
            apps = [v for k, v in RESOURCES.items() if k.startswith(APPS + "/")]
            if query.get("page") == ["2"]:
                return self.reply(200, {"value": apps[1:]})
            nxt = f"{STATE['next_host'] or 'http://127.0.0.1:' + str(self.server.server_port)}{APPS}?api-version=x&page=2"
            return self.reply(200, {"value": apps[:1], **({"nextLink": nxt} if len(apps) > 1 else {})})
        if path == ENV_ID:
            return self.reply(200, {"location": "francecentral"})
        found = RESOURCES.get(path)
        if found and found.get("properties", {}).get("provisioningState") == "Deleting":
            STATE["deleting_gets"] -= 1
            if STATE["deleting_gets"] <= 0:
                for key in [k for k in RESOURCES if k == path or k.startswith(path + "/")]:
                    RESOURCES.pop(key)  # étiquettes et autres sous-ressources de l'app
                return self.reply(404, {"error": {"code": "ResourceNotFound"}})
        return self.reply(200, found) if found else self.reply(404, {"error": {"code": "ResourceNotFound"}})

    def do_PUT(self):
        if not self.authorized():
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "/containerApps/" in self.target():
            body = {**body, "name": self.target().rsplit("/", 1)[1]}
            body["properties"] = {**body["properties"], "provisioningState": "InProgress"}
        RESOURCES[self.target()] = body
        self.reply(201, body)

    def do_PATCH(self):
        if not self.authorized():
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        RESOURCES[self.target()] = body
        self.reply(200, body)

    def do_POST(self):
        if not self.authorized():
            return
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.target().endswith("/listKeys"):
            return self.reply(200, {"keys": [{"keyName": "key1", "value": "cle-du-compte"}]})
        self.reply(404, {})

    def do_DELETE(self):
        if not self.authorized():
            return
        path = self.target()
        if "/containerApps/" in path and path in RESOURCES:
            RESOURCES[path]["properties"]["provisioningState"] = "Deleting"
            return self.reply(202)
        self.reply(200 if RESOURCES.pop(path, None) else 204)


def serve(handler) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port


ARM_PORT, ID_PORT = serve(Arm), serve(Identity)
os.environ.update(IDENTITY_ENDPOINT=f"http://127.0.0.1:{ID_PORT}/msi/token", IDENTITY_HEADER="entete-identite",
                  HUB_SECRET="h" * 40, SESSION_LLM_KEY="cle-llm", MYSKILLS_ACA_POLL="0.05")
CONFIG = {
    "missions": {"archi/portail": {"repo": "https://gitlab.exemple.local/archi/portail.git", "base": "main"}},
    "access": {"provider": "gitlab", "api": "http://127.0.0.1:1/api/v4"}, "allowed_hosts": ["127.0.0.1", "gitlab.exemple.local"],
    "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
            "gitlab": {"url": "http://127.0.0.1:1", "client_id": "hub", "client_secret_env": "HUB_GITLAB_SECRET"},
            "backend": {"kind": "aca", "subscription": SUB, "resource_group": RG, "environment": ENVNAME,
                        "storage_account": "mskmissions", "image": "registry.exemple.local/myskills/session:1.0.0",
                        "management_url": f"http://127.0.0.1:{ARM_PORT}",
                        "session_env": {"LITELLM_BASE_URL": "https://litellm.exemple.local/v1"},
                        "session_secrets": {"LITELLM_API_KEY": "SESSION_LLM_KEY"},
                        "telemetry": {"litellm": True, "tags": ["equipe:archi"]}}},
}


def main() -> int:
    errs = hub_server.check(CONFIG, OUT)
    expect(f"configuration aca refusée : {errs}", errs == [])
    bad = json.loads(json.dumps(CONFIG))
    bad["hub"]["backend"]["management_url"] = "http://arm.exemple.local"
    errs = hub_server.check(bad, OUT)
    expect("ARM en http hors de la machine accepté", any("management_url" in e for e in errs))
    exposed = json.loads(json.dumps(CONFIG))
    exposed["hub"].update(url="https://hub.exemple.local", secure_cookies=True)
    exposed["discovery"] = {"topic": "myskills-mission"}
    expect("découverte sans groupe acceptée hors de la machine", any("discovery/group" in e for e in hub_server.check(exposed, OUT)))
    exposed["discovery"]["group"] = "archi"
    expect("découverte avec groupe refusée", not any("discovery/group" in e for e in hub_server.check(exposed, OUT)))

    # Apps étrangères : sans étiquette, et session d'un autre environnement.
    RESOURCES[f"{APPS}/autre"] = {"name": "autre", "tags": {}, "properties": {"environmentId": ENV_ID}}
    RESOURCES[f"{APPS}/s-ailleurs"] = {"name": "s-ailleurs", "tags": {"myskills": "session", "sid": "f" * 32},
                                       "properties": {"environmentId": ENV_ID.replace(ENVNAME, "autre-env")}}
    hub = hub_server.Hub(CONFIG, OUT)
    backend = hub.backend
    expect("backend aca non choisi", isinstance(backend, aca_sessions.AcaBackend))
    hub.oauth.states["vieux"] = {"verifier": "v", "exp": 0}
    limit, oauth.MAX_STATES = oauth.MAX_STATES, 5
    for _ in range(12):
        hub.oauth.start()
    oauth.MAX_STATES = limit
    states = hub.oauth.states
    expect(f"états OAuth non purgés ou non plafonnés ({len(states)})", len(states) == 5 and "vieux" not in states)
    sid = "a" * 32
    record = backend.open("archi/portail", "alice", sid, "https://gitlab.exemple.local/archi/portail.git", "main")
    name = aca_sessions.name_of(sid)
    app = RESOURCES.get(f"{APPS}/{name}", {})
    expect(f"nom d'app trop long : {name}", len(name) <= 32)
    shares = aca_sessions.volumes_of(sid)
    for share in shares.values():
        expect(f"partage {share} non créé", f"{GROUP}/providers/Microsoft.Storage/storageAccounts/mskmissions/fileServices/default/shares/{share}" in RESOURCES)
        storage = RESOURCES.get(f"{ENV_ID}/storages/{share}", {}).get("properties", {}).get("azureFile", {})
        expect(f"stockage {share} sans la clé du compte", storage.get("accountKey") == "cle-du-compte" and storage.get("shareName") == share)
    expect("étiquettes de la session absentes", app.get("tags", {}).get("owner") == "alice" and app["tags"].get("sid") == sid
           and app["tags"].get("mission") == "archi/portail" and app["tags"].get("myskills") == "session")
    props = app.get("properties", {})
    ingress = props.get("configuration", {}).get("ingress", {})
    expect("app exposée hors de l'environnement", ingress.get("external") is False and ingress.get("targetPort") == 8080)
    secrets = {s["name"]: s["value"] for s in props.get("configuration", {}).get("secrets", [])}
    expect("clé de la session non dérivée de la clé du hub", secrets.get("session-key") == hub.signer.token("session-key", sid))
    expect("secrets de la session manquants", "git-token" not in secrets and secrets.get("litellm-api-key") == "cle-llm"
           and len(secrets.get("opencode-password", "")) >= 32)
    container = props.get("template", {}).get("containers", [{}])[0]
    env = {e["name"]: e for e in container.get("env", [])}
    plain = json.dumps([e.get("value", "") for e in env.values()])
    expect("secret en clair dans les variables", all(v not in plain for v in secrets.values()))
    expect("variables de la session", env.get("MISSION_BRANCH", {}).get("value") == "session/alice"
           and env.get("MISSION_BASE", {}).get("value") == "main" and env.get("AGENT_USER", {}).get("value") == "myskills"
           and env.get("SESSION_KEY", {}).get("secretRef") == "session-key"
           and env.get("LITELLM_BASE_URL", {}).get("value") == "https://litellm.exemple.local/v1")
    tele = json.loads(env.get("LLM_TELEMETRY", {}).get("value") or "{}")
    expect("télémétrie LLM demandée mais absente", tele.get("session_id") == sid
           and tele.get("metadata", {}).get("mission") == "archi/portail" and "equipe:archi" in tele.get("tags", []))
    expect("utilisateur en clair dans la télémétrie", "alice" not in json.dumps(tele)
           and tele["metadata"].get("utilisateur", "").startswith("u-"))
    expect("sonde de la porte absente", container.get("probes", [{}])[0].get("httpGet", {}).get("path") == "/_gate/sante")
    template = props.get("template", {})
    volumes = {v["name"]: v for v in template.get("volumes", [])}
    mounts = {m["volumeName"]: m["mountPath"] for m in container.get("volumeMounts", [])}
    expect("espace et état git non montés", volumes.get("workspace", {}).get("storageName") == shares["workspace"]
           and volumes.get("git", {}).get("storageName") == shares["git"] and mounts.get("git") == "/var/lib/myskills-git"
           and env.get("GIT_STATE", {}).get("value") == "/var/lib/myskills-git")
    expect("état git accessible à l'agent", "uid=0" in volumes.get("git", {}).get("mountOptions", "")
           and "uid=10001" in volumes.get("workspace", {}).get("mountOptions", ""))
    expect("échelle ou région", template.get("scale", {}).get("maxReplicas") == 1 and app.get("location") == "francecentral")
    # Sans root (gate_image) : porte et agent en deux conteneurs, chacun sous le compte de son image.
    split = json.loads(json.dumps(CONFIG))
    split["hub"]["backend"]["gate_image"] = "registry.exemple.local/myskills/session-porte:1.0.0"
    body = hub_server.Hub(split, OUT).backend.app_body("s-x", {"mission": "archi/portail"}, "bob", "c" * 32, "r", "main")
    pair = {c["name"]: c for c in body["properties"]["template"]["containers"]}
    gate, agent = pair.get("session", {}), pair.get("agent", {})
    gate_env = {e["name"]: e.get("value") for e in gate.get("env", [])}
    split_volumes = {v["name"]: v for v in body["properties"]["template"]["volumes"]}
    expect("porte sans root : images ou lancement", gate.get("image", "").endswith("session-porte:1.0.0")
           and agent.get("image", "").endswith("session:1.0.0") and gate_env.get("AGENT_USER") == ""
           and gate_env.get("AGENT_LAUNCH") == aca_sessions.LAUNCH and agent.get("command", [])[-1:] == [aca_sessions.AGENT_ENTRY])
    expect("agent avec l'état git ou un secret", {m["volumeName"] for m in agent.get("volumeMounts", [])} == {"workspace", "launch"}
           and all("secretRef" not in e for e in agent.get("env", [])))
    expect("partages sans root : comptes", "uid=10002" in split_volumes["git"]["mountOptions"]
           and "gid=10000" in split_volumes["workspace"]["mountOptions"] and "0770" in split_volumes["workspace"]["mountOptions"])
    expect("ressources de la porte et de l'agent", gate.get("resources") == {"cpu": 0.25, "memory": "0.5Gi"}
           and agent.get("resources") == {"cpu": 0.75, "memory": "1.5Gi"})
    split["layers"] = {"myskills": {}, "bmad": {"image": "registry.exemple.local/myskills/session-bmad:1.0.0"}}
    expect("couche sans image de la porte acceptée", any("layers/bmad/gate_image" in e for e in hub_server.check(split, OUT)))
    split["layers"]["bmad"]["gate_image"] = "registry.exemple.local/myskills/session-bmad-porte:1.0.0"
    expect("couche avec image de la porte refusée", hub_server.check(split, OUT) == [])
    backend.touch(sid)
    expect("dernier usage non noté", RESOURCES.get(f"{APPS}/{name}/providers/Microsoft.Resources/tags/default", {})
           .get("properties", {}).get("tags", {}).get("last_used"))

    again = backend.open("archi/portail", "alice", "b" * 32, "x", "main")
    expect("session dupliquée", again["id"] == sid and f"{APPS}/{aca_sessions.name_of('b' * 32)}" not in RESOURCES)

    restarted = hub_server.Hub(CONFIG, OUT).backend
    found = restarted.all()
    expect(f"sessions non retrouvées par leurs étiquettes : {found}", [r["id"] for r in found] == [sid])
    target = restarted.upstream(restarted.get(sid))
    expect("adresse ou clé de la porte", target["url"] == f"http://{name}" and target["password"] == ""
           and target["key"] == hub.signer.token("session-key", sid).encode())

    STATE["deleting_gets"] = 3
    expect("arrêt d'une session connue", backend.stop(sid) is True)
    try:
        backend.open("archi/portail", "alice", "c" * 32, "x", "main")
        errors.append("réouverture acceptée pendant l'arrêt")
    except aca_sessions.ArmError as error:
        expect("message de réouverture", "réessayez" in str(error))
    for worker in backend.cleanups:
        worker.join(10)
    expect("app non supprimée", f"{APPS}/{name}" not in RESOURCES)
    expect("stockage ou partage non nettoyé", not any(sid[:30] in k for k in RESOURCES))
    expect("session arrêtée encore visible", backend.get(sid) is None)

    # Droits retirés : bob perd l'entrée, son espace suit la durée de conservation.
    backend.open("archi/portail", "alice", "d" * 32, "x", "main")
    backend.open("archi/portail", "bob", "e" * 32, "x", "main")
    hub_server.access.check = lambda config, mission, user, **kw: "droit retiré" if user == "bob" else None
    expect("session révoquée supprimée tout de suite", hub.sweep() == 0
           and f"{APPS}/{aca_sessions.name_of('e' * 32)}" in RESOURCES and "e" * 32 in hub.revoked
           and "d" * 32 not in hub.revoked)

    # Conservation : inutilisée depuis plus de 21 jours, supprimée (travail non publié compris).
    with backend.lock:
        backend.cache["e" * 32]["last_used"] = int(time.time()) - 22 * 86400
    backend.loaded = time.monotonic()
    expect("session expirée non supprimée", hub.sweep() == 1)
    for worker in backend.cleanups:
        worker.join(10)
    expect("session expirée encore présente ou session récente supprimée",
           f"{APPS}/{aca_sessions.name_of('e' * 32)}" not in RESOURCES and f"{APPS}/{aca_sessions.name_of('d' * 32)}" in RESOURCES)

    # Conformité à l'interface commune des backends (lib/backends.py), comme static et kubernetes.
    errors.extend(conformite_backend.behaviour(backend, "archi/portail", "dave", "7" * 32, "8" * 32, "r"))
    for worker in backend.cleanups:
        worker.join(10)

    STATE["next_host"] = "https://ailleurs.exemple.local"
    try:
        restarted._refresh()
        errors.append("page suivante hors d'Azure suivie")
    except aca_sessions.ArmError:
        pass
    os.environ.pop("IDENTITY_ENDPOINT")
    try:
        aca_sessions.Arm(f"http://127.0.0.1:{ARM_PORT}").token()
        errors.append("jeton obtenu sans identité managée")
    except aca_sessions.ArmError as error:
        expect("message d'identité absente", "IDENTITY_ENDPOINT" in str(error))
    expect("jeton refusé par ARM", STATE["bad_token"] == 0)
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
