# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6,<7"]
# ///
"""Pipeline GitLab des missions à distance (deploy/remote-mission/.gitlab-ci.yml, ci/kaniko.sh, ci/aks.sh), sans
GitLab ni Azure : kaniko.sh avec un exécuteur simulé (cible et Dockerfile par image, une destination par registre,
cache, empreinte exportée en dotenv, couche inconnue et échec refusés) ; analyse.sh avec un Grype simulé (seuil, rapports) ; aks.sh contre un Entra ID et un ARM simulés
(federated token échangé, arrêt puis attente de l'état, cluster déjà arrêté, échange refusé, variable manquante) ;
deployer.sh avec helm et kubectl simulés (hub contrôlé après le déploiement, retour à la version qui marchait) ;
socle.sh avec helm, kubectl et wget simulés (chart vérifié par empreinte, adresse fixe et liste blanche du contrôleur
d'Ingress, émetteur DNS-01 par workload identity, plage invalide et chart altéré refusés), images du socle épinglées ;
pipeline : syntaxe shell de chaque job (ancres et !reference résolues) ; chaîne d'approvisionnement (images d'outils
par empreinte, binaires vérifiés contre une empreinte écrite dans le pipeline, verrou OpenTofu en lecture seule, ni
dind ni privileged) ; identifiants (pas de secret Azure, federated token, ACR par acr-env, jobs sensibles sur
étiquettes vX.Y.Z protégées seulement, arrêt et démarrage planifiés sur la branche par défaut) ; AKS : images tirées de l'ACR, agent GitLab exigé, pipelines planifiés qui
n'arrêtent ou ne démarrent que le cluster ; déploiements manuels dans un environnement, plan chiffré seul en
artefact, Secrets Kubernetes jamais créés. Sans bash : avertissement.

Usage : python ci_gitlab.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import yaml

SKILLS = Path(sys.argv[1]).resolve()
REMOTE = SKILLS.parent / "deploy" / "remote-mission"
PIPELINE = REMOTE / ".gitlab-ci.yml"
KANIKO = REMOTE / "ci" / "kaniko.sh"
ANALYSE = REMOTE / "ci" / "analyse.sh"
AKS = REMOTE / "ci" / "aks.sh"
AKS_DEPLOY = REMOTE / "ci" / "aks-deploy.sh"
DEPLOYER = REMOTE / "ci" / "deployer.sh"
SOCLE = REMOTE / "ci" / "socle.sh"

errors: list[str] = []
warnings: list[str] = []

# Exécuteur kaniko simulé : note ses arguments et écrit une empreinte dans --digest-file.
STUB = r"""#!/bin/sh
echo "kaniko $*" >> "$JOURNAL"
[ -z "${ECHEC:-}" ] || exit 1
for a in "$@"; do case "$a" in --digest-file=*) echo "sha256:$(printf '%064d' 7)" > "${a#--digest-file=}" ;; esac; done
exit 0
"""


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)

# Hub, sessions, puis une image par autre couche de layers/ : une couche oubliée dans la liste du pipeline fait échouer ce cas.
IMAGES = ["hub", "session"] + [f"session-{p.parent.name}" for p in sorted((REMOTE / "layers").glob("*/layer.json")) if p.parent.name != "myskills"]


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!reference", lambda loader, node: ["!reference", *loader.construct_sequence(node)])


def lines(value) -> list[str]:
    if value is None:
        return []
    return [value] if isinstance(value, str) else [x for v in value for x in lines(v)]


def resolve(pipeline: dict, job: dict, key: str) -> list[str]:
    """Lignes d'un script, avec extends (récursif) et !reference résolus."""
    value = job.get(key)
    if value is None:
        for parent in ([job["extends"]] if isinstance(job.get("extends"), str) else job.get("extends", []))[::-1]:
            value = resolve(pipeline, pipeline[parent], key) or None
            if value:
                return value
        return []
    out: list[str] = []
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, list) and item[:1] == ["!reference"]:
            out += resolve(pipeline, pipeline[item[1]], item[2])
        else:
            out += lines(item)
    return out


def kaniko(temp: Path, **env_extra: str) -> tuple[int, str, list[str], str]:
    stub = temp / "executor"
    if not stub.exists():
        stub.write_text(STUB, encoding="utf-8", newline="\n")
        stub.chmod(0o755)
    journal = temp / "journal.txt"
    journal.write_text("", encoding="utf-8")
    (temp / "images.env").unlink(missing_ok=True)
    keep = {k: v for k, v in os.environ.items() if k in ("HOME", "LANG", "PATH", "SYSTEMROOT", "TMP", "TEMP")}
    env = dict(keep, JOURNAL=str(journal), EXECUTOR=str(stub), TMPDIR=str(temp), **env_extra)
    done = subprocess.run(["sh", str(KANIKO)], capture_output=True, text=True, encoding="utf-8", env=env, cwd=temp)
    dotenv = (temp / "images.env").read_text(encoding="utf-8") if (temp / "images.env").exists() else ""
    return done.returncode, done.stdout + done.stderr, journal.read_text(encoding="utf-8").splitlines(), dotenv


