# Architecture des missions à distance (modèle C4)

Documentation de l'architecture de `deploy/remote-mission/` selon le [modèle C4](https://c4model.com) :
contexte, conteneurs, composants du hub et de la porte des sessions, puis les interactions clés en
schémas de séquence et le déploiement sur Azure Container Apps ou Kubernetes. Elle décrit **l'état de
`main`**, sécurité de l'audit de décembre 2026 comprise (section « Sécurité de la session »).

| Dossier | Contenu | Source | Rendus |
| --- | --- | --- | --- |
| `c4/ensemble/` | niveaux 1 et 2 | `modele.json` (skill `c4-architecture`) → `model.c4` LikeC4 | `contexte.png`, `conteneurs.png`, `.drawio` |
| `c4/composants/` | niveau 3 : hub et porte | `modele.json` → `model.c4` | `hub.png`, `porte.png`, `.drawio` |
| `interactions/` | 10 schémas de séquence | `NN-nom.json` (skill `mermaid-diagram`) → `.mmd` | `NN-nom.png` |
| `deploiement/` | Container Apps, Kubernetes, une session | `nom.json` → `.mmd` | `nom.png` |

Les `.json` font foi : on les modifie, puis on régénère (le reste est produit par les scripts) :

```bash
uv run skills/c4-architecture/scripts/c4_build.py deploy/remote-mission/docs/c4/ensemble/modele.json --out-dir deploy/remote-mission/docs/c4/ensemble --export png
uv run skills/c4-architecture/scripts/c4_build.py deploy/remote-mission/docs/c4/composants/modele.json --out-dir deploy/remote-mission/docs/c4/composants --export png
npx likec4 export drawio deploy/remote-mission/docs/c4/ensemble -o deploy/remote-mission/docs/c4/ensemble   # idem composants ; supprimer index.drawio
uv run skills/mermaid-diagram/scripts/mermaid_build.py deploy/remote-mission/docs/interactions/03-ouverture.json --out deploy/remote-mission/docs/interactions/03-ouverture.mmd
uv run skills/diagram-export/scripts/export.py deploy/remote-mission/docs/interactions/*.mmd deploy/remote-mission/docs/deploiement/*.mmd
```

Les niveaux 1 et 2 ont leur propre modèle : dans un modèle unique, LikeC4 regroupe les relations des
composants entre deux conteneurs sous un libellé « [...] » illisible. Les deux modèles reprennent les
mêmes éléments ; un changement d'élément se fait dans les deux. Les blocs Mermaid de cette page sont
recopiés des `.mmd` ; pour Confluence, Word ou PowerPoint, prendre les PNG (ou les `.drawio` du C4).

## Niveau 1 : contexte

![Contexte](c4/ensemble/contexte.png)

- **Membre de la mission** : se connecte au hub avec son compte GitLab, ouvre la session d'une mission
  et travaille avec l'agent dans OpenCode web, sans rien installer. Il relit et fusionne la branche
  `session/<utilisateur>` dans GitLab (MR), comme les autres membres.
