# Interactions : connexion, création, ouverture

Schémas de séquence 1 à 3. [Architecture](README.md).

## Interactions clés

Numérotées dans l'ordre d'une vie de session. Les noms suivent les schémas C4 ; « signé » veut dire
signé HMAC avec la clé de la session.

### 1. Connexion par GitLab

Le jeton OAuth (portées `read_api write_repository`) reste dans la mémoire du hub et, chiffré avec une clé dérivée de `HUB_SECRET`, dans son volume (`hub.keepLogins`) ; il sert à lister les missions et à publier. Un redémarrage du hub garde les connexions et les sessions.

```mermaid
---
title: "Connexion par GitLab (SSO OAuth PKCE)"
---
sequenceDiagram
  autonumber
  actor u as Navigateur
  box Exposé
    participant hub as Hub
  end
  box Tiers
    participant gl as GitLab
  end
  u->>hub: GET / sans cookie
  hub-->>u: page Se connecter avec GitLab
  u->>hub: GET /connexion
  Note over hub: state et verifier PKCE gardés 10 min en mémoire
  hub-->>u: 303 vers /oauth/authorize (read_api write_repository, S256)
  u->>gl: s'authentifie (SSO de l'entreprise), consent
  gl-->>u: 303 vers /oauth/callback?code&state
  u->>hub: GET /oauth/callback
  hub->>gl: POST /oauth/token (code, verifier, secret OAuth)
  gl-->>hub: jeton OAuth de l'utilisateur
  hub->>gl: GET /user
  gl-->>hub: login, nom, courriel de commit
  Note over hub: connexion en mémoire : jeton, au plus login_hours, journal connexion
  hub-->>u: 303 / et cookie __Host-msk signé (HttpOnly, SameSite Lax)
  u->>hub: GET /
  hub->>gl: GET /projects?topic=…&min_access_level=20 (jeton de l'utilisateur)
  gl-->>hub: missions visibles, droits
  hub-->>u: accueil : missions, sessions, état de publication
```

Image : [`interactions/01-connexion.png`](../../../deploy/remote-mission/docs/interactions/01-connexion.png)

### 2. Nouvelle mission et choix de la méthode

La méthode (couche `myskills` ou `bmad`) devient le topic `couche-<id>` du projet, qui choisit ensuite l'image de toutes ses sessions. Le jeton de groupe ne sort pas du hub ; le jeton de l'utilisateur garde sa portée étroite.

```mermaid
---
title: "Nouvelle mission avec choix de la méthode (couche)"
---
sequenceDiagram
  autonumber
  actor u as Navigateur
  box Exposé
    participant hub as Hub
  end
  box Tiers
    participant gl as GitLab
  end
  u->>hub: GET /missions/nouvelle
  hub-->>u: formulaire : nom, groupe, méthode (myskills, BMAD), nature, description
  u->>hub: POST /missions (Origin, jeton anti-CSRF)
  hub->>gl: rôle de l'utilisateur sur le groupe (jeton read_api du hub)
  alt rôle inférieur à creation.level
    hub-->>u: refus, journal creation_refusee
  else rôle suffisant
    hub->>gl: crée le projet privé, topics missions et couche-<id> (jeton de groupe)
    hub->>gl: un commit sur main : squelette de la couche (mission.py init ou skeleton)
    hub->>gl: utilisateur Maintainer du projet
    Note over hub: un échec en route supprime le projet
    hub->>hub: ouvre la session (schéma 3), formulaire gardé pour le démarrage
  end
  hub-->>u: 303 vers l'hôte de la session avec un ticket
```

Image : [`interactions/02-nouvelle-mission.png`](../../../deploy/remote-mission/docs/interactions/02-nouvelle-mission.png)

### 3. Ouverture d'une session

La première synchro porte le jeton de l'utilisateur : sans elle, la session attend. La copie ne se fait qu'une fois ; ensuite l'espace est repris tel quel.

```mermaid
---
title: "Ouverture d'une session : création, copie, démarrage de l'agent"
---
sequenceDiagram
  autonumber
  actor u as Navigateur
  box Exposé
    participant hub as Hub
  end
  box Tiers
    participant gl as GitLab
    participant pf as Kubernetes
  end
  box Session
    participant porte as Porte (uid 10002)
    participant oc as Agent OpenCode (uid 10001)
  end
  u->>hub: POST /sessions (mission, CSRF)
  hub->>gl: droit d'écriture : rôle Developer (jeton read_api du hub)
  hub->>pf: crée volumes w-<id> et g-<id>, secrets, pod ou app à deux conteneurs (porte, agent)
  hub-->>u: 303 https://s-<id>.<domaine>/_hub/entrer?ticket (60 s)
  u->>hub: GET /_hub/entrer?ticket (hôte de la session)
  hub-->>u: 303 / et cookie __Host-msk_s lié à (session, utilisateur)
  Note over hub: en parallèle : prepare() répète la synchro tant que la session n'est pas prête
  u->>hub: GET /
  hub-->>u: page « Votre session démarre », rechargée toutes les 5 s
  pf-)porte: démarre les conteneurs porte et agent, volumes montés
  loop jusqu'à prête (300 s au plus)
    hub->>porte: POST /_gate/synchro?h=empreinte (HMAC , jeton chiffré, nom, courriel, kickoff)
  end
  porte->>gl: git clone, branche session/<utilisateur> reprise ou créée (jeton de l'appel)
  Note over porte: jeton déchiffré (relay.seal), projet type de la couche si absent, gardes, skills et règles, config OpenCode vers le relais LLM
  porte->>oc: écrit launch.json (dossier partagé) : agent_entry.py lance OpenCode sur 127.0.0.1
  porte->>oc: conversation de démarrage : agent de la couche et formulaire
  porte-->>hub: 200 prête, état de publication
  u->>hub: GET / (rechargement)
  hub->>porte: relaie, signé HMAC
  porte-->>u: entrée sur la dernière conversation, panneau des fichiers ouvert
```

Image : [`interactions/03-ouverture.png`](../../../deploy/remote-mission/docs/interactions/03-ouverture.png)
