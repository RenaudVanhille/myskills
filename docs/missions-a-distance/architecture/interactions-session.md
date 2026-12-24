# Interactions : entrer, l'agent, déposer, publier

Schémas de séquence 4 à 7. [Architecture](README.md).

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
  porte-->>u: page d'OpenCode, boutons Relire, Photos, Déposer, Déconnecter injectés
  Note over u,hub: cookie renouvelé en cours d'usage, sinon retour par /entrer/<id>, droits GitLab revérifiés
```

Image : [`interactions/04-entree-reprise.png`](../../../deploy/remote-mission/docs/interactions/04-entree-reprise.png)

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

Image : [`interactions/05-tour-agent.png`](../../../deploy/remote-mission/docs/interactions/05-tour-agent.png)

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
  porte-->>u: 201 chemin, message proposé
  porte-)u: filesystem.changed : le fichier apparaît dans le panneau d'OpenCode
  u->>hub: « Prévenir l'agent » : POST /_myskills/api/message (type, chemins)
  hub->>porte: relaie, signé
  porte->>oc: écrit le message (documents vérifiés) dans la dernière conversation (409 si l'agent travaille)
```

Image : [`interactions/06-depot.png`](../../../deploy/remote-mission/docs/interactions/06-depot.png)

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

Image : [`interactions/07-publication.png`](../../../deploy/remote-mission/docs/interactions/07-publication.png)
