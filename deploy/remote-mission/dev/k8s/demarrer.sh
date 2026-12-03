#!/usr/bin/env bash
# Hub des missions sur un cluster local (Docker Desktop, kind, k3d, minikube), avec le vrai backend
# kubernetes : un pod et deux volumes par session, mise en veille, suppression. GitLab et LLM simulés.
# Depuis la racine du dépôt :
#
#   bash deploy/remote-mission/dev/k8s/demarrer.sh            # construit, charge, installe, relie
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --relier   # relie seulement (port-forward)
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --supprimer
#
# Puis http://hub.localhost:8780 (comptes dev, alice, bob, lecteur). « Nouvelle mission » propose les deux
# méthodes, myskills et BMAD (image session-bmad, construite aussi). Prérequis : docker, kubectl,
# helm, et le contexte kubectl du cluster local sélectionné. Vrai GitLab ou Azure AI Foundry : .env à
# côté de ce script (copie de .env.example).
set -euo pipefail
NS=${NS:-missions}
RELEASE=myskills
ROOT=$(cd "$(dirname "$0")/../../../.." && pwd)
HERE="$ROOT/deploy/remote-mission/dev/k8s"
CONTEXT=$(kubectl config current-context)

relier() {
  echo "Hub : http://hub.localhost:8780 (Ctrl+C pour arrêter le relais)"
  echo "Pods : kubectl -n $NS get pods -w  (une session = un pod s-<id>, créé à l'ouverture)"
  kubectl -n "$NS" rollout status deploy/"$RELEASE" --timeout=180s
  exec kubectl -n "$NS" port-forward deploy/"$RELEASE" 8780:8780 8929:8929
}

case "${1:-}" in
  --relier) relier ;;
  --supprimer)
    helm -n "$NS" uninstall "$RELEASE" || true
    kubectl delete namespace "$NS" --wait=false
    exit 0 ;;
esac

case "$CONTEXT" in
  docker-desktop|rancher-desktop|kind-*|k3d-*|minikube|orbstack) ;;
  *) echo "contexte kubectl « $CONTEXT » : pas un cluster local connu, arrêt (NS=... et contexte local attendus)" >&2; exit 1 ;;
esac

if ! kubectl get namespace default > /dev/null 2>&1; then
  echo "cluster « $CONTEXT » injoignable ou certificat refusé :" >&2
  kubectl get namespace default 2>&1 | tail -1 >&2
  echo "- proxy d'entreprise : export NO_PROXY=127.0.0.1,localhost,kubernetes.docker.internal" >&2
  echo "- kubeconfig périmé (cluster réinitialisé) : redémarrer le cluster local, qui réécrit ~/.kube/config" >&2
  exit 1
fi

