"""Sessions du hub dans Kubernetes : un Deployment par session, créé, endormi et supprimé par le hub.

Déploiement alternatif à Azure Container Apps (aca_sessions.py), même interface et même session
(image Dockerfile, porte signée session_entry.py). Par session, dans le namespace des
sessions : un Secret (clé de la session et mot de passe d'OpenCode, dérivés de la clé du hub),
deux PVC gardés entre deux visites (espace de l'agent w-<id>, état git de la porte g-<id>), un
Deployment à une réplique et un Service interne. Les étiquettes et annotations du Deployment font
foi : le hub n'a pas d'autre état et retrouve les sessions après un redémarrage.

Kubernetes ne met pas un Deployment à zéro tout seul : le hub endort une session sans requête
depuis backend.idle_minutes (réplique à 0, commit local de la porte à l'arrêt) et la réveille à
la requête suivante (page d'attente le temps du démarrage). Appels REST à l'API du cluster avec
le jeton du compte de service du hub (Role : deployments, services, secrets, PVC du namespace).
Bibliothèque standard seulement.
"""

import json
import ssl
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import couches
import telemetrie

SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
CACHE_SECONDS = 30
REFRESH_SECONDS = 5
LABEL = "myskills-session"
BUNDLE = "/etc/myskills-ca-bundle/ca.crt"  # autorités de l'image et autorité interne (backend.ca_secret)
# La porte tourne en root pour lancer OpenCode sous le compte de l'agent et lui donner l'espace : ces
# capacités seulement, sans élévation de privilèges.
CAPABILITIES = ["CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"]


class KubeError(RuntimeError):
    pass


def name_of(sid: str) -> str:
    return f"s-{sid[:30]}"


def volumes_of(sid: str) -> dict:
    return {"workspace": f"w-{sid[:30]}", "git": f"g-{sid[:30]}"}


