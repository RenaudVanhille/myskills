"""Sessions du hub dans Azure Container Apps : une app interne par session, créée et supprimée par le hub.

Chaque session est une app de l'environnement (hub.backend.environment), ingress interne seulement,
avec deux partages Azure Files gardés entre deux visites : son espace (fichiers de la mission,
conversation d'OpenCode, compte de l'agent) et son état git (root seulement, pour la porte). Les étiquettes de
l'app (myskills=session, sid, owner, mission) font foi : le hub n'a pas d'autre état et retrouve
les sessions après un redémarrage. La clé de la session et le mot de passe d'OpenCode sont dérivés
de la clé du hub (rien à stocker) et passés à l'app comme secrets.

Appels ARM (REST) avec l'identité managée du hub (IDENTITY_ENDPOINT, IDENTITY_HEADER) : rôles
Contributeur sur le groupe de ressources (apps, stockages de l'environnement) et lecture des clés du
compte de stockage. Bibliothèque standard seulement.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode, urlparse

import couches
import egress
from backends import Backend, BackendError, https_problem
import budget
import telemetrie

APP_API = "2024-03-01"
STORAGE_API = "2023-05-01"
TAGS_API = "2021-04-01"
RESOURCE = "https://management.azure.com/"
CACHE_SECONDS = 30
REFRESH_SECONDS = 5
CLEANUP_SECONDS = 600
DEFAULT_MOUNT = "uid=10001,gid=10001,dir_mode=0700,file_mode=0600,nobrl"  # espace : compte de l'agent
GIT_MOUNT = "uid=0,gid=0,dir_mode=0700,file_mode=0600,nobrl"                # état git : la porte (root) seule
# Sans root (gate_image : image de la porte, USER 10002 ; image : celle de l'agent, USER 10001, groupe 10000 commun) :
# Container Apps n'a pas de securityContext, chaque conteneur prend le compte de son image. Options SMB par volume.
SPLIT_MOUNT = "uid=10001,gid=10000,dir_mode=0770,file_mode=0660,nobrl"   # espace : agent, porte par le groupe
SPLIT_GIT_MOUNT = "uid=10002,gid=10002,dir_mode=0700,file_mode=0600,nobrl"  # état git : la porte seule
LAUNCH_VOLUME = "/run/myskills"
LAUNCH = f"{LAUNCH_VOLUME}/porte"
AGENT_ENTRY = "/opt/myskills/deploy/remote-mission/service/scripts/agent_entry.py"


class ArmError(BackendError):
    pass


def gibi(total: str, part: str) -> str:
    """Mémoire restante en Gi (« 2Gi » - « 0.5Gi » : « 1.5Gi »)."""
    value = float(str(total).removesuffix("Gi")) - float(str(part).removesuffix("Gi"))
    return f"{value:g}Gi"


def name_of(sid: str) -> str:
    """Nom de l'app : 32 caractères au plus."""
    return f"s-{sid[:30]}"


def volumes_of(sid: str) -> dict:
    """Partages (et stockages d'environnement) de la session : espace de l'agent, état git de la porte."""
    return {"workspace": f"w-{sid[:30]}", "git": f"g-{sid[:30]}"}


