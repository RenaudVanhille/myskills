#!/bin/sh
# Installe ou met à jour le chart des missions, contrôle le hub déployé, et revient à la version précédente en cas
# d'échec. Commun aux deux déploiements de .gitlab-ci.yml : kubernetes:deploy (sur le runner) et ci/aks-deploy.sh (dans
# le cluster, par runCommand).
#
#   sh deployer.sh NAMESPACE CHART VALEURS [options Helm des images, voir ci/images.sh]
#
# 1. helm upgrade --install --wait. 2. recette.py web, lancée dans le conteneur du hub : le hub répond, sa politique de
# contenu et ses en-têtes de sécurité sont en place. Si l'un des deux échoue : helm rollback vers la dernière version
# qui marchait, quand il y en a une. Une recette qui n'a pas pu être lancée (accès au cluster, exec refusé) est un
# échec du job, sans retour arrière : rien ne dit que le hub est fautif. Le retour arrière remet le chart, les images
# et la configuration, pas les données du hub ni des missions. Shell POSIX, helm et kubectl.
# Code 0 : déployé et contrôlé ; 1 : échec, même après un retour arrière réussi.
set -eu
[ $# -ge 3 ] || { echo "usage : deployer.sh NAMESPACE CHART VALEURS [options Helm]" >&2; exit 1; }
NS=$1 CHART=$2 VALEURS=$3
shift 3
PAUSE=${DEPLOYER_PAUSE:-15}
RECETTE=/opt/myskills/deploy/remote-mission/service/scripts/recette.py

reessaie() {  # commande... : relancée (3 essais) si l'accès au cluster tombe
  n=1
  while :; do
    sortie=$("$@" 2>&1) && { [ -z "$sortie" ] || printf '%s\n' "$sortie"; return 0; }
    code=$?
    printf '%s\n' "$sortie" >&2
    case "$sortie" in *"cluster unreachable"*|*"error on the server"*|*"connection reset"*|*"unexpected EOF"*|*"http2: "*) ;; *) return $code ;; esac
    [ "$n" -lt 3 ] || return $code
    n=$((n + 1)); echo "accès au cluster interrompu : essai $n sur 3 dans $PAUSE s" >&2; sleep "$PAUSE"
  done
}
revisions() {  # [état] : numéros des versions installées, dans l'ordre, dans cet état si donné
  helm history myskills -n "$NS" --max 50 2>/dev/null \
    | awk -F'\t' -v etat="${1:-}" 'NR > 1 { gsub(/ /, "", $1); gsub(/ /, "", $3); if (etat == "" || $3 == etat) print $1 }'
}
retour() {  # raison : revient à la version qui marchait avant ce déploiement, puis échoue
  echo "ÉCHEC : $1" >&2
  if [ "$(revisions | tail -n 1)" = "$derniere" ]; then
    echo "rien n'a été changé dans le cluster" >&2
  elif [ -z "$bonne" ]; then
    echo "première installation : aucune version précédente où revenir, déploiement laissé en place pour l'analyser" >&2
  elif reessaie helm rollback myskills "$bonne" -n "$NS" --wait --timeout 10m; then
    echo "retour arrière fait : version $bonne du chart de nouveau en service" >&2
  else
    echo "RETOUR ARRIÈRE EN ÉCHEC : hub à vérifier à la main (helm history myskills -n $NS)" >&2
  fi
  exit 1
}

bonne=$(revisions deployed | tail -n 1)
derniere=$(revisions | tail -n 1)
# Secrets du namespace : tirés du coffre par le hub (secretsStore) ou créés à part ; helm --wait échoue sans eux.
reessaie helm upgrade --install myskills "$CHART" -n "$NS" -f "$VALEURS" "$@" --wait --timeout 15m || retour "helm upgrade"
reessaie kubectl -n "$NS" rollout status deploy/myskills --timeout=5m || retour "le hub ne démarre pas"

# Le hub ne répond qu'à son nom d'hôte : celui de sa sonde. Dans le conteneur : ni DNS, ni liste d'adresses admises.
hote=$(reessaie kubectl -n "$NS" get deploy myskills \
  -o 'jsonpath={.spec.template.spec.containers[?(@.name=="hub")].readinessProbe.httpGet.httpHeaders[0].value}' | tail -n 1)
[ -n "$hote" ] || { echo "ÉCHEC : nom d'hôte du hub illisible, recette non lancée (déploiement laissé en place)" >&2; exit 1; }
if rapport=$(reessaie kubectl -n "$NS" exec deploy/myskills -c hub -- python "$RECETTE" web --hub http://127.0.0.1:8780 --hote "$hote" 2>&1); then
  echo "ok : hub $hote déployé et contrôlé (recette.py web)"
else
  printf '%s\n' "$rapport" >&2
  case "$rapport" in *'"command": "web"'*) retour "le hub déployé ne passe pas la recette" ;; esac
  echo "ÉCHEC : recette non lancée (déploiement laissé en place)" >&2; exit 1
fi