def check_kaniko(temp: Path) -> None:
    dest = "registry.gitlab.exemple/archi/myskills acr.azurecr.io/myskills"
    digest = "sha256:" + "0" * 63 + "7"
    code, out, calls, dotenv = kaniko(temp, NOM="session-bmad", DESTINATIONS=dest, IMAGE_TAG="abc123")
    call = calls[0] if calls else ""
    expect(f"kaniko.sh : échec ({out[-300:]})", code == 0 and len(calls) == 1)
    expect(f"kaniko.sh : cible, Dockerfile ou destinations ({call})", "--target=bmad" in call
           and "--dockerfile=" in call and call.split("--dockerfile=")[1].split()[0].endswith("remote-mission/Dockerfile")
           and "--destination=registry.gitlab.exemple/archi/myskills/session-bmad:abc123" in call
           and "--destination=acr.azurecr.io/myskills/session-bmad:abc123" in call)
    expect("kaniko.sh : cache dans la première destination", "--cache-repo=registry.gitlab.exemple/archi/myskills/cache" in call)
    expect(f"kaniko.sh : empreinte non exportée ({dotenv})", dotenv.strip() == f"DIGEST_SESSION_BMAD={digest}" and digest in out)
    code, out, calls, dotenv = kaniko(temp, NOM="hub", DESTINATIONS=dest, IMAGE_TAG="t", CACHE="0")
    expect("kaniko.sh : hub", code == 0 and "Dockerfile.service" in calls[0] and "--target" not in calls[0]
           and "--cache" not in calls[0] and dotenv.startswith("DIGEST_HUB="))
    code, out, calls, _ = kaniko(temp, NOM="session-porte", DESTINATIONS=dest, IMAGE_TAG="t")
    expect("kaniko.sh : image de porte (Container Apps retiré) acceptée", code == 1 and not calls)
    code, out, calls, _ = kaniko(temp, NOM="session-inconnue", DESTINATIONS=dest, IMAGE_TAG="t")
    expect("kaniko.sh : couche inconnue acceptée", code == 1 and "inconnue" in out and not calls)
    code, out, calls, dotenv = kaniko(temp, NOM="hub", DESTINATIONS=dest, IMAGE_TAG="t", ECHEC="1")
    expect("kaniko.sh : échec non signalé", code == 1 and "ÉCHEC de la construction de hub" in out and not dotenv)


# Grype simulé : note ses arguments, écrit ses rapports et rend le code demandé.
GRYPE = r"""#!/bin/sh
echo "$*" > "$JOURNAL"
for a in "$@"; do case "$a" in table=*) echo "paquet 1.0 corrigé en 1.1" > "${a#table=}" ;; cyclonedx-json=*) echo "{}" > "${a#cyclonedx-json=}" ;; esac; done
exit "$CODE"
"""


def check_analyse(temp: Path) -> None:
    stub, journal = temp / "grype", temp / "grype.txt"
    stub.write_text(GRYPE, encoding="utf-8", newline="\n")
    stub.chmod(0o755)

    def run(**more: str) -> tuple[int, str, str]:
        journal.write_text("", encoding="utf-8")
        env = {"PATH": os.environ["PATH"], "GRYPE": str(stub), "JOURNAL": str(journal), "CODE": "0", "NOM": "session-bmad",
               "REGISTRY_IMAGE": "registry.exemple/archi", "DIGEST_SESSION_BMAD": "sha256:abc", **more}
        done = subprocess.run(["sh", str(ANALYSE)], capture_output=True, text=True, encoding="utf-8", env=env, cwd=temp)
        return done.returncode, done.stdout + done.stderr, journal.read_text(encoding="utf-8")
    code, out, call = run()
    expect(f"analyse.sh : appel ({out[-200:]} {call})", code == 0 and "registry:registry.exemple/archi/session-bmad@sha256:abc" in call
           and "--only-fixed --fail-on critical" in call and "ci/grype.yaml" in call and (temp / "analyse" / "session-bmad.cdx.json").is_file()
           and "corrigé en 1.1" in out)
    code, out, _ = run(CODE="2")
    expect("analyse.sh : vulnérabilité critique acceptée", code == 1 and "REFUS" in out)
    code, out, _ = run(CODE="1")
    expect("analyse.sh : analyse en échec prise pour un succès", code == 1 and "impossible" in out)
    code, _, call = run(ANALYSE_SEUIL="aucun")
    expect("analyse.sh : rapport seul", code == 0 and "--fail-on" not in call)
    for more in ({"ANALYSE_SEUIL": "critique"}, {"DIGEST_SESSION_BMAD": ""}, {"NOM": "x; ls"}):
        code, _, call = run(**more)
        expect(f"analyse.sh : {more} accepté", code == 1 and not call)


