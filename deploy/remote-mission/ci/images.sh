#!/usr/bin/env bash
# Construit les images des missions à distance et les pousse vers un ou plusieurs registres, avec un avancement
# lisible : une section repliable par image dans les journaux GitLab, durée, taille et récapitulatif. Lancé par
# .gitlab-ci.yml (job « images ») depuis la racine du dépôt ; utilisable aussi sur un poste, après docker login.
#
#   DESTINATIONS="registry.gitlab.exemple/archi/myskills acrmissions.azurecr.io/myskills" IMAGE_TAG=1.2.3 \
#     bash deploy/remote-mission/ci/images.sh
#
# Variables :
#   DESTINATIONS    préfixes des images, séparés par des espaces (obligatoire) : <préfixe>/hub, <préfixe>/session...
#   IMAGE_TAG       étiquette des images (obligatoire)
#   SESSION_LAYERS  couches des sessions à construire (défaut « myskills bmad ») : session, session-<couche>
#   PORTE           1 : images de la porte en plus (Azure Container Apps sans root, Dockerfile.porte), une par
#                   image de session : session-porte, session-<couche>-porte. Défaut 0.
#   CACHE           1 (défaut) : couches reprises de la dernière image poussée vers la première destination
#                   (<préfixe>/<image>:cache), qui est mise à jour ; 0 : construction complète.
#   PUSH            0 : construire seulement, sans pousser (essai). Défaut 1.
#   BUILD_PROGRESS  avancement de docker build (défaut plain : toute la sortie de chaque étape du Dockerfile).
set -euo pipefail
: "${DESTINATIONS:?DESTINATIONS attendu : préfixes des images, séparés par des espaces}"
: "${IMAGE_TAG:?IMAGE_TAG attendu : étiquette des images}"
SESSION_LAYERS=${SESSION_LAYERS:-myskills bmad}
PORTE=${PORTE:-0}
CACHE=${CACHE:-1}
PUSH=${PUSH:-1}
BUILD_PROGRESS=${BUILD_PROGRESS:-plain}
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
REMOTE="$ROOT/deploy/remote-mission"
read -r -a destinations <<< "$DESTINATIONS"
PREMIERE=${destinations[0]}
DEBUT=$SECONDS

duree() {
  local s=$1
  if [ "$s" -ge 60 ]; then printf '%d min %02d s' $((s / 60)) $((s % 60)); else printf '%d s' "$s"; fi
}
# Sections repliables des journaux GitLab (texte simple ailleurs).
section_debut() {
  if [ -n "${GITLAB_CI:-}" ]; then printf '\e[0Ksection_start:%s:%s[collapsed=%s]\r\e[0K%s\n' "$(date +%s)" "$1" "$3" "$2"
  else printf '\n== %s\n' "$2"; fi
}
section_fin() {
  [ -z "${GITLAB_CI:-}" ] || printf '\e[0Ksection_end:%s:%s\r\e[0K\n' "$(date +%s)" "$1"
}

# nom|Dockerfile|options de construction
images=("hub|Dockerfile.service|")
for couche in $SESSION_LAYERS; do
  if [ "$couche" = myskills ]; then nom=session; else nom=session-$couche; fi
  [[ "$couche" =~ ^[a-z0-9-]+$ ]] || { echo "SESSION_LAYERS : couche « $couche » invalide" >&2; exit 1; }
  [ -d "$REMOTE/layers/$couche" ] || { echo "SESSION_LAYERS : couche « $couche » inconnue (deploy/remote-mission/layers/)" >&2; exit 1; }
  images+=("$nom|Dockerfile|--target $couche")
  [ "$PORTE" != 1 ] || images+=("$nom-porte|Dockerfile.porte|--build-arg IMAGE=$PREMIERE/$nom:$IMAGE_TAG")
done

echo "Images : ${#images[@]} (étiquette $IMAGE_TAG), vers : ${destinations[*]}"
[ "$PUSH" = 1 ] || echo "PUSH=0 : construction seule, rien n'est poussé"
recap=()
i=0
for entree in "${images[@]}"; do
  IFS='|' read -r nom fichier options <<< "$entree"
  i=$((i + 1)); debut=$SECONDS
  cible="$PREMIERE/$nom:$IMAGE_TAG"
  section_debut "image_${nom//-/_}" "[$i/${#images[@]}] $nom : $cible" true
  contexte=$ROOT; [ "$fichier" != Dockerfile.porte ] || contexte=$REMOTE
  cache=()
  if [ "$CACHE" = 1 ] && [ "$fichier" != Dockerfile.porte ]; then
    cache=(--cache-from "$PREMIERE/$nom:cache" --build-arg BUILDKIT_INLINE_CACHE=1)
  fi
  # shellcheck disable=SC2086  # $options : mots séparés (--target x, --build-arg X=y)
  if ! docker build --progress="$BUILD_PROGRESS" ${cache[@]+"${cache[@]}"} $options -t "$cible" \
       -f "$REMOTE/$fichier" "$contexte"; then
    section_fin "image_${nom//-/_}"
    echo "ÉCHEC de la construction de $nom après $(duree $((SECONDS - debut))) (sortie complète dans la section ci-dessus)" >&2
    exit 1
  fi
  construit=$(duree $((SECONDS - debut)))
  debut=$SECONDS
  if [ "$PUSH" = 1 ]; then
    for prefixe in "${destinations[@]}"; do
      [ "$prefixe" = "$PREMIERE" ] || docker tag "$cible" "$prefixe/$nom:$IMAGE_TAG"
      docker push --quiet "$prefixe/$nom:$IMAGE_TAG"
    done
    if [ ${#cache[@]} -gt 0 ]; then
      docker tag "$cible" "$PREMIERE/$nom:cache"
      docker push --quiet "$PREMIERE/$nom:cache"
    fi
  fi
  section_fin "image_${nom//-/_}"
  taille=$(docker image inspect -f '{{.Size}}' "$cible" | awk '{printf "%.1f Go", $1 / 1e9}' | tr . ,)
  pousse=""; [ "$PUSH" != 1 ] || pousse=", poussée en $(duree $((SECONDS - debut))) (${#destinations[@]} registre(s))"
  echo "   ok : $nom, $taille, construite en $construit$pousse"
  recap+=("$(printf '%-22s %8s  %s' "$nom" "$taille" "$construit$pousse")")
done
echo "Récapitulatif ($(duree $((SECONDS - DEBUT))) au total) :"
printf '  %s\n' "${recap[@]}"
