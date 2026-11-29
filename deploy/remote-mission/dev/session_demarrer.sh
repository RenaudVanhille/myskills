#!/bin/sh
# Session du hub en dev local : dépôt de la mission de démonstration (dépôt nu dans le volume
# « depot », qui tient lieu de GitLab) créé au premier lancement, puis la porte de la session
# (session_entry.py) comme dans Azure Container Apps. L'espace de la session vit dans les volumes
# « espace » et « etat-git » : il survit à « docker compose restart session », comme sur Azure Files.
set -e
if [ ! -d /depot/demo.git ]; then
  tmp=$(mktemp -d)
  uv run --quiet /opt/myskills/skills/mission-workspace/scripts/mission.py init "$tmp/demo" \
    --nature avant-vente --name "Démo" > /dev/null
  git -C "$tmp/demo" branch -M main
  git clone --quiet --bare "$tmp/demo" /depot/demo.git
  rm -rf "$tmp"
  echo "mission de démonstration créée : /depot/demo.git"
fi
exec uv run --quiet /opt/myskills/deploy/remote-mission/service/scripts/session_entry.py serve