class Arm:
    """Client REST minimal d'Azure Resource Manager, jeton de l'identité managée mis en cache."""

    def __init__(self, base: str, client_id: str = ""):
        self.base, self.client_id = base.rstrip("/"), client_id
        self.cached: tuple[str, float] = ("", 0.0)
        self.lock = threading.Lock()

    def token(self) -> str:
        with self.lock:
            if self.cached[0] and self.cached[1] - 300 > time.time():
                return self.cached[0]
        endpoint, header = os.environ.get("IDENTITY_ENDPOINT", ""), os.environ.get("IDENTITY_HEADER", "")
        if not endpoint or not header:
            raise ArmError("identité managée absente (IDENTITY_ENDPOINT, IDENTITY_HEADER) : à activer sur l'app du hub")
        query = {"resource": RESOURCE, "api-version": "2019-08-01", **({"client_id": self.client_id} if self.client_id else {})}
        request = urllib.request.Request(f"{endpoint}?{urlencode(query)}", headers={"X-IDENTITY-HEADER": header})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.loads(response.read())
        except (OSError, ValueError) as error:
            raise ArmError(f"jeton de l'identité managée : {type(error).__name__}") from None
        with self.lock:
            self.cached = (data["access_token"], float(data.get("expires_on") or time.time() + 600))
            return self.cached[0]

    def call(self, method: str, path: str, version: str, body=None, ok=(200, 201, 202, 204)) -> tuple[int, dict]:
        url = path if path.startswith(self.base + "/") else f"{self.base}{path}{'&' if '?' in path else '?'}api-version={version}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token()}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            if error.code in ok:
                return error.code, {}
            detail = ""
            try:
                detail = json.loads(error.read()).get("error", {}).get("code", "")
            except (OSError, ValueError, AttributeError):
                pass
            raise ArmError(f"{method} {urlparse(url).path.rsplit('/', 2)[-2]} : code {error.code} {detail}".strip()) from None
        except (OSError, ValueError) as error:
            raise ArmError(f"{method} : Azure injoignable ({type(error).__name__})") from None


def egress_env(plan: dict | None) -> dict:
    """Variables de sortie de la porte (lib/egress.py) ; {} sans relais de sortie."""
    return egress.gate_env(plan or {})


