# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Pipeline GitLab des missions à distance (deploy/remote-mission/.gitlab-ci.yml, ci/kaniko.sh), sans GitLab :
kaniko.sh avec un exécuteur simulé (cible et Dockerfile par image, une destination par registre, cache, empreinte
exportée en dotenv, porte construite sur l'empreinte de la session, étiquette seule, couche inconnue et échec
refusés) ; pipeline : syntaxe shell de chaque job (ancres et !reference résolues) ; chaîne d'approvisionnement
(images d'outils par empreinte, binaires vérifiés contre une empreinte écrite dans le pipeline, verrou OpenTofu en
lecture seule, ni dind ni privileged) ; identifiants (pas de secret Azure, federated token, ACR par acr-env, jobs sensibles sur références protégées seulement) ; images réécrites vers l'ACR,
l'étiquette et l'empreinte (programme jq du pipeline joué si jq est présent), image sans empreinte refusée ;
déploiements manuels dans un environnement, plan chiffré seul en artefact, Secrets Kubernetes jamais créés.
Sans bash : avertissement.

Usage : python ci_gitlab.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

SKILLS = Path(sys.argv[1]).resolve()
REMOTE = SKILLS.parent / "deploy" / "remote-mission"
PIPELINE = REMOTE / ".gitlab-ci.yml"
KANIKO = REMOTE / "ci" / "kaniko.sh"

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
    code, out, calls, dotenv = kaniko(temp, NOM="session-porte", DESTINATIONS=dest, IMAGE_TAG="t",
                                      BASE_IMAGE=f"registry.gitlab.exemple/archi/myskills/session@{digest}")
    expect("kaniko.sh : porte sur l'empreinte de la session", code == 0 and "Dockerfile.porte" in calls[0]
           and f"--build-arg=IMAGE=registry.gitlab.exemple/archi/myskills/session@{digest}" in calls[0]
           and "--context=dir://" in calls[0] and calls[0].split("--context=dir://")[1].split()[0].endswith("remote-mission")
           and dotenv.startswith("DIGEST_SESSION_PORTE="))
    code, out, calls, _ = kaniko(temp, NOM="session-porte", DESTINATIONS=dest, IMAGE_TAG="t", BASE_IMAGE="reg/session:t")
    expect("kaniko.sh : porte sur une étiquette acceptée", code == 1 and "sans empreinte" in out and not calls)
    code, out, calls, _ = kaniko(temp, NOM="session-inconnue", DESTINATIONS=dest, IMAGE_TAG="t")
    expect("kaniko.sh : couche inconnue acceptée", code == 1 and "inconnue" in out and not calls)
    code, out, calls, dotenv = kaniko(temp, NOM="hub", DESTINATIONS=dest, IMAGE_TAG="t", ECHEC="1")
    expect("kaniko.sh : échec non signalé", code == 1 and "ÉCHEC de la construction de hub" in out and not dotenv)


