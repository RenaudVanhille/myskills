# /// script
# requires-python = ">=3.10"
# ///
"""Dev Kubernetes (deploy/remote-mission/dev/k8s/demarrer.sh) joué avec docker, kubectl et helm simulés, sans
cluster : les services simulés ne sont construits et déployés que si .env ne configure pas le service réel
(GitLab ; LiteLLM ou Foundry) ; vrai GitLab : ni relais ni alias du GitLab simulé dans le pod du hub ; vrai LiteLLM :
adresse, clé et alias passés au chart ; LiteLLM et Foundry ensemble, variable manquante refusés avant tout travail ;
simulé devenu inutile retiré, ses dépôts gardés ; avancement des constructions (durée, taille, récapitulatif) et
options --detail et --silencieux. Sans bash (Windows sans Git Bash) : avertissement.

Usage : python dev_k8s_demarrer.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPT = SKILLS.parent / "deploy" / "remote-mission" / "dev" / "k8s" / "demarrer.sh"

errors: list[str] = []
warnings: list[str] = []

# Un seul simulateur pour les trois commandes : chaque appel est noté dans $JOURNAL ; kubectl répond au contexte,
# à « get » selon $EXISTANTS (objets déjà là) ; docker donne une taille d'image.
STUB = r"""#!/usr/bin/env bash
outil=$(basename "$0")
echo "$outil $*" >> "$JOURNAL"
case " $* " in *" -f - "*) cat > /dev/null ;; esac   # lit son entrée comme le vrai kubectl apply -f -
case "$outil $*" in
  "kubectl config current-context") echo "${CONTEXTE:-docker-desktop}" ;;
  "kubectl get namespace default") ;;
  kubectl\ -n\ missions\ get\ secret*) ;;
  kubectl\ -n\ missions\ get\ deploy/*) case " $EXISTANTS " in *" ${4#deploy/} "*) ;; *) exit 1 ;; esac ;;
  kubectl\ create\ namespace*|kubectl\ -n\ missions\ create\ secret*) echo "apiVersion: v1" ;;
  "docker image inspect"*|"podman image inspect"*) echo 4200000000 ;;
esac
exit 0
"""


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def run(temp: Path, env_file: str, *args: str, existants: str = "", **extra: str) -> tuple[int, str, list[str]]:
    bin_dir = temp / "bin"
    if not bin_dir.exists():
        bin_dir.mkdir()
        for tool in ("docker", "podman", "kind", "kubectl", "helm"):
            (bin_dir / tool).write_text(STUB, encoding="utf-8", newline="\n")
            (bin_dir / tool).chmod(0o755)
    journal = temp / "journal.txt"
    journal.write_text("", encoding="utf-8")
    (temp / "env").write_text(env_file, encoding="utf-8")
    keep = {k: v for k, v in os.environ.items() if k in ("HOME", "LANG", "SYSTEMROOT", "TMP", "TEMP")}
    env = dict(keep, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", JOURNAL=str(journal),
               ENV_FILE=str(temp / "env"), EXISTANTS=existants, **extra)
    done = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8", env=env)
    return done.returncode, done.stdout + done.stderr, journal.read_text(encoding="utf-8").splitlines()


GITLAB = "GITLAB_URL=https://gitlab.exemple.local/\nGITLAB_OAUTH_ID=app\nHUB_GITLAB_SECRET=s\nGITLAB_ACCESS_TOKEN=t\n"
LITELLM = "LITELLM_BASE_URL=https://litellm.exemple.local/v1\nLITELLM_API_KEY=cle\nLITELLM_MODELS=h, s, o\n"
FOUNDRY = "FOUNDRY_RESOURCE=ressource\nANTHROPIC_FOUNDRY_API_KEY=cle\n"


def builds(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("docker build")]


def main() -> int:
    if not shutil.which("bash"):
        warnings.append("bash absent : demarrer.sh non joué")
        print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
        return 0
    with tempfile.TemporaryDirectory(prefix="myskills-dev-k8s-") as name:
        temp = Path(name)

        code, out, calls = run(temp, "")
        expect(f"sans .env : échec ({out[-300:]})", code == 0)
        expect("sans .env : image des simulés non construite", any("myskills/dev-simules:dev" in c for c in builds(calls)))
        expect("sans .env : simulés non appliqués", any("simules.yaml -l app=gitlab-simule" in c for c in calls)
               and any("simules.yaml -l app=llm-simule" in c for c in calls))
        expect("avancement : étapes numérotées absentes", "== 1/4 images" in out and "== 4/4 hub (chart)" in out)
        expect("avancement : durée, taille ou récapitulatif absents", "ok : 4,2 Go, construite en" in out
               and "Récapitulatif des images" in out and "[4/4] services simulés" in out)
        expect("avancement : vue en direct par défaut", all("--progress=auto" in c for c in builds(calls)))

        code, out, calls = run(temp, GITLAB + LITELLM, "--detail", existants="gitlab-simule llm-simule")
        helm = next((c for c in calls if c.startswith("helm upgrade")), "")
        expect(f"GitLab et LiteLLM réels : échec ({out[-300:]})", code == 0)
        expect("GitLab et LiteLLM réels : image des simulés construite", len(builds(calls)) == 3
               and not any("dev-simules" in c for c in builds(calls)))
        expect("GitLab et LiteLLM réels : simulé appliqué", not any("simules.yaml" in c for c in calls)
               and "== 3/3 hub (chart)" in out and "Simulés : aucun" in out)
        expect("GitLab et LiteLLM réels : simulés existants non retirés",
               any(c.endswith("delete deploy/gitlab-simule svc/gitlab-simule --ignore-not-found") for c in calls)
               and any(c.endswith("delete deploy/llm-simule svc/llm-simule --ignore-not-found") for c in calls)
               and not any("delete pvc/gitlab-simule-depots" in c for c in calls))
        expect(f"vrai GitLab : relais ou alias du simulé gardés ({helm})", "hub.extraContainers=null" in helm
               and "hub.hostAliases=null" in helm and "extraAllowedHosts=null" in helm
               and "gitlab.url=https://gitlab.exemple.local" in helm)
        expect(f"vrai LiteLLM : valeurs du chart ({helm})", "llm.provider=litellm" in helm
               and "litellm.url=https://litellm.exemple.local/v1" in helm and "litellm.models.complexe=o" in helm)
        expect("vrai LiteLLM : clé de la session", any("LITELLM_API_KEY=cle " in c + " " for c in calls))
        expect("--detail : sortie complète", all("--progress=plain" in c for c in builds(calls)))

        code, out, calls = run(temp, FOUNDRY, "--silencieux")
        expect(f"Foundry seul : échec ({out[-300:]})", code == 0)
        expect("Foundry seul : GitLab simulé non gardé ou LLM simulé appliqué",
               any("simules.yaml -l app=gitlab-simule" in c for c in calls)
               and not any("app=llm-simule" in c for c in calls))
        expect("Foundry : clé Foundry seule dans le Secret des sessions",
               any("ANTHROPIC_FOUNDRY_API_KEY=cle" in c and "LITELLM_API_KEY" not in c for c in calls))
        expect("--silencieux : constructions sans -q", all(" -q " in c for c in builds(calls)))

        code, out, calls = run(temp, "CONTAINER_ENGINE=podman\n" + GITLAB + FOUNDRY, CONTEXTE="kind-dev")
        podman = [c for c in calls if c.startswith("podman build")]
        expect(f"podman : échec ({out[-300:]})", code == 0 and "moteur : podman" in out)
        expect(f"podman : constructions ({podman})", len(podman) == 3 and not builds(calls)
               and all("--progress" not in c for c in podman) and any("-t docker.io/myskills/session:dev" in c for c in podman))
        expect("podman : images passées à kind par archive", sum(c.startswith("podman save") for c in calls) == 3
               and sum(c.startswith("kind load image-archive") for c in calls) == 3 and "docker.io/myskills/hub:dev" in " ".join(calls))
        code, out, calls = run(temp, "", CONTAINER_ENGINE="podman")
        expect(f"podman avec Docker Desktop accepté ({out[-200:]})", code == 1 and "utiliser kind, k3d ou minikube" in out
               and not any(" build " in c for c in calls))
        code, out, calls = run(temp, LITELLM + FOUNDRY)
        expect("LiteLLM et Foundry ensemble acceptés", code == 1 and "pas les deux" in out and not builds(calls))
        code, out, calls = run(temp, "LITELLM_BASE_URL=https://litellm.exemple.local/v1\n")
        expect("LiteLLM sans clé accepté", code == 1 and "LITELLM_API_KEY" in out and not builds(calls))
        code, out, calls = run(temp, "", "--inconnue")
        expect("option inconnue acceptée", code == 1 and "option inconnue" in out)

    print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
