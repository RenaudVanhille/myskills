# Architecture des missions à distance (modèle C4)

Documentation de l'architecture de `deploy/remote-mission/` selon le [modèle C4](https://c4model.com) :
contexte, conteneurs, composants du hub et de la porte des sessions, puis les interactions clés en
schémas de séquence et le déploiement sur Kubernetes (AKS privé ou cluster existant). Elle décrit **l'état de
`main`**.

Les sources et les rendus sont dans `deploy/remote-mission/docs/`, à côté du code :

| Dossier | Contenu | Source | Rendus |
| --- | --- | --- | --- |
| `c4/ensemble/` | niveaux 1 et 2 | `modele.json` (skill `c4-architecture`) → `model.c4` LikeC4 | `contexte.png`, `conteneurs.png`, `.drawio` |
| `c4/composants/` | niveau 3 : hub et porte | `modele.json` → `model.c4` | `hub.png`, `porte.png`, `.drawio` |
| `interactions/` | 10 schémas de séquence | `NN-nom.json` (skill `mermaid-diagram`) → `.mmd` | `NN-nom.png` |
| `deploiement/` | AKS privé, Kubernetes, une session | `nom.json` → `.mmd` | `nom.png` |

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
mêmes éléments ; un changement d'élément se fait dans les deux. Les blocs Mermaid de ces pages sont
recopiés des `.mmd` ; pour Confluence, Word ou PowerPoint, prendre les PNG (ou les `.drawio` du C4).

## Niveau 1 : contexte

![Contexte](../../../deploy/remote-mission/docs/c4/ensemble/contexte.png)

- **Membre de la mission** : se connecte au hub avec son compte GitLab, ouvre la session d'une mission
  et travaille avec l'agent dans OpenCode web, sans rien installer. Il relit et fusionne la branche
  `session/<utilisateur>` dans GitLab (MR), comme les autres membres.
