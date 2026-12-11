#!/bin/sh
# Installe le socle du cluster AKS des missions : contrôleur d'Ingress Traefik sur l'adresse publique fixe du module
# (liste blanche hub_allowed_ips), cert-manager et son émetteur Let's Encrypt par DNS-01 sur la zone Azure DNS
# (workload identity, sans secret). Lancé par .gitlab-ci.yml (job aks:socle, par l'agent GitLab pour Kubernetes)
# depuis la racine du dépôt, avec les sorties d'OpenTofu en variables SOCLE_* (rapport dotenv d'azure:apply) :
#
#   SOCLE_RESOURCE_GROUP=rg-missions SOCLE_INGRESS_IP_NAME=myskills-entree SOCLE_ALLOWED_IPS=203.0.113.0/24 \
#   SOCLE_SUBSCRIPTION_ID=... SOCLE_DNS_ZONE=missions.exemple.fr SOCLE_DNS_ZONE_RG=rg-missions \
#   SOCLE_CERT_MANAGER_CLIENT_ID=... TRAEFIK_CHART_VERSION=... TRAEFIK_CHART_SHA256=... \
#   CERT_MANAGER_CHART_VERSION=... CERT_MANAGER_CHART_SHA256=... sh deploy/remote-mission/ci/socle.sh
#
# Chaque chart est vérifié contre une empreinte écrite dans le pipeline (pas contre un fichier servi avec lui), ses
# images sont épinglées par empreinte dans socle/*.yaml. ACME_EMAIL (facultatif) : contact Let's Encrypt ;
# ACME_SERVER : défaut production. Lançable aussi par az aks command invoke (wget ou curl). Shell POSIX ; code 0 : socle installé, 1 : erreur.
set -eu
for v in SOCLE_RESOURCE_GROUP SOCLE_INGRESS_IP_NAME SOCLE_SUBSCRIPTION_ID SOCLE_DNS_ZONE SOCLE_DNS_ZONE_RG \
         SOCLE_CERT_MANAGER_CLIENT_ID TRAEFIK_CHART_VERSION TRAEFIK_CHART_SHA256 CERT_MANAGER_CHART_VERSION \
         CERT_MANAGER_CHART_SHA256; do
  [ -n "$(eval echo "\${$v:-}")" ] || { echo "variable $v manquante" >&2; exit 1; }
done
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
SOCLE="$ROOT/deploy/remote-mission/socle"
ACME_SERVER=${ACME_SERVER:-https://acme-v02.api.letsencrypt.org/directory}
ISSUER=${ISSUER:-letsencrypt-azure-dns}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

reessaie() {  # commande... : relancée (3 essais) si l'accès au cluster par l'agent GitLab tombe (KAS instable)
  n=1
  while :; do
    sortie=$("$@" 2>&1) && { [ -z "$sortie" ] || printf '%s\n' "$sortie"; return 0; }
    code=$?
    printf '%s\n' "$sortie" >&2
    case "$sortie" in *"cluster unreachable"*|*"error on the server"*|*"connection reset"*|*"unexpected EOF"*|*"http2: "*) ;; *) return $code ;; esac
    [ "$n" -lt 3 ] || return $code
    n=$((n + 1)); echo "accès au cluster interrompu : essai $n sur 3 dans 15 s" >&2; sleep 15
  done
}

chart() {  # nom url empreinte -> chemin de l'archive vérifiée
  if command -v wget > /dev/null; then wget -q -O "$TMP/$1.tgz" "$2"; else curl -fsSL -o "$TMP/$1.tgz" "$2"; fi || { echo "chart $1 introuvable : $2" >&2; exit 1; }
  echo "$3  $TMP/$1.tgz" | sha256sum -c - > /dev/null || { echo "chart $1 : empreinte différente de celle du pipeline" >&2; exit 1; }
  echo "$TMP/$1.tgz"
}

# Plages de la liste blanche, au format JSON de loadBalancerSourceRanges (vide : tout Internet, comme le NSG).
plages=""
for p in $(echo "${SOCLE_ALLOWED_IPS:-}" | tr ',' ' '); do
  case "$p" in *[!0-9./]*|'') echo "SOCLE_ALLOWED_IPS : plage invalide « $p »" >&2; exit 1 ;; esac
  plages="$plages${plages:+,}\"$p\""
done

traefik=$(chart traefik "https://traefik.github.io/charts/traefik/traefik-$TRAEFIK_CHART_VERSION.tgz" "$TRAEFIK_CHART_SHA256")
set -- --set-string "service.annotations.service\.beta\.kubernetes\.io/azure-load-balancer-resource-group=$SOCLE_RESOURCE_GROUP" \
       --set-string "service.annotations.service\.beta\.kubernetes\.io/azure-pip-name=$SOCLE_INGRESS_IP_NAME"
[ -z "$plages" ] || set -- "$@" --set-json "service.spec.loadBalancerSourceRanges=[$plages]"
echo "Traefik $TRAEFIK_CHART_VERSION : adresse $SOCLE_INGRESS_IP_NAME, liste blanche [${plages:-tout Internet}]"
reessaie helm upgrade --install traefik "$traefik" -n traefik --create-namespace -f "$SOCLE/traefik.yaml" "$@" --wait --timeout 10m

manager=$(chart cert-manager "https://charts.jetstack.io/charts/cert-manager-$CERT_MANAGER_CHART_VERSION.tgz" "$CERT_MANAGER_CHART_SHA256")
echo "cert-manager $CERT_MANAGER_CHART_VERSION"
reessaie helm upgrade --install cert-manager "$manager" -n cert-manager --create-namespace -f "$SOCLE/cert-manager.yaml" \
  --wait --timeout 10m

contact=""; [ -z "${ACME_EMAIL:-}" ] || contact="    email: $ACME_EMAIL"
echo "Émetteur $ISSUER : DNS-01 sur $SOCLE_DNS_ZONE ($ACME_SERVER)"
cat > "$TMP/emetteur.yaml" <<EOF
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: $ISSUER
spec:
  acme:
    server: $ACME_SERVER
$contact
    privateKeySecretRef:
      name: $ISSUER-compte
    solvers:
      - dns01:
          azureDNS:
            environment: AzurePublicCloud
            subscriptionID: $SOCLE_SUBSCRIPTION_ID
            resourceGroupName: $SOCLE_DNS_ZONE_RG
            hostedZoneName: $SOCLE_DNS_ZONE
            managedIdentity:
              clientID: $SOCLE_CERT_MANAGER_CLIENT_ID
EOF
reessaie kubectl apply -f "$TMP/emetteur.yaml"
echo "ok : socle installé (Traefik, cert-manager, émetteur $ISSUER) ; certificats demandés par le chart (hub.ingress.clusterIssuer)"