def check_images(temp: Path) -> None:
    """ci/images.sh : une option par couche construite, myskills toujours déclarée, valeur douteuse refusée."""
    base = {"PATH": os.environ["PATH"], "REGISTRY_IMAGE": "r.exemple/m", "IMAGE_TAG": "main", "DIGEST_HUB": "sha256:1", "DIGEST_SESSION": "sha256:2"}

    def run(**more: str) -> tuple[int, str]:
        done = subprocess.run(["sh", str(REMOTE / "ci" / "images.sh")], capture_output=True, text=True, encoding="utf-8", env={**base, **more}, cwd=temp)
        return done.returncode, done.stdout + done.stderr
    code, out = run(DIGEST_SESSION_BMAD="sha256:3")
    expect(f"images.sh : options ({out})", code == 0 and all(x in out.split() for x in (
        "image.tag=main@sha256:2", "hubImage.tag=main@sha256:1", "layers.myskills.image=r.exemple/m/session:main@sha256:2",
        "layers.bmad.image=r.exemple/m/session-bmad:main@sha256:3")))
    code, out = run()
    expect("images.sh : couche non construite déclarée", code == 0 and "layers.bmad" not in out)
    expect("images.sh : empreinte douteuse ou manquante acceptée", run(DIGEST_SESSION_BMAD="$(id)")[0] == 1 and run(DIGEST_HUB="")[0] != 0)


class Azure(BaseHTTPRequestHandler):
    """Entra ID et ARM simulés : un jeton pour le bon federated token, puis un cluster qui s'arrête ou démarre."""

    state = {"power": "Running", "calls": [], "scopes": [], "run": None, "polls": 0, "exit": 0}

    def log_message(self, *args) -> None:
        pass

    def reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.state["calls"].append(f"POST {self.path}")
        if "/oauth2/v2.0/token" in self.path:
            form = parse_qs(body)
            ok = form.get("client_assertion") in (["jeton-gitlab"], ["jeton-gitlab-aks"]) and form.get("grant_type") == ["client_credentials"]
            self.state["scopes"].append((form.get("client_assertion", [""])[0], form.get("scope", [""])[0]))
            self.reply(200 if ok else 401, {"access_token": "arm"} if ok else {"error": "invalid_client"})
        elif self.headers.get("Authorization") != "Bearer arm":
            self.reply(401, {})
        elif "/runCommand?" in self.path:
            self.state["run"] = json.loads(body)
            data = b"{}"
            self.send_response(202)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/commandResults/1?api-version=2024-09-01")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.state["power"] = "Stopped" if "/stop?" in self.path else "Running"
            self.reply(202, {})

    def do_GET(self) -> None:
        self.state["calls"].append(f"GET {self.path}")
        if self.headers.get("Authorization") != "Bearer arm":
            return self.reply(401, {})
        if self.path.startswith("/commandResults/"):
            self.state["polls"] += 1
            if self.state["polls"] < 2:
                return self.reply(202, {})
            code = self.state["exit"]
            return self.reply(200, {"properties": {"provisioningState": "Succeeded", "exitCode": code,
                                                   "logs": "release myskills déployée" if code == 0 else "Error: secrets absents"}})
        self.reply(200, {"properties": {"powerState": {"code": self.state["power"]}, "provisioningState": "Succeeded"}})


