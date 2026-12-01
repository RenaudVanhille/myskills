#!/usr/bin/env bash
# Hub des missions sur un cluster local (Docker Desktop, kind, k3d, minikube), avec le vrai backend
# kubernetes : un pod et deux volumes par session, mise en veille, suppression. GitLab et LLM simulés.
# Depuis la racine du dépôt :
#
#   bash deploy/remote-mission/dev/k8s/demarrer.sh            # construit, charge, installe, relie
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --relier   # relie seulement (port-forward)
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --supprimer
#
# Puis http://hub.localhost:8780 (comptes dev, alice, bob, lecteur). Prérequis : docker, kubectl,
# helm, et le contexte kubectl du cluster local sélectionné.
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

echo "1/4 images (la première construction de l'image des sessions est longue)"
docker build -q -t myskills/session:dev -f "$ROOT/deploy/remote-mission/Dockerfile" "$ROOT"
docker build -q -t myskills/hub:dev -f "$ROOT/deploy/remote-mission/Dockerfile.service" "$ROOT"
docker build -q -t myskills/dev-simules:dev -f "$HERE/Dockerfile" "$ROOT"
for image in myskills/session:dev myskills/hub:dev myskills/dev-simules:dev; do
  case "$CONTEXT" in
    kind-*) kind load docker-image "$image" --name "${CONTEXT#kind-}" ;;
    k3d-*) k3d image import "$image" -c "${CONTEXT#k3d-}" ;;
    minikube) minikube image load "$image" ;;
    *) ;;  # Docker Desktop, Rancher Desktop (moby), OrbStack : images du démon Docker visibles du cluster
  esac
done

echo "2/4 espace de noms et secrets (générés une fois, gardés ensuite)"
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
if ! kubectl -n "$NS" get secret myskills-hub > /dev/null 2>&1; then
  kubectl -n "$NS" create secret generic myskills-hub \
    --from-literal=HUB_SECRET="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')" \
    --from-literal=HUB_GITLAB_SECRET=secret-oauth-dev \
    --from-literal=GITLAB_ACCESS_TOKEN=jeton-service-dev
fi
kubectl -n "$NS" patch secret myskills-hub --type merge \
  -p '{"stringData":{"GITLAB_CREATE_TOKEN":"jeton-creation-dev"}}' > /dev/null   # « Nouvelle mission »
kubectl -n "$NS" create secret generic myskills-session --from-literal=LITELLM_API_KEY=cle-simulee \
  --dry-run=client -o yaml | kubectl apply -f -

echo "3/4 GitLab et LLM simulés"
kubectl -n "$NS" apply -f "$HERE/simules.yaml"
kubectl -n "$NS" delete deploy/simules svc/simules pvc/simules-depots --ignore-not-found > /dev/null   # ancienne forme (un seul pod)
kubectl -n "$NS" rollout restart deploy/gitlab-simule deploy/llm-simule > /dev/null   # images :dev reconstruites
kubectl -n "$NS" rollout status deploy/gitlab-simule --timeout=300s
kubectl -n "$NS" rollout status deploy/llm-simule --timeout=120s

echo "4/4 hub (chart)"
helm upgrade --install "$RELEASE" "$ROOT/deploy/remote-mission/chart" -n "$NS" -f "$HERE/values.yaml"
kubectl -n "$NS" rollout restart deploy/"$RELEASE" > /dev/null
relier
