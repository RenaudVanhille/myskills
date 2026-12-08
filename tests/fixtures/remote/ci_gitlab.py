# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Pipeline GitLab des missions à distance (deploy/remote-mission/.gitlab-ci.yml, ci/images.sh), sans GitLab :
images.sh avec docker simulé (hub et une image par couche, poussées vers chaque registre, cache, images de la porte
pour Azure construites sur la session, PUSH=0, couche inconnue refusée, sections et récapitulatif) ; pipeline :
syntaxe shell de chaque job (ancres et !reference résolues), Azure par id_token GitLab (aud
api://AzureADTokenExchange) sans secret, ACR existant (jeton échangé, existing_registry exigé), images réécrites vers
l'ACR et l'étiquette du pipeline (programme jq du pipeline joué si jq est présent), déploiements manuels dans un
environnement, plan chiffré seul en artefact, Secrets Kubernetes jamais créés par la CI. Sans bash : avertissement.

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
IMAGES = REMOTE / "ci" / "images.sh"

errors: list[str] = []
warnings: list[str] = []

STUB = r"""#!/usr/bin/env bash
echo "docker $*" >> "$JOURNAL"
case "$1 $2" in "image inspect") echo 1500000000 ;; esac
[ "${ECHEC:-}" != "$1" ] || exit 1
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


def images_sh(temp: Path, **env_extra: str) -> tuple[int, str, list[str]]:
    bin_dir = temp / "bin"
    if not bin_dir.exists():
        bin_dir.mkdir()
        (bin_dir / "docker").write_text(STUB, encoding="utf-8", newline="\n")
        (bin_dir / "docker").chmod(0o755)
    journal = temp / "journal.txt"
    journal.write_text("", encoding="utf-8")
    keep = {k: v for k, v in os.environ.items() if k in ("HOME", "LANG", "SYSTEMROOT", "TMP", "TEMP")}
    env = dict(keep, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", JOURNAL=str(journal), **env_extra)
    done = subprocess.run(["bash", str(IMAGES)], capture_output=True, text=True, encoding="utf-8", env=env)
    return done.returncode, done.stdout + done.stderr, journal.read_text(encoding="utf-8").splitlines()


def check_images(temp: Path) -> None:
    dest = "registry.gitlab.exemple/archi/myskills acr.azurecr.io/myskills"
    code, out, calls = images_sh(temp, DESTINATIONS=dest, IMAGE_TAG="abc123")
    builds = [c for c in calls if c.startswith("docker build")]
    pushes = [c for c in calls if c.startswith("docker push")]
    expect(f"images.sh : échec ({out[-300:]})", code == 0)
    expect(f"images.sh : hub et une image par couche ({len(builds)})", len(builds) == 3
           and any("--target bmad" in b and "archi/myskills/session-bmad:abc123" in b for b in builds)
           and any("--target myskills" in b and "archi/myskills/session:abc123" in b for b in builds)
           and any("Dockerfile.service" in b for b in builds))
    expect("images.sh : porte construite sans PORTE", not any("porte" in b for b in builds))
    expect("images.sh : poussée vers chaque registre", "docker push --quiet acr.azurecr.io/myskills/session:abc123" in pushes
           and "docker push --quiet registry.gitlab.exemple/archi/myskills/session:abc123" in pushes)
    expect("images.sh : cache de la première destination", any("--cache-from registry.gitlab.exemple/archi/myskills/session:cache" in b
           for b in builds) and "docker push --quiet registry.gitlab.exemple/archi/myskills/hub:cache" in pushes
           and not any("acr.azurecr.io/myskills/hub:cache" in p for p in pushes))
    expect("images.sh : sortie complète des constructions", all("--progress=plain" in b for b in builds))
    expect("images.sh : récapitulatif ou taille absents", "Récapitulatif" in out and "ok : session-bmad, 1,5 Go" in out)

    code, out, calls = images_sh(temp, DESTINATIONS=dest, IMAGE_TAG="abc123", PORTE="1", GITLAB_CI="true")
    builds = [c for c in calls if c.startswith("docker build")]
    expect(f"images.sh PORTE=1 : images de la porte ({len(builds)})", len(builds) == 5 and any(
        "Dockerfile.porte" in b and "--build-arg IMAGE=registry.gitlab.exemple/archi/myskills/session-bmad:abc123" in b
        and b.endswith("deploy/remote-mission") for b in builds))
    expect("images.sh : sections repliables GitLab", "section_start:" in out and "section_end:" in out)

    code, out, calls = images_sh(temp, DESTINATIONS=dest, IMAGE_TAG="t", PUSH="0", CACHE="0", SESSION_LAYERS="myskills")
    expect("images.sh PUSH=0 : poussé ou cache utilisé", code == 0 and not any(c.startswith("docker push") for c in calls)
           and not any("--cache-from" in c for c in calls) and sum(c.startswith("docker build") for c in calls) == 2)
    code, out, calls = images_sh(temp, DESTINATIONS=dest, IMAGE_TAG="t", SESSION_LAYERS="inconnue")
    expect("images.sh : couche inconnue acceptée", code == 1 and "inconnue" in out and not calls)
    code, out, calls = images_sh(temp, DESTINATIONS=dest, IMAGE_TAG="t", ECHEC="build")
    expect("images.sh : échec de construction non signalé", code == 1 and "ÉCHEC de la construction de hub" in out)


def check_pipeline(temp: Path) -> None:
    text = PIPELINE.read_text(encoding="utf-8")
    pipeline = yaml.load(text, Loader=Loader)
    jobs = {k: v for k, v in pipeline.items() if isinstance(v, dict) and not k.startswith(".") and "stage" in v}
    expect(f"jobs attendus ({sorted(jobs)})", {"images", "azure:plan", "azure:apply", "kubernetes:deploy"} <= set(jobs))
    for name, job in jobs.items():
        script = resolve(pipeline, job, "before_script") + resolve(pipeline, job, "script")
        done = subprocess.run(["bash", "-n"], input="\n".join(script), capture_output=True, text=True, encoding="utf-8")
        expect(f"{name} : shell invalide ({done.stderr.strip()[:200]})", done.returncode == 0)
    expect("Azure : id_token pour Entra ID", pipeline[".azure"]["id_tokens"]["AZURE_ID_TOKEN"]["aud"] == "api://AzureADTokenExchange"
           and pipeline[".azure"]["variables"]["ARM_USE_OIDC"] == "true")
    for name in ("images", "azure:plan", "azure:apply"):
        expect(f"{name} : sans id_token Azure", ".azure" in str(jobs[name].get("extends")) or ".azure-tofu" == jobs[name].get("extends"))
    expect("Azure : secret de compte de service", not re.search(r"CLIENT_SECRET|client_secret=|AZURE_PASSWORD", text))
    images = "\n".join(resolve(pipeline, jobs["images"], "before_script"))
    expect("images : ACR existant non joint par jeton échangé", "oauth2/exchange" in images and "client_assertion=$ARM_OIDC_TOKEN" in images
           and "$AZURE_ACR.azurecr.io" in images and "PORTE=1" in images)
    expect("images : script images.sh non lancé", "bash deploy/remote-mission/ci/images.sh" in jobs["images"]["script"])
    for name in ("azure:apply", "kubernetes:deploy"):
        rules = jobs[name]["rules"]
        expect(f"{name} : déploiement non manuel", all(r.get("when") == "manual" for r in rules))
        expect(f"{name} : sans environnement", bool(jobs[name].get("environment", {}).get("name")))
    expect("azure:plan : artefact autre que le plan chiffré", jobs["azure:plan"]["artifacts"]["paths"] == ["deploy/remote-mission/infra/aca/plan.tfplan"])
    tofu = "\n".join(resolve(pipeline, jobs["azure:plan"], "script"))
    expect("azure : existing_registry non exigé", "existing_registry.name == $n" in tofu)
    kube = "\n".join(resolve(pipeline, jobs["kubernetes:deploy"], "script"))
    expect("kubernetes : Secrets créés par la CI", "create secret" not in kube and "get secret myskills-hub myskills-session" in kube)

    program = re.search(r"jq --arg r \"\$AZURE_ACR\.azurecr\.io\" --arg t \"\$IMAGE_TAG\" '(.*?)'", tofu, re.S)
    expect("azure : réécriture des images introuvable", program is not None)
    if program is None or not shutil.which("jq"):
        if program is not None:
            warnings.append("jq absent : réécriture des images non jouée")
        return
    tfvars = temp / "vars.json"
    tfvars.write_text((REMOTE / "infra" / "aca" / "exemple.tfvars.json").read_text(encoding="utf-8"), encoding="utf-8")
    done = subprocess.run(["jq", "--arg", "r", "acrmissions.azurecr.io", "--arg", "t", "v9", program.group(1), str(tfvars)],
                          capture_output=True, text=True, encoding="utf-8")
    result = json.loads(done.stdout or "{}")
    backend = result.get("hub_config", {}).get("hub", {}).get("backend", {})
    expect(f"azure : images non réécrites ({done.stderr[:200]})", result.get("hub_image") == "acrmissions.azurecr.io/myskills/hub:v9"
           and backend.get("image") == "acrmissions.azurecr.io/myskills/session:v9"
           and backend.get("gate_image") == "acrmissions.azurecr.io/myskills/session-porte:v9"
           and result.get("allowed_domains") == json.loads(tfvars.read_text(encoding="utf-8"))["allowed_domains"])


def main() -> int:
    if not shutil.which("bash"):
        warnings.append("bash absent : pipeline et images.sh non joués")
        print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 0
    with tempfile.TemporaryDirectory(prefix="myskills-ci-gitlab-") as name:
        check_images(Path(name))
        check_pipeline(Path(name))
    print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