def aks(base: str, action: str, **extra: str) -> tuple[int, str]:
    keep = {k: v for k, v in os.environ.items() if k in ("HOME", "LANG", "PATH", "SYSTEMROOT", "TMP", "TEMP")}
    env = dict(keep, AZURE_TENANT_ID="t", AZURE_CLIENT_ID="c", AZURE_SUBSCRIPTION_ID="s", AZURE_ID_TOKEN="jeton-gitlab",
               AKS_RESOURCE_GROUP="rg-missions", AKS_NAME="myskills-aks", AZURE_LOGIN_URL=base, AZURE_ARM_URL=base,
               AKS_PAS="0", AKS_ATTENTE="5", NO_PROXY="127.0.0.1")
    env.update(extra)
    done = subprocess.run(["sh", str(AKS), action], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    return done.returncode, done.stdout + done.stderr


def check_aks() -> None:
    if not (shutil.which("curl") and shutil.which("jq")):
        warnings.append("curl ou jq absent : aks.sh non joué")
        return
    server = ThreadingHTTPServer(("127.0.0.1", 0), Azure)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        code, out = aks(base, "stop")
        calls = Azure.state["calls"]
        cluster = "/subscriptions/s/resourceGroups/rg-missions/providers/Microsoft.ContainerService/managedClusters/myskills-aks"
        expect(f"aks.sh stop : échec ({out[-300:]})", code == 0 and "ok : cluster myskills-aks Stopped" in out)
        expect(f"aks.sh stop : appels ({calls})", calls[:3] == ["POST /t/oauth2/v2.0/token", f"GET {cluster}?api-version=2024-09-01",
                                                                f"POST {cluster}/stop?api-version=2024-09-01"])
        Azure.state["calls"] = []
        code, out = aks(base, "stop")
        expect(f"aks.sh : cluster déjà arrêté arrêté de nouveau ({out[-200:]})", code == 0 and "déjà dans l'état Stopped" in out
               and not any("/stop" in c for c in Azure.state["calls"]))
        code, out = aks(base, "start")
        expect(f"aks.sh start : échec ({out[-200:]})", code == 0 and Azure.state["power"] == "Running")
        code, out = aks(base, "stop", AZURE_ID_TOKEN="autre")
        expect("aks.sh : federated token refusé non signalé", code == 1 and "refusé par Entra ID" in out and Azure.state["power"] == "Running")
        code, out = aks(base, "stop", AKS_NAME="")
        expect("aks.sh : variable manquante acceptée", code == 1 and "AKS_NAME manquante" in out)
        code, out = aks(base, "supprimer")
        expect("aks.sh : action inconnue acceptée", code == 1 and "usage" in out)
    finally:
        server.shutdown()


SOCLE_STUB = r"""#!/bin/sh
echo "$(basename "$0") $*" >> "$JOURNAL"
case "$(basename "$0")" in
  wget) while [ $# -gt 0 ]; do [ "$1" = -O ] && { printf 'chart' > "$2"; shift; }; shift; done ;;
  kubectl) if [ "${2:-}" = -f ] && [ "${3:--}" != - ]; then cat "$3"; else cat; fi >> "$JOURNAL" ;;
esac
exit 0
"""


def socle(temp: Path, **extra: str) -> tuple[int, str, str]:
    stubs = temp / "socle-bin"
    stubs.mkdir(exist_ok=True)
    for tool in ("wget", "helm", "kubectl"):
        (stubs / tool).write_text(SOCLE_STUB, encoding="utf-8", newline="\n")
        (stubs / tool).chmod(0o755)
    journal = temp / "socle.txt"
    journal.write_text("", encoding="utf-8")
    keep = {k: v for k, v in os.environ.items() if k in ("HOME", "LANG", "SYSTEMROOT", "TMP", "TEMP")}
    empreinte = "cc57fc1903e444cf6a726490b43b27ee9f87facc037f86872201847c565b45fb"   # sha256("chart")
    env = dict(keep, PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}", JOURNAL=str(journal), TMPDIR=str(temp),
               SOCLE_RESOURCE_GROUP="rg-missions", SOCLE_INGRESS_IP_NAME="myskills-entree",
               SOCLE_ALLOWED_IPS="203.0.113.0/24,198.51.100.4/32", SOCLE_SUBSCRIPTION_ID="s", SOCLE_DNS_ZONE="missions.exemple.fr",
               SOCLE_DNS_ZONE_RG="rg-missions", SOCLE_CERT_MANAGER_CLIENT_ID="1111", TRAEFIK_CHART_VERSION="43.1.0",
               TRAEFIK_CHART_SHA256=empreinte, CERT_MANAGER_CHART_VERSION="v1.21.3", CERT_MANAGER_CHART_SHA256=empreinte)
    env.update(extra)
    done = subprocess.run(["sh", str(SOCLE)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    return done.returncode, done.stdout + done.stderr, journal.read_text(encoding="utf-8")


def aks_deploy(base: str, temp: Path, **extra: str) -> tuple[int, str]:
    keep = {k: v for k, v in os.environ.items() if k in ("HOME", "LANG", "PATH", "SYSTEMROOT", "TMP", "TEMP")}
    values = temp / "mes-valeurs.yaml"
    values.write_text("hub:\n  host: hub.missions.exemple.fr\n", encoding="utf-8")
    env = dict(keep, AZURE_TENANT_ID="t", AZURE_CLIENT_ID="c", AZURE_SUBSCRIPTION_ID="s", AZURE_ID_TOKEN="jeton-gitlab",
               AZURE_ID_TOKEN_AKS="jeton-gitlab-aks", AKS_RESOURCE_GROUP="rg-missions", AKS_NAME="myskills-aks",
               HELM_VALUES=str(values), REGISTRY_IMAGE="acr.azurecr.io/myskills", IMAGE_TAG="main",
               DIGEST_HUB="sha256:" + "1" * 64, DIGEST_SESSION="sha256:" + "2" * 64, AZURE_LOGIN_URL=base,
               AZURE_ARM_URL=base, AKS_PAS="0", AKS_ATTENTE="5", NO_PROXY="127.0.0.1")
    env.update(extra)
    done = subprocess.run(["sh", str(AKS_DEPLOY)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    return done.returncode, done.stdout + done.stderr


def check_aks_deploy(temp: Path) -> None:
    if not (shutil.which("curl") and shutil.which("jq") and shutil.which("zip")):
        warnings.append("curl, jq ou zip absent : aks-deploy.sh non joué")
        return
    import base64
    import io
    import zipfile
    server = ThreadingHTTPServer(("127.0.0.1", 0), Azure)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        Azure.state.update(scopes=[], run=None, polls=0, exit=0)
        code, out = aks_deploy(base, temp)
        run = Azure.state["run"] or {}
        expect(f"aks-deploy.sh : échec ({out[-300:]})", code == 0 and "ok : chart déployé" in out and "release myskills déployée" in out)
        expect(f"aks-deploy.sh : un id_token par jeton ({Azure.state['scopes']})", sorted(Azure.state["scopes"]) == sorted(
            [("jeton-gitlab", f"{base}/.default"), ("jeton-gitlab-aks", "6dae42f8-4368-4678-94ff-3960e28e3630/.default")]))
        command = run.get("command", "")
        expect(f"aks-deploy.sh : commande ({command[:200]})", "secret" not in command.replace("--set-string", "")
               and "sh deployer.sh myskills chart valeurs.yaml --set-string" in command
               and "image.tag=main@sha256:" + "2" * 64 in command and "hubImage.tag=main@sha256:" + "1" * 64 in command
               and "create secret" not in command and run.get("clusterToken") == "arm")
        names = zipfile.ZipFile(io.BytesIO(base64.b64decode(run.get("context", "") or b""))).namelist() if run.get("context") else []
        expect(f"aks-deploy.sh : pièce jointe ({names[:5]})", {"valeurs.yaml", "deployer.sh", "chart/Chart.yaml"} <= set(names)
               and all(n in ("valeurs.yaml", "deployer.sh") or n.startswith("chart/") for n in names))
        Azure.state.update(polls=0, exit=1)
        code, out = aks_deploy(base, temp)
        expect("aks-deploy.sh : échec de la commande non signalé", code == 1 and "ÉCHEC" in out and "secrets absents" in out)
        code, out = aks_deploy(base, temp, AZURE_ID_TOKEN_AKS="autre")
        expect("aks-deploy.sh : federated token refusé non signalé", code == 1 and "refusé par Entra ID" in out)
        code, out = aks_deploy(base, temp, IMAGE_TAG="main;rm")
        expect("aks-deploy.sh : valeur d'image douteuse acceptée", code == 1 and "refusée" in out)
    finally:
        server.shutdown()


DEPLOYER_STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$JOURNAL"
case "$(basename "$0") $*" in
  "helm history"*)
    [ -n "$AVANT" ] || { echo "Error: release: not found" >&2; exit 1; }
    printf 'REVISION\\tUPDATED                 \\tSTATUS    \\tCHART\\n3       \\tMon Dec 1 10:00:00 2026\\tsuperseded\\tm-3\\n'
    printf '4       \\tMon Dec 2 10:00:00 2026\\t%-10s\\tm-4\\n' "$AVANT"
    ! grep -q "^helm upgrade" "$JOURNAL" || [ "$HELM" = rendu ] || printf '5       \\tMon Dec 3 10:00:00 2026\\tfailed    \\tm-5\\n' ;;
  "helm upgrade"*) case "$HELM" in ok) ;; coupe) [ "$(grep -c '^helm upgrade' "$JOURNAL")" -gt 1 ] || { echo "http2: client lost" >&2; exit 1; } ;;
    *) echo "Error: $HELM" >&2; exit 1 ;; esac ;;
  "helm rollback"*) [ "$RETOUR" = ok ] || exit 1 ;;
  *" get deploy "*) printf hub.missions.exemple.fr ;;
  *" exec "*) case "$SIMU_RECETTE" in ok) printf '{"command": "web", "errors": []}' ;;
    faute) printf '{"command": "web", "errors": ["CSP du hub"]}'; exit 1 ;; *) echo "error: exec refusé" >&2; exit 1 ;; esac ;;