# .env (facultatif, voir .env.example) : vrai GitLab et/ou Azure AI Foundry à la place des simulés.
# Lu sans être exécuté ; une variable déjà définie dans le shell l'emporte. Fins de ligne CRLF tolérées.
if [ -f "$HERE/.env" ]; then
  while IFS= read -r ligne || [ -n "$ligne" ]; do
    ligne=${ligne%$'\r'}
    case "$ligne" in ''|'#'*) continue ;; esac
    cle=${ligne%%=*}; valeur=${ligne#*=}
    cle=${cle//[[:space:]]/}
    [[ "$cle" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo ".env : ligne ignorée (« $cle »)" >&2; continue; }
    case "$valeur" in \"*\") valeur=${valeur:1:${#valeur}-2} ;; \'*\') valeur=${valeur:1:${#valeur}-2} ;; esac
    [ -n "${!cle:-}" ] || export "$cle=$valeur"
  done < "$HERE/.env"
fi

manque=()
requis() { local v; for v in "$@"; do [ -n "${!v:-}" ] || manque+=("$v ($1 renseigné)"); done; }
set_args=()
if [ -n "${GITLAB_URL:-}" ]; then
  requis GITLAB_URL GITLAB_OAUTH_ID HUB_GITLAB_SECRET GITLAB_ACCESS_TOKEN
  set_args+=(--set-string "gitlab.url=${GITLAB_URL%/}" --set-string "gitlab.oauthClientId=${GITLAB_OAUTH_ID:-}"
             --set "gitlab.creation.groups=null")   # pas les groupes du GitLab simulé
fi
[ -z "${GITLAB_TOPIC:-}" ] || set_args+=(--set-string "gitlab.discovery.topic=$GITLAB_TOPIC")
[ -z "${GITLAB_GROUP:-}" ] || set_args+=(--set-string "gitlab.discovery.group=$GITLAB_GROUP")
if [ -n "${GITLAB_CREATION_GROUPS:-}" ]; then
  [ -z "${GITLAB_URL:-}" ] || requis GITLAB_CREATION_GROUPS GITLAB_CREATE_TOKEN
  set_args+=(--set "gitlab.creation.groups={${GITLAB_CREATION_GROUPS// /}}")
fi
if [ -n "${FOUNDRY_RESOURCE:-}" ]; then
  requis FOUNDRY_RESOURCE ANTHROPIC_FOUNDRY_API_KEY
  set_args+=(--set-string llm.provider=foundry --set-string "foundry.resource=$FOUNDRY_RESOURCE")
  if [ -n "${FOUNDRY_MODELS:-}" ]; then
    IFS=, read -r m_simple m_moyen m_complexe <<< "${FOUNDRY_MODELS// /}"
    [ -n "$m_complexe" ] || manque+=("FOUNDRY_MODELS (trois déploiements : simple,moyen,complexe)")
    set_args+=(--set-string "foundry.models.simple=$m_simple" --set-string "foundry.models.moyen=$m_moyen"
               --set-string "foundry.models.complexe=$m_complexe")
  fi
fi
if [ ${#manque[@]} -gt 0 ]; then
  echo ".env incomplet, variables manquantes :" >&2
  printf -- '- %s\n' "${manque[@]}" >&2
  exit 1
fi
modeles="LLM simulé"; [ -z "${FOUNDRY_RESOURCE:-}" ] || modeles="Azure AI Foundry ($FOUNDRY_RESOURCE)"
echo "GitLab : ${GITLAB_URL:-simulé (gitlab.localhost:8929)} ; modèles : $modeles"

echo "1/4 images (la première construction de l'image des sessions est longue)"
docker build -q -t myskills/session:dev -f "$ROOT/deploy/remote-mission/Dockerfile" "$ROOT"
docker build -q -t myskills/session-bmad:dev --target bmad -f "$ROOT/deploy/remote-mission/Dockerfile" "$ROOT"
docker build -q -t myskills/hub:dev -f "$ROOT/deploy/remote-mission/Dockerfile.service" "$ROOT"
docker build -q -t myskills/dev-simules:dev -f "$HERE/Dockerfile" "$ROOT"
for image in myskills/session:dev myskills/session-bmad:dev myskills/hub:dev myskills/dev-simules:dev; do
  case "$CONTEXT" in
    kind-*) kind load docker-image "$image" --name "${CONTEXT#kind-}" ;;
    k3d-*) k3d image import "$image" -c "${CONTEXT#k3d-}" ;;
    minikube) minikube image load "$image" ;;
    *) ;;  # Docker Desktop, Rancher Desktop (moby), OrbStack : images du démon Docker visibles du cluster
  esac
done

echo "2/4 espace de noms et secrets (HUB_SECRET généré une fois, le reste repris de .env à chaque lancement)"
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
hub_secret=$(kubectl -n "$NS" get secret myskills-hub -o jsonpath='{.data.HUB_SECRET}' 2> /dev/null | base64 --decode || true)
[ -n "$hub_secret" ] || hub_secret=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
if [ -n "${GITLAB_URL:-}" ]; then
  oauth_secret=$HUB_GITLAB_SECRET; access_token=$GITLAB_ACCESS_TOKEN; create_token=${GITLAB_CREATE_TOKEN:-desactive}
else
  oauth_secret=secret-oauth-dev; access_token=jeton-service-dev; create_token=jeton-creation-dev
fi
kubectl -n "$NS" create secret generic myskills-hub --from-literal=HUB_SECRET="$hub_secret" \
  --from-literal=HUB_GITLAB_SECRET="$oauth_secret" --from-literal=GITLAB_ACCESS_TOKEN="$access_token" \
  --from-literal=GITLAB_CREATE_TOKEN="$create_token" --dry-run=client -o yaml | kubectl apply -f - > /dev/null
session_cles=(--from-literal=LITELLM_API_KEY=cle-simulee)
[ -z "${FOUNDRY_RESOURCE:-}" ] || session_cles+=(--from-literal=ANTHROPIC_FOUNDRY_API_KEY="$ANTHROPIC_FOUNDRY_API_KEY")
kubectl -n "$NS" create secret generic myskills-session "${session_cles[@]}" \
  --dry-run=client -o yaml | kubectl apply -f - > /dev/null

echo "3/4 GitLab et LLM simulés"
kubectl -n "$NS" apply -f "$HERE/simules.yaml"
kubectl -n "$NS" delete deploy/simules svc/simules pvc/simules-depots --ignore-not-found > /dev/null   # ancienne forme (un seul pod)
kubectl -n "$NS" rollout restart deploy/gitlab-simule deploy/llm-simule > /dev/null   # images :dev reconstruites
kubectl -n "$NS" rollout status deploy/gitlab-simule --timeout=300s
kubectl -n "$NS" rollout status deploy/llm-simule --timeout=120s

echo "4/4 hub (chart)"
helm upgrade --install "$RELEASE" "$ROOT/deploy/remote-mission/chart" -n "$NS" -f "$HERE/values.yaml" ${set_args[@]+"${set_args[@]}"}
kubectl -n "$NS" rollout restart deploy/"$RELEASE" > /dev/null
relier