- **GitLab** : identité (OAuth, SSO de l'entreprise), droits (rôle sur le projet de la mission), dépôts
  des missions, découverte par topic, création des nouvelles missions.
- **LiteLLM ou Azure AI Foundry** : seuls fournisseurs de modèles des sessions ; seules les sessions les
  appellent.
- **Kubernetes (AKS privé ou existant)** : exécute le hub et un Deployment par session, avec ses deux
  volumes persistants ; le hub les pilote par l'API du cluster.
- **Administrateur** : installe le hub (OpenTofu ou Helm), les images, les secrets et les quotas.

## Niveau 2 : conteneurs

![Conteneurs](../../../deploy/remote-mission/docs/c4/ensemble/conteneurs.png)

| Conteneur | Technologie | Rôle | Données et secrets |
| --- | --- | --- | --- |
| Hub | Python, `hub_server.py`, image `Dockerfile.service` | seul point exposé : connexion, accueil, cycle de vie des sessions, relais de `s-<id>.<sessions_domain>` | connexions et jetons OAuth, chiffrés dans son volume ; `HUB_SECRET`, `HUB_GITLAB_SECRET`, `GITLAB_ACCESS_TOKEN`, `GITLAB_CREATE_TOKEN` facultatif ; état des sessions = étiquettes des Deployments |
| Porte de la session | Python, `session_entry.py`, conteneur uid 10002 | vérifie chaque requête du hub, filtre OpenCode, relaie les appels de modèles, tient l'historique git, copie et publie | clé de session (dérivée de `HUB_SECRET`), clé du modèle, jeton GitLab chiffré, déchiffré le temps d'un appel, jamais écrit |
| OpenCode web et agent | OpenCode 2.4.3 lancé par `agent_entry.py`, conteneur uid 10001 | interface web (127.0.0.1, mot de passe) et agent ; skills et scripts de la couche par `uv run` | aucun secret : clé du modèle remplacée par une valeur de substitution |
| Espace de la session | volume `w-<id>` (PVC) | fichiers de la mission, conversation, `HOME` de l'agent | groupe de la session (10000), partagé par l'agent et la porte |
| État git | volume `g-<id>`, 0700 | historique local de la porte | monté par la porte seule |

La porte et OpenCode sont **deux conteneurs sans root** du même pod. L'agent prend l'image de la
couche (`Dockerfile`, cible `myskills` ou `bmad`) ; la porte prend la même image (compte fixé par
`securityContext`). La porte écrit le lancement d'OpenCode (`launch.json`) dans un dossier
partagé (`AGENT_LAUNCH`), que `agent_entry.py` lit dans le conteneur de l'agent. Une session par
utilisateur et par mission ; plusieurs personnes travaillent sur une mission chacune dans sa session
et sur sa branche.

## Niveau 3 : composants du hub

![Composants du hub](../../../deploy/remote-mission/docs/c4/composants/hub.png)

| Composant | Code | Responsabilité |
| --- | --- | --- |
| Aiguillage | `ROUTES`, `Handler.dispatch` | hôte du hub (accueil, connexion) ou hôte `s-<id>` (entrée, relais) ; tout autre hôte : 404 |
| Connexion GitLab | `lib/oauth.py` (`GitLabLogin`, `Signer`), `Hub.who` | OAuth avec state et PKCE, connexion de `login_hours`, cookie `__Host-msk` signé |
| Pages | `lib/pages/commun.py`, `lib/hub_pages.py`, `Handler.form` | base de toutes les pages (réponses, CSP stricte, bandeau), gabarit et fragments HTML ; même origine et jeton anti-CSRF sur chaque POST |
| Accueil | `lib/pages/accueil.py`, `lib/pages/cartes.py` | missions, recherche, carte de chaque session |
| Droits et découverte | `lib/access.py`, `lib/discovery.py` | missions par topic avec le jeton de l'utilisateur ; rôle Reporter pour voir, Developer pour ouvrir, lu avec le jeton `read_api` du hub |
| Nouvelle mission | `lib/pages/nouvelle.py`, `lib/creation.py`, `lib/couches.py` | projet privé, squelette de la couche, topics, Maintainer ; jeton de groupe ; défait tout en cas d'échec |
| Mission éphémère, suites | `lib/pages/suites.py`, `ephemeral_mission`, `Repo.create` | session sans projet ni jeton GitLab : [règles](../exploitation/missions-ephemeres.md) |
| Actions sur une session | `lib/pages/actions.py`, `lib/operations.py` | ouvrir, publier, arrêter, supprimer en tâche de fond, une à la fois par session |
| Relecteurs, commentaires, passations | `lib/pages/equipe.py`, `lib/relecteurs.py`, `lib/passations.py` | invitations et passations gardées dans le volume du hub ; les commentaires restent chez la porte |
| Administration | `lib/pages/occupation.py`, `lib/administration.py` | occupation et mise en pause pour `hub.admins`, sans le contenu des missions |
| Deux exemplaires | `lib/bail.py`, `lib/memoire.py`, `lib/ecriture.py` | bail Kubernetes : un seul actif ; connexions et état repris, chiffrés ; fichiers écrits d'un coup |
| Mesures | `lib/mesures.py` | `/metrics` pour Prometheus, port à part |
| Avancement, coûts | `lib/avancement.py`, `lib/budget.py` | étape de chaque mission ; clé LiteLLM et budget par session, facultatifs |
| Sorties | `lib/pages/sorties.py`, `lib/egress.py`, `egress_proxy.py` | domaines ouverts par mission, relais de sortie facultatif : [règles](../exploitation/securite.md#sorties-par-nom-de-domaine-relais-de-sortie) |
| Entrée | `ticket`, `take_ticket`, `session` | ticket à usage unique (60 s) échangé sur l'hôte de la session contre un cookie `__Host-msk_s` lié à (session, utilisateur) |
| Relais | `lib/pages/hote.py`, `lib/relay.py` | requêtes et SSE en flux, cookie du hub retiré, signature `X-Myskills-Signature` (HMAC de l'heure, de la méthode et du chemin, 60 s), page d'attente (`lib/demarrage.py`) |
| Synchro | `Hub.synchro`, `prepare`, `refresh`, `gate` | `POST /_gate/synchro` (empreinte du corps dans le chemin) avec jeton chiffré par la clé de la session (`relay.seal`), nom, courriel ; `GET /_gate/etat` |
| Contrôle périodique | `Hub.sweep`, `sweeper` | rétention, droits retirés, veille des sessions inactives |
| Backend des sessions | `lib/backends.py` (interface, `StaticBackend`), `lib/k8s_sessions.py` | ressources d'une session, réveil, veille, suppression ; secrets dérivés de `HUB_SECRET` |

Journal : une ligne JSON par événement (`audit`), sans contenu ni secret.

## Niveau 3 : composants de la porte

![Composants de la porte](../../../deploy/remote-mission/docs/c4/composants/porte.png)

| Composant | Code | Responsabilité |
| --- | --- | --- |
| Contrôle de signature | `Gate.handle_any`, `relay.verify` | 401 sans signature valide (seul `/_gate/sante` y échappe, pour la sonde) |
| Filtre OpenCode | `lib/opencode_routes.py`, `Gate.allowed` | 403 pour terminal, shell, appairage, identifiants, écriture de fichiers ou de configuration, chemins hors de l'espace, permissions élargies |
| Relais OpenCode | `relay.forward`, `opencode_page`, `last_chat` | mot de passe Basic ajouté ; CSP des pages d'OpenCode limitée à l'origine de la session (`page_csp`) ; boutons Relire, Photos, Déposer, Déconnecter injectés ; entrée sur la dernière conversation |
| Événements de fichiers | `lib/arbre.py` | événements `filesystem.changed` ajoutés au flux `/api/event` (git status toutes les `WATCH_SECONDS`) |
| Fichiers et dépôt | `lib/fichiers.py`, `lib/vault_nav.py`, `lib/vault_notes.py`, `lib/vault_graphe.py`, `static/` | page des fichiers en lecture seule, vault navigable, notes par type et recherche dans leur texte, liens d'une note et cartes Obsidian dessinés, dépôt de documents nouveaux seulement ; liens symboliques jamais suivis |
| Archives | `lib/projet.py`, `lib/livrables.py` | zip de tous les fichiers du dernier enregistrement, ou des seuls livrables validés |
| Commentaires, conversation | `lib/commentaires.py`, `lib/lecture.py` | remarques des relecteurs, transmises à l'agent par le propriétaire seulement ; conversation en lecture ou en Markdown |
| Messages à l'agent | `lib/messages.py`, `Gate.tell` | boutons « Prévenir l'agent » : la page dit de quoi il s'agit, la porte vérifie et écrit le texte |
| Relecture d'une étape | `lib/revue.py`, `Gate.review` | étapes en revue et livrables soumis ; « Valider » ou « Demander une correction » transmis à l'agent, liés à l'empreinte de ce que la page a montré |
| Recherche web | `lib/recherche_web.py` | fiche relue par l'utilisateur, envoyée par la porte, jamais par l'agent |
| Photos d'étape | `lib/photos.py` | commits nommés, demandes de l'agent (`MYSKILLS_PHOTO_INBOX`), retour par un nouveau commit |
| Historique git | `lib/repo.py` (`Repo`, `state_unsafe`, `own_state`) | copie, commits automatiques (`QUIET_SECONDS`, `AUTOSAVE_SECONDS`, arrêt), fusion, push, branche de secours ; jeton déchiffré (`relay.unseal`) le temps de l'appel ; config et crochets git coupés, état git refusé s'il n'est plus à la porte |
| Lanceur | `launch`, `lib/gardes.py` (`guard`, `give`, `guards_intact`), `install_skills`, `apply_layer`, `apply_telemetry` (`lib/telemetrie.py`) | gardes de la config projet d'OpenCode, skills et règles de la couche dans `OPENCODE_CONFIG_DIR` (lecture seule pour l'agent), configuration d'OpenCode réécrite vers le relais LLM, `launch.json` pour l'agent, conversation de démarrage ou de reprise ; gardes remises si l'agent les retire |
| Relais LLM | `lib/llm_relay.py`, 127.0.0.1:8081 | ajoute la clé du modèle ; ne laisse passer que l'API du fournisseur, les modèles déclarés et les outils de l'agent (recherche web, exécution de code, MCP du fournisseur refusés) ; `LLM_RELAY=0` le coupe |

## Suite

- Interactions clés : [connexion, création, ouverture](interactions-connexion.md) ;
  [entrer, l'agent, déposer, publier](interactions-session.md) ;
  [photos, veille, contrôle](interactions-veille.md)
- [Déploiement](deploiement.md)
- [Sécurité de la session](securite-session.md)