- **GitLab** : identité (OAuth, SSO de l'entreprise), droits (rôle sur le projet de la mission), dépôts
  des missions, découverte par topic, création des nouvelles missions.
- **LiteLLM ou Azure AI Foundry** : seuls fournisseurs de modèles des sessions ; seules les sessions les
  appellent.
- **Azure Container Apps ou Kubernetes** : exécute le hub et une app (ou un Deployment) par session,
  avec ses deux volumes persistants ; le hub les pilote (ARM ou API du cluster).
- **Administrateur** : installe le hub (OpenTofu ou Helm), les images, les secrets et les quotas.

## Niveau 2 : conteneurs

![Conteneurs](c4/ensemble/conteneurs.png)

| Conteneur | Technologie | Rôle | Données et secrets |
| --- | --- | --- | --- |
| Hub | Python, `hub_server.py`, image `Dockerfile.service` | seul point exposé : connexion, accueil, cycle de vie des sessions, relais de `s-<id>.<sessions_domain>` | connexions et jetons OAuth en mémoire ; `HUB_SECRET`, `HUB_GITLAB_SECRET`, `GITLAB_ACCESS_TOKEN`, `GITLAB_CREATE_TOKEN` facultatif ; état des sessions = étiquettes des apps ou Deployments |
| Porte de la session | Python, `session_entry.py`, conteneur uid 10002 | vérifie chaque requête du hub, filtre OpenCode, relaie les appels de modèles, tient l'historique git, copie et publie | clé de session (dérivée de `HUB_SECRET`), clé du modèle, jeton GitLab chiffré, déchiffré le temps d'un appel, jamais écrit |
| OpenCode web et agent | OpenCode 2.4.3 lancé par `agent_entry.py`, conteneur uid 10001 | interface web (127.0.0.1, mot de passe) et agent ; skills et scripts de la couche par `uv run` | aucun secret : clé du modèle remplacée par une valeur de substitution |
| Espace de la session | volume `w-<id>` (Azure Files, PVC) | fichiers de la mission, conversation, `HOME` de l'agent | groupe de la session (10000), partagé par l'agent et la porte |
| État git | volume `g-<id>`, 0700 | historique local de la porte | monté par la porte seule |

La porte et OpenCode sont **deux conteneurs sans root** du même pod (Kubernetes) ou de la même app
(Container Apps). L'agent prend l'image de la couche (`Dockerfile`, cible `myskills` ou `bmad`) ; la porte
prend la même image sur Kubernetes (compte fixé par `securityContext`), son image `Dockerfile.porte` sur
Container Apps (`gate_image`). La porte écrit le lancement d'OpenCode (`launch.json`) dans un dossier
partagé (`AGENT_LAUNCH`), que `agent_entry.py` lit dans le conteneur de l'agent. Une session par
utilisateur et par mission ; plusieurs personnes travaillent sur une mission chacune dans sa session
et sur sa branche.

## Niveau 3 : composants du hub

![Composants du hub](c4/composants/hub.png)

| Composant | Code | Responsabilité |
| --- | --- | --- |
| Aiguillage | `Handler.dispatch` | hôte du hub (accueil, connexion) ou hôte `s-<id>` (entrée, relais) ; tout autre hôte : 404 |
| Connexion GitLab | `lib/oauth.py` (`GitLabLogin`, `Signer`), `Hub.who` | OAuth avec state et PKCE, connexion en mémoire (`login_hours`), cookie `__Host-msk` signé |
| Accueil et formulaires | `home`, `open_session`, `publish_session`, `stop_session`, `delete_session`, `lib/hub_pages.py` | pages HTML (CSP stricte, gabarit et styles dans `hub_pages`), même origine et jeton anti-CSRF sur chaque POST |
| Droits et découverte | `lib/access.py`, `lib/discovery.py` | missions par topic avec le jeton de l'utilisateur ; rôle Reporter pour voir, Developer pour ouvrir, lu avec le jeton `read_api` du hub |
| Nouvelle mission | `lib/creation.py`, `lib/couches.py` | projet privé, squelette de la couche, topics, Maintainer ; jeton de groupe ; défait tout en cas d'échec |
| Entrée | `ticket`, `take_ticket`, `session` | ticket à usage unique (60 s) échangé sur l'hôte de la session contre un cookie `__Host-msk_s` lié à (session, utilisateur) |
| Relais | `lib/relay.py`, `Handler.relay` | requêtes et SSE en flux, cookie du hub retiré, signature `X-Myskills-Signature` (HMAC de l'heure, de la méthode et du chemin, 60 s), page d'attente |
| Synchro | `Hub.synchro`, `prepare`, `refresh`, `gate` | `POST /_gate/synchro` (empreinte du corps dans le chemin) avec jeton chiffré par la clé de la session (`relay.seal`), nom, courriel ; `GET /_gate/etat` |
| Contrôle périodique | `Hub.sweep`, `sweeper` | rétention, droits retirés, veille des sessions inactives (Kubernetes) |
| Backend des sessions | `lib/backends.py` (interface, `StaticBackend`), `lib/aca_sessions.py`, `lib/k8s_sessions.py` | ressources d'une session, réveil, veille, suppression ; secrets dérivés de `HUB_SECRET` |

Journal : une ligne JSON par événement (`audit`), sans contenu ni secret.

## Niveau 3 : composants de la porte

![Composants de la porte](c4/composants/porte.png)

| Composant | Code | Responsabilité |
| --- | --- | --- |
| Contrôle de signature | `Gate.handle_any`, `relay.verify` | 401 sans signature valide (seul `/_gate/sante` y échappe, pour la sonde) |
| Filtre OpenCode | `lib/opencode_routes.py`, `Gate.allowed` | 403 pour terminal, shell, appairage, identifiants, écriture de fichiers ou de configuration, chemins hors de l'espace, permissions élargies |
| Relais OpenCode | `relay.forward`, `opencode_page`, `last_chat` | mot de passe Basic ajouté ; CSP des pages d'OpenCode limitée à l'origine de la session (`page_csp`) ; boutons Photos, Déposer, Déconnecter injectés ; entrée sur la dernière conversation |
| Événements de fichiers | `lib/arbre.py` | événements `filesystem.changed` ajoutés au flux `/api/event` (git status toutes les `WATCH_SECONDS`) |
| Fichiers et dépôt | `lib/fichiers.py`, `static/` | page des fichiers en lecture seule, dépôt de documents nouveaux seulement ; liens symboliques jamais suivis |
| Photos d'étape | `lib/photos.py` | commits nommés, demandes de l'agent (`MYSKILLS_PHOTO_INBOX`), retour par un nouveau commit |
| Historique git | `lib/repo.py` (`Repo`, `state_unsafe`, `own_state`) | copie, commits automatiques (`QUIET_SECONDS`, `AUTOSAVE_SECONDS`, arrêt), fusion, push, branche de secours ; jeton déchiffré (`relay.unseal`) le temps de l'appel ; config et crochets git coupés, état git refusé s'il n'est plus à la porte |
| Lanceur | `launch`, `lib/gardes.py` (`guard`, `give`, `guards_intact`), `install_skills`, `apply_layer`, `apply_telemetry` | gardes de la config projet d'OpenCode, skills et règles de la couche dans `OPENCODE_CONFIG_DIR` (lecture seule pour l'agent), configuration d'OpenCode réécrite vers le relais LLM, `launch.json` pour l'agent, conversation de démarrage ou de reprise ; gardes remises si l'agent les retire |
| Relais LLM | `lib/llm_relay.py`, 127.0.0.1:8081 | ajoute la clé du modèle ; ne laisse passer que l'API du fournisseur, les modèles déclarés et les outils de l'agent (recherche web, exécution de code, MCP du fournisseur refusés) ; `LLM_RELAY=0` le coupe |

## Interactions clés

Numérotées dans l'ordre d'une vie de session. Les noms suivent les schémas C4 ; « signé » veut dire
signé HMAC avec la clé de la session.

### 1. Connexion par GitLab

Le jeton OAuth (portées `read_api write_repository`) reste dans la mémoire du hub ; il sert à lister les missions et à publier. Un redémarrage du hub oublie les connexions : chacun se reconnecte, les sessions continuent.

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

Image : [`interactions/01-connexion.png`](interactions/01-connexion.png)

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

Image : [`interactions/02-nouvelle-mission.png`](interactions/02-nouvelle-mission.png)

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
    participant pf as ACA ou Kubernetes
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

Image : [`interactions/03-ouverture.png`](interactions/03-ouverture.png)

### 4. Entrer dans une session existante

Chaque entrée lance une publication : la branche GitLab rattrape le travail de la visite précédente.

```mermaid
---
title: "Entrer dans une session existante (reprise)"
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
  box Session
    participant porte as Porte (uid 10002)
    participant oc as Agent OpenCode (uid 10001)
  end
  u->>hub: GET /entrer/<id> (bouton Reprendre)
  hub->>gl: mission connue et rôle Developer
  hub-->>u: 303 vers /_hub/entrer?ticket
  u->>hub: échange du ticket, cookie de session
  hub-)porte: POST /_gate/synchro (jeton) : publie ce que la visite précédente a laissé
  porte->>gl: fetch, fusion si la branche a avancé, push
  u->>hub: GET / sur l'hôte de la session
  hub->>porte: relaie, signé HMAC
  porte->>oc: GET /api/session : dernière conversation de la mission
  alt aucune conversation dans cette session
    porte->>oc: conversation de reprise : l'agent fait le point (une fois par session)
  else conversation trouvée
    Note over porte: entree.js ouvre cette conversation, panneau des fichiers
  end
  porte-->>u: page d'OpenCode, boutons Photos, Déposer, Déconnecter injectés
  Note over u,hub: cookie de session expiré (session_cookie_minutes) : retour par /entrer/<id>, droits GitLab revérifiés
```

Image : [`interactions/04-entree-reprise.png`](interactions/04-entree-reprise.png)

### 5. Un tour avec l'agent et les appels de modèles

OpenCode appelle les modèles par le relais LLM de la porte, avec une clé de substitution ; la porte ajoute la vraie clé et filtre l'appel. Les commits automatiques restent locaux ; rien ne part sans l'utilisateur.

```mermaid
---
title: "Un tour avec l'agent : relais, filtre, appels de modèles par la porte, commit local"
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
  box Tiers
    participant llm as LiteLLM ou Foundry
  end
  u->>hub: POST /api/session/<id>/prompt (cookie de session)
  Note over hub: cookie vérifié, cookie du hub retiré
  hub->>porte: relaie, X-Myskills-Signature HMAC (heure, méthode, chemin)
  Note over porte: signature (401 sinon) puis filtre OpenCode : terminal, shell, config, chemins hors espace refusés (403)
  porte->>oc: relaie, mot de passe Basic ajouté
  loop tant que l'agent travaille (sous-agents au modèle de leur niveau)
    oc->>porte: appel de modèle au relais LLM 127.0.0.1:8081, clé de substitution
    Note over porte: relais : API du fournisseur, modèle déclaré, outils de l'agent seulement (web, code, MCP du fournisseur refusés)
    porte->>llm: appel avec la vraie clé, en-têtes de télémétrie facultatifs
    llm-->>porte: réponse en flux
    porte-->>oc: réponse en flux
    oc->>oc: outils : lecture, écriture dans l'espace, uv run des skills
  end
  oc-)porte: événements en flux /api/event (SSE)
  porte-)u: flux relayé par le hub, avec filesystem.changed ajoutés par la porte
  Note over porte: fichiers calmes depuis QUIET_SECONDS (20 s) : commit local dans l'état git, rien sur le réseau
  opt télémétrie Lens activée
    oc-)porte: trace du tour (/v1/traces seulement)
    porte-)llm: trace avec la clé (contenu compris)
  end
```

Image : [`interactions/05-tour-agent.png`](interactions/05-tour-agent.png)

### 6. Déposer un document

```mermaid
---
title: "Déposer un document dans la mission"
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
  u->>hub: bouton Déposer : GET /_myskills/fichiers (onglet à part)
  hub->>porte: relaie, signé
  porte-->>u: page des fichiers (bibliothèques de l'image, CSP sans script tiers)
  u->>hub: PUT /_myskills/api/depot?nom&dossier (X-Myskills-Depot, même origine)
  hub->>porte: relaie, signé
  Note over porte: extension admise, UPLOAD_MAX_MB, fichier nouveau seulement, dossier des documents de mission.json
  porte->>porte: écrit le fichier dans l'espace (fichier temporaire puis renommage, aucun lien suivi), lisible par l'agent
  porte-->>u: 201 chemin, phrase à écrire à l'agent
  porte-)u: filesystem.changed : le fichier apparaît dans le panneau d'OpenCode
  u->>oc: « convertis le document déposé… » (schéma 5)
```

Image : [`interactions/06-depot.png`](interactions/06-depot.png)

### 7. Publier vers GitLab

Les commits portent le nom de l'utilisateur et GitLab vérifie ses droits au push : son journal d'audit le nomme. `main` est protégée : les sessions ne poussent que sur leur branche.

```mermaid
---
title: "Publier vers GitLab"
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
    participant gl as GitLab
  end
  u->>hub: POST /sessions/<id>/publier (message facultatif, CSRF)
  Note over hub: jeton OAuth du propriétaire chiffré avec la clé de la session (relay.seal), jamais en clair sur le réseau interne
  hub->>porte: POST /_gate/synchro?h=sha256(corps) (HMAC , jeton chiffré, nom, courriel, message)
  porte->>porte: commit des changements, au nom de l'utilisateur
  porte->>gl: git fetch session/<utilisateur> (jeton déchiffré en mémoire, crochets et config git coupés)
  alt la branche a avancé (IDE local)
    porte->>porte: fusion
  else conflit
    porte->>gl: push vers session/<utilisateur>-secours-<date>, rien n'est écrasé
  else sinon
    porte->>gl: git push session/<utilisateur>
  end
  gl-->>porte: droits vérifiés au push, journal d'audit au nom de l'utilisateur
  porte-->>hub: état : publiée le…, changements restants, erreur
  hub-->>u: accueil mis à jour
  Note over u,gl: aussi à chaque entrée, à Déconnecter, à Arrêter et avant Supprimer, la MR se fusionne dans GitLab par une personne
```

Image : [`interactions/07-publication.png`](interactions/07-publication.png)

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
    porte-->>u: fichiers changés (filesystem.changed), phrase à écrire à l'agent
  end
  Note over porte,oc: l'historique n'est jamais réécrit : un retour se défait, la conversation n'est pas remise en arrière
```

Image : [`interactions/08-photos.png`](interactions/08-photos.png)

### 9. Déconnecter, veille et réveil

Sur Container Apps, la plateforme réveille l'app à la première requête relayée ; sur Kubernetes, le hub remet la réplique à 1.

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
    participant pf as ACA ou Kubernetes
  end
  u->>hub: POST /_hub/quitter (bouton Déconnecter, X-Myskills-Quitter)
  hub->>porte: synchro : publication (schéma 7)
  alt Kubernetes
    hub->>pf: replicas 0 (aussi après idle_minutes sans requête, ou bouton Arrêter)
  else Container Apps
    Note over pf: min_replicas 0 : la plateforme met l'app à zéro sans requête
  end
  pf-)porte: SIGTERM : la porte fait le commit « arrêt de la session », l'agent s'arrête
  hub-->>u: cookie de session oublié, retour à l'accueil
  Note over pf: volumes w-<id> et g-<id> gardés : fichiers, commits locaux, conversation
  u->>hub: plus tard : Reprendre (schéma 4)
  alt Kubernetes
    hub->>pf: replicas 1 (upstream)
  else Container Apps
    hub->>pf: première requête : la plateforme démarre l'app
  end
  hub-->>u: page d'attente rechargée tant que la porte ne répond pas
  pf-)porte: démarre, espace repris tel quel, sans GitLab
```

Image : [`interactions/09-veille-reveil.png`](interactions/09-veille-reveil.png)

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
    participant pf as ACA ou Kubernetes
  end
  loop toutes les sweep_minutes (10)
    hub->>pf: liste des sessions (étiquettes : propriétaire, mission, dernier usage)
    alt inutilisée depuis retention_days (21 j)
      hub->>pf: supprime app ou Deployment et volumes, publié ou non
    else sinon
      hub->>gl: rôle Developer du propriétaire (jeton read_api)
      opt droit retiré
        Note over hub: entrée coupée tout de suite (403), session gardée
      end
    end
    opt Kubernetes, sans requête depuis idle_minutes
      hub->>pf: replicas 0
    end
  end
```

Image : [`interactions/10-controle.png`](interactions/10-controle.png)

## Déploiement

### Azure Container Apps (backend `aca`)

Une app par session (conteneurs porte et agent, chacun avec le compte de son image : Container Apps n'a
pas de `securityContext`) dans un environnement en VNet, ingress interne, sortie filtrée par NSG vers
GitLab, le LLM et Azure ; deux partages Azure Files par session. Les requêtes DNS passent par le DNS
d'Azure, que le NSG ne filtre pas : une politique de sécurité DNS d'Azure sur le VNet ne répond qu'aux noms
utiles (infrastructure, hors du hub). Le hub crée et supprime ces
ressources avec son identité managée. Configuration : `hub.example.json`.

```mermaid
---
title: "Déploiement sur Azure Container Apps"
---
flowchart LR
  subgraph g1["Environnement Container Apps (VNet, NSG)"]
    hub["App hub (ingress externe, identité managée)"]
  end
  subgraph g2["App s-ID par session, même environnement (0 à 1 réplique)"]
    porte["Conteneur porte (gate_image, compte porte)"]
    agent["Conteneur agent (image de la couche, compte myskills)"]
  end
  subgraph g3["Compte de stockage"]
    w[("Azure Files w-ID (uid 10001, groupe 10000)")]
    g[("Azure Files g-ID (porte seule, 0700)")]
  end
  u(["Navigateur"])
  arm["Azure Resource Manager"]
  dns["DNS Azure (politique de sécurité DNS)"]
  gl["GitLab"]
  llm["LiteLLM ou Foundry"]
  u -->|"HTTPS hub et *.sessions"| hub
  hub -->|"HTTP interne signé HMAC"| porte
  hub -->|"apps, partages, stockages"| arm
  hub -->|"OAuth, API"| gl
  porte -->|"localhost"| agent
  porte -->|"monte"| g
  porte -->|"monte"| w
  agent -->|"monte"| w
  porte -->|"git HTTPS"| gl
  porte -->|"HTTPS, clé"| llm
  porte -->|"noms autorisés seulement"| dns
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef person fill:#fef3c7,stroke:#b45309,color:#1f2937
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class w,g db
  class arm,dns,gl,llm external
  class u person
  class hub,porte,agent system
```

### Kubernetes (backend `kubernetes`, chart Helm)

Par session : Secret, deux PVC, Deployment à une réplique (`Recreate`) et Service interne. Pod sans
root, sans capacité ni jeton de compte de service, volumes au groupe 10000 (`fsGroup`) ; sans DNS : les
adresses de GitLab et des modèles sont dans `/etc/hosts` (`sessions.hostAliases`, `dnsPolicy: None`).
NetworkPolicy : une session n'est joignable que par le hub et ne sort que vers GitLab et les modèles.
Le compte de service du hub crée et supprime ces objets sans pouvoir lire les Secrets.

```mermaid
---
title: "Déploiement sur Kubernetes (chart Helm)"
---
flowchart LR
  subgraph g1["Namespace du hub"]
    ing["Ingress hub.host et *.sessionsDomain"]
    hub["Deployment hub (compte de service, Role)"]
    sec[("Secret de session")]
    w[("PVC w-ID 5 Gio (fsGroup 10000)")]
    g[("PVC g-ID 1 Gio (porte seule)")]
    pre["DaemonSet prepull"]
  end
  subgraph g2["Pod s-ID du namespace, sans root ni DNS (hostAliases)"]
    porte["Conteneur porte (uid 10002)"]
    agent["Conteneur agent (uid 10001)"]
  end
  u(["Navigateur"])
  api["API Kubernetes"]
  gl["GitLab"]
  llm["LiteLLM ou Foundry"]
  u -->|"HTTPS"| ing
  ing -->|"tout le trafic"| hub
  hub -->|"HTTP signé HMAC"| porte
  hub -->|"crée, met à l'échelle, supprime"| api
  hub -->|"OAuth, API"| gl
  porte -->|"localhost"| agent
  porte -->|"lit"| sec
  porte -->|"monte"| g
  porte -->|"monte"| w
  agent -->|"monte"| w
  porte -->|"git HTTPS"| gl
  porte -->|"HTTPS, clé"| llm
  pre -.->|"précharge l'image"| agent
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef person fill:#fef3c7,stroke:#b45309,color:#1f2937
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class sec,w,g db
  class api,gl,llm external
  class u person
  class ing,hub,porte,agent,pre system
```

En dev local, `dev/compose.yaml` remplace GitLab et le LLM par des simulés et le backend par `static`
(une session déjà lancée par couche) ; `dev/k8s/` installe le chart sur un cluster local.

## Sécurité de la session

Après l'audit de sécurité de décembre 2026 (PR #181, #186 à #190) :

- **Sans root** : porte (uid 10002) et agent (uid 10001) en deux conteneurs ; seule la porte monte l'état
  git et tient la clé de la session. Python, outils et dépôt de l'image appartiennent à root : la porte et
  l'agent ne peuvent que les lire. L'ancienne session à un conteneur (porte root) reste possible
  (`root_gate` sur Kubernetes, sans `gate_image` sur Container Apps), à éviter.
- **Clé du modèle dans la porte** : relais LLM (127.0.0.1:8081), qui refuse les outils exécutés par le
  fournisseur ; l'agent n'a qu'une valeur de substitution.
- **Jeton GitLab chiffré** entre le hub et la porte avec la clé de la session ; jamais écrit, jamais chez
  l'agent.
- **Gardes de la configuration d'OpenCode** (`opencode.json`, `.opencode/` du projet) remises à chaque
  tour de sauvegarde automatique ; **liens symboliques** de l'agent jamais suivis par la porte.
- **CSP** des pages d'OpenCode limitée à l'origine de la session : une image Markdown d'une réponse ne
  fait plus sortir de contenu vers un hôte tiers.
- **Sans DNS** : `hostAliases` sur Kubernetes, politique de sécurité DNS d'Azure sur Container Apps.

```mermaid
---
title: "Une session : deux conteneurs sans root"
---
flowchart TD
  subgraph g1["Session sans root"]
    porte["Conteneur porte, uid 10002 : signature, filtre, état git, relais LLM"]
    agent["Conteneur agent, uid 10001 : agent_entry.py, OpenCode et skills"]
    lanc[("Dossier de lancement (launch.json, écrit par la porte)")]
    w[("Espace w-ID (groupe 10000)")]
    g[("État git g-ID (porte seule)")]
    gardes["Gardes OpenCode : montages en lecture seule dans l'agent"]
  end
  hub["Hub"]
  gl["GitLab"]
  llm["LiteLLM ou Foundry"]
  hub -->|"HTTP signé, jeton chiffré"| porte
  porte -->|"écrit"| lanc
  agent -->|"lit"| lanc
  porte -->|"127.0.0.1:4096, mot de passe"| agent
  agent -->|"modèles par 127.0.0.1:8081, sans clé"| porte
  porte -->|"HTTPS, clé"| llm
  porte -->|"git, jeton en mémoire"| gl
  porte -->|"historique"| g
  porte -->|"commits, dépôts"| w
  agent -->|"lit, écrit"| w
  classDef alert fill:#fee2e2,stroke:#b91c1c,color:#1f2937
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class gardes alert
  class lanc,w,g db
  class gl,llm external
  class hub,porte,agent system
```

Image : [`deploiement/session.png`](deploiement/session.png)
