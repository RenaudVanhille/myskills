#!/bin/sh
# Construit UNE image des missions à distance avec kaniko (sans démon Docker ni conteneur privilégié) et la pousse
# vers chaque registre de DESTINATIONS ; écrit son empreinte dans images.env (rapport dotenv de GitLab : les jobs de
# déploiement tirent l'image par empreinte, pas par étiquette). Shell POSIX : l'image kaniko n'a que busybox.
# Lancé par .gitlab-ci.yml (jobs images et images:porte) depuis la racine du dépôt :
#
#   NOM=session DESTINATIONS="registry.gitlab.exemple/archi/myskills acr.azurecr.io/myskills" IMAGE_TAG=abc123 \
#     sh deploy/remote-mission/ci/kaniko.sh
#
# NOM : hub | session | session-<couche> | session-porte | session-<couche>-porte (porte : BASE_IMAGE, l'image de la
# session déjà poussée, par empreinte). CACHE=1 (défaut) : couches en cache dans <première destination>/cache.
# EXECUTOR : chemin de l'exécuteur kaniko (défaut /kaniko/executor).
set -eu
: "${NOM:?NOM attendu (hub, session, session-<couche>, ...-porte)}"
: "${DESTINATIONS:?DESTINATIONS attendu : préfixes des images, séparés par des espaces}"
: "${IMAGE_TAG:?IMAGE_TAG attendu}"
CACHE=${CACHE:-1}
EXECUTOR=${EXECUTOR:-/kaniko/executor}
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
REMOTE="$ROOT/deploy/remote-mission"
DEBUT=$(date +%s)
# shellcheck disable=SC2086  # préfixes séparés par des espaces
set -- $DESTINATIONS
PREMIERE=$1

case "$NOM" in
  hub) fichier="$REMOTE/Dockerfile.service"; contexte=$ROOT; options="" ;;
  *-porte)
    : "${BASE_IMAGE:?BASE_IMAGE attendu : image de la session à reprendre, par empreinte}"
    case "$BASE_IMAGE" in *@sha256:*) ;; *) echo "BASE_IMAGE sans empreinte (@sha256:...) : $BASE_IMAGE" >&2; exit 1 ;; esac
    fichier="$REMOTE/Dockerfile.porte"; contexte=$REMOTE; options="--build-arg=IMAGE=$BASE_IMAGE" ;;
  session) fichier="$REMOTE/Dockerfile"; contexte=$ROOT; options="--target=myskills" ;;
  session-*)
    couche=${NOM#session-}
    case "$couche" in *[!a-z0-9-]*|'') echo "NOM : couche « $couche » invalide" >&2; exit 1 ;; esac
    [ -d "$REMOTE/layers/$couche" ] || { echo "NOM : couche « $couche » inconnue (deploy/remote-mission/layers/)" >&2; exit 1; }
    fichier="$REMOTE/Dockerfile"; contexte=$ROOT; options="--target=$couche" ;;
  *) echo "NOM inconnu : $NOM" >&2; exit 1 ;;
esac

cibles=""
for prefixe in "$@"; do cibles="$cibles --destination=$prefixe/$NOM:$IMAGE_TAG"; done
cache=""; [ "$CACHE" != 1 ] || cache="--cache=true --cache-repo=$PREMIERE/cache"
empreinte="${TMPDIR:-/tmp}/empreinte-$NOM"
echo "Image $NOM ($IMAGE_TAG) -> $*"
# shellcheck disable=SC2086  # listes d'options en mots séparés
if ! "$EXECUTOR" --context="dir://$contexte" --dockerfile="$fichier" $options $cibles $cache \
     --digest-file="$empreinte" --snapshot-mode=redo --compressed-caching=false --log-timestamp --verbosity=info; then
  echo "ÉCHEC de la construction de $NOM après $(( $(date +%s) - DEBUT )) s (sortie de kaniko ci-dessus)" >&2
  exit 1
fi
digest=$(cat "$empreinte")
case "$digest" in sha256:*) ;; *) echo "empreinte illisible pour $NOM : « $digest »" >&2; exit 1 ;; esac
variable=DIGEST_$(echo "$NOM" | tr 'a-z-' 'A-Z_')
echo "$variable=$digest" >> images.env
echo "ok : $NOM $digest, construite et poussée en $(( $(date +%s) - DEBUT )) s vers $# registre(s)"