class KubeBackend:
    """Backend de sessions du hub (même interface que AcaBackend) : all, get, open, stop, touch, sleep, upstream."""

    def __init__(self, config: dict, derive, audit):
        self.config, self.backend, self.derive, self.audit = config, config["hub"]["backend"], derive, audit
        b = self.backend
        self.api = b.get("api", "https://kubernetes.default.svc").rstrip("/")
        token_file = Path(b.get("token_file", SA / "token"))
        self.token_file = token_file
        ns_file = SA / "namespace"
        self.ns = b.get("namespace") or (ns_file.read_text(encoding="utf-8").strip() if ns_file.is_file() else "default")
        ca = Path(b.get("ca_file", SA / "ca.crt"))
        self.context = ssl.create_default_context(cafile=str(ca)) if ca.is_file() else None
        self.cache: dict[str, dict] = {}
        self.loaded = 0.0
        self.lock = threading.Lock()
        self.open_lock = threading.Lock()

    # -- API du cluster -----------------------------------------------------------------------------
    def call(self, method: str, path: str, body: dict | None = None, ok=(200, 201, 202), patch: bool = False):
        """Réponse JSON ; None sur 404 (absent)."""
        token = self.token_file.read_text(encoding="utf-8").strip() if self.token_file.is_file() else ""
        request = urllib.request.Request(self.api + path, method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": f"Bearer {token}",
                                                  "Content-Type": "application/merge-patch+json" if patch else "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30, context=self.context) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code in ok:
                return {}
            raise KubeError(f"{method} {path.rsplit('/', 2)[-2]} : code {error.code}") from None
        except (OSError, ValueError) as error:
            raise KubeError(f"{method} : API du cluster injoignable ({type(error).__name__})") from None

    def path(self, kind: str, name: str = "") -> str:
        group = "/apis/apps/v1" if kind == "deployments" else "/api/v1"
        return f"{group}/namespaces/{self.ns}/{kind}" + (f"/{name}" if name else "")

    # -- lecture ----------------------------------------------------------------------------------
    def _refresh(self) -> None:
        found = {}
        page = self.call("GET", self.path("deployments") + f"?labelSelector=app%3D{LABEL}") or {}
        for item in page.get("items", []):
            meta, notes = item["metadata"], item["metadata"].get("annotations") or {}
            sid = (meta.get("labels") or {}).get("myskills/sid", "")
            if not sid or meta.get("deletionTimestamp"):
                continue
            created = int(notes.get("myskills/created") or 0)
            found[sid] = {"id": sid, "mission": notes.get("myskills/mission", ""), "owner": notes.get("myskills/owner", ""),
                          "created": created, "app": meta["name"], "last_used": int(notes.get("myskills/last-used") or created),
                          "awake": (item.get("spec") or {}).get("replicas", 1) > 0}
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
            except KubeError:
                pass
            with self.lock:
                record = self.cache.get(sid)
        return dict(record) if record else None

    # -- création ---------------------------------------------------------------------------------
    def open(self, mission: str, user: str, sid: str, repo: str, base: str, layer: dict | None = None) -> dict:
        """Session de user sur mission : la sienne si elle existe, sinon créée (image et variables de la couche)."""
        with self.open_lock:
            for record in self.all():
                if record["mission"] == mission and record["owner"] == user:
                    return record
            created = int(time.time())
            try:
                for kind, body in self.resources(mission, user, sid, repo, base, created, layer):
                    self.call("POST", self.path(kind), body)
            except KubeError:
                self.stop(sid)  # rien de créé à moitié
                raise
            record = {"id": sid, "mission": mission, "owner": user, "created": created, "app": name_of(sid),
                      "last_used": created, "awake": True}
            with self.lock:
                self.cache[sid] = record
            return dict(record)

    def resources(self, mission: str, user: str, sid: str, repo: str, base: str, created: int,
                  layer: dict | None = None) -> list[tuple[str, dict]]:
        b, name, volumes = couches.backend_for(self.backend, layer), name_of(sid), volumes_of(sid)
        labels = {"app": LABEL, "myskills/sid": sid}
        notes = {"myskills/owner": user, "myskills/mission": mission, "myskills/created": str(created),
                 "myskills/last-used": str(created), **({"myskills/layer": layer["id"]} if layer else {})}
        secret = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque", "metadata": {"name": name, "labels": labels},
                  "stringData": {"SESSION_KEY": self.derive("session-key", sid),
                                 "OPENCODE_SERVER_PASSWORD": self.derive("opencode", sid)}}
        claims = []
        for key, claim in volumes.items():
            spec = {"accessModes": ["ReadWriteOnce"],
                    "resources": {"requests": {"storage": b.get("size", "5Gi") if key == "workspace" else b.get("git_size", "1Gi")}}}
            if b.get("storage_class"):
                spec["storageClassName"] = b["storage_class"]
            claims.append(("persistentvolumeclaims", {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                                                      "metadata": {"name": claim, "labels": labels}, "spec": spec}))
        values = {"MISSION_REPO": repo, "MISSION_BRANCH": f"{b.get('branch_prefix', 'session/')}{user}", "MISSION_BASE": base,
                  "WORKSPACE": "/workspace", "GIT_STATE": "/var/lib/myskills-git", "AGENT_USER": b.get("agent_user", "myskills"),
                  **b.get("session_env", {}),
                  **telemetrie.session_env(b, mission, user, sid, self.derive)}
        env = [{"name": k, "value": str(v)} for k, v in values.items()]
        mounts = [{"name": "workspace", "mountPath": "/workspace"}, {"name": "git", "mountPath": "/var/lib/myskills-git"}]
        pod_volumes = [{"name": "workspace", "persistentVolumeClaim": {"claimName": volumes["workspace"]}},
                       {"name": "git", "persistentVolumeClaim": {"claimName": volumes["git"]}}]
        if b.get("config_map"):  # configuration d'OpenCode et modèles par niveau, en lecture seule
            mounts.append({"name": "config", "mountPath": "/etc/myskills", "readOnly": True})
            pod_volumes.append({"name": "config", "configMap": {"name": b["config_map"]}})
        init = []
        resources = b.get("resources", {"requests": {"cpu": "250m", "memory": "1Gi"}, "limits": {"memory": "4Gi"}})
        if b.get("ca_secret"):
            # Autorité interne (GitLab, LiteLLM) ajoutée aux autorités de l'image, pour git, Python et Node.
            env += [{"name": v, "value": BUNDLE} for v in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "GIT_SSL_CAINFO", "NODE_EXTRA_CA_CERTS")]
            mounts.append({"name": "ca-bundle", "mountPath": "/etc/myskills-ca-bundle", "readOnly": True})
            pod_volumes += [{"name": "ca", "secret": {"secretName": b["ca_secret"]}}, {"name": "ca-bundle", "emptyDir": {}}]
            init.append({"name": "ca", "image": b["image"], "resources": resources,
                         "command": ["sh", "-c", f"cat /etc/ssl/certs/ca-certificates.crt /etc/myskills-ca/*.crt > {BUNDLE}"],
                         "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                         "volumeMounts": [{"name": "ca", "mountPath": "/etc/myskills-ca", "readOnly": True},
                                          {"name": "ca-bundle", "mountPath": "/etc/myskills-ca-bundle"}]})
        container = {
            "name": "session", "image": b["image"], "env": env, "resources": resources,
            "envFrom": [{"secretRef": {"name": name}}] + ([{"secretRef": {"name": b["session_secret"]}}] if b.get("session_secret") else []),
            "ports": [{"containerPort": 8080}],
            "readinessProbe": {"httpGet": {"path": "/_gate/sante", "port": 8080}, "periodSeconds": 5},
            "securityContext": {"runAsUser": 0, "allowPrivilegeEscalation": False,
                                "capabilities": {"drop": ["ALL"], "add": CAPABILITIES}},
            "volumeMounts": mounts}
        pod = {"automountServiceAccountToken": False, "enableServiceLinks": False,
               "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
               "terminationGracePeriodSeconds": 120, "initContainers": init, "containers": [container],
               "volumes": pod_volumes}
        if b.get("image_pull_secrets"):
            pod["imagePullSecrets"] = [{"name": n} for n in b["image_pull_secrets"]]
        for key in ("node_selector", "tolerations"):
            if b.get(key):
                pod["nodeSelector" if key == "node_selector" else "tolerations"] = b[key]
        deployment = {"apiVersion": "apps/v1", "kind": "Deployment",
                      "metadata": {"name": name, "labels": labels, "annotations": notes},
                      "spec": {"replicas": 1, "strategy": {"type": "Recreate"},  # volumes ReadWriteOnce
                               "selector": {"matchLabels": labels},
                               "template": {"metadata": {"labels": labels}, "spec": pod}}}
        service = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "labels": labels},
                   "spec": {"selector": labels, "ports": [{"port": 80, "targetPort": 8080}]}}
        return [("secrets", secret), *claims, ("deployments", deployment), ("services", service)]

    # -- cycle de vie -----------------------------------------------------------------------------
    def scale(self, sid: str, replicas: int) -> None:
        self.call("PATCH", self.path("deployments", name_of(sid)), {"spec": {"replicas": replicas}}, patch=True)
        with self.lock:
            if sid in self.cache:
                self.cache[sid]["awake"] = replicas > 0

    def sleep(self, sid: str) -> None:
        """Réplique à 0 : la porte fait un commit local à l'arrêt, l'espace reste sur ses volumes."""
        self.scale(sid, 0)

    def touch(self, sid: str) -> None:
        now = str(int(time.time()))
        self.call("PATCH", self.path("deployments", name_of(sid)),
                  {"metadata": {"annotations": {"myskills/last-used": now}}}, patch=True)
        with self.lock:
            if sid in self.cache:
                self.cache[sid]["last_used"] = int(now)

    def stop(self, sid: str) -> bool:
        """Supprime la session : Deployment, Service, Secret et volumes (espace et état git)."""
        with self.lock:
            record = self.cache.pop(sid, None)
        name = name_of(sid)
        for kind, item in (("deployments", name), ("services", name), ("secrets", name),
                           *(("persistentvolumeclaims", claim) for claim in volumes_of(sid).values())):
            self.call("DELETE", self.path(kind, item), ok=(200, 202))
        self.audit("session_nettoyee", session=sid)
        return record is not None

    def upstream(self, record: dict) -> dict:
        """Service interne de la session, réveillée si elle dort ; la porte ajoute le mot de passe d'OpenCode."""
        if not record.get("awake", True):
            try:
                self.scale(record["id"], 1)
            except KubeError as error:
                self.audit("reveil_echec", session=record["id"], erreur=str(error)[:200])
        return {"url": f"http://{record['app']}.{self.ns}.svc", "password": "",
                "key": self.derive("session-key", record["id"]).encode()}
