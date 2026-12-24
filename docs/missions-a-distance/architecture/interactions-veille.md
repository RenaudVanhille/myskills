# Interactions : photos, veille, contrôle

Schémas de séquence 8 à 10. [Architecture](README.md).

### 8. Photos d'étape

```mermaid
---
title: "Photos d'étape : prendre, demander par l'agent, revenir"
---
sequenceDiagram
  autonumber
  actor u as Navigateur
  box Exposé
    participant hub as Hub
  end
  box Session
    participant porte as Porte (uid 10002)
    participant oc as Agent OpenCode (uid 10001)
  end
  alt bouton « Prendre une photo »
    u->>hub: POST /_myskills/api/photo?nom (X-Myskills-Photo)
    hub->>porte: relaie, signé
    porte->>porte: commit pied Myskills-Photo (vide si rien n'a changé)
  else étape validée (journal.py) ou « prends une photo » dans la conversation
    oc->>oc: mission.py photo : demande déposée dans MYSKILLS_PHOTO_INBOX
    porte->>porte: lit la demande sans suivre de lien (WATCH_SECONDS), commit photo
  end
  u->>hub: POST /_myskills/api/retour?id (confirmé)
  hub->>porte: relaie, signé
  porte->>oc: GET /api/session/active
  alt l'agent travaille
    porte-->>u: 409 : attendre la fin de sa réponse
  else agent au repos
    porte->>porte: commit de l'état courant, fichiers suivis remis, commit « retour »
    porte-->>u: fichiers changés (filesystem.changed), « Prévenir l'agent » proposé
  end
  Note over porte,oc: l'historique n'est jamais réécrit : un retour se défait, la conversation n'est pas remise en arrière
```

Image : [`interactions/08-photos.png`](../../../deploy/remote-mission/docs/interactions/08-photos.png)

### 9. Déconnecter, veille et réveil

Le hub met la réplique à zéro (Déconnecter, Arrêter, inactivité) et la remet à 1 au retour, avec l'image et les
réglages actuels. Règles exactes : [Durée de vie d'une session](../exploitation/duree-de-vie.md).

```mermaid
---
title: "Déconnecter, veille et réveil d'une session"
---
sequenceDiagram
  autonumber
  actor u as Navigateur
  box Exposé
    participant hub as Hub
  end
  box Session
    participant porte as Porte (uid 10002)
  end
  box Tiers
    participant pf as Kubernetes
  end
  u->>hub: POST /_hub/quitter (bouton Déconnecter, X-Myskills-Quitter)
  hub->>porte: synchro : publication (schéma 7)
  hub->>pf: replicas 0 (aussi bouton Arrêter, ou inactivité une fois l'agent au repos)
  pf-)porte: SIGTERM : la porte fait le commit « arrêt de la session », l'agent s'arrête
  hub-->>u: cookie de session oublié, retour à l'accueil
  Note over pf: volumes w-<id> et g-<id> gardés : fichiers, commits locaux, conversation
  u->>hub: plus tard : Reprendre (schéma 4)
  hub->>pf: replicas 1, image et réglages actuels
  hub-->>u: page d'attente rechargée tant que la porte ne répond pas
  pf-)porte: démarre, espace repris tel quel, sans GitLab
```

Image : [`interactions/09-veille-reveil.png`](../../../deploy/remote-mission/docs/interactions/09-veille-reveil.png)

### 10. Contrôle périodique

```mermaid
---
title: "Contrôle périodique du hub"
---
sequenceDiagram
  autonumber
  box Exposé
    participant hub as Hub
  end
  box Tiers
    participant gl as GitLab
    participant pf as Kubernetes
  end
  loop toutes les sweep_minutes (10)
    hub->>pf: liste des sessions (étiquettes : propriétaire, mission, dernier usage)
    alt inutilisée depuis retention_days (21 j, éphémère 3 j)
      hub->>pf: supprime Deployment et volumes, publié ou non
    else sinon
      hub->>gl: rôle Developer du propriétaire (jeton read_api)
      opt droit retiré
        Note over hub: entrée coupée tout de suite (403), session gardée
      end
    end
    opt sans requête depuis idle_minutes et agent au repos
      hub->>pf: replicas 0
    end
  end
```

Image : [`interactions/10-controle.png`](../../../deploy/remote-mission/docs/interactions/10-controle.png)
