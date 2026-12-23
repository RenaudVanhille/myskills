#!/usr/bin/env bash
# Hub des missions sur un cluster local (Docker Desktop, kind, k3d, minikube), avec le vrai backend
# kubernetes : un pod et deux volumes par session, mise en veille, suppression. Depuis la racine du dépôt :
#
#   bash deploy/remote-mission/dev/k8s/demarrer.sh              # construit, charge, installe, relie
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --detail     # idem, journal complet de chaque construction
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --silencieux # idem, sans l'avancement des constructions
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --relier     # relie seulement (port-forward)
#   bash deploy/remote-mission/dev/k8s/demarrer.sh --supprimer
#
# Puis http://hub.localhost:8780. « Nouvelle mission » propose les deux méthodes, myskills et BMAD (image
# session-bmad, construite aussi). Prérequis : docker ou podman, kubectl, helm, et le contexte kubectl du cluster
# local sélectionné. Moteur : CONTAINER_ENGINE=docker|podman, sinon docker s'il est là (et n'est pas podman), podman sinon. .env à côté de ce script (copie de .env.example) : vrai GitLab, vrai LiteLLM ou Azure AI Foundry.
# Seuls les services qui n'y sont pas configurés sont simulés (GitLab simulé : comptes dev, alice, bob, lecteur) ;
# avec un vrai GitLab et un vrai fournisseur de modèles, rien de simulé n'est construit ni déployé.
set -euo pipefail
NS=${NS:-missions}
RELEASE=myskills
ROOT=$(cd "$(dirname "$0")/../../../.." && pwd)
HERE="$ROOT/deploy/remote-mission/dev/k8s"
DEBUT=$SECONDS

# Avancement des constructions : auto (vue en direct dans un terminal, sinon une ligne par étape), plain avec
# --detail (toute la sortie de chaque RUN), rien avec --silencieux. BUILD_PROGRESS=... l'emporte.
action=installer
progress=${BUILD_PROGRESS:-auto}
for arg in "$@"; do
  case "$arg" in
    --relier) action=relier ;;
    --supprimer) action=supprimer ;;
    --detail) progress=plain ;;
    --silencieux) progress=quiet ;;
    *) echo "option inconnue : $arg (--relier, --supprimer, --detail, --silencieux)" >&2; exit 1 ;;
  esac
done

duree() {  # secondes -> « 2 min 05 s »
  local s=$1
  if [ "$s" -ge 60 ]; then printf '%d min %02d s' $((s / 60)) $((s % 60)); else printf '%d s' "$s"; fi
}
etape_num=0
etape() {
  etape_num=$((etape_num + 1))
  printf '\n== %d/%d %s  (depuis le début : %s)\n' "$etape_num" "$ETAPES" "$1" "$(duree $((SECONDS - DEBUT)))"
}

relier() {
  echo "Hub : http://hub.localhost:8780 (Ctrl+C pour arrêter le relais)"
  echo "Pods : kubectl -n $NS get pods -w  (une session = un pod s-<id>, créé à l'ouverture)"
  kubectl -n "$NS" rollout status deploy/"$RELEASE" --timeout=180s
  exec kubectl -n "$NS" port-forward deploy/"$RELEASE" 8780:8780 8929:8929
}

case "$action" in
  relier) relier ;;
  supprimer)
    helm -n "$NS" uninstall "$RELEASE" || true
    kubectl delete namespace "$NS" --wait=false
    exit 0 ;;
esac

CONTEXT=$(kubectl config current-context)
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

