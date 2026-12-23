"""Sessions du hub dans Kubernetes : un Deployment par session, créé, endormi et supprimé par le hub.

Déploiement des sessions (AKS privé, infra/aks, ou autre cluster), interface de lib/backends.py, même session
(image Dockerfile, porte signée session_entry.py). Par session, dans le namespace des
sessions : un Secret (clé de la session et mot de passe d'OpenCode, dérivés de la clé du hub),
deux PVC gardés entre deux visites (espace de l'agent w-<id>, état git de la porte g-<id>), un
Deployment à une réplique et un Service interne. Les étiquettes et annotations du Deployment font
foi : le hub n'a pas d'autre état et retrouve les sessions après un redémarrage.

Kubernetes ne met pas un Deployment à zéro tout seul : le hub endort une session sans requête
depuis backend.idle_minutes (réplique à 0, commit local de la porte à l'arrêt) et la réveille à
la requête suivante (page d'attente le temps du démarrage), avec l'image et les réglages du moment : une session
gardée des semaines suit les mises à jour du hub (wake). Appels REST à l'API du cluster avec
le jeton du compte de service du hub (Role : deployments, services, secrets, PVC du namespace ; pods en lecture).
Bibliothèque standard seulement.
"""

import functools
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import bail
import couches
import budget
from backends import Backend, BackendError, https_problem
import recherche_web
import telemetrie

SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
CACHE_SECONDS = 30
REFRESH_SECONDS = 5
STALE_SECONDS = 300  # liste plus vieille que CACHE_SECONDS mais plus jeune : rendue tout de suite, relue en fond
LABEL = "myskills-session"
NO_BACKUP = "velero.io/exclude-from-backup"  # mission éphémère : sa suppression est définitive, sauvegardes comprises
COMPONENTS = "/opt/myskills-composants"  # bases de component-lifecycle (backend.components_claim), lecture seule
BUNDLE = "/etc/myskills-ca-bundle/ca.crt"  # autorités de l'image et autorité interne (backend.ca_secret)
# La porte tourne en root pour lancer OpenCode sous le compte de l'agent et lui donner l'espace : ces
# capacités seulement, sans élévation de privilèges.
CAPABILITIES = ["CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"]  # porte en root (root_gate) seulement
# Pod à deux conteneurs sans root (défaut) : porte (clé de la session, état git, jeton de publication) et agent
# (OpenCode, scripts des skills) sous deux comptes de l'image, groupe commun de la session pour l'espace.
GATE_UID, AGENT_UID, SESSION_GID = 10002, 10001, 10000
LAUNCH_VOLUME = "/run/myskills"     # partagé ; lecture seule pour l'agent
LAUNCH = f"{LAUNCH_VOLUME}/porte"    # dossier de la porte (0755, à elle seule) : lancement et configuration d'OpenCode
AGENT_ENTRY = "/opt/myskills/deploy/remote-mission/service/scripts/agent_entry.py"
VM_CPU = "2"  # processeurs de la machine virtuelle d'une session (runtime_class) : un seul sans limite, trop peu pour l'agent
GATE_RESOURCES = {"requests": {"cpu": "50m", "memory": "128Mi"}, "limits": {"memory": "512Mi"}}
# Sorties par domaine (lib/egress.py) : jetons de la session dans des annotations du modèle de pod, lus par la porte
# (API descendante) ; le hub les renouvelle en changeant ces annotations, ce qui redémarre la session.
EGRESS_NOTES = {"HTTPS_PROXY": "gate", "https_proxy": "gate", "EGRESS_AGENT_PROXY": "agent", "NO_PROXY": "no_proxy",
                "no_proxy": "no_proxy"}


EPHEMERAL = "myskills/ephemeral"  # mission éphémère : titre, groupe, nature et sorties, gardés avec la session


def ephemeral_of(notes: dict) -> dict:
    """{ephemeral: ...} d'une session éphémère, {} sinon. Annotation abîmée : éphémère quand même (jamais publiée)."""
    if EPHEMERAL not in notes:
        return {}
    try:
        found = json.loads(notes[EPHEMERAL])
    except ValueError:
        found = None
    return {"ephemeral": {"title": "Mission éphémère", "group": "", "nature": "", "exits": [],
                          **(found if isinstance(found, dict) else {})}}


