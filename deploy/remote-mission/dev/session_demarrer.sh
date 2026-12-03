#!/bin/sh
# Session du hub en dev local : dépôt de la mission de démonstration (dépôt nu dans le volume
# « depot », qui tient lieu de GitLab) créé au premier lancement, puis la porte de la session
# (session_entry.py) comme dans Azure Container Apps. L'espace de la session vit dans des volumes :
# il survit à « docker compose restart session », comme sur Azure Files. La mission dépend de la
# couche de l'image (SESSION_LAYER) : myskills, espace de mission (mission.py init) ; bmad, projet
# presque vide, BMAD y est posé et commité par la porte à la première session.
set -e
if [ ! -d "$MISSION_REPO" ]; then
  tmp=$(mktemp -d)
  if [ "${SESSION_LAYER:-myskills}" = bmad ]; then
    mkdir -p "$tmp/demo/documents"
    printf '# Démo BMAD\n\nMission BMAD de démonstration (dev local).\n' > "$tmp/demo/README.md"
    : > "$tmp/demo/documents/.gitkeep"
    git -C "$tmp/demo" init --quiet --initial-branch=main
    git -C "$tmp/demo" add -A
    git -C "$tmp/demo" -c user.name=dev -c user.email=dev@exemple.local commit --quiet -m "mission de démonstration"
  else
    uv run --quiet /opt/myskills/skills/mission-workspace/scripts/mission.py init "$tmp/demo" \
      --nature avant-vente --name "Démo" > /dev/null
    git -C "$tmp/demo" branch -M main
  fi
  git clone --quiet --bare "$tmp/demo" "$MISSION_REPO"
  rm -rf "$tmp"
  echo "mission de démonstration créée : $MISSION_REPO"
fi
exec uv run --quiet /opt/myskills/deploy/remote-mission/service/scripts/session_entry.py serve
