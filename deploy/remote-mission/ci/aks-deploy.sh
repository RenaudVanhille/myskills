#!/bin/sh
# Déploie le chart des missions sur le cluster AKS privé par l'API d'Azure (runCommand, ce que fait
# az aks command invoke), sans agent GitLab ni accès réseau à l'API du cluster. Lancé par .gitlab-ci.yml (job
# kubernetes:deploy, cible azure) depuis la racine du dépôt :
#
#   AZURE_TENANT_ID=... AZURE_CLIENT_ID=... AZURE_SUBSCRIPTION_ID=... AZURE_ID_TOKEN=<id_token GitLab> \
#   AZURE_ID_TOKEN_AKS=<second id_token GitLab> AKS_RESOURCE_GROUP=rg-missions AKS_NAME=myskills-aks \
#   HELM_VALUES=mes-valeurs.yaml REGISTRY_IMAGE=registre.azurecr.io/myskills IMAGE_TAG=main \
#   DIGEST_HUB=sha256:... DIGEST_SESSION=sha256:... [DIGEST_SESSION_BMAD=sha256:...] sh deploy/remote-mission/ci/aks-deploy.sh
#
# Deux id_token GitLab (federated token), chacun échangé une fois par l'identité fédérée de la CI : un jeton ARM
# (appel de runCommand) et un jeton du cluster (Entra ID, application serveur AKS), avec lequel la commande s'exécute
# dans le cluster. L'identité n'a besoin que de « Azure Kubernetes Service RBAC Cluster Admin » limité au namespace (README).
# Le chart du dépôt et HELM_VALUES (sans secret) partent en pièce jointe ; images par empreinte. Les secrets ne
# passent jamais ici : le hub les tire du Key Vault (secretsStore du chart). Shell POSIX (curl, jq, zip). Code 0 : déployé ; 1 : erreur.
set -eu
for v in AZURE_TENANT_ID AZURE_CLIENT_ID AZURE_SUBSCRIPTION_ID AZURE_ID_TOKEN AZURE_ID_TOKEN_AKS AKS_RESOURCE_GROUP \
         AKS_NAME HELM_VALUES REGISTRY_IMAGE IMAGE_TAG DIGEST_HUB DIGEST_SESSION; do
  [ -n "$(eval echo "\${$v:-}")" ] || { echo "variable $v manquante" >&2; exit 1; }