# .env (facultatif, voir .env.example) : vrai GitLab, vrai LiteLLM ou Azure AI Foundry à la place des simulés.
# Lu sans être exécuté ; une variable déjà définie dans le shell l'emporte. Fins de ligne CRLF tolérées.
# ENV_FILE=chemin : un autre fichier que .env (plusieurs configurations sur un même poste).
ENV_FILE=${ENV_FILE:-$HERE/.env}
if [ -f "$ENV_FILE" ]; then
  echo "Configuration lue dans $ENV_FILE"
  while IFS= read -r ligne || [ -n "$ligne" ]; do
    ligne=${ligne%$'\r'}
    case "$ligne" in ''|'#'*) continue ;; esac
    cle=${ligne%%=*}; valeur=${ligne#*=}
    cle=${cle//[[:space:]]/}
    [[ "$cle" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo ".env : ligne ignorée (« $cle »)" >&2; continue; }
    case "$valeur" in \"*\") valeur=${valeur:1:${#valeur}-2} ;; \'*\') valeur=${valeur:1:${#valeur}-2} ;; esac
    [ -n "${!cle:-}" ] || export "$cle=$valeur"
  done < "$ENV_FILE"
fi

# Moteur de construction : docker, ou podman (Podman Desktop, podman-docker). Avec podman, les images sont nommées
# docker.io/myskills/... (nom que le kubelet cherche pour myskills/...) et passées au cluster par une archive.
moteur=${CONTAINER_ENGINE:-}
if [ -z "$moteur" ]; then
  if command -v docker > /dev/null 2>&1 && ! docker --version 2>/dev/null | grep -qi podman; then moteur=docker
  elif command -v podman > /dev/null 2>&1; then moteur=podman
  else echo "ni docker ni podman trouvé (CONTAINER_ENGINE=docker|podman)" >&2; exit 1; fi
fi
case "$moteur" in
  docker) ;;
  podman)
    case "$CONTEXT" in
      kind-*|k3d-*|minikube) ;;
      *) echo "podman : le cluster « $CONTEXT » lit les images du démon Docker ; avec podman, utiliser kind, k3d ou minikube" >&2; exit 1 ;;
    esac
    case "$CONTEXT" in kind-*) export KIND_EXPERIMENTAL_PROVIDER=${KIND_EXPERIMENTAL_PROVIDER:-podman} ;; esac ;;
  *) echo "CONTAINER_ENGINE : docker ou podman, pas « $moteur »" >&2; exit 1 ;;
esac

manque=()
requis() { local v; for v in "$@"; do [ -n "${!v:-}" ] || manque+=("$v ($1 renseigné)"); done; }
niveaux() {  # niveaux VARIABLE prefixe : trois noms simple,moyen,complexe -> valeurs du chart
  local m_simple m_moyen m_complexe
  IFS=, read -r m_simple m_moyen m_complexe <<< "${!1// /}"
  if [ -z "$m_complexe" ]; then manque+=("$1 (trois modèles : simple,moyen,complexe)"); return; fi
  set_args+=(--set-string "$2.simple=$m_simple" --set-string "$2.moyen=$m_moyen" --set-string "$2.complexe=$m_complexe")
}
set_args=()

# GitLab : réel si GITLAB_URL est renseigné, sinon simulé (pod gitlab-simule et relais dans le pod du hub).
gitlab_simule=1
if [ -n "${GITLAB_URL:-}" ]; then
  gitlab_simule=0
  requis GITLAB_URL GITLAB_OAUTH_ID HUB_GITLAB_SECRET GITLAB_ACCESS_TOKEN
  set_args+=(--set-string "gitlab.url=${GITLAB_URL%/}" --set-string "gitlab.oauthClientId=${GITLAB_OAUTH_ID:-}"
             --set "gitlab.creation.groups=null"        # pas les groupes du GitLab simulé
             --set "hub.extraContainers=null" --set "hub.hostAliases=null" --set "extraAllowedHosts=null")
fi
[ -z "${GITLAB_TOPIC:-}" ] || set_args+=(--set-string "gitlab.discovery.topic=$GITLAB_TOPIC")
[ -z "${GITLAB_GROUP:-}" ] || set_args+=(--set-string "gitlab.discovery.group=$GITLAB_GROUP")
if [ -n "${GITLAB_CREATION_GROUPS:-}" ]; then
  [ "$gitlab_simule" = 1 ] || requis GITLAB_CREATION_GROUPS GITLAB_CREATE_TOKEN
  set_args+=(--set "gitlab.creation.groups={${GITLAB_CREATION_GROUPS// /}}")
fi

# Modèles : vrai LiteLLM (LITELLM_BASE_URL) ou Azure AI Foundry (FOUNDRY_RESOURCE), sinon LLM simulé.
llm_simule=1
if [ -n "${LITELLM_BASE_URL:-}" ] && [ -n "${FOUNDRY_RESOURCE:-}" ]; then
  manque+=("LITELLM_BASE_URL ou FOUNDRY_RESOURCE, pas les deux")