esac
exit 0
"""


def deployer(temp: Path, avant: str = "deployed", helm: str = "ok", recette: str = "ok", retour: str = "ok") -> tuple[int, str, str]:
    stubs, journal = temp / "deployer-bin", temp / "deployer.txt"
    stubs.mkdir(exist_ok=True)
    for tool in ("helm", "kubectl"):
        (stubs / tool).write_text(DEPLOYER_STUB, encoding="utf-8", newline="\n")
        (stubs / tool).chmod(0o755)
    journal.write_text("", encoding="utf-8")
    env = dict(os.environ, PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}", JOURNAL=str(journal), DEPLOYER_PAUSE="0",
               AVANT=avant, HELM=helm, SIMU_RECETTE=recette, RETOUR=retour)
    done = subprocess.run(["sh", str(DEPLOYER), "myskills", "chart", "valeurs.yaml", "--set-string", "image.tag=v1"],
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    return done.returncode, done.stdout + done.stderr, journal.read_text(encoding="utf-8")


def check_deployer(temp: Path) -> None:
    """Déploiement contrôlé : recette dans le conteneur du hub, retour à la version qui marchait si elle échoue."""
    code, out, journal = deployer(temp)
    expect(f"deployer.sh : échec ({out[-300:]})", code == 0 and "déployé et contrôlé" in out and "helm rollback" not in journal
           and "helm upgrade --install myskills chart -n myskills -f valeurs.yaml --set-string image.tag=v1 --wait" in journal
           and "exec deploy/myskills -c hub -- python" in journal and "--hote hub.missions.exemple.fr" in journal)
    back = "helm rollback myskills 4 -n myskills --wait"
    for label, options in (("hub qui ne démarre pas", {"helm": "timed out"}), ("recette refusée", {"recette": "faute"})):
        code, out, journal = deployer(temp, **options)
        expect(f"deployer.sh : {label}, sans retour arrière ({out[-300:]})", code == 1 and back in journal and "retour arrière fait" in out)
    code, out, journal = deployer(temp, avant="failed", recette="faute")
    expect("deployer.sh : retour à une version en échec", code == 1 and "helm rollback" not in journal)
    code, out, journal = deployer(temp, avant="", recette="faute")
    expect(f"deployer.sh : première installation annulée ({out[-300:]})", code == 1 and "helm rollback" not in journal)
    code, out, journal = deployer(temp, helm="rendu")
    expect(f"deployer.sh : retour arrière sans changement ({out[-300:]})", code == 1 and "helm rollback" not in journal and "rien n'a été changé" in out)
    code, out, journal = deployer(temp, recette="injoignable")
    expect("deployer.sh : recette non lancée prise pour une faute du hub", code == 1 and "helm rollback" not in journal and "recette non lancée" in out)
    code, out, journal = deployer(temp, recette="faute", retour="non")
    expect("deployer.sh : retour arrière en échec non signalé", code == 1 and "RETOUR ARRIÈRE EN ÉCHEC" in out)
    code, out, journal = deployer(temp, helm="coupe")
    expect(f"deployer.sh : accès coupé non réessayé ({out[-300:]})", code == 0 and journal.count("helm upgrade") == 2)


def check_socle(temp: Path) -> None:
    import hashlib
    expect("socle : empreinte du chart simulé", hashlib.sha256(b"chart").hexdigest() == "cc57fc1903e444cf6a726490b43b27ee9f87facc037f86872201847c565b45fb")
    code, out, journal = socle(temp)
    expect(f"socle.sh : échec ({out[-300:]})", code == 0 and "ok : socle installé" in out)
    expect("socle.sh : charts téléchargés ailleurs", "https://traefik.github.io/charts/traefik/traefik-43.1.0.tgz" in journal
           and "https://charts.jetstack.io/charts/cert-manager-v1.21.3.tgz" in journal)
    traefik = next((l for l in journal.splitlines() if l.startswith("helm upgrade --install traefik")), "")
    expect(f"socle.sh : Traefik sans adresse fixe ou liste blanche ({traefik[:300]})",
           "azure-load-balancer-resource-group=rg-missions" in traefik and "azure-pip-name=myskills-entree" in traefik
           and 'service.spec.loadBalancerSourceRanges=["203.0.113.0/24","198.51.100.4/32"]' in traefik
           and "socle/traefik.yaml" in traefik and "--wait" in traefik)
    expect("socle.sh : émetteur DNS-01 sans workload identity", "kind: ClusterIssuer" in journal and "hostedZoneName: missions.exemple.fr" in journal
           and "clientID: 1111" in journal and "acme-v02.api.letsencrypt.org" in journal and "secret" not in journal.split("kind: ClusterIssuer")[1].replace("privateKeySecretRef", ""))
    code, out, journal = socle(temp, SOCLE_ALLOWED_IPS="")
    expect("socle.sh : liste blanche vide mal traitée", code == 0 and "loadBalancerSourceRanges" not in journal)
    code, out, journal = socle(temp, SOCLE_ALLOWED_IPS="0.0.0.0/0 ;rm")
    expect("socle.sh : plage invalide acceptée", code == 1 and "plage invalide" in out and "helm" not in journal)
    code, out, journal = socle(temp, TRAEFIK_CHART_SHA256="0" * 64)
    expect(f"socle.sh : chart altéré accepté (code {code}, {out[-200:]!r}, {journal[-200:]!r})", code == 1 and "empreinte différente" in out and "helm" not in journal)
    code, out, journal = socle(temp, SOCLE_DNS_ZONE="")
    expect("socle.sh : variable manquante acceptée", code == 1 and "SOCLE_DNS_ZONE manquante" in out)
    for name in ("traefik", "cert-manager"):
        values = yaml.safe_load((REMOTE / "socle" / f"{name}.yaml").read_text(encoding="utf-8"))
        digests = [values["image"]["digest"]] + [values[k]["image"]["digest"] for k in ("webhook", "cainjector", "acmesolver", "startupapicheck")
                                                 if name == "cert-manager"]
        expect(f"socle/{name}.yaml : image sans empreinte", all(re.fullmatch(r"sha256:[0-9a-f]{64}", d or "") for d in digests))
    traefik_values = yaml.safe_load((REMOTE / "socle" / "traefik.yaml").read_text(encoding="utf-8"))
    expect("socle/traefik.yaml : port 80, tableau de bord ou CRD exposés", traefik_values["ports"]["web"]["expose"]["default"] is False
           and traefik_values["api"]["dashboard"] is False and traefik_values["providers"]["kubernetesCRD"]["enabled"] is False)


def check_pipeline(temp: Path) -> None:
    text = PIPELINE.read_text(encoding="utf-8")
    pipeline = yaml.load(text, Loader=Loader)
    jobs = {k: v for k, v in pipeline.items() if isinstance(v, dict) and not k.startswith(".") and k not in ("workflow", "variables")}
    expect(f"jobs attendus ({sorted(jobs)})", {"images", "azure:plan", "azure:apply", "aks:arreter", "aks:demarrer", "aks:deploy", "kubernetes:deploy"} <= set(jobs)
           and "images:porte" not in jobs)
    for name, job in jobs.items():
        script = resolve(pipeline, job, "before_script") + resolve(pipeline, job, "script")
        done = subprocess.run(["bash", "-n"], input="\n".join(script), capture_output=True, text=True, encoding="utf-8")
        expect(f"{name} : shell invalide ({done.stderr.strip()[:200]})", done.returncode == 0)
    variables = pipeline["variables"]
    for key in ("ALPINE_IMAGE", "HELM_IMAGE", "KANIKO_IMAGE"):
        expect(f"{key} non épinglée par empreinte", re.search(r"@sha256:[0-9a-f]{64}$", variables[key]) is not None)
    for key in ("TOFU_SHA256", "KUBECTL_SHA256", "GRYPE_SHA256", "TRAEFIK_CHART_SHA256", "CERT_MANAGER_CHART_SHA256"):
        expect(f"{key} : empreinte absente", re.fullmatch(r"[0-9a-f]{64}", variables[key]) is not None)
    expect("binaires : empreinte lue dans un fichier téléchargé", "SHA256SUMS" not in text and "kubectl.sha256" not in text
           and text.count('sha256sum -c -') == 3)
    expect("OpenTofu : fichier de verrouillage modifiable", text.count("-lockfile=readonly") == 2)
    chart = "\n".join(resolve(pipeline, jobs["verifier:chart"], "script")) if "verifier:chart" in jobs else ""
    expect("chart : rendu sans adresses de GitLab et des modèles (sessions.hostAliases ou egress.enabled), refusé par le chart",
           "ci/dns-values.yaml" in chart and "ci/sortie-values.yaml" in chart
           and "chart -n myskills > /dev/null" not in chart)
    expect("images : docker:dind ou privileged", "dind" not in text and "privileged" not in text)
    tokens = [pipeline[".kaniko"]["id_tokens"]["AZURE_ID_TOKEN"]["aud"], pipeline[".azure-tofu"]["id_tokens"]["AZURE_ID_TOKEN"]["aud"]]
    expect(f"Azure : id_token pour Entra ID ({tokens})", tokens == ["api://AzureADTokenExchange"] * 2
           and pipeline[".azure-tofu"]["variables"]["ARM_USE_OIDC"] == "true"
           and pipeline[".azure-tofu"]["variables"].get("TF_VAR_state_use_oidc") == "true")
    expect("Azure : tofu output sans -var-file (clé de l'état : variables exigées)",
           all("-var-file=" in l for l in text.splitlines() if re.match(r"\s*-?\s*tofu (output|plan|init -lockfile=readonly -var)", l)))
    expect("Azure : timeout des jobs à id_token trop long", pipeline[".kaniko"]["timeout"] == "2h" and pipeline[".azure-tofu"]["timeout"] == "30m")
    expect("Azure : secret de compte de service", not re.search(r"CLIENT_SECRET|client_secret|AZURE_PASSWORD", text))
    scan = jobs.get("images:analyser") or {}
    expect("analyse : une par image, avant tout déploiement", scan.get("parallel") == jobs["images"]["parallel"] and scan.get("needs") == ["images"]
           and all("images:analyser" in jobs[name]["needs"] for name in ("aks:deploy", "kubernetes:deploy"))
           and scan.get("rules") == pipeline[".kaniko"]["rules"])
    kaniko_before = "\n".join(resolve(pipeline, jobs["images"], "before_script"))
    expect("images : ACR par l'assistant acr-env et le federated token", r'\"acr-env\"' in kaniko_before
           and "requis AZURE_ACR AZURE_CLIENT_ID AZURE_TENANT_ID" in kaniko_before and 'AZURE_FEDERATED_TOKEN="$AZURE_ID_TOKEN"' in kaniko_before)
    expect(f"images : kaniko.sh non lancé, ou liste NOM différente de layers/ (attendu : {IMAGES})", "sh deploy/remote-mission/ci/kaniko.sh" in jobs["images"]["script"]
           and jobs["images"]["parallel"]["matrix"][0]["NOM"] == IMAGES)
    expect("images : empreintes non transmises", pipeline[".kaniko"]["artifacts"]["reports"]["dotenv"] == "images.env")
    tag = r'$CI_COMMIT_REF_PROTECTED == "true" && $CI_COMMIT_TAG =~ /^v\d+\.\d+\.\d+/'
    # Jobs qui touchent un registre ou un cloud, trouvés par leur étape : un job ajouté est contrôlé aussi.
    for name, job in jobs.items():
        if job.get("stage", pipeline.get(job.get("extends", ""), {}).get("stage")) == "verifier" or name in ("aks:arreter", "aks:demarrer"):
            continue
        rules = [r for r in job.get("rules") or pipeline[job["extends"]]["rules"] if r.get("when") != "never"]
        expect(f"{name} : lancé hors d'une étiquette vX.Y.Z protégée", bool(rules) and all(
            r.get("if", "").endswith(" && " + tag) and "||" not in r["if"] for r in rules))
    expect("images : étiquette autre que la version", variables["IMAGE_TAG"] == "$CI_COMMIT_TAG")
    for name in ("azure:apply", "aks:deploy", "kubernetes:deploy"):
        rules = jobs[name]["rules"]
        expect(f"{name} : déploiement non manuel", all(r.get("when") in ("manual", "never") for r in rules))
        expect(f"{name} : lancé par un pipeline planifié", rules[0] == {"if": '$CI_PIPELINE_SOURCE == "schedule"', "when": "never"})
        expect(f"{name} : sans environnement", bool(jobs[name].get("environment", {}).get("name")))
    expect("azure:plan : artefact autre que le plan chiffré", jobs["azure:plan"]["artifacts"]["paths"] == ["deploy/remote-mission/infra/aks/plan.tfplan"])
    tofu = "\n".join(resolve(pipeline, jobs["azure:plan"], "script"))
    expect("azure : existing_registry non exigé", "existing_registry.name == $n" in tofu)
    kube = "\n".join(resolve(pipeline, jobs["kubernetes:deploy"], "script"))
    expect("kubernetes : Secrets créés par la CI", "create secret" not in kube and "get secret myskills-hub myskills-session" in kube)

    expect("azure : module inattendu", "infra/aks" in text and "infra/aca" not in text and "gate_image" not in text)
    state = pipeline[".azure-tofu"]["variables"]
    expect("azure : état non géré par GitLab", state["TF_HTTP_ADDRESS"].startswith("${CI_API_V4_URL}/projects/${CI_PROJECT_ID}/terraform/state/")
           and state["TF_STATE_NAME"] == "missions-aks" and 'TF_HTTP_PASSWORD="$CI_JOB_TOKEN"' in tofu and "TOFU_BACKEND" not in text)
    expect("kubernetes : images hors de ci/images.sh, ou déploiement non contrôlé", "ci/images.sh" in kube
           and 'ci/deployer.sh "$KUBE_NAMESPACE" deploy/remote-mission/chart "$HELM_VALUES" $images' in kube)
    deploy = "\n".join(resolve(pipeline, jobs["aks:deploy"], "script"))
    expect("aks:deploy : images hors de l'ACR ou sans runCommand",
           'REGISTRY_IMAGE="$AZURE_ACR.azurecr.io/myskills" sh deploy/remote-mission/ci/aks-deploy.sh' in deploy
           and "KUBE_CONTEXT" not in deploy and "kubectl" not in deploy)
    expect("aks:deploy : deux id_token pour Entra ID", sorted(jobs["aks:deploy"]["id_tokens"]) == ["AZURE_ID_TOKEN", "AZURE_ID_TOKEN_AKS"]
           and all(v["aud"] == "api://AzureADTokenExchange" for v in jobs["aks:deploy"]["id_tokens"].values()))
    expect("aks:socle : socle (droits sur tout le cluster) installé par la CI", "aks:socle" not in jobs)
    for name, action in (("aks:arreter", "stop"), ("aks:demarrer", "start")):
        job = jobs[name]
        rules = job["rules"]
        expect(f"{name} : hors pipeline planifié de la branche par défaut protégée", len(rules) == 1
               and f'$AKS_ACTION == "{action}"' in rules[0]["if"] and '$CI_PIPELINE_SOURCE == "schedule"' in rules[0]["if"]
               and '$CI_COMMIT_REF_PROTECTED == "true" && $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH' in rules[0]["if"])
        expect(f"{name} : aks.sh non lancé", job["script"] == [f"sh deploy/remote-mission/ci/aks.sh {action}"]
               and pipeline[".aks-alimentation"]["id_tokens"]["AZURE_ID_TOKEN"]["aud"] == "api://AzureADTokenExchange")
    for name, job in jobs.items():
        if name.startswith("aks:"):
            continue
        rules = job.get("rules") or pipeline.get(job.get("extends", ""), {}).get("rules") or []
        expect(f"{name} : lancé par l'arrêt ou le démarrage planifié", any(r.get("when") == "never" and "schedule" in r.get("if", "")
                                                                           for r in rules))

def main() -> int:
    if not shutil.which("bash"):
        warnings.append("bash absent : pipeline et kaniko.sh non joués")
        print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 0
    with tempfile.TemporaryDirectory(prefix="myskills-ci-gitlab-") as name:
        check_kaniko(Path(name))
        check_analyse(Path(name))
        check_images(Path(name))
        check_aks()
        check_aks_deploy(Path(name))
        check_deployer(Path(name))
        check_socle(Path(name))
        check_pipeline(Path(name))
    print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