done
[ -f "$HELM_VALUES" ] || { echo "HELM_VALUES : fichier introuvable" >&2; exit 1; }
LOGIN=${AZURE_LOGIN_URL:-https://login.microsoftonline.com}
ARM=${AZURE_ARM_URL:-https://management.azure.com}
AKS_SERVEUR=6dae42f8-4368-4678-94ff-3960e28e3630   # application serveur Entra ID d'AKS (identique pour tous les clusters)
API=2024-09-01
NS=${KUBE_NAMESPACE:-myskills}
ATTENTE=${AKS_ATTENTE:-1800}   # secondes au plus pour la commande (helm --wait compris)
PAS=${AKS_PAS:-15}
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -r "$TMP"' EXIT

jeton() {  # id_token portée -> jeton Entra ID
  curl -sS --fail-with-body -X POST "$LOGIN/$AZURE_TENANT_ID/oauth2/v2.0/token" \
    --data-urlencode "client_id=$AZURE_CLIENT_ID" --data-urlencode "scope=$2" \
    --data-urlencode "grant_type=client_credentials" \
    --data-urlencode "client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    --data-urlencode "client_assertion=$1" | jq -r '.access_token // empty'
}
arm=$(jeton "$AZURE_ID_TOKEN" "$ARM/.default") || true
cluster_jeton=$(jeton "$AZURE_ID_TOKEN_AKS" "$AKS_SERVEUR/.default") || true
[ -n "$arm" ] && [ -n "$cluster_jeton" ] || {
  echo "échange du federated token refusé par Entra ID (identifiant fédéré du projet et de la branche ?)" >&2; exit 1; }
CLUSTER="$ARM/subscriptions/$AZURE_SUBSCRIPTION_ID/resourceGroups/$AKS_RESOURCE_GROUP/providers/Microsoft.ContainerService/managedClusters/$AKS_NAME"

# Pièce jointe : le chart du dépôt et les valeurs, rien d'autre.
mkdir "$TMP/ctx"
cp -R "$ROOT/deploy/remote-mission/chart" "$TMP/ctx/chart"
cp "$HELM_VALUES" "$TMP/ctx/valeurs.yaml"
(cd "$TMP/ctx" && zip -qr "$TMP/ctx.zip" .)

images="--set-string image.repository=$REGISTRY_IMAGE/session --set-string image.tag=$IMAGE_TAG@$DIGEST_SESSION"
images="$images --set-string hubImage.repository=$REGISTRY_IMAGE/hub --set-string hubImage.tag=$IMAGE_TAG@$DIGEST_HUB"
[ -z "${DIGEST_SESSION_BMAD:-}" ] || images="$images --set-string layers.bmad.image=$REGISTRY_IMAGE/session-bmad:$IMAGE_TAG@$DIGEST_SESSION_BMAD"
for valeur in $REGISTRY_IMAGE $IMAGE_TAG $DIGEST_HUB $DIGEST_SESSION ${DIGEST_SESSION_BMAD:-}; do
  case "$valeur" in *[!A-Za-z0-9._:/@-]*) echo "valeur d'image refusée : « $valeur »" >&2; exit 1 ;; esac
done
# Secrets du namespace : tirés du coffre par le hub (secretsStore) ou créés à part ; helm --wait échoue sans eux.
commande="helm upgrade --install myskills chart -n $NS -f valeurs.yaml $images --wait --timeout 15m"
commande="$commande && kubectl -n $NS rollout status deploy/myskills --timeout=5m"

base64 < "$TMP/ctx.zip" | tr -d '\n' > "$TMP/ctx.b64"
jq -n --arg c "$commande" --arg t "$cluster_jeton" --rawfile z "$TMP/ctx.b64" '{command: $c, context: $z, clusterToken: $t}' > "$TMP/corps.json"

echo "runCommand sur $AKS_NAME : helm upgrade --install myskills (namespace $NS, images $REGISTRY_IMAGE/*:$IMAGE_TAG par empreinte)"
code=$(curl -sS -o "$TMP/reponse.json" -D "$TMP/entetes" -w '%{http_code}' -X POST -H "Authorization: Bearer $arm" \
  -H "Content-Type: application/json" --data-binary "@$TMP/corps.json" "$CLUSTER/runCommand?api-version=$API") || code=000
case "$code" in
  200) cp "$TMP/reponse.json" "$TMP/resultat.json" ;;
  202) suivi=$(tr -d '\r' < "$TMP/entetes" | sed -n 's/^[Ll]ocation: *//p' | head -n 1)
       [ -n "$suivi" ] || { echo "runCommand accepté sans adresse de suivi" >&2; exit 1; }
       debut=$(date +%s)
       while :; do
         sleep "$PAS"
         code=$(curl -sS -o "$TMP/resultat.json" -w '%{http_code}' -H "Authorization: Bearer $arm" "$suivi") || code=000
         [ "$code" = 200 ] && break
         [ "$code" = 202 ] || { echo "suivi de la commande : HTTP $code" >&2; cat "$TMP/resultat.json" >&2 2>/dev/null || true; exit 1; }
         [ $(( $(date +%s) - debut )) -lt "$ATTENTE" ] || { echo "ÉCHEC : commande toujours en cours après $ATTENTE s" >&2; exit 1; }
       done ;;
  *) echo "runCommand refusé par Azure (HTTP $code ; droits de l'identité sur le cluster ?)" >&2
     jq -r '.error.message // empty' "$TMP/reponse.json" >&2 2>/dev/null || true; exit 1 ;;
esac

jq -r '.properties.logs // empty' "$TMP/resultat.json"
etat=$(jq -r '.properties.provisioningState // "?"' "$TMP/resultat.json")
sortie=$(jq -r '.properties.exitCode // "?"' "$TMP/resultat.json")
[ "$etat" = Succeeded ] && [ "$sortie" = 0 ] || {
  echo "ÉCHEC : état $etat, code $sortie $(jq -r '.properties.reason // empty' "$TMP/resultat.json")" >&2; exit 1; }
echo "ok : chart déployé sur $AKS_NAME (namespace $NS)"