# Champs du pod que le hub pose ou non selon sa configuration : retirés au réveil quand elle ne les demande plus.
OPTIONAL = ("hostAliases", "dnsPolicy", "dnsConfig", "imagePullSecrets", "nodeSelector", "tolerations", "runtimeClassName")


def egress_notes(plan: dict) -> dict:
    return {f"myskills/egress-{key.replace('_', '-')}": plan[key] for key in sorted(set(EGRESS_NOTES.values()))}


class KubeError(BackendError):
    pass


def non_root(uid: int) -> dict:
    """Compte d'un conteneur sans root : uid de l'image, groupe de la session."""
    return {"runAsUser": uid, "runAsGroup": SESSION_GID, "runAsNonRoot": True}


def name_of(sid: str) -> str:
    return f"s-{sid[:30]}"


def volumes_of(sid: str) -> dict:
    return {"workspace": f"w-{sid[:30]}", "git": f"g-{sid[:30]}"}


class KubeBackend(Backend):
    """Backend de sessions du hub (backends.Backend). Kubernetes ne met pas un Deployment à zéro seul : le hub
    endort les sessions inactives (can_sleep)."""

    kind = "kubernetes"
    can_sleep = True
    can_set_egress = True
    can_ephemeral = True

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
        self.open_locks: dict[str, threading.Lock] = {}  # une création à la fois par mission et utilisateur
        self.refreshing = False

    # -- API du cluster -----------------------------------------------------------------------------
    def call(self, method: str, path: str, body: dict | None = None, ok=(200, 201, 202), patch: bool = False, timeout: float = 30):
        """Réponse JSON ; None sur 404 (absent)."""
        token = self.token_file.read_text(encoding="utf-8").strip() if self.token_file.is_file() else ""
        request = urllib.request.Request(self.api + path, method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": f"Bearer {token}",
                                                  "Content-Type": "application/merge-patch+json" if patch else "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=self.context) as response:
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

    def lease(self, name: str) -> bail.Lease:
        """Bail qui désigne l'exemplaire actif du hub (hub.lease), pour ce pod."""
        return bail.Lease(functools.partial(self.call, timeout=bail.CALL_SECONDS), KubeError, self.ns, name,
                          os.environ.get("HOSTNAME", ""), "app%3Dmyskills-hub", self.audit)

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
                          "awake": (item.get("spec") or {}).get("replicas", 1) > 0,
                          "sealed": notes.get("myskills/sealed") == "1", "egress": notes.get("myskills/egress", ""),
                          **ephemeral_of(notes)}
        with self.lock:
            self.cache, self.loaded = found, time.monotonic()

    def _refresh_later(self) -> None:
        """Relecture en arrière-plan, une à la fois : l'accueil n'attend pas l'API du cluster."""
        with self.lock:
            if self.refreshing:
                return
            self.refreshing = True

        def run() -> None:
            try:
                self._refresh()
            except KubeError as error:
                self.audit("sessions_illisibles", erreur=str(error)[:200])
            finally:
                with self.lock:
                    self.refreshing = False
        threading.Thread(target=run, daemon=True).start()

    def all(self) -> list[dict]:
        age = time.monotonic() - self.loaded
        if age > CACHE_SECONDS:
            if self.loaded and age < STALE_SECONDS:
                self._refresh_later()
            else:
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
    def open(self, mission: str, user: str, sid: str, repo: str, base: str, layer: dict | None = None,
             exits: dict | None = None, ephemeral: dict | None = None) -> dict:
        """Session de user sur mission : la sienne si elle existe, sinon créée (image et variables de la couche,
        sorties de la mission : egress.plan)."""
        with self.lock:
            guard = self.open_locks.setdefault(f"{user}\n{mission}", threading.Lock())
        with guard:
            if time.monotonic() - self.loaded > REFRESH_SECONDS:
                self._refresh()  # liste à jour : jamais deux sessions pour la même mission et le même utilisateur
            for record in self.all():
                if record["mission"] == mission and record["owner"] == user:
                    return record
            created = int(time.time())
            try:
                for kind, body in self.resources(mission, user, sid, repo, base, created, layer, exits, ephemeral):
                    self.call("POST", self.path(kind), body)
            except KubeError:
                self.stop(sid)  # rien de créé à moitié
                raise
            record = {"id": sid, "mission": mission, "owner": user, "created": created, "app": name_of(sid), "sealed": True,
                      "last_used": created, "awake": True, "egress": (exits or {}).get("fp", ""), **({"ephemeral": ephemeral} if ephemeral else {})}
            with self.lock:
                self.cache[sid] = record
            return dict(record)

    def resources(self, mission: str, user: str, sid: str, repo: str, base: str, created: int,
                  layer: dict | None = None, exits: dict | None = None, ephemeral: dict | None = None) -> list[tuple[str, dict]]:
        b, name, volumes = couches.backend_for(self.backend, layer), name_of(sid), volumes_of(sid)
        labels = {"app": LABEL, "myskills/sid": sid}
        kept = {**labels, **({NO_BACKUP: "true"} if ephemeral else {})}
        notes = {"myskills/owner": user, "myskills/mission": mission, "myskills/created": str(created),
                 "myskills/last-used": str(created), "myskills/sealed": "1",  # porte qui déchiffre le jeton (relay.seal)
                 **({"myskills/layer": layer["id"]} if layer else {}),
                 **({"myskills/egress": exits["fp"]} if exits else {}),
                 **({EPHEMERAL: json.dumps(ephemeral, ensure_ascii=False)} if ephemeral else {})}
        secret = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque", "metadata": {"name": name, "labels": kept},
                  "stringData": {"SESSION_KEY": self.derive("session-key", sid),
                                 "OPENCODE_SERVER_PASSWORD": self.derive("opencode", sid),
                                 **budget.session_secret(b, sid, self.derive)}}  # clé LiteLLM de la session
        claims = []
        for key, claim in volumes.items():
            spec = {"accessModes": ["ReadWriteOnce"],
                    "resources": {"requests": {"storage": b.get("size", "5Gi") if key == "workspace" else b.get("git_size", "1Gi")}}}
            if b.get("storage_class"):
                spec["storageClassName"] = b["storage_class"]
            claims.append(("persistentvolumeclaims", {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                                                      "metadata": {"name": claim, "labels": kept}, "spec": spec}))
        split = not b.get("root_gate", False)
        if ephemeral:  # traces Lens : elles garderaient le contenu de la mission après sa suppression
            b = {**b, "telemetry": {**(b.get("telemetry") or {}), "lens": False}}
        values = {"MISSION_REPO": repo, "MISSION_BRANCH": f"{b.get('branch_prefix', 'session/')}{user}", "MISSION_BASE": base,
                  "WORKSPACE": "/workspace",
                  **({"MISSION_EPHEMERAL": "1", "MISSION_NAME": ephemeral["title"]} if ephemeral else {}),
                  # Sans root : état git dans un sous-dossier du volume, au seul compte de la porte (la racine du
                  # volume est au groupe de la session, fsGroup).
                  **({"GIT_STATE": "/var/lib/myskills-git/etat", "AGENT_USER": "", "AGENT_LAUNCH": LAUNCH, "UV_NO_CACHE": "1",
                        "HOME": "/tmp"}
                     if split else {"GIT_STATE": "/var/lib/myskills-git", "AGENT_USER": b.get("agent_user", "myskills")}),
                  **b.get("session_env", {}),
                  **recherche_web.session_env(b),
                  **telemetrie.session_env(b, mission, user, sid, self.derive)}
        env = [{"name": k, "value": str(v)} for k, v in values.items()]
        if exits:  # relais de sortie : variables lues dans les annotations du pod, renouvelables (set_egress)
            env += [{"name": name, "valueFrom": {"fieldRef": {
                "fieldPath": f"metadata.annotations['myskills/egress-{key.replace('_', '-')}']"}}}
                for name, key in EGRESS_NOTES.items()]
        mounts = [{"name": "workspace", "mountPath": "/workspace"}, {"name": "git", "mountPath": "/var/lib/myskills-git"}]
        pod_volumes = [{"name": "workspace", "persistentVolumeClaim": {"claimName": volumes["workspace"]}},
                       {"name": "git", "persistentVolumeClaim": {"claimName": volumes["git"]}}]
        if b.get("config_map"):  # configuration d'OpenCode et modèles par niveau, en lecture seule
            mounts.append({"name": "config", "mountPath": "/etc/myskills", "readOnly": True})
            pod_volumes.append({"name": "config", "configMap": {"name": b["config_map"]}})
        init = []
        resources = b.get("resources", {"requests": {"cpu": "250m", "memory": "1Gi"}, "limits": {"memory": "4Gi"}})
        if b.get("runtime_class"):  # la machine virtuelle est taillée sur les limites du pod
            resources = {**resources, "limits": {"cpu": VM_CPU, **resources.get("limits", {})}}
        agent_mounts = [{"name": "workspace", "mountPath": "/workspace"},
                        {"name": "launch", "mountPath": LAUNCH_VOLUME, "readOnly": True}]
        if b.get("components_claim"):  # bases publiques de composants, tenues à jour hors des sessions (chart)
            env.append({"name": "MYSKILLS_LIFECYCLE", "value": COMPONENTS})
            (agent_mounts if split else mounts).append({"name": "composants", "mountPath": COMPONENTS, "readOnly": True})
            pod_volumes.append({"name": "composants", "persistentVolumeClaim": {"claimName": b["components_claim"], "readOnly": True}})
        if split:
            mounts += [{"name": "launch", "mountPath": LAUNCH_VOLUME}, {"name": "gate-tmp", "mountPath": "/tmp"}]
            pod_volumes += [{"name": "launch", "emptyDir": {}}, {"name": "gate-tmp", "emptyDir": {"sizeLimit": "1Gi"}}]
            if b.get("config_map"):
                agent_mounts.append({"name": "config", "mountPath": "/etc/myskills", "readOnly": True})
        if b.get("ca_secret"):
            # Autorité interne (GitLab, LiteLLM) ajoutée aux autorités de l'image, pour git, Python et Node.
            env += [{"name": v, "value": BUNDLE} for v in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "GIT_SSL_CAINFO", "NODE_EXTRA_CA_CERTS")]
            mounts.append({"name": "ca-bundle", "mountPath": "/etc/myskills-ca-bundle", "readOnly": True})
            agent_mounts.append({"name": "ca-bundle", "mountPath": "/etc/myskills-ca-bundle", "readOnly": True})
            pod_volumes += [{"name": "ca", "secret": {"secretName": b["ca_secret"]}}, {"name": "ca-bundle", "emptyDir": {}}]
            init.append({"name": "ca", "image": b["image"], "resources": resources,
                         "command": ["sh", "-c", f"cat /etc/ssl/certs/ca-certificates.crt /etc/myskills-ca/*.crt > {BUNDLE}"],
                         "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]},
                                             **(non_root(GATE_UID) if split else {})},
                         "volumeMounts": [{"name": "ca", "mountPath": "/etc/myskills-ca", "readOnly": True},
                                          {"name": "ca-bundle", "mountPath": "/etc/myskills-ca-bundle"}]})
        container = {
            "name": "session", "image": b["image"], "env": env, "resources": b.get("gate_resources", GATE_RESOURCES) if split else resources,
            # Secret de la session en dernier : sa clé LiteLLM (budget) l'emporte sur la clé partagée de session_secret.
            "envFrom": ([{"secretRef": {"name": b["session_secret"]}}] if b.get("session_secret") else []) + [{"secretRef": {"name": name}}],
            "ports": [{"containerPort": 8080}],
            "readinessProbe": {"httpGet": {"path": "/_gate/sante", "port": 8080}, "periodSeconds": 5},
            # Porte : système de fichiers de l'image en lecture seule, /tmp à part (uv sans cache, fichiers temporaires).
            "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]},
                                "readOnlyRootFilesystem": True, **non_root(GATE_UID)}
            if split else {"runAsUser": 0, "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"], "add": CAPABILITIES}},
            "volumeMounts": mounts}
        containers = [container]
        if split:  # agent : ni clé, ni état git, ni Secret ; OpenCode lancé d'après le lancement écrit par la porte
            agent_env = [{"name": "AGENT_LAUNCH", "value": LAUNCH}]
            if b.get("ca_secret"):
                agent_env += [{"name": v, "value": BUNDLE} for v in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "GIT_SSL_CAINFO", "NODE_EXTRA_CA_CERTS")]
            containers.append({
                "name": "agent", "image": b["image"], "command": ["uv", "run", AGENT_ENTRY], "env": agent_env,
                "resources": resources, "volumeMounts": agent_mounts,
                "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}, **non_root(AGENT_UID)}})
        pod_security = {"seccompProfile": {"type": "RuntimeDefault"}}
        if split:  # volumes au groupe de la session (racine en 2775), une fois à la création
            pod_security.update(runAsNonRoot=True, fsGroup=SESSION_GID, fsGroupChangePolicy="OnRootMismatch")
        pod = {"automountServiceAccountToken": False, "enableServiceLinks": False, "securityContext": pod_security,
               "terminationGracePeriodSeconds": 120, "initContainers": init, "containers": containers,
               "volumes": pod_volumes}
        if b.get("host_aliases") or exits:  # sans DNS : une requête DNS porterait un extrait de la mission hors du
            # cluster ; avec le relais de sortie, c'est lui qui résout les noms
            pod.update(dnsPolicy="None", dnsConfig={"nameservers": ["127.0.0.1"]})
            if b.get("host_aliases"):
                pod["hostAliases"] = b["host_aliases"]
        if b.get("image_pull_secrets"):
            pod["imagePullSecrets"] = [{"name": n} for n in b["image_pull_secrets"]]
        for key, field in (("node_selector", "nodeSelector"), ("tolerations", "tolerations"), ("runtime_class", "runtimeClassName")):
            if b.get(key):
                pod[field] = b[key]
        deployment = {"apiVersion": "apps/v1", "kind": "Deployment",
                      "metadata": {"name": name, "labels": labels, "annotations": notes},
                      "spec": {"replicas": 1, "strategy": {"type": "Recreate"},  # volumes ReadWriteOnce
                               "selector": {"matchLabels": labels},
                               "template": {"metadata": {"labels": labels, **({"annotations": egress_notes(exits)} if exits else {})},
                                            "spec": pod}}}
        service = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "labels": labels},
                   "spec": {"selector": labels, "ports": [{"port": 80, "targetPort": 8080}]}}
        return [("secrets", secret), *claims, ("deployments", deployment), ("services", service)]

    # -- cycle de vie -----------------------------------------------------------------------------
    def scale(self, sid: str, replicas: int) -> None:
        self.call("PATCH", self.path("deployments", name_of(sid)), {"spec": {"replicas": replicas}}, patch=True)
        with self.lock:
            if sid in self.cache:
                self.cache[sid]["awake"] = replicas > 0

    def wake(self, sid: str) -> None:
        """Réplique à 1, avec l'image et les réglages actuels du hub (couche de la session comprise). Modèle de pod non
        refait (lecture ou écriture en échec, état git rangé autrement) : la session repart telle quelle."""
        try:
            template = self.current_template(sid)
            if template:
                self.call("PATCH", self.path("deployments", name_of(sid)), {"spec": {"replicas": 1, "template": template}}, patch=True)
                with self.lock:
                    if sid in self.cache:
                        self.cache[sid]["awake"] = True
                return
        except (KubeError, KeyError, TypeError, ValueError, AttributeError, IndexError) as error:
            self.audit("mise_a_jour_echec", session=sid, erreur=str(error)[:200])
        self.scale(sid, 1)

    def attach(self, sid: str, mission: str, repo: str, base: str) -> None:
        """Session éphémère rattachée à sa mission GitLab : annotations et variables d'une mission ordinaire, volumes gardés."""
        template = self.current_template(sid, (mission, repo, base))
        if not template:
            raise KubeError("session trop ancienne ou couche absente du hub : rattachement impossible")
        self.call("PATCH", self.path("deployments", name_of(sid)),
                  {"metadata": {"annotations": {EPHEMERAL: None, "myskills/mission": mission}},
                   "spec": {"replicas": 1, "template": template}}, patch=True)
        with self.lock:
            if sid in self.cache:
                self.cache[sid].update(mission=mission, awake=True)
                self.cache[sid].pop("ephemeral", None)

    def current_template(self, sid: str, target: tuple[str, str, str] | None = None) -> dict | None:
        """Modèle de pod de la session refait avec la configuration actuelle ; dépôt, branche de départ, couche et sorties
        repris du Deployment. None s'il ne faut pas y toucher. target : (mission, dépôt, branche de départ) à rattacher."""
        found = self.call("GET", self.path("deployments", name_of(sid)))
        if not found:
            return None
        notes = found["metadata"].get("annotations") or {}
        old = found["spec"]["template"]
        env = {e["name"]: e.get("value", "") for e in old["spec"]["containers"][0].get("env", [])}
        layers = couches.configured(self.config)
        layer = layers.get(notes["myskills/layer"]) if notes.get("myskills/layer") else None
        if notes.get("myskills/layer") and not layer:
            self.audit("mise_a_jour_echec", session=sid, erreur=f"couche {notes['myskills/layer']} absente du hub")
            return None
        exits = None
        if notes.get("myskills/egress"):  # jetons gardés dans les annotations du pod, renouvelés à l'entrée (set_egress)
            pod_notes = (old.get("metadata") or {}).get("annotations") or {}
            exits = {"fp": notes["myskills/egress"],
                     **{key: pod_notes[f"myskills/egress-{key.replace('_', '-')}"] for key in set(EGRESS_NOTES.values())}}
        mission, repo, base = target or (notes.get("myskills/mission", ""), env.get("MISSION_REPO", ""), env.get("MISSION_BASE") or "main")
        items = dict(self.resources(mission, notes["myskills/owner"], sid, repo, base, int(notes.get("myskills/created") or 0), layer,
                                    exits, None if target else ephemeral_of(notes).get("ephemeral")))
        new = items["deployments"]["spec"]["template"]
        git_state = next((e.get("value") for e in new["spec"]["containers"][0]["env"] if e["name"] == "GIT_STATE"), None)
        if env.get("GIT_STATE") != git_state:  # session d'avant les deux conteneurs : son historique est rangé ailleurs
            return None
        new["spec"].update({key: None for key in OPTIONAL if key in old["spec"] and key not in new["spec"]})
        return {"spec": new["spec"]}

    def trouble(self, sid: str) -> str:
        """Démarrage bloqué, lu sur le Deployment (quota du namespace) puis sur son pod (nœud, image)."""
        try:
            found = self.call("GET", self.path("deployments", name_of(sid))) or {}
            for condition in (found.get("status") or {}).get("conditions") or []:
                if condition.get("type") == "ReplicaFailure" and condition.get("status") == "True" \
                        and "quota" in str(condition.get("message", "")):
                    return "quota"
            pods = (self.call("GET", self.path("pods") + f"?labelSelector=myskills/sid%3D{sid}") or {}).get("items") or []
        except KubeError:
            return ""
        for pod in pods:
            status = pod.get("status") or {}
            if any(c.get("type") == "PodScheduled" and c.get("status") == "False" and c.get("reason") == "Unschedulable"
                   for c in status.get("conditions") or []):
                return "place"
            for item in (status.get("initContainerStatuses") or []) + (status.get("containerStatuses") or []):
                if ((item.get("state") or {}).get("waiting") or {}).get("reason") in ("ErrImagePull", "ImagePullBackOff", "InvalidImageName"):
                    return "image"
        return ""

    def free(self) -> int | None:
        """Pods encore admis par le quota du namespace (ResourceQuota du chart), un par session éveillée."""
        try:
            items = (self.call("GET", self.path("resourcequotas")) or {}).get("items") or []
            left = [int(q["status"]["hard"]["pods"]) - int(q["status"]["used"]["pods"]) for q in items
                    if "pods" in ((q.get("status") or {}).get("hard") or {})]
        except (KubeError, KeyError, TypeError, ValueError):
            return None
        return max(0, min(left)) if left else None

    def set_egress(self, sid: str, plan: dict) -> None:
        """Sorties de la session remises au choix actuel de la mission : nouvelles annotations du modèle de pod, donc
        redémarrage de la session avec ses nouveaux jetons (commit local de la porte à l'arrêt)."""
        self.call("PATCH", self.path("deployments", name_of(sid)),
                  {"metadata": {"annotations": {"myskills/egress": plan["fp"]}},
                   "spec": {"template": {"metadata": {"annotations": egress_notes(plan)}}}}, patch=True)
        with self.lock:
            if sid in self.cache:
                self.cache[sid]["egress"] = plan["fp"]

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
                self.wake(record["id"])
            except KubeError as error:
                self.audit("reveil_echec", session=record["id"], erreur=str(error)[:200])
        return {"url": f"http://{record['app']}.{self.ns}.svc", "password": "",
                "key": self.derive("session-key", record["id"]).encode()}

    @classmethod
    def problems(cls, config: dict, local: bool) -> list[str]:
        return https_problem("api", config["hub"]["backend"].get("api") or "https://kubernetes.default.svc")
