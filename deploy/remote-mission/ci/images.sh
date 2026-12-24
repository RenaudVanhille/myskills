#!/bin/sh
# Options Helm des images à déployer, toutes par empreinte : hub, sessions, puis une par couche de layers/. Partagé par
# les deux déploiements de .gitlab-ci.yml (kubernetes:deploy et ci/aks-deploy.sh) : une couche ajoutée n'y change rien.
#
#   REGISTRY_IMAGE=registry.exemple/archi/myskills IMAGE_TAG=v3.11.0 DIGEST_HUB=sha256:... DIGEST_SESSION=sha256:... \
#     [DIGEST_SESSION_<COUCHE>=sha256:...] sh deploy/remote-mission/ci/images.sh
#
# Sortie : une ligne, sans espace dans les valeurs. La couche myskills est l'image session ; elle est toujours déclarée, sinon
# une autre couche la remplacerait pour les missions sans topic. Shell POSIX. Code non nul : valeur manquante ou douteuse.
set -eu
: "${REGISTRY_IMAGE:?REGISTRY_IMAGE attendu}" "${IMAGE_TAG:?IMAGE_TAG attendu}" "${DIGEST_HUB:?DIGEST_HUB attendu}" "${DIGEST_SESSION:?DIGEST_SESSION attendu}"
LAYERS=$(cd "$(dirname "$0")/../layers" && pwd)
options="--set-string image.repository=$REGISTRY_IMAGE/session --set-string image.tag=$IMAGE_TAG@$DIGEST_SESSION"
options="$options --set-string hubImage.repository=$REGISTRY_IMAGE/hub --set-string hubImage.tag=$IMAGE_TAG@$DIGEST_HUB"
options="$options --set-string layers.myskills.image=$REGISTRY_IMAGE/session:$IMAGE_TAG@$DIGEST_SESSION"
valeurs="$REGISTRY_IMAGE$IMAGE_TAG$DIGEST_HUB$DIGEST_SESSION"
for manifeste in "$LAYERS"/*/layer.json; do
  couche=$(basename "$(dirname "$manifeste")")
  [ "$couche" != myskills ] || continue
  digest=$(eval echo "\"\${DIGEST_SESSION_$(echo "$couche" | tr 'a-z-' 'A-Z_'):-}\"")
  [ -n "$digest" ] || continue   # image non construite par ce pipeline : couche non proposée
  options="$options --set-string layers.$couche.image=$REGISTRY_IMAGE/session-$couche:$IMAGE_TAG@$digest"
  valeurs="$valeurs$digest"
done
case "$valeurs" in *[!A-Za-z0-9._:/@-]*) echo "valeur d'image refusée : « $valeurs »" >&2; exit 1 ;; esac
echo "$options"
