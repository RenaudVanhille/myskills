"""Backend Kubernetes du hub (lib/k8s_sessions.py) face à une API de cluster simulée en local.

Jeton du compte de service vérifié ; création d'une session : Secret (clé de la session et mot de
passe d'OpenCode dérivés de la clé du hub, jamais en clair dans les variables), deux PVC (espace
et état git), Deployment à une réplique (Recreate, porte en root sans élévation, capacités réduites,
pas de jeton de compte de service, sonde de la porte, branche propre à l'utilisateur, Secret du LLM
chargé) et Service interne ; session reprise au lieu d'être dupliquée, retrouvée par ses étiquettes
après un redémarrage du hub ; dernier usage noté ; autorité interne ajoutée par un conteneur
d'initialisation ; mise en veille d'une session sans requête depuis idle_minutes par le contrôle
périodique ou à la demande de l'utilisateur (publication d'abord), réveil à la requête suivante ; suppression de toutes les ressources ; échec à la création
sans rien laisser ; API en http hors de la machine refusée ; un seul objet par fichier du chart.

Usage : python k8s_sessions.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
import conformite_backend  # noqa: E402
import hub_server  # noqa: E402
import k8s_sessions  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="myskills-k8s-"))
NS = "missions"
STORE: dict[str, dict] = {}   # chemin de la ressource -> objet
STATE = {"fail_kind": "", "bad_token": 0}
errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


class Kube(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code: int, body=None) -> None:
        data = json.dumps(body if body is not None else {}).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self) -> dict:
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

    def handle_any(self) -> None:
        if self.headers.get("Authorization") != "Bearer jeton-sa":
            STATE["bad_token"] += 1
            return self.reply(401)
        url = urlparse(self.path)
        path = unquote(url.path)
        parts = path.strip("/").split("/")
        kind = parts[-1] if parts[-2] == NS else parts[-2]
        if self.command == "POST":
            item = self.body()
            if kind == STATE["fail_kind"]:
                return self.reply(403, {"message": "interdit"})
            key = f"{path}/{item['metadata']['name']}"
            if key in STORE:
                return self.reply(409)
            STORE[key] = item
            return self.reply(201, item)
        if self.command == "GET" and parts[-2] == NS:  # liste
            selector = parse_qs(url.query).get("labelSelector", [""])[0]
            want = dict(p.split("=", 1) for p in selector.split(",") if p)
            items = [v for k, v in STORE.items() if k.rsplit("/", 1)[0] == path
                     and all((v["metadata"].get("labels") or {}).get(a) == b for a, b in want.items())]
            return self.reply(200, {"items": items})
        if path not in STORE:
            return self.reply(404)
        if self.command == "GET":
            return self.reply(200, STORE[path])
        if self.command == "DELETE":
            STORE.pop(path)
            return self.reply(200)
        if self.command == "PATCH":
            expect("PATCH sans merge-patch", self.headers.get("Content-Type") == "application/merge-patch+json")
            change, item = self.body(), STORE[path]
            for section, values in change.items():
                for name, value in values.items():
                    if isinstance(value, dict):
                        item.setdefault(section, {}).setdefault(name, {}).update(value)
                    else:
                        item.setdefault(section, {})[name] = value
            return self.reply(200, item)
        self.reply(405)

    do_GET = do_POST = do_PATCH = do_DELETE = handle_any


server = ThreadingHTTPServer(("127.0.0.1", 0), Kube)
threading.Thread(target=server.serve_forever, daemon=True).start()
(OUT / "token").write_text("jeton-sa\n", encoding="utf-8")
os.environ["HUB_SECRET"] = "h" * 40
CONFIG = {
    "missions": {"archi/portail": {"repo": "https://gitlab.exemple.local/archi/portail.git", "base": "main"}},
    "access": {"provider": "gitlab", "api": "http://127.0.0.1:1/api/v4"}, "allowed_hosts": ["127.0.0.1", "gitlab.exemple.local"],
    "hub": {"url": "http://hub.localhost:8780", "sessions_domain": "sessions.localhost", "secure_cookies": False,
            "gitlab": {"url": "http://127.0.0.1:1", "client_id": "hub"},
            "backend": {"kind": "kubernetes", "image": "registry.exemple.local/myskills/session:1.0.0", "namespace": NS,
                        "api": f"http://127.0.0.1:{server.server_port}", "token_file": str(OUT / "token"),
                        "session_secret": "myskills-session", "storage_class": "chiffre", "idle_minutes": 5,
                        "session_env": {"LITELLM_BASE_URL": "https://litellm.exemple.local/v1"}}},
}


def resource(kind: str, name: str) -> dict:
    group = "apis/apps/v1" if kind == "deployments" else "api/v1"
    return STORE.get(f"/{group}/namespaces/{NS}/{kind}/{name}") or {}


def main() -> int:
    expect(f"configuration kubernetes refusée : {hub_server.check(CONFIG, OUT)}", hub_server.check(CONFIG, OUT) == [])
    bad = json.loads(json.dumps(CONFIG))
    bad["hub"]["backend"]["api"] = "http://cluster.exemple.local"
    expect("API du cluster en http hors de la machine acceptée", any("backend/api" in e for e in hub_server.check(bad, OUT)))

    hub = hub_server.Hub(CONFIG, OUT)
    backend = hub.backend
    expect("backend kubernetes non choisi", isinstance(backend, k8s_sessions.KubeBackend))
    sid = "b" * 32
    name = k8s_sessions.name_of(sid)
    record = backend.open("archi/portail", "alice", sid, CONFIG["missions"]["archi/portail"]["repo"], "main")
    expect("session non ouverte", record["id"] == sid and record["awake"])

    secret = resource("secrets", name)
    expect("clé de la session absente du Secret", secret.get("stringData", {}).get("SESSION_KEY") == hub.signer.token("session-key", sid))
    claims = {k: resource("persistentvolumeclaims", v) for k, v in k8s_sessions.volumes_of(sid).items()}
    expect("volumes de session absents", all(claims.values()))
    expect("classe de stockage ignorée", all(c["spec"].get("storageClassName") == "chiffre" for c in claims.values()))
    deployment = resource("deployments", name)
    pod = deployment.get("spec", {}).get("template", {}).get("spec", {})
    containers = {c["name"]: c for c in pod.get("containers", [])}
    container, agent = containers.get("session", {}), containers.get("agent", {})
    env = {e["name"]: e.get("value") for e in container.get("env", [])}
    expect("Deployment absent ou plusieurs répliques", deployment.get("spec", {}).get("replicas") == 1
           and deployment["spec"]["strategy"]["type"] == "Recreate")
    expect("jeton du compte de service monté", pod.get("automountServiceAccountToken") is False)
    security, agent_security = container.get("securityContext", {}), agent.get("securityContext", {})
    expect("porte en root ou avec des capacités", security.get("allowPrivilegeEscalation") is False
           and security.get("capabilities") == {"drop": ["ALL"]} and security.get("runAsUser") == 10002
           and security.get("runAsNonRoot") is True)
    expect("agent en root ou avec des capacités", agent_security.get("runAsUser") == 10001
           and agent_security.get("capabilities") == {"drop": ["ALL"]} and agent_security.get("allowPrivilegeEscalation") is False)
    expect("pod sans groupe de la session", pod.get("securityContext", {}).get("fsGroup") == 10000
           and pod["securityContext"].get("runAsNonRoot") is True)
    agent_mounts = {m["mountPath"]: m for m in agent.get("volumeMounts", [])}
    expect("agent avec l'état git, un Secret ou le lancement en écriture", "/var/lib/myskills-git" not in agent_mounts
           and not agent.get("envFrom") and agent_mounts.get("/run/myskills", {}).get("readOnly") is True
           and agent.get("command", [])[-1:] == [k8s_sessions.AGENT_ENTRY])
    expect("secret en clair dans les variables", "SESSION_KEY" not in env and "OPENCODE_SERVER_PASSWORD" not in env
           and hub.signer.token("session-key", sid) not in json.dumps(container.get("env")))
    expect("Secrets non chargés", [s["secretRef"]["name"] for s in container.get("envFrom", [])] == ["myskills-session", name])  # Secret de la session en dernier : sa clé LiteLLM l'emporte
    expect("branche ou lancement de l'agent", env.get("MISSION_BRANCH") == "session/alice" and env.get("AGENT_USER") == ""
           and env.get("AGENT_LAUNCH") == k8s_sessions.LAUNCH and env.get("GIT_STATE") == "/var/lib/myskills-git/etat"
           and env.get("LITELLM_BASE_URL") == "https://litellm.exemple.local/v1")
    expect("télémétrie LLM active sans être demandée", "LLM_TELEMETRY" not in env)
    expect("volumes non montés", {m["mountPath"] for m in container.get("volumeMounts", [])}
           == {"/workspace", "/var/lib/myskills-git", "/run/myskills", "/tmp"})
    expect("porte avec un système de fichiers modifiable", security.get("readOnlyRootFilesystem") is True)
    expect("sonde de la porte absente", container.get("readinessProbe", {}).get("httpGet", {}).get("path") == "/_gate/sante")
    expect("propriétaire non noté", deployment["metadata"]["annotations"].get("myskills/owner") == "alice")
    expect("Service interne absent", resource("services", name).get("spec", {}).get("ports", [{}])[0].get("targetPort") == 8080)

    again = backend.open("archi/portail", "alice", "c" * 32, "x", "main")
    expect("session dupliquée", again["id"] == sid and not resource("deployments", k8s_sessions.name_of("c" * 32)))
    restarted = hub_server.Hub(CONFIG, OUT).backend
    found = restarted.get(sid)
    expect("session non retrouvée après redémarrage", found and found["owner"] == "alice" and found["mission"] == "archi/portail")
    target = restarted.upstream(found)
    expect("adresse ou clé de la porte", target["url"] == f"http://{name}.{NS}.svc" and target["key"] == hub.signer.token("session-key", sid).encode())

    deployment["metadata"]["annotations"]["myskills/last-used"] = "1"
    backend.touch(sid)
    expect("dernier usage non noté", int(resource("deployments", name)["metadata"]["annotations"]["myskills/last-used"]) > time.time() - 60)

    # Veille : sans requête depuis idle_minutes, réplique à 0 ; réveil à la requête suivante.
    hub.seen[sid] = time.time()
    backend.loaded = 0
    hub.sweep()
    expect("session active endormie", resource("deployments", name)["spec"]["replicas"] == 1)
    hub.seen[sid] = time.time() - 600
    backend.loaded = 0
    hub.sweep()
    expect("session inactive non endormie", resource("deployments", name)["spec"]["replicas"] == 0)
    backend.loaded = 0
    asleep = backend.get(sid)
    expect("veille non lue", asleep and asleep["awake"] is False)
    backend.upstream(asleep)
    expect("session non réveillée", resource("deployments", name)["spec"]["replicas"] == 1)

    # Arrêt demandé par l'utilisateur : publication tentée d'abord, puis réplique à 0 ; réveil à l'entrée.
    published: list[str] = []
    synchro = hub.synchro
    hub.synchro = lambda rec, publish=True: (published.append(rec["id"]), {"ready": True, "published": True})[1]
    hub.pause(backend.get(sid), "alice")
    hub.synchro = synchro
    expect("arrêt sans publication", published == [sid])
    expect("session non arrêtée", resource("deployments", name)["spec"]["replicas"] == 0 and backend.get(sid)["awake"] is False)
    expect("espace supprimé à l'arrêt", resource("persistentvolumeclaims", k8s_sessions.volumes_of(sid)["workspace"]) != {})
    backend.upstream(backend.get(sid))
    expect("session arrêtée non relancée", resource("deployments", name)["spec"]["replicas"] == 1)

    # Pod pas encore prêt à l'entrée : synchro répétée jusqu'à la copie (sinon la session attend sans fin).
    answers = [{"ready": False, "error": "session injoignable (ConnectionRefusedError)"}, {"ready": False}, {"ready": True}]
    calls: list[str] = []
    hub.synchro = lambda rec, publish=True: (calls.append(rec["id"]), answers[len(calls) - 1])[1]
    state = hub.prepare({"id": sid}, pause=0)
    expect("copie non relancée tant que la session n'est pas prête", len(calls) == 3 and state.get("ready") is True)
    hub.copying.add(sid)
    expect("copie lancée deux fois en même temps", hub.prepare({"id": sid}, pause=0) is None and len(calls) == 3)
    hub.copying.discard(sid)

    # Autorité interne : conteneur d'initialisation et variables des autorités.
    ca = json.loads(json.dumps(CONFIG))
    ca["hub"]["backend"]["ca_secret"] = "autorite-interne"
    items = dict((k, v) for k, v in hub_server.Hub(ca, OUT).backend.resources("m", "bob", "d" * 32, "r", "main", 1)
                 if k == "deployments")
    spec = items["deployments"]["spec"]["template"]["spec"]
    variables = {e["name"] for e in spec["containers"][0]["env"]}
    expect("autorité interne ignorée", spec["initContainers"] and {"SSL_CERT_FILE", "GIT_SSL_CAINFO", "NODE_EXTRA_CA_CERTS"} <= variables
           and {"SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS"} <= {e["name"] for e in spec["containers"][1]["env"]}
           and spec["initContainers"][0]["securityContext"].get("runAsUser") == 10002)
    expect("DNS coupé sans hostAliases demandé", "dnsPolicy" not in spec and "hostAliases" not in spec)
    # Recherche web et bases de composants : réglage à la porte seule, bases en lecture seule chez l'agent seul.
    more = json.loads(json.dumps(CONFIG))
    more["hub"]["backend"].update(web_search={"model": "claude-sonnet-5-5"}, components_claim="myskills-composants")
    expect(f"recherche web ou bases refusées : {hub_server.check(more, OUT)}", hub_server.check(more, OUT) == [])
    items = dict((k, v) for k, v in hub_server.Hub(more, OUT).backend.resources("m", "bob", "d" * 32, "r", "main", 1)
                 if k == "deployments")
    spec = items["deployments"]["spec"]["template"]["spec"]
    gate, agent = ({"env": {e["name"]: e.get("value") for e in c.get("env", [])},
                    "mounts": {m["mountPath"]: m.get("readOnly") for m in c["volumeMounts"]}} for c in spec["containers"])
    expect("réglage de la recherche absent de la porte ou donné à l'agent", "WEB_SEARCH" not in agent["env"]
           and json.loads(gate["env"].get("WEB_SEARCH", "{}")) == {"model": "claude-sonnet-5-5"})
    expect("bases de composants non montées en lecture seule chez l'agent", agent["mounts"].get(k8s_sessions.COMPONENTS) is True
           and k8s_sessions.COMPONENTS not in gate["mounts"] and gate["env"].get("MYSKILLS_LIFECYCLE") == k8s_sessions.COMPONENTS
           and {"name": "composants", "persistentVolumeClaim": {"claimName": "myskills-composants", "readOnly": True}} in spec["volumes"])
    # Session dans sa machine virtuelle : taillée sur les limites du pod, processeurs de l'agent compris.
    isolated = json.loads(json.dumps(CONFIG))
    isolated["hub"]["backend"]["runtime_class"] = "kata-vm-isolation"
    expect("runtime_class refusé", hub_server.check(isolated, OUT) == [])
    pods = [dict(hub_server.Hub(c, OUT).backend.resources("m", "bob", "d" * 32, "r", "main", 1))["deployments"]["spec"]["template"]["spec"]
            for c in (isolated, CONFIG)]
    limits = [[c["resources"]["limits"] for c in pod["containers"]] for pod in pods]
    expect(f"machine virtuelle : classe ou limites ({limits})", pods[0].get("runtimeClassName") == "kata-vm-isolation"
           and "runtimeClassName" not in pods[1] and limits[0][1].get("cpu") == k8s_sessions.VM_CPU and "cpu" not in limits[1][1]
           and all("memory" in one for one in limits[0]))
    # Sessions sans DNS : adresses de GitLab et des modèles dans /etc/hosts du pod.
    quiet = json.loads(json.dumps(CONFIG))
    quiet["hub"]["backend"]["host_aliases"] = [{"ip": "10.0.0.10", "hostnames": ["gitlab.exemple.local"]}]
    items = dict((k, v) for k, v in hub_server.Hub(quiet, OUT).backend.resources("m", "bob", "d" * 32, "r", "main", 1)
                 if k == "deployments")
    spec = items["deployments"]["spec"]["template"]["spec"]
    expect("session sans DNS : DNS du cluster ou hôtes", spec.get("dnsPolicy") == "None"
           and spec.get("dnsConfig") == {"nameservers": ["127.0.0.1"]} and spec.get("hostAliases") == quiet["hub"]["backend"]["host_aliases"])
    policy = (SKILLS.parent / "deploy" / "remote-mission" / "chart" / "templates" / "networkpolicy-sessions.yaml").read_text(encoding="utf-8")
    expect("chart : DNS des sessions ouvert sans clusterDns", "{{- if .Values.sessions.clusterDns }}\n    {{- include \"myskills.dnsEgress\"" in policy
           and "sessions.hostAliases vide" in policy)
    # Ancienne session à un conteneur (root_gate) : porte en root qui change de compte, capacités réduites.
    old = json.loads(json.dumps(CONFIG))
    old["hub"]["backend"]["root_gate"] = True
    items = dict((k, v) for k, v in hub_server.Hub(old, OUT).backend.resources("m", "bob", "d" * 32, "r", "main", 1)
                 if k == "deployments")
    spec = items["deployments"]["spec"]["template"]["spec"]
    security = spec["containers"][0]["securityContext"]
    expect("porte en root : capacités ou conteneurs", len(spec["containers"]) == 1 and security.get("runAsUser") == 0
           and "SETUID" in security["capabilities"]["add"] and "SYS_ADMIN" not in security["capabilities"]["add"]
           and {e["name"]: e.get("value") for e in spec["containers"][0]["env"]}.get("AGENT_USER") == "myskills")

    # Suppression : toutes les ressources.
    expect("suppression non signalée", backend.stop(sid) is True)
    left = [k for k in STORE if sid[:30] in k]
    expect(f"ressources restantes : {left}", not left)

    # Échec à la création : rien de laissé à moitié.
    STATE["fail_kind"] = "deployments"
    try:
        backend.open("archi/portail", "carol", "e" * 32, "r", "main")
        expect("échec de création non signalé", False)
    except k8s_sessions.KubeError:
        pass
    STATE["fail_kind"] = ""
    expect("création à moitié laissée", not [k for k in STORE if ("e" * 30) in k])
    # Conformité à l'interface commune des backends (lib/backends.py), comme static.
    errors.extend(conformite_backend.behaviour(backend, "archi/portail", "dave", "7" * 32, "8" * 32, "r"))
    expect("jeton refusé par l'API simulée", STATE["bad_token"] == 0)

    # Image : Python, outils de uv et dépôt à root (l'agent ne garde que les caches) ; comptes de la porte et de la session.
    dockerfile = (SKILLS.parent / "deploy" / "remote-mission" / "Dockerfile").read_text(encoding="utf-8")
    expect("image : uv ou dépôt laissés à l'agent", "chown -R myskills /opt/uv " not in dockerfile
           and "chown -R myskills /opt/uv \\" not in dockerfile and "chown myskills /opt/uv /" not in dockerfile
           and dockerfile.rstrip().endswith("RUN chown -R root:root /opt/myskills && chmod -R go-w /opt/myskills")
           and "--uid 10002" in dockerfile and "--gid 10000 session" in dockerfile)
    # Chart Helm : un seul objet Kubernetes par fichier de templates/.
    for template in sorted((SKILLS.parent / "deploy" / "remote-mission" / "chart" / "templates").glob("*.yaml")):
        kinds = [line for line in template.read_text(encoding="utf-8").splitlines() if line.startswith("kind:")]
        expect(f"chart : {template.name} contient {len(kinds)} objets (un seul par fichier)", len(kinds) <= 1)
    # Données du hub : workdir inscriptible (volume du hub), jamais la ConfigMap en lecture seule.
    chart = SKILLS.parent / "deploy" / "remote-mission" / "chart"
    helpers = (chart / "templates" / "_helpers.tpl").read_text(encoding="utf-8")
    deployment = (chart / "templates" / "deployment.yaml").read_text(encoding="utf-8")
    expect("chart : workdir du hub absent (ConfigMap en lecture seule)", '"workdir" "/var/lib/myskills-hub"' in helpers
           and "{name: donnees, mountPath: /var/lib/myskills-hub}" in deployment and "fsGroup: 10001" in deployment
           and (chart / "templates" / "pvc-hub.yaml").is_file())
    import relecteurs  # noqa: E402
    with tempfile.TemporaryDirectory() as folder:
        blocked = Path(folder) / "fichier"
        blocked.write_text("", encoding="utf-8")  # un fichier à la place du dossier : non inscriptible, même en root
        store = relecteurs.Store(blocked / "clones" / "_hub_relecteurs.json")
        expect("workdir non inscriptible non signalé", "non inscriptible" in store.writable())
        try:
            store.add("s" * 32, "carol")
            expect("invitation non enregistrée sans erreur", False)
        except relecteurs.StoreError:
            pass
        store.drop("s" * 32)  # suppression d'une session jamais bloquée par les invitations
        good = relecteurs.Store(Path(folder) / "hub" / "_hub_relecteurs.json")
        good.add("s" * 32, "carol")
        expect("workdir inscriptible refusé", good.writable() == "" and good.of("s" * 32) == ["carol"])
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
