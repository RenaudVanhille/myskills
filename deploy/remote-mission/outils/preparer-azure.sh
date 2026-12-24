#!/usr/bin/env bash
# Partie manuelle du déploiement AKS des missions (cible azure de .gitlab-ci.yml), celle qu'OpenTofu et Helm ne
# portent pas : coffre et clé de l'état, identité fédérée de la CI et ses rôles, réglages et variables du projet
# GitLab, rôles posés à la main (assign_roles = false), socle et namespace du cluster, secrets du Key Vault, bilan
# (serveurs DNS à déclarer, adresses, valeurs de mes-valeurs.yaml). Chaque étape vérifie avant d'écrire : on peut la
# relancer sans risque. Aucun secret en argument de commande ni dans l'historique du shell.
#
#   bash preparer-azure.sh ETAPE... [--config FICHIER] [--simulation] [--remplacer-secrets] [--sans-socle]
#
# Étapes, dans l'ordre :
#   avant    = etat + gitlab        avant le premier azure:plan / azure:apply du pipeline
#   apres    = roles + cluster + secrets + gitlab + bilan     après azure:apply (relancer après chaque azure:apply
#              tant qu'une étape signale une ressource absente : avec assign_roles = false, le premier apply
#              s'arrête avant le cluster, faute des rôles posés ici)
#   etat     groupe, Key Vault et clé de chiffrement de l'état OpenTofu (state_key_vault_uri, state_key_name)
#   gitlab   chemin du pipeline, branche, étiquettes v* et environnement protégés, identifiant fédéré de ces étiquettes,
#            variables CI/CD, pipelines planifiés
#   roles    rôles de assign_roles = false, coffre des secrets, droits de la CI limités au namespace
#   cluster  socle (Traefik, cert-manager) et namespace, par az aks command invoke (cluster privé)
#   secrets  les 6 secrets du hub dans le Key Vault (2 tirés au hasard, 4 demandés sans écho)
#   bilan    enregistrements NS à créer chez le registraire, adresses, valeurs à reporter dans mes-valeurs.yaml
#
# --config : fichier JSON (preparer-azure.example.json), défaut preparer-azure.json du dossier courant ; chemins
# relatifs à ce fichier. tfvars est le TOFU_VARS du pipeline (même fichier), helm_values son HELM_VALUES.
# --simulation : lit Azure et GitLab mais n'écrit rien (commandes affichées). --remplacer-secrets : réécrit aussi
# les secrets déjà présents (rotation). --sans-socle : étape cluster sans réinstaller le socle.
# Prérequis : az (az login, compte administrateur), glab (glab auth login --hostname <gitlab>), jq, openssl.
# Code 0 : étapes faites ; 1 : erreur (message en français, rien d'écrit après l'erreur).
set -euo pipefail
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'   # Git Bash : chemins Azure (/subscriptions/...) intacts

ICI=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
RACINE=$(cd "$ICI/../../.." && pwd)
CONFIG=preparer-azure.json
SIMULATION=0
REMPLACER=0
SOCLE=1
ETAPES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --config) CONFIG=${2:?--config demande un fichier}; shift 2 ;;
    --simulation) SIMULATION=1; shift ;;
    --remplacer-secrets) REMPLACER=1; shift ;;
    --sans-socle) SOCLE=0; shift ;;
    -h|--help) sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    avant) ETAPES+=(etat gitlab); shift ;;
    apres) ETAPES+=(roles cluster secrets gitlab bilan); shift ;;
    etat|gitlab|roles|cluster|secrets|bilan) ETAPES+=("$1"); shift ;;
    *) echo "argument inconnu : $1 (étapes : avant, apres, etat, gitlab, roles, cluster, secrets, bilan)" >&2; exit 1 ;;
  esac