def check_pipeline(temp: Path) -> None:
    text = PIPELINE.read_text(encoding="utf-8")
    pipeline = yaml.load(text, Loader=Loader)
    jobs = {k: v for k, v in pipeline.items() if isinstance(v, dict) and not k.startswith(".") and k not in ("workflow", "variables")}
    expect(f"jobs attendus ({sorted(jobs)})", {"images", "images:porte", "azure:plan", "azure:apply", "kubernetes:deploy"} <= set(jobs))
    for name, job in jobs.items():
        script = resolve(pipeline, job, "before_script") + resolve(pipeline, job, "script")
        done = subprocess.run(["bash", "-n"], input="\n".join(script), capture_output=True, text=True, encoding="utf-8")
        expect(f"{name} : shell invalide ({done.stderr.strip()[:200]})", done.returncode == 0)
    variables = pipeline["variables"]
    for key in ("ALPINE_IMAGE", "HELM_IMAGE", "KANIKO_IMAGE"):
        expect(f"{key} non épinglée par empreinte", re.search(r"@sha256:[0-9a-f]{64}$", variables[key]) is not None)
    for key in ("TOFU_SHA256", "KUBECTL_SHA256"):
        expect(f"{key} : empreinte absente", re.fullmatch(r"[0-9a-f]{64}", variables[key]) is not None)
    expect("binaires : empreinte lue dans un fichier téléchargé", "SHA256SUMS" not in text and "kubectl.sha256" not in text
           and text.count('sha256sum -c -') == 2)
    expect("OpenTofu : fichier de verrouillage modifiable", text.count("-lockfile=readonly") == 2)
    chart = "\n".join(resolve(pipeline, jobs["verifier:chart"], "script")) if "verifier:chart" in jobs else ""
    expect("chart : rendu sans adresses de GitLab et des modèles (sessions.hostAliases ou egress.enabled), refusé par le chart",
           "sessions.hostAliases[0].ip=" in chart and "egress.enabled=true" in chart
           and "chart -n myskills > /dev/null" not in chart)
    expect("images : docker:dind ou privileged", "dind" not in text and "privileged" not in text)
    tokens = [pipeline[".kaniko"]["id_tokens"]["AZURE_ID_TOKEN"]["aud"], pipeline[".azure-tofu"]["id_tokens"]["AZURE_ID_TOKEN"]["aud"]]
    expect(f"Azure : id_token pour Entra ID ({tokens})", tokens == ["api://AzureADTokenExchange"] * 2
           and pipeline[".azure-tofu"]["variables"]["ARM_USE_OIDC"] == "true")
    expect("Azure : timeout des jobs à id_token trop long", pipeline[".kaniko"]["timeout"] == "2h" and pipeline[".azure-tofu"]["timeout"] == "30m")
    expect("Azure : secret de compte de service", not re.search(r"CLIENT_SECRET|client_secret|AZURE_PASSWORD", text))
    kaniko_before = "\n".join(resolve(pipeline, jobs["images"], "before_script"))
    expect("images : ACR par l'assistant acr-env et le federated token", r'\"acr-env\"' in kaniko_before
           and "requis AZURE_ACR AZURE_CLIENT_ID AZURE_TENANT_ID" in kaniko_before and 'AZURE_FEDERATED_TOKEN="$AZURE_ID_TOKEN"' in kaniko_before)
    expect("images : kaniko.sh non lancé", "sh deploy/remote-mission/ci/kaniko.sh" in jobs["images"]["script"]
           and jobs["images"]["parallel"]["matrix"][0]["NOM"] == ["hub", "session", "session-bmad"])
    expect("images : empreintes non transmises", pipeline[".kaniko"]["artifacts"]["reports"]["dotenv"] == "images.env")
    for name in ("images", "images:porte", "azure:plan", "azure:apply", "kubernetes:deploy"):
        rules = jobs[name].get("rules") or pipeline[".kaniko"]["rules"]
        expect(f"{name} : lancé hors d'une référence protégée", all(r.get("when") == "never" or "$CI_COMMIT_REF_PROTECTED == \"true\"" in r.get("if", "")
                                                                   for r in rules))
    for name in ("azure:apply", "kubernetes:deploy"):
        rules = jobs[name]["rules"]
        expect(f"{name} : déploiement non manuel", all(r.get("when") == "manual" for r in rules))
        expect(f"{name} : sans environnement", bool(jobs[name].get("environment", {}).get("name")))
    expect("azure:plan : artefact autre que le plan chiffré", jobs["azure:plan"]["artifacts"]["paths"] == ["deploy/remote-mission/infra/aca/plan.tfplan"])
    tofu = "\n".join(resolve(pipeline, jobs["azure:plan"], "script"))
    expect("azure : existing_registry non exigé", "existing_registry.name == $n" in tofu)
    kube = "\n".join(resolve(pipeline, jobs["kubernetes:deploy"], "script"))
    expect("kubernetes : Secrets créés par la CI", "create secret" not in kube and "get secret myskills-hub myskills-session" in kube)

    expect("azure : image sans empreinte acceptée", "images sans empreinte" in tofu)
    state = pipeline[".azure-tofu"]["variables"]
    expect("azure : état non géré par GitLab", state["TF_HTTP_ADDRESS"].startswith("${CI_API_V4_URL}/projects/${CI_PROJECT_ID}/terraform/state/")
           and 'TF_HTTP_PASSWORD="$CI_JOB_TOKEN"' in tofu and "TOFU_BACKEND" not in text)
    program = re.search(r"jq --arg r \"\$AZURE_ACR\.azurecr\.io\" --arg t \"\$IMAGE_TAG\" --argjson d \"\$empreintes\" '(.*?)'", tofu, re.S)
    expect("azure : réécriture des images introuvable", program is not None)
    if program is None or not shutil.which("jq"):
        if program is not None:
            warnings.append("jq absent : réécriture des images non jouée")
        return
    tfvars = temp / "vars.json"
    tfvars.write_text((REMOTE / "infra" / "aca" / "exemple.tfvars.json").read_text(encoding="utf-8"), encoding="utf-8")
    digests = {"hub": "sha256:" + "a" * 64, "session": "sha256:" + "b" * 64, "session-porte": "sha256:" + "c" * 64}
    done = subprocess.run(["jq", "--arg", "r", "acrmissions.azurecr.io", "--arg", "t", "v9", "--argjson", "d", json.dumps(digests),
                           program.group(1), str(tfvars)],
                          capture_output=True, text=True, encoding="utf-8")
    result = json.loads(done.stdout or "{}")
    backend = result.get("hub_config", {}).get("hub", {}).get("backend", {})
    expect(f"azure : images non réécrites ({done.stderr[:200]})", result.get("hub_image") == "acrmissions.azurecr.io/myskills/hub:v9@" + digests["hub"]
           and backend.get("image") == "acrmissions.azurecr.io/myskills/session:v9@" + digests["session"]
           and backend.get("gate_image") == "acrmissions.azurecr.io/myskills/session-porte:v9@" + digests["session-porte"]
           and result.get("allowed_domains") == json.loads(tfvars.read_text(encoding="utf-8"))["allowed_domains"])


def main() -> int:
    if not shutil.which("bash"):
        warnings.append("bash absent : pipeline et kaniko.sh non joués")
        print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 0
    with tempfile.TemporaryDirectory(prefix="myskills-ci-gitlab-") as name:
        check_kaniko(Path(name))
        check_pipeline(Path(name))
    print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