class AcaBackend(Backend):
    """Backend de sessions du hub (backends.Backend). Pas de veille demandée par le hub : Container Apps met
    l'app à zéro seule quand elle ne reçoit plus de requête."""

    kind = "aca"
    can_set_egress = True

    def __init__(self, config: dict, derive, audit):
        self.config, self.backend, self.derive, self.audit = config, config["hub"]["backend"], derive, audit
        b = self.backend
        self.arm = Arm(b.get("management_url", "https://management.azure.com"), b.get("identity_client_id", ""))
        self.group = f"/subscriptions/{b['subscription']}/resourceGroups/{b['resource_group']}"
        self.env_id = f"{self.group}/providers/Microsoft.App/managedEnvironments/{b['environment']}"
        self.account = f"{self.group}/providers/Microsoft.Storage/storageAccounts/{b['storage_account']}"
        self.cache: dict[str, dict] = {}
        self.loaded = 0.0
        self.stopping: dict[str, tuple[str, str]] = {}  # sid -> (mission, propriétaire) en cours d'arrêt
        self.cleanups: list[threading.Thread] = []
        self.lock = threading.Lock()
        self.open_lock = threading.Lock()  # deux clics : une seule app
        self.location = ""

    # -- lecture ----------------------------------------------------------------------------------
    def _refresh(self) -> None:
        found, path = {}, f"{self.group}/providers/Microsoft.App/containerApps"
        while path:
            _, page = self.arm.call("GET", path, APP_API)
            for app in page.get("value", []):
                tags, props = app.get("tags") or {}, app.get("properties") or {}
                if tags.get("myskills") != "session" or (props.get("environmentId") or props.get("managedEnvironmentId") or "").lower() != self.env_id.lower():
                    continue
                if props.get("provisioningState") == "Deleting" or tags.get("sid") in self.stopping:
                    continue
                found[tags["sid"]] = {"id": tags["sid"], "mission": tags.get("mission", ""), "owner": tags.get("owner", ""),
                                      "created": int(tags.get("created") or 0), "app": app["name"],
                                      "last_used": int(tags.get("last_used") or tags.get("created") or 0),
                                      "sealed": tags.get("sealed") == "1", "egress": tags.get("egress", "")}
            path = page.get("nextLink") or ""
            if path and not path.startswith(self.arm.base + "/"):
                raise ArmError("nextLink hors d'Azure Resource Manager")
        with self.lock:
            self.cache, self.loaded = found, time.monotonic()

    def all(self) -> list[dict]:
        if time.monotonic() - self.loaded > CACHE_SECONDS:
            self._refresh()
        with self.lock:
            return [dict(r) for r in self.cache.values()]

    def get(self, sid: str) -> dict | None:
        with self.lock:
            record, age = self.cache.get(sid), time.monotonic() - self.loaded
        if record is None and age > REFRESH_SECONDS or age > CACHE_SECONDS:
            try:
                self._refresh()
            except ArmError:
                pass
            with self.lock:
                record = self.cache.get(sid)
        return dict(record) if record else None

    # -- création ---------------------------------------------------------------------------------
    def open(self, mission: str, user: str, sid: str, repo: str, base: str, layer: dict | None = None,
             exits: dict | None = None) -> dict:
        """Session de user sur mission : la sienne si elle existe, sinon partage, stockage et app créés (image et
        variables de la couche de la mission, layer ; sorties de la mission, egress.plan)."""
        with self.open_lock:
            return self._open(mission, user, sid, repo, base, layer, exits)

    def _open(self, mission: str, user: str, sid: str, repo: str, base: str, layer: dict | None = None,
              exits: dict | None = None) -> dict:
        for record in self.all():
            if record["mission"] == mission and record["owner"] == user:
                return record
        with self.lock:
            if (mission, user) in self.stopping.values():
                raise ArmError("la session précédente est en cours de suppression : réessayez dans une minute")
        b, name = self.backend, name_of(sid)
        if not self.location:
            self.location = self.arm.call("GET", self.env_id, APP_API)[1].get("location", "")
        _, keys = self.arm.call("POST", f"{self.account}/listKeys", STORAGE_API)
        for share in volumes_of(sid).values():
            self.arm.call("PUT", f"{self.account}/fileServices/default/shares/{share}", STORAGE_API,
                          {"properties": {"shareQuota": b.get("share_gib", 5)}})
            self.arm.call("PUT", f"{self.env_id}/storages/{share}", APP_API, {"properties": {"azureFile": {
                "accountName": b["storage_account"], "accountKey": keys["keys"][0]["value"], "shareName": share,
                "accessMode": "ReadWrite"}}})
        created = int(time.time())
        tags = {"myskills": "session", "sid": sid, "owner": user, "mission": mission, "created": str(created),
                "last_used": str(created), "sealed": "1"}  # porte qui déchiffre le jeton (relay.seal)
        if layer:
            tags["layer"] = layer["id"]
        if exits:
            tags["egress"] = exits["fp"]
        self.arm.call("PUT", f"{self.group}/providers/Microsoft.App/containerApps/{name}", APP_API,
                      self.app_body(name, tags, user, sid, repo, base, layer, exits))
        record = {"id": sid, "mission": mission, "owner": user, "created": created, "app": name, "last_used": created,
                  "sealed": True, "egress": tags.get("egress", "")}
        with self.lock:
            self.cache[sid] = record
        return dict(record)

    def app_body(self, name: str, tags: dict, user: str, sid: str, repo: str, base: str, layer: dict | None = None,
                 exits: dict | None = None) -> dict:
        b = couches.backend_for(self.backend, layer)
        secrets = {"session-key": self.derive("session-key", sid), "opencode-password": self.derive("opencode", sid)}
        env = [{"name": "SESSION_KEY", "secretRef": "session-key"},
               {"name": "OPENCODE_SERVER_PASSWORD", "secretRef": "opencode-password"}]
        for variable, source in sorted(b.get("session_secrets", {}).items()):
            ref = variable.lower().replace("_", "-")
            secrets[ref] = os.environ.get(source, "")
            env.append({"name": variable, "secretRef": ref})
        for variable, key in budget.session_secret(b, sid, self.derive).items():  # clé LiteLLM de la session (budget)
            secrets["llm-budget-key"] = key
            env = [e for e in env if e["name"] != variable] + [{"name": variable, "secretRef": "llm-budget-key"}]
        split = bool(b.get("gate_image"))
        values = {"MISSION_REPO": repo, "MISSION_BRANCH": f"{b.get('branch_prefix', 'session/')}{user}", "MISSION_BASE": base,
                  "WORKSPACE": "/workspace", "GIT_STATE": "/var/lib/myskills-git",
                  **({"AGENT_USER": "", "AGENT_LAUNCH": LAUNCH, "UV_NO_CACHE": "1"} if split
                     else {"AGENT_USER": b.get("agent_user", "myskills")}), **b.get("session_env", {}),
                  **telemetrie.session_env(b, tags["mission"], user, sid, self.derive),
                  **egress_env(exits)}
        env += [{"name": k, "value": str(v)} for k, v in values.items()]
        configuration = {"activeRevisionsMode": "Single", "secrets": [{"name": k, "value": v} for k, v in secrets.items()],
                         "ingress": {"external": False, "targetPort": 8080, "transport": "http", "allowInsecure": True}}
        identity = None
        if b.get("registry"):
            configuration["registries"] = [{"server": b["registry"]["server"], "identity": b["registry"]["identity"]}]
            identity = {"type": "UserAssigned", "userAssignedIdentities": {b["registry"]["identity"]: {}}}
        cpu, memory = b.get("cpu", 1.0), b.get("memory", "2Gi")
        mounts = [{"volumeName": "workspace", "mountPath": "/workspace"}, {"volumeName": "git", "mountPath": "/var/lib/myskills-git"}]
        volumes = [{"name": "workspace", "storageType": "AzureFile", "storageName": volumes_of(sid)["workspace"],
                    "mountOptions": b.get("mount_options", SPLIT_MOUNT if split else DEFAULT_MOUNT)},
                   {"name": "git", "storageType": "AzureFile", "storageName": volumes_of(sid)["git"],
                    "mountOptions": SPLIT_GIT_MOUNT if split else GIT_MOUNT}]
        gate = {"name": "session", "image": b["gate_image"] if split else b["image"], "env": env,
                "resources": {"cpu": cpu, "memory": memory},
                "probes": [{"type": "Readiness", "httpGet": {"path": "/_gate/sante", "port": 8080}}], "volumeMounts": mounts}
        containers = [gate]
        if split:  # porte au plus petit palier, le reste à l'agent (somme : cpu et memory de la session)
            gate_cpu, gate_memory = b.get("gate_cpu", 0.25), b.get("gate_memory", "0.5Gi")
            gate["resources"] = {"cpu": gate_cpu, "memory": gate_memory}
            mounts.append({"volumeName": "launch", "mountPath": LAUNCH_VOLUME})
            volumes.append({"name": "launch", "storageType": "EmptyDir"})
            containers.append({"name": "agent", "image": b["image"], "command": ["uv", "run", AGENT_ENTRY],
                               "env": [{"name": "AGENT_LAUNCH", "value": LAUNCH}],
                               "resources": {"cpu": round(cpu - gate_cpu, 2), "memory": gibi(memory, gate_memory)},
                               "volumeMounts": [{"volumeName": "workspace", "mountPath": "/workspace"},
                                                {"volumeName": "launch", "mountPath": LAUNCH_VOLUME}]})
        body = {"location": self.location, "tags": tags, "properties": {
            "environmentId": self.env_id, "workloadProfileName": b.get("workload_profile", "Consumption"),
            "configuration": configuration,
            "template": {
                "containers": containers,
                "scale": {"minReplicas": b.get("min_replicas", 0), "maxReplicas": 1},
                "terminationGracePeriodSeconds": 120,
                "volumes": volumes}}}
        if identity:
            body["identity"] = identity
        return body

    def set_egress(self, sid: str, plan: dict) -> None:
        """Sorties de la session remises au choix actuel de la mission : variables de la porte changées dans le modèle
        de l'app (nouvelle révision, donc redémarrage avec les nouveaux jetons), étiquette egress à jour."""
        app = f"{self.group}/providers/Microsoft.App/containerApps/{name_of(sid)}"
        _, found = self.arm.call("GET", app, APP_API)
        template = (found.get("properties") or {}).get("template") or {}
        fresh = egress_env(plan)
        for container in template.get("containers", []):
            if container.get("name") == "session":
                container["env"] = [e for e in container.get("env", []) if e.get("name") not in fresh]
                container["env"] += [{"name": k, "value": v} for k, v in fresh.items()]
        self.arm.call("PATCH", app, APP_API, {"properties": {"template": template}})
        self.arm.call("PATCH", f"{app}/providers/Microsoft.Resources/tags/default", TAGS_API,
                      {"operation": "Merge", "properties": {"tags": {"egress": plan["fp"]}}})
        with self.lock:
            if sid in self.cache:
                self.cache[sid]["egress"] = plan["fp"]

    def touch(self, sid: str) -> None:
        """Note le dernier usage (étiquette last_used) sans toucher à l'app : durée de conservation de l'espace."""
        now = str(int(time.time()))
        self.arm.call("PATCH", f"{self.group}/providers/Microsoft.App/containerApps/{name_of(sid)}"
                      "/providers/Microsoft.Resources/tags/default", TAGS_API,
                      {"operation": "Merge", "properties": {"tags": {"last_used": now}}})
        with self.lock:
            if sid in self.cache:
                self.cache[sid]["last_used"] = int(now)

    # -- suppression ------------------------------------------------------------------------------
    def stop(self, sid: str) -> bool:
        """Supprime la session : l'app (commit local à l'arrêt), puis ses stockages et ses partages."""
        with self.lock:
            record = self.cache.pop(sid, None)
            self.stopping[sid] = (record["mission"], record["owner"]) if record else ("", "")
        name = name_of(sid)
        app = f"{self.group}/providers/Microsoft.App/containerApps/{name}"
        self.arm.call("DELETE", app, APP_API, ok=(200, 202, 204, 404))
        worker = threading.Thread(target=self._cleanup, args=(sid, app), daemon=True)
        worker.start()
        self.cleanups.append(worker)
        return record is not None

    def _cleanup(self, sid: str, app: str) -> None:
        deadline = time.monotonic() + CLEANUP_SECONDS
        try:
            while time.monotonic() < deadline:
                if self.arm.call("GET", app, APP_API, ok=(200, 404))[0] == 404:
                    break
                time.sleep(float(os.environ.get("MYSKILLS_ACA_POLL", "5")))
            else:
                raise ArmError("app toujours présente après 10 minutes")
            for share in volumes_of(sid).values():
                self.arm.call("DELETE", f"{self.env_id}/storages/{share}", APP_API, ok=(200, 202, 204, 404))
                self.arm.call("DELETE", f"{self.account}/fileServices/default/shares/{share}", STORAGE_API,
                              ok=(200, 202, 204, 404))
            self.audit("session_nettoyee", session=sid)
        except ArmError as error:
            self.audit("nettoyage_echec", session=sid, erreur=str(error)[:200])
        finally:
            with self.lock:
                self.stopping.pop(sid, None)

    def upstream(self, record: dict) -> dict:
        """Adresse interne de l'app ; la porte de la session ajoute le mot de passe d'OpenCode."""
        return {"url": f"http://{record['app']}", "password": "", "key": self.derive("session-key", record["id"]).encode()}

    @classmethod
    def problems(cls, config: dict, local: bool) -> list[str]:
        backend = config["hub"]["backend"]
        errors = https_problem("management_url", backend.get("management_url") or "https://management.azure.com")
        for name, spec in (config.get("layers") or {}).items():
            if backend.get("gate_image") and spec.get("image") and not spec.get("gate_image"):
                errors.append(f"layers/{name}/gate_image : image de la porte de la couche attendue avec son image "
                              "(sinon la porte n'a ni ses manifestes ni son projet type)")
        return errors