done
[ ${#ETAPES[@]} -gt 0 ] || { echo "aucune étape : bash $0 avant | apres | etat gitlab roles cluster secrets bilan" >&2; exit 1; }

erreur() { echo "ERREUR : $*" >&2; exit 1; }
info() { echo "== $*"; }
note() { echo "   $*"; }
for outil in az jq; do command -v "$outil" >/dev/null || erreur "$outil introuvable (az : https://aka.ms/azure-cli ; jq : winget install jqlang.jq ou apt install jq)"; done
[ -f "$CONFIG" ] || erreur "configuration $CONFIG absente : copier $ICI/preparer-azure.example.json et la remplir"
DOSSIER=$(cd "$(dirname "$CONFIG")" && pwd)
conf() { jq -r "$1 // empty" "$CONFIG"; }
chemin() { case "$1" in /*|?:*) echo "$1" ;; *) echo "$DOSSIER/$1" ;; esac; }
TFVARS=$(chemin "$(conf .tfvars)")
HELM=$(chemin "$(conf .helm_values)")
[ -f "$TFVARS" ] || erreur "tfvars $TFVARS absent (même fichier que la variable TOFU_VARS)"
tf() { jq -r "$1 // empty" "$TFVARS"; }

SUB=$(conf .subscription_id); NS=$(conf '.namespace'); NS=${NS:-myskills}
ETAT_RG=$(conf .state.resource_group); ETAT_LOC=$(conf .state.location)
CI_RG=$(conf .ci_identity.resource_group); CI_NOM=$(conf .ci_identity.name); CI_CLIENT=$(conf .ci_identity.client_id)
GL_HOTE=$(conf .gitlab.host); GL_PROJET=$(conf .gitlab.project); GL_BRANCHE=$(conf .gitlab.branch); GL_BRANCHE=${GL_BRANCHE:-main}
GL_ENV=$(conf .gitlab.environment); GL_ENV=${GL_ENV:-missions-azure}
ACME=$(conf .acme_email)
RG=$(tf .resource_group_name); LOC=$(tf .location); PREFIX=$(tf .prefix); PREFIX=${PREFIX:-missions}
ZONE=$(tf .dns_zone_name); ZONE_RG=$(tf .existing_dns_zone_resource_group); ZONE_RG=${ZONE_RG:-$RG}
ACR=$(tf .existing_registry.name); ACR_RG=$(tf .existing_registry.resource_group_name)
COFFRE_URI=$(tf .state_key_vault_uri); CLE=$(tf .state_key_name)
COFFRE=${COFFRE_URI#https://}; COFFRE=${COFFRE%%.*}
ROLES_CI=$(jq -r 'if .assign_roles == false then "non" else "oui" end' "$TFVARS")
CLUSTER="$PREFIX-aks"
manque=()
for v in SUB ETAT_RG ETAT_LOC GL_HOTE GL_PROJET RG LOC ZONE ACR ACR_RG COFFRE CLE; do
  [ -n "${!v}" ] || manque+=("$v")
done
[ -n "$CI_CLIENT" ] || { [ -n "$CI_RG" ] || manque+=(CI_RG); [ -n "$CI_NOM" ] || manque+=(CI_NOM); }
[ ${#manque[@]} -eq 0 ] || erreur "valeurs absentes de la configuration ou du tfvars : ${manque[*]}"
if grep -q 'A-FOURNIR' "$TFVARS"; then erreur "$TFVARS contient encore des A-FOURNIR"; fi
if grep -q 'A-FOURNIR' "$CONFIG"; then erreur "$CONFIG contient encore des A-FOURNIR"; fi
ADMINS=()
while IFS= read -r a; do [ -z "$a" ] || ADMINS+=("$a"); done < <(jq -r '.cluster_admin_object_ids[]?' "$TFVARS" | tr -d '\r')

# -- accès à Azure ------------------------------------------------------------------------------------------------
lire() { az "$@" 2>/dev/null | tr -d '\r' || true; }   # lecture : vide si absent ; tsv sans retour chariot (Windows)
ecrire() {  # écriture : affichée, jouée sauf en simulation
  echo "   + az $*"
  [ "$SIMULATION" = 1 ] || az "$@" -o none
}
role() {  # objet type rôle portée : attribué s'il ne l'est pas déjà (type vide : laissé à az, utilisateur ou groupe)
  local objet=$1 type=$2 nom=$3 portee=$4
  [ -n "$objet" ] && [ -n "$portee" ] || { note "rôle « $nom » non attribué : identité ou ressource absente (relancer après azure:apply)"; return 0; }
  if [ -n "$(lire role assignment list --assignee "$objet" --role "$nom" --scope "$portee" --query '[0].id' -o tsv)" ]; then
    note "rôle « $nom » déjà attribué ($objet)"
  elif [ -n "$type" ]; then
    ecrire role assignment create --assignee-object-id "$objet" --assignee-principal-type "$type" --role "$nom" --scope "$portee"
  else
    ecrire role assignment create --assignee "$objet" --role "$nom" --scope "$portee"
  fi
}
principal() { lire identity show -g "$RG" -n "$1" --query principalId -o tsv; }
ci_principal() {  # identité de la CI : celle du module (ci_identity.name) ou une existante (ci_identity.client_id)
  if [ -n "$CI_CLIENT" ]; then lire ad sp show --id "$CI_CLIENT" --query id -o tsv
  else lire identity show -g "$CI_RG" -n "$CI_NOM" --query principalId -o tsv; fi
}
ci_client() { if [ -n "$CI_CLIENT" ]; then echo "$CI_CLIENT"; else lire identity show -g "$CI_RG" -n "$CI_NOM" --query clientId -o tsv; fi; }
commande() {  # commande dans le cluster privé (API d'Azure) ; sortie de la commande, code 1 si elle échoue
  local sortie code
  sortie=$(az aks command invoke -g "$RG" -n "$CLUSTER" "$@" -o json | tr -d '\r') || return 1
  printf '%s\n' "$(jq -r '.logs // ""' <<<"$sortie")"
  code=$(jq -r '.exitCode // 1' <<<"$sortie")
  [ "$code" = 0 ]
}
cluster_existe() { [ -n "$(lire aks show -g "$RG" -n "$CLUSTER" --query id -o tsv)" ]; }
coffre_secrets() {
  local nom; nom=$(tf .secrets_key_vault_name)
  [ -n "$nom" ] || nom=$(lire keyvault list -g "$RG" --query "[?starts_with(name,'${PREFIX:0:13}-sec-')].name" -o tsv | head -1)
  echo "$nom"
}

az account show >/dev/null 2>&1 || erreur "az non connecté : az login"
lire account set -s "$SUB" >/dev/null
[ "$(lire account show --query id -o tsv)" = "$SUB" ] || erreur "abonnement $SUB inaccessible avec ce compte"
TENANT=$(lire account show --query tenantId -o tsv)
[ "$SIMULATION" = 0 ] || info "simulation : aucune écriture"

ci_contributor() {  # principal de la CI -> portée de son Contributor : le groupe des missions, l'abonnement tant
  local ci=$1 portee large   # que le module n'a pas créé le groupe
  portee=$(lire group show -n "$RG" --query id -o tsv)
  if [ -z "$portee" ]; then
    portee="/subscriptions/$SUB"
    note "groupe $RG absent : Contributor sur l'abonnement jusqu'au premier azure:apply (« apres » le restreint au groupe)" >&2
  else
    large=$(lire role assignment list --assignee "$ci" --role Contributor --scope "/subscriptions/$SUB" --query '[0].id' -o tsv)
    [ -z "$large" ] || note "à retirer une fois le rôle sur le groupe en place : Contributor de la CI sur l'abonnement (az role assignment delete --ids $large)" >&2
  fi
  role "$ci" ServicePrincipal Contributor "$portee" >&2
  echo "$portee"
}

# -- étapes ---------------------------------------------------------------------------------------------------------
etape_etat() {
  info "État OpenTofu : coffre $COFFRE, clé $CLE ; identité de la CI ${CI_CLIENT:-$CI_NOM}"
  [ -n "$(lire group show -n "$ETAT_RG" --query id -o tsv)" ] || ecrire group create -n "$ETAT_RG" -l "$ETAT_LOC"
  if [ -z "$(lire keyvault show -n "$COFFRE" --query id -o tsv)" ]; then
    ecrire keyvault create -n "$COFFRE" -g "$ETAT_RG" -l "$ETAT_LOC" --enable-rbac-authorization true \
      --enable-purge-protection true --retention-days 90
  fi
  local coffre_id moi
  coffre_id=$(lire keyvault show -n "$COFFRE" --query id -o tsv)
  if [ -z "$(lire keyvault key show --vault-name "$COFFRE" -n "$CLE" --query key.kid -o tsv)" ]; then
    moi=$(lire ad signed-in-user show --query id -o tsv)
    role "$moi" User "Key Vault Crypto Officer" "$coffre_id"   # pour créer la clé
    local n=1   # le rôle tout juste attribué met quelques minutes à valoir
    until ecrire keyvault key create --vault-name "$COFFRE" -n "$CLE" --kty RSA --size 4096 --ops encrypt decrypt wrapKey unwrapKey; do
      [ "$n" -lt 6 ] || erreur "clé $CLE non créée : relancer l'étape etat dans quelques minutes"
      n=$((n + 1)); note "rôle pas encore effectif : essai $n sur 6 dans 30 s"; sleep 30
    done
  fi
  local sujet="project_path:$GL_PROJET:ref_type:branch:ref:$GL_BRANCHE"
  if [ -n "$CI_CLIENT" ]; then
    note "identité existante $CI_CLIENT : son identifiant fédéré (sujet $sujet) se règle là où elle est gérée"
  else
    [ -n "$(lire group show -n "$CI_RG" --query id -o tsv)" ] || ecrire group create -n "$CI_RG" -l "$ETAT_LOC"
    [ -n "$(lire identity show -g "$CI_RG" -n "$CI_NOM" --query id -o tsv)" ] || ecrire identity create -g "$CI_RG" -n "$CI_NOM" -l "$ETAT_LOC"
    if [ "$(lire identity federated-credential show -g "$CI_RG" --identity-name "$CI_NOM" -n gitlab --query subject -o tsv)" != "$sujet" ]; then
      ecrire identity federated-credential create -g "$CI_RG" --identity-name "$CI_NOM" -n gitlab \
        --issuer "https://$GL_HOTE" --audiences api://AzureADTokenExchange --subject "$sujet"
    fi
  fi
  local ci acr_id portee
  ci=$(ci_principal)
  acr_id=$(lire acr show -n "$ACR" -g "$ACR_RG" --query id -o tsv)
  [ -n "$acr_id" ] || erreur "ACR $ACR introuvable dans $ACR_RG (existing_registry du tfvars)"
  role "$ci" ServicePrincipal "Key Vault Crypto User" "${coffre_id:+$coffre_id/keys/$CLE}"
  role "$ci" ServicePrincipal AcrPush "$acr_id"
  portee=$(ci_contributor "$ci")
  if [ "$ROLES_CI" = oui ]; then
    note "assign_roles n'est pas false : la CI reçoit aussi le droit d'attribuer des rôles (groupe et ACR)"
    role "$ci" ServicePrincipal "Role Based Access Control Administrator" "$portee"
    role "$ci" ServicePrincipal "Role Based Access Control Administrator" "$acr_id"
  fi
}

federe_etiquettes() {  # identifiant du projet GitLab : l'identité de la CI accepte les étiquettes v*, qui seules déploient
  local expression identite url
  expression="claims['sub'] matches 'project_path:$GL_PROJET:ref_type:tag:ref:v*' and claims['project_id'] eq '$1'"
  if [ -n "$CI_CLIENT" ]; then
    note "identité existante $CI_CLIENT : lui ajouter l'identifiant fédéré flexible des étiquettes (docs/missions-a-distance/exploitation/ci-gitlab.md) : $expression"
    return 0
  fi
  identite=$(lire identity show -g "$CI_RG" -n "$CI_NOM" --query id -o tsv)
  [ -n "$identite" ] || { note "identifiant fédéré des étiquettes non créé : identité $CI_NOM absente (étape etat)"; return 0; }
  # Sujet à joker : identifiant fédéré « flexible », que seule l'API ARM sait écrire (pas az identity).
  url="https://management.azure.com$identite/federatedIdentityCredentials/gitlab-etiquettes?api-version=2025-01-31-preview"
  if [ "$(lire rest --method get --url "$url" --query properties.claimsMatchingExpression.value -o tsv)" = "$expression" ]; then
    note "identifiant fédéré des étiquettes v* déjà présent"
  else
    ecrire rest --method put --url "$url" --body "$(jq -nc --arg i "https://$GL_HOTE" --arg e "$expression" \
      '{properties: {issuer: $i, audiences: ["api://AzureADTokenExchange"], claimsMatchingExpression: {value: $e, languageVersion: 1}}}')"
  fi
}

gl() {  # méthode chemin [fichier JSON du corps] : appel de l'API GitLab par glab
  local args=(api --hostname "$GL_HOTE" -X "$1" "$2")
  [ -z "${3:-}" ] || args+=(-H "Content-Type: application/json" --input "$3")
  glab "${args[@]}"
}
gl_ecrire() {
  echo "   + glab api -X $1 $2${3:+ ($(jq -c 'if has("value") and (.value|length) > 60 then .value = "(\(.value|length) caractères)" else . end' "$3"))}"
  [ "$SIMULATION" = 1 ] || gl "$@" >/dev/null
}
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
corps() { jq -n "$@" > "$TMP/corps.json"; echo "$TMP/corps.json"; }
variable() {  # clé valeur [file] : variable CI/CD protégée, portée * ; une variable existante garde ses options
  local cle=$1 valeur=$2 type=${3:-env_var} p
  p="projects/$PROJET_URL/variables"
  if gl GET "$p/$cle?filter%5Benvironment_scope%5D=%2A" >/dev/null 2>&1; then
    gl_ecrire PUT "$p/$cle?filter%5Benvironment_scope%5D=%2A" "$(corps --arg v "$valeur" --arg t "$type" '{value: $v, variable_type: $t}')"
  else
    gl_ecrire POST "$p" "$(corps --arg k "$cle" --arg v "$valeur" --arg t "$type" \
      '{key: $k, value: $v, variable_type: $t, protected: true, masked: false, environment_scope: "*"}')"
  fi
}
planifie() {  # description cron action
  local id
  id=$(gl GET "projects/$PROJET_URL/pipeline_schedules?per_page=100" | jq -r --arg d "$1" '[.[] | select(.description == $d)][0].id // empty')
  if [ -n "$id" ]; then note "pipeline planifié « $1 » déjà présent"; return 0; fi
  gl_ecrire POST "projects/$PROJET_URL/pipeline_schedules" "$(corps --arg d "$1" --arg r "$GL_BRANCHE" --arg c "$2" \
    --arg z "$(conf .gitlab.schedules.timezone)" '{description: $d, ref: $r, cron: $c, cron_timezone: ($z | if . == "" then "Europe/Paris" else . end), active: true}')"
  [ "$SIMULATION" = 1 ] && return 0
  id=$(gl GET "projects/$PROJET_URL/pipeline_schedules?per_page=100" | jq -r --arg d "$1" '[.[] | select(.description == $d)][0].id')
  gl_ecrire POST "projects/$PROJET_URL/pipeline_schedules/$id/variables" "$(corps --arg a "$3" '{key: "AKS_ACTION", value: $a}')"
}
etape_gitlab() {
  info "Projet GitLab $GL_PROJET ($GL_HOTE)"
  command -v glab >/dev/null || erreur "glab introuvable : https://gitlab.com/gitlab-org/cli (puis glab auth login --hostname $GL_HOTE)"
  PROJET_URL=$(jq -rn --arg p "$GL_PROJET" '$p | @uri')
  gl GET "projects/$PROJET_URL" > "$TMP/projet.json" 2>/dev/null || erreur "projet $GL_PROJET inaccessible : glab auth login --hostname $GL_HOTE"
  local chemin_ci=deploy/remote-mission/.gitlab-ci.yml
  [ "$(jq -r '.ci_config_path // ""' "$TMP/projet.json")" = "$chemin_ci" ] ||
    gl_ecrire PUT "projects/$PROJET_URL" "$(corps --arg c "$chemin_ci" '{ci_config_path: $c}')"
  if gl GET "projects/$PROJET_URL/protected_branches/$GL_BRANCHE" >/dev/null 2>&1; then
    note "branche $GL_BRANCHE déjà protégée"
  else
    gl_ecrire POST "projects/$PROJET_URL/protected_branches" "$(corps --arg b "$GL_BRANCHE" '{name: $b, push_access_level: 40, merge_access_level: 40}')"
  fi
  # Avant l'identifiant fédéré : sans protection, tout développeur pourrait créer une étiquette v* et obtenir l'identité.
  if gl GET "projects/$PROJET_URL/protected_tags/v%2A" >/dev/null 2>&1; then
    note "étiquettes v* déjà protégées"
  else
    gl_ecrire POST "projects/$PROJET_URL/protected_tags" "$(corps '{name: "v*", create_access_level: 40}')"
  fi
  federe_etiquettes "$(jq -r .id "$TMP/projet.json")"
  if [ -z "$(gl GET "projects/$PROJET_URL/environments?name=$GL_ENV" | jq -r '.[0].id // empty')" ]; then
    gl_ecrire POST "projects/$PROJET_URL/environments" "$(corps --arg e "$GL_ENV" '{name: $e}')"
  fi
  if gl GET "projects/$PROJET_URL/protected_environments/$GL_ENV" >/dev/null 2>&1; then
    note "environnement $GL_ENV déjà protégé"
  else
    gl_ecrire POST "projects/$PROJET_URL/protected_environments" "$(corps --arg e "$GL_ENV" '{name: $e, deploy_access_levels: [{access_level: 40}]}')"
  fi
  local client_id
  client_id=$(ci_client)
  [ -n "$client_id" ] || [ "$SIMULATION" = 1 ] || erreur "identité de la CI absente : lancer l'étape etat"
  variable DEPLOY_TARGET azure
  variable AZURE_CLIENT_ID "${client_id:-a-creer-par-l-etape-etat}"
  variable AZURE_TENANT_ID "$TENANT"
  variable AZURE_SUBSCRIPTION_ID "$SUB"
  variable AZURE_ACR "$ACR"
  variable AKS_RESOURCE_GROUP "$RG"
  variable AKS_NAME "$CLUSTER"
  variable TOFU_VARS "$(cat "$TFVARS")" file
  if [ ! -f "$HELM" ]; then
    note "helm_values $HELM absent : HELM_VALUES non envoyée"
  elif grep -q 'A-FOURNIR' "$HELM"; then
    note "HELM_VALUES non envoyée : $HELM contient encore des A-FOURNIR (valeurs données par l'étape bilan)"
  else
    variable HELM_VALUES "$(cat "$HELM")" file
  fi
  local arret demarrage
  arret=$(conf .gitlab.schedules.stop); demarrage=$(conf .gitlab.schedules.start)
  [ -z "$arret" ] || planifie "Arrêt du cluster des missions" "$arret" stop
  [ -z "$demarrage" ] || planifie "Démarrage du cluster des missions" "$demarrage" start
}

etape_roles() {
  info "Rôles (assign_roles = false : posés ici, la CI n'attribue aucun rôle)"
  local rg_id; rg_id=$(lire group show -n "$RG" --query id -o tsv)
  [ -n "$rg_id" ] || erreur "groupe $RG absent : lancer azure:plan puis azure:apply dans GitLab"
  local coffre coffre_id
  coffre=$(coffre_secrets); coffre_id=${coffre:+$(lire keyvault show -n "$coffre" --query id -o tsv)}
  if [ "$ROLES_CI" = non ]; then
    role "$(principal "$PREFIX-aks")" ServicePrincipal "Network Contributor" "$rg_id"
    role "$(principal "$PREFIX-aks")" ServicePrincipal "Managed Identity Operator" "$(lire identity show -g "$RG" -n "$PREFIX-noeuds" --query id -o tsv)"
    role "$(principal "$PREFIX-noeuds")" ServicePrincipal AcrPull "$(lire acr show -n "$ACR" -g "$ACR_RG" --query id -o tsv)"
    role "$(principal "$PREFIX-cert-manager")" ServicePrincipal "DNS Zone Contributor" "$(lire network dns zone show -g "$ZONE_RG" -n "$ZONE" --query id -o tsv)"
    role "$(principal "$PREFIX-secrets")" ServicePrincipal "Key Vault Secrets User" "$coffre_id"
    local a
    for a in "${ADMINS[@]}"; do
      role "$a" "" "Azure Kubernetes Service RBAC Cluster Admin" "$rg_id"
      role "$a" "" "Key Vault Secrets Officer" "$coffre_id"
    done
  else
    note "assign_roles n'est pas false : rôles des identités du module posés par OpenTofu"
  fi
  local ci cluster_id
  ci=$(ci_principal)
  [ -n "$ci" ] || erreur "identité de la CI absente : lancer l'étape etat"
  ci_contributor "$ci" >/dev/null
  cluster_id=$(lire aks show -g "$RG" -n "$CLUSTER" --query id -o tsv)
  # RBAC Admin ne peut pas écrire le ResourceQuota du chart : Cluster Admin, limité au namespace
  role "$ci" ServicePrincipal "Azure Kubernetes Service RBAC Cluster Admin" "${cluster_id:+$cluster_id/namespaces/$NS}"
}

pipeline_var() { sed -n "s/^  $1: *//p" "$RACINE/deploy/remote-mission/.gitlab-ci.yml" | head -1 | tr -d "\"'\r"; }
etape_cluster() {
  info "Cluster $CLUSTER : socle et namespace $NS (az aks command invoke)"
  cluster_existe || erreur "cluster $CLUSTER absent de $RG : lancer azure:apply (après l'étape roles si assign_roles = false)"
  if [ "$SOCLE" = 1 ]; then
    local d="$TMP/socle" ips cm sortie
    mkdir -p "$d/deploy/remote-mission"
    cp -R "$RACINE/deploy/remote-mission/ci" "$RACINE/deploy/remote-mission/socle" "$d/deploy/remote-mission/"
    ips=$(jq -r '.hub_allowed_ips // [] | join(",")' "$TFVARS")
    cm=$(lire identity show -g "$RG" -n "$PREFIX-cert-manager" --query clientId -o tsv)
    sortie="SOCLE_RESOURCE_GROUP=$RG SOCLE_INGRESS_IP_NAME=$PREFIX-entree SOCLE_ALLOWED_IPS=$ips SOCLE_SUBSCRIPTION_ID=$SUB"
    sortie="$sortie SOCLE_DNS_ZONE=$ZONE SOCLE_DNS_ZONE_RG=$ZONE_RG SOCLE_CERT_MANAGER_CLIENT_ID=$cm"
    local v; for v in TRAEFIK_CHART_VERSION TRAEFIK_CHART_SHA256 CERT_MANAGER_CHART_VERSION CERT_MANAGER_CHART_SHA256; do
      sortie="$sortie $v=$(pipeline_var "$v")"
    done
    [ -z "$ACME" ] || sortie="$sortie ACME_EMAIL=$ACME"
    echo "   + az aks command invoke -g $RG -n $CLUSTER --file . --command \"... sh deploy/remote-mission/ci/socle.sh\""
    if [ "$SIMULATION" = 0 ]; then
      (cd "$d" && commande --file . --command "$sortie sh deploy/remote-mission/ci/socle.sh") || erreur "socle non installé (journal ci-dessus)"
    fi
  fi
  local labels="pod-security.kubernetes.io/enforce=baseline pod-security.kubernetes.io/warn=restricted pod-security.kubernetes.io/audit=restricted"
  echo "   + az aks command invoke -g $RG -n $CLUSTER --command \"kubectl create namespace $NS ... && kubectl label ...\""
  if [ "$SIMULATION" = 0 ]; then
    commande --command "kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f - && kubectl label namespace $NS --overwrite $labels" ||
      erreur "namespace $NS non créé (journal ci-dessus)"
  fi
}

secret_absent() { [ -z "$(lire keyvault secret show --vault-name "$1" -n "$2" --query id -o tsv)" ]; }
pose_secret() {  # coffre nom fichier : valeur lue dans un fichier (jamais en argument de commande)
  echo "   + az keyvault secret set --vault-name $1 -n $2 --file (valeur)"
  [ "$SIMULATION" = 1 ] || az keyvault secret set --vault-name "$1" -n "$2" --file "$3" --encoding utf-8 -o none
}
etape_secrets() {
  local coffre; coffre=$(coffre_secrets)
  [ -n "$coffre" ] || erreur "coffre des secrets absent de $RG : lancer azure:apply"
  info "Secrets du hub dans le coffre $coffre (depuis une adresse de hub_allowed_ips ou secrets_admin_ips)"
  command -v openssl >/dev/null || erreur "openssl introuvable"
  local f="$TMP/valeur" nom libelle
  umask 077
  for nom in hub-secret egress-secret; do
    if [ "$REMPLACER" = 1 ] || secret_absent "$coffre" "$nom"; then
      printf '%s' "$(openssl rand -hex 32)" > "$f"; pose_secret "$coffre" "$nom" "$f"
    else note "$nom déjà présent"; fi
  done
  while IFS='|' read -r nom libelle <&3; do
    if [ "$REMPLACER" = 0 ] && ! secret_absent "$coffre" "$nom"; then note "$nom déjà présent"; continue; fi
    printf '   %s (%s), vide pour passer : ' "$nom" "$libelle"
    IFS= read -rs valeur || valeur=""   # entrée standard : le clavier, sans écho
    echo
    if [ -z "$valeur" ]; then note "$nom non écrit"; continue; fi
    printf '%s' "$valeur" > "$f"; valeur=""
    pose_secret "$coffre" "$nom" "$f"
  done 3<<'LISTE'
hub-gitlab-secret|secret de l'application OAuth du hub dans GitLab
gitlab-access-token|jeton read_api d'un compte de service
gitlab-create-token|jeton du groupe des missions, portée api, rôle Maintainer (facultatif)
litellm-api-key|clé virtuelle LiteLLM des sessions
LISTE
  rm -f "$f"
  note "rotation : relancer avec --remplacer-secrets, puis kubectl rollout restart deploy/myskills (Secrets suivis en 2 min)"
}

etape_bilan() {
  info "Bilan"
  local ns entree sortie coffre client hub
  ns=$(lire network dns zone show -g "$ZONE_RG" -n "$ZONE" --query 'nameServers' -o tsv)
  entree=$(lire network public-ip show -g "$RG" -n "$PREFIX-entree" --query ipAddress -o tsv)
  sortie=$(lire network public-ip show -g "$RG" -n "$PREFIX-sortie" --query ipAddress -o tsv)
  coffre=$(coffre_secrets)
  client=$(lire identity show -g "$RG" -n "$PREFIX-secrets" --query clientId -o tsv)
  hub="$(tf .hub_label).$ZONE"; hub=${hub#.}
  if [ -n "$ns" ]; then
    note "Chez le registraire du domaine parent : 4 enregistrements NS pour « ${ZONE%%.*} » (délégation de $ZONE) :"
    local s; for s in $ns; do note "  ${ZONE%%.*}  NS  ${s%.}."; done
  else note "zone $ZONE absente : lancer azure:apply"; fi
  note "Adresse d'entrée (hub, sessions) : ${entree:-absente} ; adresse de sortie (à admettre côté LiteLLM, GitLab) : ${sortie:-absente}"
  note "Application OAuth GitLab du hub : URL de retour https://$hub/oauth/callback, portées read_api write_repository"
  echo "   À reporter dans $(basename "$HELM") (puis relancer l'étape gitlab pour envoyer HELM_VALUES) :"
  echo "     secretsStore: {enabled: true, keyVaultName: ${coffre:-?}, tenantId: $TENANT, clientId: ${client:-?}}"
  # API privée : son adresse, prise dans le sous-réseau des nœuds, change à chaque arrêt et démarrage du cluster
  local reseau; reseau=$(lire network vnet subnet show -g "$RG" --vnet-name "$PREFIX-vnet" -n "$PREFIX-noeuds" --query addressPrefix -o tsv)
  [ -z "$reseau" ] || echo "     kubernetes: {apiCidrs: [$reseau]}"
  if [ -f "$HELM" ] && grep -q 'A-FOURNIR' "$HELM"; then
    note "encore à remplir dans $(basename "$HELM") :"; grep -n 'A-FOURNIR' "$HELM" | sed 's/^/     /'
  fi
}

for e in "${ETAPES[@]}"; do "etape_$e"; done
info "Fini : ${ETAPES[*]}"
