#!/bin/sh
# Analyse UNE image construite par le pipeline : inventaire (SBOM CycloneDX) et vulnérabilités connues, avec Grype. Lue dans
# le registre du projet par son empreinte ; rien du contenu ne sort, Grype télécharge sa base publique de vulnérabilités.
# Lancé par .gitlab-ci.yml (jobs images:analyser) :
#
#   NOM=session REGISTRY_IMAGE=registry.gitlab.exemple/archi/myskills DIGEST_SESSION=sha256:... sh deploy/remote-mission/ci/analyse.sh
#
# ANALYSE_SEUIL : gravité qui bloque le déploiement quand un correctif existe (défaut : critical ; high, medium... ; aucun :
# rapport seul). Exceptions relues en revue, avec leur raison : ci/grype.yaml. Écrit analyse/<NOM>.cdx.json (SBOM et
# vulnérabilités) et analyse/<NOM>.txt. Shell POSIX. Code 0 : rien au seuil ; 1 : correctif à prendre, ou analyse impossible.
set -eu
: "${NOM:?NOM attendu (hub, session, session-<couche>)}"
: "${REGISTRY_IMAGE:?REGISTRY_IMAGE attendu}"
SEUIL=${ANALYSE_SEUIL:-critical}
GRYPE=${GRYPE:-grype}
ICI=$(cd "$(dirname "$0")" && pwd)
case "$NOM" in *[!a-z0-9-]*) echo "NOM invalide : « $NOM »" >&2; exit 1 ;; esac
case "$SEUIL" in negligible|low|medium|high|critical|aucun) ;; *) echo "ANALYSE_SEUIL inconnu : « $SEUIL »" >&2; exit 1 ;; esac
variable=DIGEST_$(echo "$NOM" | tr 'a-z-' 'A-Z_')
digest=$(eval echo "\${$variable:-}")
case "$digest" in sha256:*) ;; *) echo "variable $variable : empreinte de l'image attendue" >&2; exit 1 ;; esac

export GRYPE_CHECK_FOR_APP_UPDATE=false
mkdir -p analyse
seuil=""; [ "$SEUIL" = aucun ] || seuil="--fail-on $SEUIL"
code=0
# shellcheck disable=SC2086  # option et sa valeur
"$GRYPE" "registry:$REGISTRY_IMAGE/$NOM@$digest" --config "$ICI/grype.yaml" --only-fixed $seuil \
  -o "table=analyse/$NOM.txt" -o "cyclonedx-json=analyse/$NOM.cdx.json" || code=$?
[ ! -f "analyse/$NOM.txt" ] || cat "analyse/$NOM.txt"
case "$code" in
  0) echo "ok : $NOM $digest, aucune vulnérabilité corrigeable au seuil « $SEUIL »" ;;
  2) echo "REFUS : $NOM a une vulnérabilité de gravité $SEUIL ou plus, avec un correctif. Mettre à jour l'image de base ou le" \
          "paquet, ou l'écarter dans ci/grype.yaml avec sa raison." >&2; exit 1 ;;
  *) echo "analyse de $NOM impossible (code $code) : registre ou base de vulnérabilités (grype.anchore.io) injoignable ?" >&2; exit 1 ;;
esac