elif [ -n "${LITELLM_BASE_URL:-}" ]; then
  llm_simule=0
  requis LITELLM_BASE_URL LITELLM_API_KEY
  set_args+=(--set-string llm.provider=litellm --set-string "litellm.url=${LITELLM_BASE_URL%/}")
  [ -z "${LITELLM_MODELS:-}" ] || niveaux LITELLM_MODELS litellm.models
  modeles="LiteLLM (${LITELLM_BASE_URL%/})"
elif [ -n "${FOUNDRY_RESOURCE:-}" ]; then
  llm_simule=0
  requis FOUNDRY_RESOURCE ANTHROPIC_FOUNDRY_API_KEY
  set_args+=(--set-string llm.provider=foundry --set-string "foundry.resource=$FOUNDRY_RESOURCE")
  [ -z "${FOUNDRY_MODELS:-}" ] || niveaux FOUNDRY_MODELS foundry.models
  modeles="Azure AI Foundry ($FOUNDRY_RESOURCE)"
fi
if [ ${#manque[@]} -gt 0 ]; then
  echo ".env incomplet, variables manquantes :" >&2
  printf -- '- %s\n' "${manque[@]}" >&2
  exit 1
fi

simules=()
[ "$gitlab_simule" = 0 ] || simules+=(gitlab-simule)
[ "$llm_simule" = 0 ] || { simules+=(llm-simule); modeles="simulé (llm-simule)"; }

# Images : nom, cible et Dockerfile. L'image des simulés seulement si un service reste simulé.
images=(
  "session|myskills/session:dev|$ROOT/deploy/remote-mission/Dockerfile|"
  "hub|myskills/hub:dev|$ROOT/deploy/remote-mission/Dockerfile.service|"
)
for manifeste in "$ROOT"/deploy/remote-mission/layers/*/layer.json; do  # une image par autre méthode (BMAD...)
  couche=$(basename "$(dirname "$manifeste")")
  [ "$couche" != myskills ] || continue
  images+=("session $couche|myskills/session-$couche:dev|$ROOT/deploy/remote-mission/Dockerfile|--target $couche")
  set_args+=(--set-string "layers.$couche.image=myskills/session-$couche:dev")
done
[ ${#simules[@]} -eq 0 ] || images+=("services simulés|myskills/dev-simules:dev|$HERE/Dockerfile|")

ETAPES=4; [ ${#simules[@]} -gt 0 ] || ETAPES=3
echo "Contexte kubectl : $CONTEXT, espace de noms : $NS, moteur : $moteur"
echo "GitLab  : ${GITLAB_URL:-simulé (gitlab.localhost:8929)}"
echo "Modèles : $modeles"
if [ ${#simules[@]} -gt 0 ]; then echo "Simulés : ${simules[*]}"; else echo "Simulés : aucun (rien de simulé construit ni déployé)"; fi
echo "Images  : ${#images[@]} à construire (avancement : $progress)"

etape "images (la première construction de l'image des sessions est longue)"
# podman build n'a pas --progress : sa sortie est toujours complète (auto et plain), -q pour --silencieux.
build_opts=(--progress="$progress"); [ "$moteur" = docker ] || build_opts=()
[ "$progress" != quiet ] || build_opts=(-q)
archives=$(mktemp -d)
trap 'rm -rf "$archives"' EXIT
recap=()
i=0
for entree in "${images[@]}"; do
  IFS='|' read -r libelle image fichier cible <<< "$entree"
  i=$((i + 1)); debut=$SECONDS
  echo "-- [$i/${#images[@]}] $libelle : $image"
  nom=$image; [ "$moteur" = docker ] || nom=docker.io/$image
  # shellcheck disable=SC2086  # $cible : « --target bmad » en deux mots, ou rien
  if ! "$moteur" build ${build_opts[@]+"${build_opts[@]}"} $cible -t "$nom" -f "$fichier" "$ROOT"; then
    echo "ÉCHEC de la construction de « $libelle » après $(duree $((SECONDS - debut)))." >&2
    echo "Relancer avec --detail pour la sortie complète de chaque étape du Dockerfile." >&2
    exit 1
  fi
  taille=$("$moteur" image inspect -f '{{.Size}}' "$nom" | awk '{printf "%.1f Go", $1 / 1e9}' | tr . ,)
  construit=$(duree $((SECONDS - debut)))
  debut=$SECONDS
  if [ "$moteur" = podman ]; then
    source="$archives/image.tar"; podman save -o "$source" "$nom"
  else
    source=$image
  fi
  case "$CONTEXT" in
    kind-*) if [ "$moteur" = podman ]; then kind load image-archive "$source" --name "${CONTEXT#kind-}"
            else kind load docker-image "$image" --name "${CONTEXT#kind-}"; fi ;;
    k3d-*) k3d image import "$source" -c "${CONTEXT#k3d-}" ;;
    minikube) minikube image load "$source" ;;
    *) ;;  # Docker Desktop, Rancher Desktop (moby), OrbStack : images du démon Docker visibles du cluster
  esac
  rm -f "$archives/image.tar"
  charge=""; [ $((SECONDS - debut)) -eq 0 ] || charge=", chargée en $(duree $((SECONDS - debut)))"
  echo "   ok : $taille, construite en $construit$charge"
  recap+=("$(printf '%-28s %8s  %s' "$image" "$taille" "$construit$charge")")
done
echo "Récapitulatif des images :"
printf '  %s\n' "${recap[@]}"

etape "espace de noms et secrets (HUB_SECRET généré une fois, le reste repris de .env à chaque lancement)"
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
hub_secret=$(kubectl -n "$NS" get secret myskills-hub -o jsonpath='{.data.HUB_SECRET}' 2> /dev/null | base64 --decode || true)
[ -n "$hub_secret" ] || hub_secret=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
if [ "$gitlab_simule" = 0 ]; then
  oauth_secret=$HUB_GITLAB_SECRET; access_token=$GITLAB_ACCESS_TOKEN; create_token=${GITLAB_CREATE_TOKEN:-desactive}
else
  oauth_secret=secret-oauth-dev; access_token=jeton-service-dev; create_token=jeton-creation-dev
fi
kubectl -n "$NS" create secret generic myskills-hub --from-literal=HUB_SECRET="$hub_secret" \
  --from-literal=HUB_GITLAB_SECRET="$oauth_secret" --from-literal=GITLAB_ACCESS_TOKEN="$access_token" \
  --from-literal=GITLAB_CREATE_TOKEN="$create_token" --dry-run=client -o yaml | kubectl apply -f - > /dev/null
session_cles=(--from-literal=LITELLM_API_KEY="${LITELLM_API_KEY:-cle-simulee}")
[ -z "${FOUNDRY_RESOURCE:-}" ] || session_cles=(--from-literal=ANTHROPIC_FOUNDRY_API_KEY="$ANTHROPIC_FOUNDRY_API_KEY")
kubectl -n "$NS" create secret generic myskills-session "${session_cles[@]}" \
  --dry-run=client -o yaml | kubectl apply -f - > /dev/null
echo "secrets myskills-hub et myskills-session à jour"

# Simulés : seuls ceux qui restent utiles sont appliqués (étiquette app), les autres retirés ; les dépôts du
# GitLab simulé (PVC gitlab-simule-depots) sont gardés pour un retour au simulé.
kubectl -n "$NS" delete deploy/simules svc/simules pvc/simules-depots --ignore-not-found > /dev/null   # ancienne forme (un seul pod)
for app in gitlab-simule llm-simule; do
  case " ${simules[*]-} " in *" $app "*) ;; *)
    if kubectl -n "$NS" get deploy/"$app" > /dev/null 2>&1; then
      kubectl -n "$NS" delete deploy/"$app" svc/"$app" --ignore-not-found > /dev/null
      echo "$app retiré (service réel configuré)"
    fi ;;
  esac
done
if [ ${#simules[@]} -gt 0 ]; then
  etape "services simulés : ${simules[*]}"
  for app in "${simules[@]}"; do
    debut=$SECONDS
    kubectl -n "$NS" apply -f "$HERE/simules.yaml" -l "app=$app"
    kubectl -n "$NS" rollout restart deploy/"$app" > /dev/null   # image :dev reconstruite
    kubectl -n "$NS" rollout status deploy/"$app" --timeout=300s
    echo "$app prêt en $(duree $((SECONDS - debut)))"
  done
fi

etape "hub (chart)"
helm upgrade --install "$RELEASE" "$ROOT/deploy/remote-mission/chart" -n "$NS" -f "$HERE/values.yaml" ${set_args[@]+"${set_args[@]}"}
kubectl -n "$NS" rollout restart deploy/"$RELEASE" > /dev/null
echo "Installé en $(duree $((SECONDS - DEBUT))) au total."
relier
