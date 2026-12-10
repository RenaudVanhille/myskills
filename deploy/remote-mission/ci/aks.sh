#!/bin/sh
# Arrête ou démarre le cluster AKS des missions (infra/aks), pour ne payer le calcul qu'aux heures d'usage. Lancé par
# les pipelines planifiés de .gitlab-ci.yml (jobs aks:arreter et aks:demarrer) depuis la racine du dépôt :
#
#   AZURE_TENANT_ID=... AZURE_CLIENT_ID=... AZURE_SUBSCRIPTION_ID=... AZURE_ID_TOKEN=<id_token GitLab> \
#     AKS_RESOURCE_GROUP=rg-missions AKS_NAME=myskills-aks sh deploy/remote-mission/ci/aks.sh stop|start|status
#
# Aucun secret Azure : l'id_token GitLab (federated token) est échangé contre un jeton ARM par l'identité fédérée de la
# CI, puis l'API d'Azure est appelée directement (curl, jq), sans Azure CLI. Shell POSIX. Code 0 : cluster dans l'état
# demandé (déjà ou après l'opération) ; 1 : erreur.
set -eu
ACTION=${1:-}
case "$ACTION" in stop|start|status) ;; *) echo "usage : aks.sh stop|start|status" >&2; exit 1 ;; esac
for v in AZURE_TENANT_ID AZURE_CLIENT_ID AZURE_SUBSCRIPTION_ID AZURE_ID_TOKEN AKS_RESOURCE_GROUP AKS_NAME; do
  [ -n "$(eval echo "\${$v:-}")" ] || { echo "variable $v manquante" >&2; exit 1; }
done
LOGIN=${AZURE_LOGIN_URL:-https://login.microsoftonline.com}
ARM=${AZURE_ARM_URL:-https://management.azure.com}
API=2024-09-01
ATTENTE=${AKS_ATTENTE:-1200}   # secondes au plus pour l'opération
PAS=${AKS_PAS:-20}

jeton=$(curl -sS --fail-with-body -X POST "$LOGIN/$AZURE_TENANT_ID/oauth2/v2.0/token" \
  --data-urlencode "client_id=$AZURE_CLIENT_ID" \
  --data-urlencode "scope=$ARM/.default" \
  --data-urlencode "grant_type=client_credentials" \
  --data-urlencode "client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
  --data-urlencode "client_assertion=$AZURE_ID_TOKEN" | jq -r '.access_token // empty') || true
[ -n "$jeton" ] || { echo "échange du federated token refusé par Entra ID (identifiant fédéré du projet et de la branche ?)" >&2; exit 1; }
CLUSTER="$ARM/subscriptions/$AZURE_SUBSCRIPTION_ID/resourceGroups/$AKS_RESOURCE_GROUP/providers/Microsoft.ContainerService/managedClusters/$AKS_NAME"

etat() {
  curl -sS --fail-with-body -H "Authorization: Bearer $jeton" "$CLUSTER?api-version=$API" \
    | jq -r '"\(.properties.powerState.code // "?") \(.properties.provisioningState // "?")"'
}

courant=$(etat) || { echo "cluster $AKS_NAME illisible (groupe $AKS_RESOURCE_GROUP, droits de l'identité ?)" >&2; exit 1; }
echo "cluster $AKS_NAME : $courant"
voulu=Running; [ "$ACTION" = stop ] && voulu=Stopped
[ "$ACTION" = status ] && exit 0
case "$courant" in "$voulu Succeeded") echo "déjà dans l'état $voulu"; exit 0 ;; esac

curl -sS --fail-with-body -X POST -H "Authorization: Bearer $jeton" -H "Content-Length: 0" \
  "$CLUSTER/$ACTION?api-version=$API" > /dev/null || { echo "$ACTION refusé par Azure" >&2; exit 1; }
debut=$(date +%s)
while :; do
  sleep "$PAS"
  courant=$(etat) || courant="? ?"
  echo "$(( $(date +%s) - debut )) s : $courant"
  case "$courant" in
    "$voulu Succeeded") echo "ok : cluster $AKS_NAME $voulu"; exit 0 ;;
    *Failed*) echo "ÉCHEC : $courant" >&2; exit 1 ;;
  esac
  [ $(( $(date +%s) - debut )) -lt "$ATTENTE" ] || { echo "ÉCHEC : toujours « $courant » après $ATTENTE s" >&2; exit 1; }
done
