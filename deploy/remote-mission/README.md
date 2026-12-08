# Déployer les missions à distance (hub GitLab, Azure Container Apps ou Kubernetes)

Les missions myskills menées à distance : une mission vit dans son dépôt GitLab ; l'utilisateur se
connecte au hub avec son compte GitLab, ouvre sa session de la mission et travaille avec l'agent dans
OpenCode web, comme en local, sans rien installer. Ce n'est pas un skill (aucun agent ne s'en sert) :
c'est un service et son déploiement, gardés hors de `skills/`, donc jamais copiés par
`install.py sync` sur les postes ni dans les sessions.

| Fichier | Rôle |
| --- | --- |
| `service/` | le hub (`hub_server.py`), la porte des sessions (`session_entry.py`), backends `static`, `aca` et `kubernetes` derrière une interface commune (`lib/backends.py`), `contract.json` |
| `Dockerfile` | images des sessions : base commune (OpenCode, porte de la session) et une cible par couche (`myskills`, lourde, par défaut ; `bmad`, légère) |
| `layers/` | couches des sessions : un manifeste par méthode (`layers/<id>/layer.json`, schéma `layers/layer.schema.json`) |
| `Dockerfile.service` | image du hub : Python et les scripts (légère) |
| `chart/` | chart Helm : hub, sessions (RBAC, quota, préchargement), NetworkPolicy ; un objet Kubernetes par fichier de `templates/` (vérifié par les tests) |
| `dev/` | dev local docker-compose : GitLab simulé, hub, une session par méthode (myskills, BMAD), LLM simulé ; `dev/k8s/` : même chose sur un cluster local |
| `infra/aca/` | infrastructure Container Apps en OpenTofu (`*.tf`, `exemple.tfvars.json`, `backend.example.hcl`, tests de plan dans `tests/`) : réseaux, NSG, DNS, registre, stockage, identités, hub et relais de sortie ; état géré par GitLab, chiffré par OpenTofu |
| `.gitlab-ci.yml`, `ci/` | pipeline GitLab : vérifications, images (kaniko, `ci/kaniko.sh`, registre GitLab et ACR existant), déploiement sur Azure Container Apps (OpenTofu, Entra ID par id_token) ou Kubernetes (Helm) : section « Déployer depuis GitLab CI » |
| `hub.example.json` | configuration du hub sur Azure Container Apps ; le chart génère la sienne |
| `docs/` | architecture au modèle C4 (contexte, conteneurs, composants du hub et de la porte), séquences des interactions clés, déploiement : [docs/README.md](docs/README.md) |

## Fonctionnement

Le hub (`service/scripts/hub_server.py`) est le seul point exposé : connexion GitLab, page d'accueil, sessions réservées à leur propriétaire. Chaque
session a sa propre adresse, `https://s-<identifiant>.<sessions_domain>`, que le hub relaie vers l'interface
de la session (interface web d'OpenCode 2.x, `opencode serve`, en lecture seule : les corrections passent
par le chat, les retouches manuelles par GitLab ou un IDE local). Trois backends : `static` (une interface déjà lancée : dev local, tests), `aca` (une app Azure
Container Apps par session) et `kubernetes` (un Deployment par session, chart Helm), créées et
supprimées par le hub. Ils ont la même interface (`lib/backends.py`) : le hub ne lit que leurs capacités
déclarées (`can_sleep`, `can_set_egress`) ; ajouter une plateforme, c'est une classe et une ligne de
`backends.KINDS`, sans toucher au hub.

```mermaid
flowchart LR
  U[Navigateur] -->|hub.url : connexion, accueil| H[Hub<br>hub_server.py]
  U -->|s-ID.sessions_domain : cookie de session| H
  H <-->|OAuth PKCE, droits read_api| G[(GitLab)]
  H -->|ARM, identité managée,<br>ou API du cluster :<br>sessions et volumes| A[Azure Container Apps<br>ou Kubernetes]
  H -->|requêtes signées HMAC<br>publication : jeton de l'utilisateur| P
  subgraph S[Session : une app par utilisateur et par mission]
    P[Conteneur porte<br>session_entry.py, uid 10002] -->|127.0.0.1, mot de passe| O[Conteneur agent<br>OpenCode, uid 10001]
    P --- GS[(Volume g-ID<br>état git, porte seule)]
    O --- W[(Volume w-ID<br>mission, conversation)]
  end
  P -->|clone, fusion, push<br>avec le jeton de l'appel| G
  O -->|clé virtuelle| L[LiteLLM ou Foundry]
```

- **Connexion** : application OAuth GitLab (portées `read_api write_repository`, retour
  `<hub.url>/oauth/callback`), avec state et PKCE. Les missions affichées sont lues avec le jeton de
  l'utilisateur (rôle de lecture au moins). Le jeton reste en mémoire du hub, le temps de la connexion
  (`login_hours`, au plus sa durée de vie GitLab) ; après un redémarrage du hub, chacun se reconnecte.
- **Ouverture** : droit d'écriture vérifié (`access.write_level`), une session par utilisateur et par mission ;
  la page d'accueil montre qui d'autre a une session ouverte sur la mission.
- **Entrée** : ticket à usage unique valable 60 s, échangé sur l'hôte de la session contre un cookie signé,
  propre à cet hôte (`__Host-`), lié à la session et à l'utilisateur, valable `session_cookie_minutes`.
  À son expiration, le hub revérifie les droits GitLab avant d'en donner un autre. Chaque entrée lance aussi
  une publication (ci-dessous) : la branche GitLab rattrape le travail laissé par la visite précédente.
- **Relais** : chaque requête de l'hôte de session est vérifiée puis relayée en flux (SSE compris). Le cookie
  du hub est retiré et la requête signée avec la clé de la session (`X-Myskills-Signature` : HMAC de l'heure,
  de la méthode et du chemin, 60 s). Pendant la création ou le réveil d'une session, une page d'attente se
  recharge toute seule (sans script) et montre les étapes réelles (`lib/demarrage.py`) avec la durée écoulée :
  démarrage du conteneur (le hub, tant que la porte ne répond pas), puis, servies par la porte, copie de la
  mission ou reprise de l'espace, skills et méthode, OpenCode, conversation de démarrage.
- **Panneau des fichiers** : à la première entrée, la conversation s'ouvre avec le panneau latéral
  d'OpenCode sur l'arborescence de la mission ; un fichier s'y lit en lecture seule, Markdown, tableaux et
  schémas Mermaid mis en forme. OpenCode ne signale de lui-même que les fichiers ouverts dans un onglet :
  la porte ajoute au flux `/api/event` qu'elle relaie un événement `filesystem.changed` pour chaque
  fichier déposé, écrit, changé ou supprimé (git status, toutes les `WATCH_SECONDS`), et l'arborescence se
  met à jour sans recharger la page (`lib/arbre.py`).
- **Photos, Déposer et Déconnecter** : trois boutons ajoutés en haut à droite d'OpenCode par la porte.
  Déconnecter publie le travail, arrête la session (veille sur Kubernetes ; sur Container Apps, la
  plateforme la met à zéro sans requête), oublie son cookie et revient à l'accueil du hub (`POST
  /_hub/quitter`, traité par le hub : en-tête du bouton, même origine) ; l'espace est gardé, la session
  redémarre à l'entrée. Déposer ouvre la page des fichiers de la mission (`/_myskills/fichiers`, onglet à
  part), qui montre aussi les fichiers : Markdown mis en forme (propriétés,
  callouts et liens `[[...]]` d'Obsidian, images), schémas Mermaid, images, PDF, texte ; le vault se
  parcourt comme dans Obsidian (`lib/vault_nav.py`) : rétroliens sous chaque note, et un `Tableaux.base`
  écrit par myskills s'affiche en tableaux calculés sur les notes de son dossier (filtres de type et de
  propriété, tri par rang d'énumération ; une autre forme montre le texte du fichier) ; lecture seule,
  contenu assaini (DOMPurify, Mermaid en mode strict, CSP sans script tiers), fichiers et dossiers cachés
  et liens symboliques exclus. Déposer : glisser-déposer vers le dossier des documents de la mission
  (`documents` de mission.json), fichier nouveau seulement (jamais d'écrasement), extensions de
  documents, images, audio et vidéo, `UPLOAD_MAX_MB` (50 Mo) ; la page donne la phrase à écrire à
  l'agent. Bibliothèques (marked, DOMPurify, Mermaid) épinglées dans l'image (`VIEWER_LIBS`), lues par
  la porte au démarrage, comme ses pages : l'agent ne peut pas les modifier.
- **Livrables validés** (`lib/livrables.py`) : bouton de la page des fichiers, aussi pour un relecteur. Il
  télécharge une archive zip (`GET /_myskills/api/livrables`) des fichiers des étapes validées de chaque
  workflow de la mission, dans la version validée : empreinte gardée par journal.py, fichier changé depuis
  repris du dernier commit où il l'avait, sinon écarté. Tout est lu dans l'historique git de la porte au
  dernier enregistrement, jamais sur le système de fichiers (un lien posé par l'agent ne mène nulle part) ;
  rien n'est écrit dans la mission. Un `LISEZMOI.md` range les fichiers par workflow et étape et nomme les
  écartés. Archive faite en mémoire, 200 Mo au plus. Sans passer par GitLab.
- **Photos d'étape** (`lib/photos.py`) : une photo garde l'état de toute la mission pour y revenir en cas de
  problème. C'est un commit de l'historique de la porte (pied `Myskills-Photo`, vide si rien n'a changé,
  publié vers GitLab comme les autres). Elle est prise par « Prendre une photo » (bouton Photos, page des
  fichiers, nom donné par l'utilisateur), à chaque étape validée (journal.py) et quand l'utilisateur la
  demande dans la conversation (`mission.py photo --name NOM`, skill mission-workspace). La mission n'a pas
  de `.git` dans une session : le script dépose une demande dans `MYSKILLS_PHOTO_INBOX` (dans le HOME de
  l'agent), que la porte lit sans suivre de lien et transforme en commit dans les `WATCH_SECONDS`.
  « Revenir à cette photo » (confirmé) garde d'abord l'état courant, remet les fichiers suivis comme dans
  la photo et fait un commit « retour » : l'historique n'est jamais réécrit, un retour se défait. Refusé
  tant que l'agent travaille (`GET /api/session/active` d'OpenCode) ; la conversation n'est pas remise en
  arrière, la page donne la phrase à écrire à l'agent.
- **Relecteurs invités** (`lib/relecteurs.py`, `lib/lecture.py`) : le propriétaire d'une session invite,
  depuis sa carte (bouton Relecteurs), un utilisateur GitLab qui peut voir la mission (`read_level`), et le
  retire quand il veut (dix au plus ; la session supprimée ou expirée emporte ses invitations, gardées par
  le hub dans `_hub_relecteurs.json` de son dossier de travail). Le relecteur trouve la session sous « À
  relire » et la suit (`/suivre/ID`) : cookie de rôle lecteur, invitation et droit de lecture revus à chaque
  requête. Il ne voit que la conversation en texte (`/_myskills/lecture`, page sans script ni formulaire,
  rechargée toute seule) et les fichiers de la mission, sans dépôt ni photo ; jamais l'interface d'OpenCode,
  il ne peut pas écrire à l'agent. Le hub ne relaie pour lui que des lectures (GET) d'une liste fermée et
  pose l'en-tête `X-Myskills-Role` (celui du navigateur est retiré), que la porte vérifie à son tour. Il
  n'entre pas dans le dernier usage de la session ni ne retarde sa mise en veille.
- **Publier** : bouton de la page d'accueil, et à chaque entrée. Le hub appelle la porte
  (`POST /_gate/synchro`, signé, corps couvert par son empreinte) avec le jeton GitLab de l'utilisateur, son
  nom et son courriel : les commits portent son nom, GitLab vérifie ses droits au push et son journal
  d'audit le nomme. La page d'accueil montre l'état : publiée le…, N changements non publiés, publication en
  échec (raison), conflit (branche de secours).
  Un champ facultatif à côté du bouton donne le message du commit (une ligne, 200 caractères) ; vide, ou
  sans changement à valider, le commit garde « session : publication ». Le journal du hub note qu'un
  message a été donné, jamais son contenu.
  Le bouton ouvre aussi la demande de fusion GitLab de la branche de la session vers la branche de base de
  la mission (ou la met à jour si elle existe), titrée par ce message, sinon « Session de <nom> » : la porte
  pousse avec les options de push de GitLab (`merge_request.create`, `merge_request.target`), sans autre droit
  que `write_repository` ni suppression de la branche à la fusion. Le lien « Demande de fusion !N » s'affiche
  sur la carte de la session. Une branche de secours vise la branche de la session. Un serveur sans options de
  push reçoit le push simple ; `hub.merge_requests: false` coupe la demande.
- **Avancement** (`lib/avancement.py`) : sous chaque mission, la page d'accueil donne une ligne par workflow
  (trois au plus) : « Avant-vente · Solutioning · étape 5 sur 9, Architecture cible : en attente de
  validation », ou à reprendre, en cours, à démarrer, terminé, avec les étapes menées en parallèle. Pour la
  session de l'utilisateur, la porte le lit au dernier commit de son dépôt (git, jamais le système de
  fichiers : un lien posé par l'agent ne mène nulle part), donc le travail en cours même non publié ; pour
  les autres missions, le hub lit `mission.json` et les `workflow.json` de la branche principale dans
  GitLab avec le jeton de l'utilisateur (gardé deux minutes). Texte borné et échappé, revérifié par le hub ;
  `hub.progress: false` le coupe.
- **Supprimer** : bouton de la page d'accueil. Si du travail n'est pas publié (ou si l'état est inconnu), une
  page avertit « le travail non publié sur GitLab sera perdu » et demande de confirmer. La suppression
  efface l'app et ses deux partages.
- **Rétention** : une session inutilisée depuis `retention_days` (21 jours par défaut, dernier usage noté au
  plus une fois par heure) est supprimée avec son espace, publié ou non : trois semaines suffisent pour
  publier.
- **Droits retirés** : toutes les `sweep_minutes` (10 par défaut), le hub revérifie le droit d'écriture de
  chaque propriétaire ; pour celui qui l'a perdu, l'entrée est coupée tout de suite (la session reste, sans
  accès, jusqu'à sa rétention ou sa suppression par un administrateur).
- **Formulaires** : même origine et jeton anti-CSRF. **Journal** : une ligne JSON par connexion, ouverture,
  entrée, publication, refus, suppression, expiration, révocation, sans contenu ni secret.

### Une session (`session_entry.py`, image `Dockerfile`)

- **Espace persistant** : deux volumes gardés quand le conteneur s'arrête (Azure Files sur `aca`, PVC sur
  `kubernetes`, volumes Docker en dev) : `WORKSPACE` (fichiers de la mission, conversation et configuration d'OpenCode, à l'agent)
  et `GIT_STATE` (historique git, à la porte seule). La session peut s'endormir (`min_replicas` 0) ou être
  redéployée : au retour de l'utilisateur, fichiers, commits locaux et conversation sont là, sans GitLab.
- **Copie** : la première fois seulement, la mission est clonée avec le jeton de l'utilisateur passé par le
  hub dans l'appel de publication ; la branche `session/<utilisateur>` est reprise de GitLab ou créée depuis
  la branche de départ (`MISSION_BASE`).
- **Porte** : refuse toute requête sans signature valide du hub (401) ; une autre session de l'environnement,
  qui n'a pas la clé, ne peut rien lire. Elle ajoute ensuite le mot de passe d'OpenCode, qui n'écoute que
  sur 127.0.0.1. Elle refuse (403, `lib/opencode_routes.py`, journal `refus_opencode`) ce qui sortirait de la
  mission ou la modifierait sans l'agent : terminal, commandes shell, appairage et tunnel, identifiants et
  intégrations, écriture de fichiers ou de configuration, initialisation d'un dépôt git, dossier ou fichier
  hors de l'espace (paramètres, en-têtes, pièces jointes `file:`), règles de permission élargies.
- **Agent isolé, sans root** : porte et agent tournent dans deux conteneurs du même pod, sous deux comptes
  de l'image (`porte`, uid 10002 ; `myskills`, uid 10001) et le groupe de la session (10000) pour l'espace.
  Seule la porte a la clé de la session, le jeton de l'appel en cours et l'état git (volume que le
  conteneur de l'agent ne monte pas). Elle écrit le lancement d'OpenCode (commande, dossier, variables)
  dans un dossier partagé, à elle seule, et `agent_entry.py` le lance dans le conteneur de l'agent
  (`AGENT_LAUNCH`). La porte ignore la configuration système et globale de git, coupe les crochets et refuse
  un état git qui n'est plus à elle : rien de ce que l'agent écrit ne s'exécute quand elle valide et pousse.
  Une garde de la configuration du projet retirée par l'agent est remise au tour suivant de la sauvegarde
  automatique. L'ancienne session à un conteneur (porte en root qui change de compte, `AGENT_USER`) reste
  possible (`root_gate` sur Kubernetes, sans `gate_image` sur Container Apps), à éviter.
- **Clé du modèle dans la porte** : OpenCode appelle le modèle par le relais LLM de la porte
  (`127.0.0.1:8081`, `lib/llm_relay.py`), qui ajoute la clé (LiteLLM, Azure AI Foundry) ; l'agent n'en reçoit
  qu'une valeur de substitution. Le relais ne laisse passer que l'API du modèle, les modèles déclarés et les
  outils de l'agent : recherche ou lecture web, exécution de code et MCP du fournisseur sont refusés (ils
  feraient sortir la mission par le modèle). `LLM_RELAY=0` le coupe.
- **Commits locaux** : dès que les fichiers ne bougent plus depuis `QUIET_SECONDS` (20 s : une réponse de
  l'agent donne un commit), au plus tard `AUTOSAVE_SECONDS` (300 s) après le premier changement, et à
  l'arrêt (SIGTERM). Rien ne part sur le réseau sans l'utilisateur.
- **Publication** : seulement à l'appel du hub, donc l'utilisateur présent. La porte valide, récupère la
  branche GitLab, fusionne si elle a avancé (IDE local) et pousse avec le jeton de l'appel. En cas de
  conflit, le travail part sur `session/<utilisateur>-secours-<date>` sans rien écraser, et les publications
  suivantes y vont. Le jeton n'est jamais écrit sur disque ni donné à l'agent. Il part chiffré avec la clé de
  la session (`relay.seal` : flux HMAC-SHA256 et contrôle), jamais en clair sur le réseau interne entre le hub
  et la session ; une session créée avant ce chiffrement (sans l'étiquette `sealed`) le reçoit encore en clair.

### Backend `aca`

Environnement Container Apps en VNet, sortie filtrée par NSG (GitLab, LLM, Azure seulement), sessions en
ingress interne. Container Apps n'a pas de `securityContext` : chaque conteneur prend le compte de son
image, d'où une image de la porte (`gate_image`, construite par `Dockerfile.porte` depuis l'image de la
session, compte `porte`) à côté de celle de l'agent (`image`), et une par couche (`layers.<id>.gate_image`).
La porte prend `gate_cpu` et `gate_memory` (0,25 vCPU et 0,5 Gi) sur `cpu` et `memory`. Le hub crée par
session deux partages Azure Files (`w-<id>` pour l'espace, monté pour l'uid 10001 et le groupe 10000, droits
0770/0660 ; `g-<id>` pour l'état git, monté pour la porte seule, droits 0700/0600), leurs stockages dans
l'environnement et l'app `s-<id>`, étiquetée `myskills=session`, `sid`, `owner`, `mission`, `created`,
`last_used` : ces étiquettes font foi, le hub n'a pas d'autre état. Les partages sont chiffrés au repos par
Azure (clés gérées par Microsoft) et supprimés avec l'app. La clé de la session et le mot de passe
d'OpenCode sont dérivés de `HUB_SECRET` et passés comme secrets de l'app, comme les secrets du LLM
(`session_secrets`). Aucun jeton git dans l'app : la session ne parle à GitLab qu'avec le jeton que lui passe
le hub à chaque publication. Le hub appelle Azure Resource Manager avec son identité managée : rôle
personnalisé limité à ce qu'il appelle (`infra/aca/platform.tf`), pas Contributeur.

Sorties DNS : Container Apps résout par le DNS d'Azure (168.63.129.16), que le NSG ne filtre pas, et une
requête DNS peut porter un extrait de la mission. À poser sur le VNet de l'environnement : une politique de
sécurité DNS d'Azure (DNS security policy) qui ne répond qu'aux noms de GitLab, des modèles et d'Azure
(registre, stockage) et bloque le reste. Cette politique relève de l'infrastructure, pas du hub : `infra/aca/network.tf` la pose.

Configuration d'exemple : `hub.example.json`.

### Infrastructure en OpenTofu (`infra/aca/`)

Le module [OpenTofu](https://opentofu.org) (1.11 ou plus) crée tout l'environnement dans un groupe de ressources, à
l'identique à chaque déploiement. Fournisseurs `azurerm` et `azapi` épinglés à une version exacte ; `azapi` sert à la
politique de sécurité DNS (absente d'`azurerm`) et aux apps du hub et du relais (seul `hub.json` est monté, et les
secrets passent en écriture seule, sans être gardés dans l'état).

- **Réseau des sessions et du hub** : un environnement Container Apps (profil Consumption) dans un sous-réseau
  délégué. Son NSG laisse sortir vers le sous-réseau lui-même, les liens privés, le relais, GitLab et les modèles
  (`gitlab_cidrs`, `llm_cidrs`, port 443), et vers la plateforme (images de Microsoft, Entra ID, ARM). Le reste du
  réseau et Internet sont refusés.
- **DNS** : une politique de sécurité DNS sur ce réseau. `allowed_domains` et les domaines d'Azure se résolvent, tout
  autre nom est bloqué (`dns_default_action`). `Alert` sert seulement à diagnostiquer un premier déploiement.
- **Registre et stockage** : par liens privés seulement. Registre Premium sans compte admin, poussée limitée à
  `registry_allowed_ips`. Compte Azure Files sans accès public. Une session ne peut donc écrire ni dans le compte ni
  dans le registre d'un tiers.
- **Journaux** : envoyés par la plateforme (diagnostics vers Log Analytics), sans sortie du sous-réseau.
- **Relais de sortie** : dans un réseau à part, appairé, hors de la politique DNS (il résout les domaines de chaque
  mission). Environnement interne, ingress TCP. Son NSG l'empêche de joindre le réseau des sessions et ne le laisse
  sortir qu'en 443.
- **Identités** : celle du hub porte un rôle personnalisé (apps, stockages de l'environnement, partages, clés du
  compte, étiquettes, attribution de l'identité de tirage). L'identité de tirage n'a que `AcrPull`.
- **Hub et relais** : `hub.json` leur est remis en secret monté (`/etc/myskills/hub.json`). C'est `hub_config`,
  complété par l'environnement, le stockage, les identités, le registre et l'adresse du relais. Les secrets viennent
  de `hub_secrets` et `egress_secret`.

- **État** : géré par GitLab (backend `http` de l'API d'état Terraform de GitLab, avec verrou et versions), **chiffré
  par OpenTofu** avant l'envoi (AES-GCM, clé RSA dans un Key Vault, fournisseur `azure_vault`) : il contient des
  secrets (clés du compte Azure Files, valeurs sensibles), dont GitLab ne voit que le chiffré. Chiffrement imposé :
  sans la clé, OpenTofu refuse d'écrire un état ou un plan en clair. En CI, le job s'authentifie à GitLab par son
  jeton (`CI_JOB_TOKEN`) ; en local, par `TF_HTTP_PASSWORD` (jeton portée `api`, rôle Maintainer), jamais écrit dans
  `backend.hcl`.

Clé de chiffrement de l'état, une fois par abonnement (coffre hors du groupe des missions, pour survivre à un
`tofu destroy`) :

```bash
az group create -n rg-missions-etat -l francecentral
az keyvault create -g rg-missions-etat -n <coffre> --enable-rbac-authorization true --enable-purge-protection true
az keyvault key create --vault-name <coffre> -n etat-missions --kty RSA --size 4096
# à la personne ou à la CI qui déploie : « Key Vault Crypto User » sur le coffre
# (et les droits de créer le groupe des missions)
```

Déploiement :

```bash
cd infra/aca
cp backend.example.hcl backend.hcl                  # à remplir (ignoré par git) ; export TF_HTTP_PASSWORD=<jeton>
cp exemple.tfvars.json missions.tfvars.json         # à remplir, hors du dépôt (secrets ; ignoré par git)
tofu init -backend-config=backend.hcl -var-file=missions.tfvars.json   # la variable du coffre sert dès l'init
tofu apply -var-file=missions.tfvars.json -var deploy_apps=false
# pousser les images (hub, session, porte) vers la sortie registry_server, depuis une adresse de registry_allowed_ips
tofu apply -var-file=missions.tfvars.json
tofu output -raw hub_json > hub.json && uv run ../../service/scripts/hub_server.py check --config hub.json
```

**Fournisseurs** : `.terraform.lock.hcl` est écrit pour les paquets du registre OpenTofu (pour `hashicorp/*`, ce
sont ses propres builds, d'empreintes différentes de releases.hashicorp.com), sur linux, macOS et Windows. Changer
de version : modifier `versions.tf`, puis `tofu providers lock -platform=linux_amd64 -platform=linux_arm64
-platform=darwin_amd64 -platform=darwin_arm64 -platform=windows_amd64` et relire le diff en revue.

**Registre existant** : `existing_registry` (`{"name": ..., "resource_group_name": ...}`, ACR Premium) remplace
le registre créé par le module, par exemple l'ACR où la CI pousse les images. Le module y ajoute le lien privé des
sessions et le rôle `AcrPull` de l'identité de tirage, sans toucher à ses règles réseau : il faut donc, à qui
déploie, le droit d'attribuer un rôle sur ce registre et d'y approuver un lien privé. `registry_allowed_ips` ne
s'applique alors pas. Avec un registre existant, pas besoin du premier passage `deploy_apps=false` : les images y
sont avant le déploiement.

**Liste blanche d'adresses** : `hub_allowed_ips` (CIDR IPv4, 100 au plus) ne laisse joindre le hub, et donc les
sessions qu'il relaie, que depuis ces plages : restrictions d'IP de l'ingress du hub (Container Apps) et source de
la règle d'entrée du NSG, en double. Vide : tout Internet, l'accès reposant alors sur la connexion GitLab seule.

Ensuite, pointer le DNS du hub vers la sortie `hub_fqdn` et lancer la recette de sécurité (`recette.py`).
Le cas `mission-distance-infra-aca` lit le module, valide `hub.json` d'exemple et, si `tofu` est installé, lance
`tofu fmt -check`, `tofu validate` et `tofu test` (plans simulés de `tests/plan.tftest.hcl`, sans Azure : règles des
NSG, DNS, registre et stockage fermés, secrets hors du corps des apps, `hub.json` complété, variantes sans relais et
premier passage). Le module n'a pas encore été déployé sur Azure.

### Backend `kubernetes` (chart Helm)

Déploiement alternatif, sur un cluster existant. Par session, dans le namespace du hub : un Secret
(clé de la session et mot de passe d'OpenCode dérivés de `HUB_SECRET`), deux PVC (`w-<id>` 5 Gio,
`g-<id>` 1 Gio, classe de stockage chiffrée de préférence), un Deployment à une réplique (`Recreate`)
et un Service interne ; le Deployment, étiqueté `app=myskills-session` et annoté (propriétaire,
mission, dates), fait foi. Kubernetes ne met pas un Deployment à zéro tout seul : le hub endort une
session sans requête depuis `idle_minutes` (60) et la réveille à la requête suivante, derrière la page
d'attente. L'utilisateur peut aussi l'arrêter lui-même (bouton « Arrêter » de l'accueil) : le hub
publie son travail, met la réplique à zéro et garde l'espace. Le pod de session n'a ni jeton de compte de
service, ni root, ni capacité, ni élévation de privilèges : porte (uid 10002, `sessions.gateResources`) et
agent (uid 10001, `sessions.resources`) en deux conteneurs, volumes au groupe de la session (`fsGroup`
10000), état git dans `g-<id>/etat`, monté par la porte seule. Sessions sans DNS : une requête DNS peut porter
un extrait de la mission jusqu'à un serveur extérieur malgré la NetworkPolicy. Les adresses de GitLab et des
modèles vont donc dans `/etc/hosts` du pod (`sessions.hostAliases`, `dnsPolicy: None`). Le chart refuse une
NetworkPolicy sans elles, sauf `sessions.clusterDns: true` (à éviter).
NetworkPolicy : une session n'est joignable que par le hub, et ne sort que vers GitLab et les modèles.
Le compte de service du hub crée et supprime Deployments, Services, Secrets et PVC du namespace, sans
pouvoir lire les Secrets. Installation : section « Installer sur Kubernetes ».

### Secrets et commandes

Secrets, lus dans l'environnement du hub : `HUB_SECRET` (clé de signature, 32 caractères au moins),
`HUB_GITLAB_SECRET` (secret OAuth), `GITLAB_ACCESS_TOKEN` (jeton `read_api` d'un compte de service,
pour lire les droits) ; en `static`, la clé de la porte (`backend.key_env`) ; en `aca`, les secrets des
sessions (`session_secrets`) ; en `kubernetes`, les secrets des sessions restent dans leur Secret
(`session_secret`), que le hub ne lit pas. DNS et certificat wildcard pour `*.<sessions_domain>`, qui ne
doit pas contenir l'hôte du hub (`check` le refuse, comme http hors de la machine).

```bash
uv run deploy/remote-mission/service/scripts/hub_server.py check --config hub.json
uv run deploy/remote-mission/service/scripts/hub_server.py serve --config hub.json --host 0.0.0.0 --port 8780
```

## Dev local (docker-compose)

`dev/compose.yaml` lance le hub comme sur Azure, sans Azure ni GitLab : un GitLab simulé
(`dev/gitlab_simule.py` : connexion OAuth avec choix du compte, droits), le hub (backend `static`,
`dev/hub.json`), une session par méthode et le LLM simulé : `session` (image `--target myskills`, mission
`demo`) et `session-bmad` (image `--target bmad`, mission `demo-bmad`), chacune avec sa mission de
démonstration dans un dépôt nu qui tient lieu de GitLab.

```bash
cd deploy/remote-mission/dev
cp .env.example .env
docker compose up --build     # image des sessions longue à construire la première fois
```

1. Ouvrir http://hub.localhost:8780 (les navigateurs résolvent `*.localhost` vers la machine), se
   connecter et choisir un compte : `dev` ou `alice` (Maintainer), `lecteur` (lecture : voit la mission,
   ne peut pas ouvrir de session).
2. Ouvrir la session de la mission de démonstration : la session clone la mission, crée
   `session/dev` dans le dépôt nu et affiche OpenCode web sur `s-<id>.sessions.localhost:8780`. La
   mission BMAD de démonstration reçoit le projet BMAD à sa première ouverture (commit « méthode BMAD
   Method 7.1.0 installée ») et démarre sur le skill `bmad`.
3. Écrire à l'agent, revenir à l'accueil : « N changements non publiés », puis Publier. Supprimer avertit
   tant que du travail n'est pas publié.
4. `docker compose restart session` : l'espace (volumes `espace`, `etat-git`) est
   repris tel quel, comme une session réveillée sur Azure Files.

Une session déjà lancée par méthode (backend `static`, `upstream` de la couche dans `dev/hub.json`) : un
compte et une mission à la fois chacune. `docker compose up --build session-bmad hub` ne construit que la
petite image BMAD si l'image myskills est déjà là. Comptes du GitLab simulé :
`DEV_USERS` dans `.env`. Vérifié sans Docker (GitLab simulé, hub, porte, interface factice) : connexion,
copie, branche créée, relais, commit local, publication au nom d'Alice, refus de `lecteur`, reprise après
redémarrage de la session.

Variantes : un vrai LiteLLM (`LITELLM_BASE_URL`, `LITELLM_API_KEY` dans `.env`) ou Azure AI Foundry
(`LLM_PROVIDER=foundry`, `FOUNDRY_RESOURCE`, `ANTHROPIC_FOUNDRY_API_KEY` ; OpenCode prend alors
`opencode.foundry.json` et `models.foundry.json`).

## Dev local sur Kubernetes (`dev/k8s/`)

Le compose n'a qu'une session par méthode (backend `static`). Pour les vraies sessions (un pod et deux volumes par
session, mise en veille et bouton « Arrêter », suppression, plusieurs comptes et missions, « Nouvelle
mission »), le chart s'installe sur un
cluster local (Docker Desktop, Rancher Desktop, kind, k3d, minikube) avec `dev/k8s/values.yaml` :

```bash
bash deploy/remote-mission/dev/k8s/demarrer.sh              # images, secrets, simulés utiles, chart, port-forward
bash deploy/remote-mission/dev/k8s/demarrer.sh --detail     # idem, sortie complète de chaque construction
bash deploy/remote-mission/dev/k8s/demarrer.sh --silencieux # idem, constructions sans avancement
bash deploy/remote-mission/dev/k8s/demarrer.sh --relier     # port-forward seulement (après un redémarrage)
bash deploy/remote-mission/dev/k8s/demarrer.sh --supprimer
```

Le script annonce d'abord ce qu'il va faire (GitLab, modèles, simulés, images), puis numérote ses étapes avec le
temps écoulé. Chaque image affiche l'avancement de sa construction (vue en direct dans un terminal), puis sa
taille et ses durées de construction et de chargement dans le cluster ; un récapitulatif suit. En cas d'échec, il
nomme l'image et propose `--detail`. `BUILD_PROGRESS=plain|auto` choisit l'affichage de `docker build`.

Moteur : docker, ou podman (`CONTAINER_ENGINE=docker|podman`, dans le shell ou `.env` ; vide : docker s'il est
là et n'est pas un alias de podman, sinon podman). Avec podman, le cluster est kind (`KIND_EXPERIMENTAL_PROVIDER=podman`
posé), k3d ou minikube : les images, nommées `docker.io/myskills/...` (le nom que le kubelet cherche), lui sont
passées par une archive (`podman save`). Docker Desktop, Rancher Desktop et OrbStack lisent le démon Docker : refusés
avec podman. `podman build` n'a pas d'option d'affichage : sa sortie est toujours complète (`--silencieux` la coupe).

Puis http://hub.localhost:8780, comptes `dev`, `alice`, `bob` (Maintainer) et `lecteur` (Reporter).
« Nouvelle mission » propose les deux méthodes : `demarrer.sh` construit et charge aussi l'image
`myskills/session-bmad:dev` (`layers` de `values.yaml`), et le GitLab simulé garde le topic
`couche-<id>` de la mission créée.

- Pods : `gitlab-simule`, `llm-simule` (tient lieu de LiteLLM), le hub, puis un pod `s-<id>` par
  session, créé par le hub à l'ouverture avec ses deux PVC (`kubectl -n missions get pods,pvc -w`).
- `simules.yaml` : GitLab simulé (connexion, API, missions `archi/demo` et `avant-vente/ao-demo` en
  dépôts nus servis en HTTP avec le jeton de l'utilisateur, créés au premier démarrage par l'image des
  sessions) et LLM simulé, dans l'espace de noms `missions`.
- Le navigateur et le hub joignent le GitLab simulé à la même adresse, `gitlab.localhost:8929` : le
  navigateur par le port-forward du pod du hub, le hub par un alias d'hôte vers 127.0.0.1, et un
  relais (`relais_tcp.py`, conteneur ajouté au pod du hub) vers le service `gitlab-simule`.
- `values.yaml` : http et cookies non Secure, ni Ingress, ni NetworkPolicy, ni quota ; veille après
  5 minutes (`sessions.idleMinutes`) pour la voir : `kubectl -n missions get deploy -w` montre la
  réplique passer à 0, puis à 1 à la requête suivante.
- Le script refuse un contexte kubectl qui n'est pas un cluster local connu.
- Vrai GitLab, vrai LiteLLM ou Azure AI Foundry : `cp .env.example .env` dans `dev/k8s/` (ignoré par git) et
  le remplir (`ENV_FILE=chemin` pour un autre fichier) ; `demarrer.sh` le relit à chaque lancement (valeurs du
  chart et secrets `myskills-hub`, `myskills-session`). Seuls les services qu'il ne configure pas sont simulés :
  `GITLAB_URL` renseigné, pas de GitLab simulé (ni son relais ni son alias dans le pod du hub) ;
  `LITELLM_BASE_URL` (avec `LITELLM_API_KEY`, alias `LITELLM_MODELS`) ou `FOUNDRY_RESOURCE`, pas de LLM simulé.
  Les deux : l'image `dev-simules` n'est ni construite ni déployée. Un simulé devenu inutile est retiré ; les
  dépôts du GitLab simulé (PVC) sont gardés pour y revenir. Après un changement de fournisseur de modèles,
  supprimer les sessions déjà créées pour qu'elles repartent de la nouvelle configuration.

## Couches des sessions (myskills, BMAD...)

Une session = l'image de base (OpenCode, uv, git, porte de la session, aperçu des fichiers) + une
couche, la méthode de la mission. Chaque couche a un manifeste, `layers/<id>/layer.json` (schéma
`layers/layer.schema.json`), lu par la porte (couche de l'image, `SESSION_LAYER`) et par le hub :

| Champ | Rôle |
| --- | --- |
| `source` | provenance épinglée (nom, version, licence, adresse), relue avant d'ajouter ou de monter la couche |
| `skills` | `myskills` (`install.py sync`) ou `copy` (dossiers de skills de l'image, `exclude` pour en laisser de côté), copiés dans le dossier de configuration d'OpenCode de la porte, en lecture seule pour l'agent ; `project` : ceux commités dans la mission (la version du dépôt fait foi), projet type `seed` de l'image posé dans une mission qui n'a pas `marker` |
| `deny_skills` | skills refusés dans la session (règles `skill` d'OpenCode), même présents dans le dépôt |
| `rules` | consignes de la session (AGENTS.md d'OpenCode) |
| `shell` | commandes propres à la couche, en plus de la lecture commune (`layers/lecture.json`) ; tout le reste est refusé : la porte remplace les règles shell de la configuration montée |
| `kickoff` | agent et premier message (création, reprise) |
| `natures`, `skeleton` | natures proposées à la création et squelette du projet GitLab créé |

| Couche | Image | Contenu |
| --- | --- | --- |
| `myskills` | `--target myskills` (défaut), plusieurs Go | skills et agents de myskills, rendus, LibreOffice, OCR, Docling, Whisper |
| `bmad` | `--target bmad`, base + environ 20 Mo | la mission est un projet BMAD 7 (method et tea) : `.agents/skills` et `_bmad/` commités avec elle ; projet type BMAD 7.1.0 posé et commité à la première session d'une mission qui n'a pas `_bmad` (nom du projet GitLab dans `_bmad/config.toml`, échanges en français) ; le projet type ajoute `AGENTS.md` (règles de Karpathy) et le skill `ponytail`, sources épinglées dans `layers/bmad/projet/` ; démarrage par le skill `bmad` ; phases amont seulement, skills d'implémentation refusés |

Dans `hub.json`, `layers` donne l'image de chaque couche (`{"myskills": {}, "bmad": {"image": "..."}}`)
et `default_layer` celle des missions sans topic `couche-<id>` (défaut : myskills). Le formulaire
« Nouvelle mission » propose alors méthode et nature ; la mission créée porte le topic `couche-<id>`,
qui choisit l'image de ses sessions. Sans `layers` : myskills seule, comme avant. Ajouter une couche :
un dossier `layers/<id>/` (manifeste, consignes), une cible du `Dockerfile` qui pose `SESSION_LAYER`
et prépare tout hors ligne, puis son image dans `layers` de `hub.json` (chart : `layers`, `defaultLayer`).

## Images

```bash
docker build -f deploy/remote-mission/Dockerfile -t registry.exemple.local/myskills/session:0.2.0 .
docker build -f deploy/remote-mission/Dockerfile --target bmad -t registry.exemple.local/myskills/session-bmad:0.2.0 .
docker build -f deploy/remote-mission/Dockerfile.service -t registry.exemple.local/myskills/hub:0.2.0 .
# Container Apps seulement : images de la porte (compte porte), une par image de session.
docker build -f deploy/remote-mission/Dockerfile.porte --build-arg IMAGE=registry.exemple.local/myskills/session:0.2.0 \
  -t registry.exemple.local/myskills/session-porte:0.2.0 deploy/remote-mission
```

- **Hub** (`Dockerfile.service`) : Python, le hub et les bibliothèques partagées, quelques dizaines de Mo ;
  il redémarre en quelques secondes (connexions en mémoire : chacun se reconnecte).
- **Sessions** (`Dockerfile`) : plusieurs Go, tout ce que les skills utilisent, préparé à la construction
  pour qu'une session travaille hors ligne (`UV_OFFLINE`, `MYSKILLS_OFFLINE`, `HF_HUB_OFFLINE`). Pour
  l'alléger : PyTorch en version CPU, sans RapidOCR (interdit par AGENTS.md, écarté par `convert.py`), Chromium sans fenêtre seul (`--only-shell`), environnements uv liés à leur cache (liens physiques) plutôt que
  copiés, caches npm vidés, aucun `chown -R` qui recopierait une couche. Sur
  Kubernetes, le chart la précharge sur chaque nœud (DaemonSet `prepull`).

| Besoin | Dans l'image des sessions |
| --- | --- |
| Agent | OpenCode 2.x (`OPENCODE_VERSION`, licence MIT, binaire seul de `@opencode/cli-${OPENCODE_TARGET}`), skills et agents de myskills copiés à chaque démarrage dans un dossier de la porte en lecture seule pour l'agent (`OPENCODE_CONFIG_DIR`, à la place de `~/.config/opencode`, qui est dans son `HOME`) : un agent ne peut ni s'écrire une configuration ou un agent aux droits élargis, ni changer ceux de myskills. Configuration du projet : OpenCode 2.x lit `opencode.json`, `opencode.jsonc` et `.opencode/` de la mission et de ses dossiers parents malgré `OPENCODE_DISABLE_PROJECT_CONFIG` ; la porte les remplace par des gardes à root (vides, `.opencode/` en lecture seule dont seules les commandes sont gardées), dans un dossier de mission à root en 1777 : l'agent ne peut ni les changer, ni les renommer, ni les supprimer ; rien de cela n'est publié |
| Scripts | uv, Python 3.12, environnement de chaque script préparé (`uv sync --script`) |
| Schémas | draw.io Desktop (`DRAWIO_VERSION`) sous écran virtuel (xvfb), un seul Chromium sans fenêtre (la révision du Playwright de LikeC4, lancée par les scripts Python via `MYSKILLS_BROWSER`), Node.js et LikeC4 (avec Graphviz), paquets Mermaid et Excalidraw en cache |
| Extraction | Tesseract (fr, en), modèles Docling et Whisper préchargés depuis leurs sources épinglées (`doctor.py tout --prefetch`, empreintes vérifiées), Docling lui-même dans la version que `convert.py` lance par `uvx` (`DOCLING_VERSION`), avec PyTorch en version CPU (`UV_TORCH_BACKEND=cpu` : les nœuds n'ont pas de GPU, ni paquet NVIDIA/CUDA ni triton, environnement Docling de 5,9 Go à 1,5 Go ; la construction doit joindre `download.pytorch.org` et `download-r2.pytorch.org` ; la construction échoue si torch CUDA s'y trouve) : hors ligne, sans lui, la conversion se replie sur MarkItDown |
| Publication | LibreOffice sans interface, polices ; skill externe markdown-to-pptx si `MD2PPTX_REPO` est donné |
| Revue | graphify (skill externe) |

La construction finit par `doctor.py tout` : un outil absent y est signalé. Les caches (uv, modèles,
navigateur) sont hors du `HOME` de l'agent, qui est sur le volume de la session. Chromium et draw.io
tournent sans bac à sable (`MYSKILLS_NO_SANDBOX=1`) : la frontière est le conteneur de la session.

## Modèles : LiteLLM ou Azure AI Foundry

OpenCode est configuré avec un seul fournisseur (`opencode.json`, format 2.x : `policies` qui n'autorisent
que lui et refusent recherche web, intégrations et MCP, partage désactivé, ni mise à jour ni téléchargement
de modèles, `webfetch` refusé, shell limité aux scripts (`uv run`) et à la lecture : `ls`, `cat`, `head`, `tail`, `wc`, `grep`, `rg`, `find`,
`sort`, `cut`, `diff`, `stat`, `file`, `du`, `sed -n`, sans ce qui écrit, supprime ou lance une autre commande
(`find -exec`, `-delete`, `rg --pre`, `sort -o`...). Cette liste de lecture est commune aux agents de myskills, en
local comme en session (`READ_ALLOW` et `READ_DENY` de `scripts/agents_lib.py`, rendus dans `layers/lecture.json`
par `build.py`). Elle n'est pas une barrière de sécurité, `uv run` exécutant déjà n'importe quel script : les
barrières sont le compte sans root, les montages et le relais de sortie. OpenCode vérifie
chaque commande d'une ligne composée : `cat a; rm b` est refusée, sous-agents
imbriqués sur trois niveaux : `experimental.subagent_depth` 3, au lieu de 1 par défaut, pour
qu'orientation lance un workflow, qui lance l'agent d'une étape, qui confie un lot d'un autre niveau),
et le modèle de chaque niveau des agents de myskills dans `models.json` (`SKILLS_MODELS`), écrit dans
chaque agent (`model`). Les noms de `models.json` sont ceux des modèles déclarés dans `opencode.json`
(`fournisseur/modèle`). Le moteur de workflow lance l'agent d'une étape au modèle du niveau de l'étape
(`level` de la définition) : l'étape Documents est de niveau simple, donc Haiku ; l'agent
document-extractor confie la transcription par la vision à un sous-agent de niveau complexe. La porte écrit aussi les consignes de
la session dans `AGENTS.md` de ce dossier, lu par OpenCode pour chaque agent et sous-agent : scripts
par `uv run`, fichiers listés par les outils glob et grep (ripgrep est dans l'image : sans lui, OpenCode
veut le télécharger), documents binaires convertis par doc-to-markdown, format non couvert lu par un
court script Python de la bibliothèque standard (aucun paquet ne s'installe : PyPI n'est pas joignable). Le shell
n'admettant ni `rm` ni `mv`, un agent retire un fichier de la mission par `mission.py tidy --remove CHEMIN
--apply` (skill mission-workspace) : rangé dans `.historique/`, jamais mission.json, l'état d'un workflow ou
un livrable soumis au journal. Le chart les
génère dans une ConfigMap montée dans les sessions ; sur Container Apps, `session_env` les désigne
(`OPENCODE_CONFIG`).

- **LiteLLM** (défaut, hors du cluster ou de l'environnement) : clé virtuelle dédiée aux sessions,
  limitée aux modèles utiles, avec un budget (`/key/generate`), dans le Secret des sessions
  (`LITELLM_API_KEY`). Seules les sessions l'appellent ; côté LiteLLM, n'admettre que l'adresse de
  sortie du cluster ou de l'environnement, aucun callback de journalisation en ligne,
  `store_prompts_in_spend_logs: false`.
- **Télémétrie LiteLLM facultative** (tout désactivé par défaut, vers la passerelle LiteLLM des sessions
  seulement : même hôte que les appels de modèle, aucun nouveau flux ni règle réseau ; sans effet avec
  Foundry). Le hub pose `LLM_TELEMETRY` à la création de chaque session ; la porte en tire une copie de
  `opencode.json` (hors de l'espace, en lecture seule pour l'agent, `lib/telemetrie.py`). Une session
  déjà créée garde son réglage jusqu'à sa suppression. En dev local : `LLM_TELEMETRY` dans `.env`.
  - **Métadonnées** (`litellm.telemetry.enabled` dans le chart, `hub.backend.telemetry.litellm` dans
    `hub.json`) : trois en-têtes sur chaque appel, `x-litellm-session-id`, `x-litellm-tags` (`myskills`,
    `mission:<chemin>`, `tags`) et `x-litellm-spend-logs-metadata` (session, mission, utilisateur), rangés
    dans les journaux de dépenses : coût et usage par mission, session, personne. Aucun contenu en plus.
    Utilisateur : pseudonyme stable tiré de la clé du hub (`user: pseudonyme`, défaut), login GitLab
    (`identifiant`) ou rien (`aucun`).
  - **Traces [LiteLLM Lens](https://docs.litellm.ai/docs/proxy/lens)** (`litellm.telemetry.lens`,
    `hub.backend.telemetry.lens`) : le plugin OpenCode de Lens (`litellm-lens-opencode`, MIT, épinglé par
    commit dans l'image, `LENS_PLUGIN_COMMIT`) envoie une trace par tour à `LITELLM_BASE_URL/v1/traces`
    avec la clé des sessions (jamais écrite dans un fichier) : prompt, réponse, appels de modèle (jetons,
    coût facturé par la passerelle) et d'outils. **La trace contient le contenu des tours** (fichiers de la
    mission lus, sorties de commandes, jusqu'à `lensMaxContent` caractères par élément), gardé par Lens :
    à n'activer que si Lens est hébergé et protégé comme LiteLLM. Lens doit être activé sur la passerelle.
- **Coût et budget LLM par session** (facultatif, LiteLLM seulement : `hub.backend.budget`, `litellm.budget`
  dans le chart ; `lib/budget.py`) : à l'ouverture d'une session, le hub crée dans LiteLLM
  (`POST /key/generate`, clé d'administration `LITELLM_ADMIN_KEY` du hub) une clé virtuelle propre à la
  session, dérivée de la clé du hub (rien à stocker), avec un budget en dollars (`max_usd`, ou `budget_usd`
  d'une mission de la configuration ; remis à zéro tous les `duration` si donné) et les métadonnées de suivi
  (utilisateur pseudonymisé). La session la reçoit à la place de la clé partagée (`key_env`, défaut
  `LITELLM_API_KEY` : Secret de la session chargé en dernier en Kubernetes, secret de l'app en ACA) ; la porte
  la garde, l'agent ne la voit jamais. Une fois le budget atteint, LiteLLM refuse les appels : l'agent
  s'arrête, la carte de la session le dit. L'accueil montre le coût de chaque session et, sommé, celui de
  chaque mission (`GET /key/info`, gardé deux minutes). La clé est supprimée avec la session. Le hub joint
  LiteLLM (NetworkPolicy du hub vers `litellm.cidrs`) ; une session refuse de s'ouvrir si LiteLLM ne crée pas
  sa clé.
- **Azure AI Foundry** (`llm.provider: foundry` dans le chart) : API Anthropic de la ressource
  (`https://<ressource>.services.ai.azure.com/anthropic`), clé `ANTHROPIC_FOUNDRY_API_KEY` dans le Secret
  des sessions, noms des déploiements par niveau (`claude-haiku-5-5`, `claude-sonnet-5-5`,
  `claude-opus-5-5` par défaut), point de terminaison privé de préférence (`foundry.cidrs`).

## Qui accède à quelle mission

Les droits sont ceux du projet GitLab de la mission : le rôle de l'utilisateur connecté, groupes hérités
compris, lu avec le jeton `read_api` du hub (`access`).

| Moment | Rôle exigé (défaut) |
| --- | --- |
| Voir la mission sur l'accueil | Reporter (20, `read_level`) |
| Ouvrir une session, y entrer | Developer (30, `write_level`) |
| Suivre une session en relecteur invité | Reporter (20, `read_level`), revu à chaque requête |
| Toutes les `sweep_minutes` | Developer : sinon l'entrée est coupée |
| Publier | les droits de l'utilisateur, vérifiés par GitLab au push (son jeton) |
| Créer une mission (`creation`) | Developer (30, `creation.level`) sur un groupe de `creation.groups` |

Missions : déclarées dans `missions`, ou découvertes par topic GitLab (`discovery`, dans un groupe si
`group` est donné). Protéger `main` : les sessions ne poussent que sur `session/<utilisateur>` (ou une
branche de secours) ; la fusion se fait dans GitLab, par une personne.

**Nouvelle mission** (`creation`, avec `discovery`) : le bouton de l'accueil ouvre un formulaire (nom,
groupe, nature, description). Le hub revérifie le rôle de l'utilisateur sur le groupe, crée le projet
privé avec le topic des missions, y enregistre le squelette (`mission.py init`, skill
`mission-workspace`) en un commit sur `main`, fait de l'utilisateur un Maintainer, puis ouvre sa
session : la première entrée ouvre une conversation d'OpenCode où l'agent `orientation` a reçu le
formulaire (nom, nature, description) et présente la mission. Ensuite, chaque entrée mène à la dernière conversation de
la mission, panneau des fichiers ouvert ; une nouvelle session sur une mission existante s'ouvre sur
une conversation de reprise où l'agent fait le point (une fois par session). Un échec en route supprime le projet. Il crée avec un **jeton de groupe**
(`GITLAB_CREATE_TOKEN`, portée `api`, rôle Maintainer, créé sur le groupe des missions seulement) :
le jeton OAuth de l'utilisateur garde sa portée étroite, et le hub ne peut rien créer hors de ce
groupe. Chaque création ou refus est journalisé (`mission_creee`, `creation_refusee`).

## Sorties par nom de domaine (relais de sortie)

Par défaut, les sessions ne sortent que vers GitLab et les modèles, par leurs **adresses** (NetworkPolicy, NSG) :
il faut des adresses fixes, en pratique Private Link. Un service public (GitLab SaaS, un modèle, un registre)
change d'adresse derrière son CDN. La section `egress` de `hub.json` (`egress.enabled` dans le chart) ajoute une
**liste blanche explicite de domaines, réglée par mission** :

- **Relais de sortie** (`egress_proxy.py`, image du hub, Deployment à part) : seul composant qui résout les noms et
  joint Internet. Les sessions ne joignent que lui (et les adresses fixes restantes) et restent sans DNS. Pour chaque
  connexion (tunnel `CONNECT`, HTTPS seulement), il vérifie le **jeton signé** de la session, refuse un nom hors de
  ses domaines, une adresse IP en clair, un port hors `egress.ports`, une adresse non publique (privée, métadonnées
  `169.254.169.254` ; sauf celles de `egress.hosts`, fixées par l'administrateur), et coupe si le nom annoncé dans le
  TLS (SNI) n'est pas celui demandé ou s'il est chiffré (ECH). Il relaie sans déchiffrer et journalise session,
  mission, portée, domaine et volumes, jamais le contenu.
- **Catalogue du hub** (`egress.catalog`) : domaines admissibles, par entrée (`label`, `domains`, `scope`,
  `description`). Une mission ne peut jamais en sortir. `scope: agent` (défaut) ouvre l'entrée à la porte et aux
  scripts de l'agent ; `scope: porte`, à la porte seule. `check` refuse `*` et les jokers de premier niveau, et
  signale les domaines où l'on peut écrire (dépôts publics, stockage, partage), car chacun est un canal de sortie.
- **Choix par mission** : un **Maintainer** de la mission coche les entrées dans le hub (lien « Modifier » de la
  mission, ou formulaire « Nouvelle mission »), qui les écrit en **topics GitLab** `sortie-<id>` avec le jeton de
  création (`creation`). Sans `creation`, un mainteneur pose les topics dans GitLab. Missions déclarées :
  `missions.<nom>.egress`. Aucune par défaut. Le choix n'est **jamais dans le dépôt** de la mission, où l'agent
  écrit : l'usage local du projet reste libre.
- **Par session** : le hub remet deux jetons, signés avec `EGRESS_SECRET` (distinct de `HUB_SECRET`, que le relais
  ne connaît pas). Celui de la **porte** porte `egress.gate` (GitLab et modèles sans adresses fixes) et tout le
  choix de la mission ; celui de l'**agent**, les seules entrées de portée agent. La porte ne transmet jamais le
  sien à l'agent (`HTTPS_PROXY` de l'agent : son jeton, ou rien). `egress.direct` (NO_PROXY) : hôtes joints sans
  le relais. Quand le choix change, le hub renouvelle les jetons à l'entrée suivante dans la session, qui
  redémarre (`sorties_appliquees` au journal).

```json
"egress": {
  "proxy": "http://myskills-egress.myskills.svc.cluster.local:3128",
  "gate": ["gitlab.com", "ma-ressource.services.ai.azure.com"],
  "catalog": {
    "pypi": {"label": "Registre PyPI", "domains": ["pypi.org", "files.pythonhosted.org"]},
    "doc-azure": {"label": "Documentation Azure", "domains": ["learn.microsoft.com"], "scope": "porte"}
  }
}
```

Chart : `egress.enabled: true`, `egress.catalog`, secret `myskills-egress` (`EGRESS_SECRET`). GitLab et les modèles
dont les `cidrs` sont vides passent par le relais (`egress.gate` d'office) ; le hub joint alors GitLab sur Internet
(443, hors plages internes). Le relais a sa NetworkPolicy : entrée depuis les sessions, sortie vers le DNS et
Internet sur `egress.ports` hors plages internes (`egress.exceptCidrs`), plus les adresses de `egress.hosts`.

Container Apps : le relais est une app à part, dans un **sous-réseau distinct** de celui des sessions (le NSG ne
distingue pas deux apps du même environnement), avec un ingress **TCP** (le CONNECT ne passe pas par l'ingress HTTP)
sur une adresse interne fixe ; le NSG des sessions ne laisse sortir que vers lui, celui du relais vers Internet en 443.
`infra/aca/` le décrit (réseau appairé à part, adresse remplie dans `egress.proxy`).

Limite : un domaine permis reste un canal de sortie si l'on peut y écrire ; ne garder au catalogue que ce dont les
missions ont besoin. Les outils de l'agent qui ignorent `HTTPS_PROXY` (fetch de Node.js) ne sortent pas.

## Installer sur Kubernetes

Un namespace, une installation (le hub retrouve les sessions par leurs étiquettes dans son namespace).

1. **Application OAuth GitLab** (Admin > Applications, ou celle d'un groupe) : URI de redirection
   `https://<hub.host>/oauth/callback`, confidentielle, portées `read_api` et `write_repository`.
2. **Secrets**, créés à part (le chart ne fait que les nommer) :

   ```bash
   kubectl create namespace myskills
   # Pod Security Admission : baseline imposé, restricted signalé (le chart ne crée pas le namespace)
   kubectl label namespace myskills pod-security.kubernetes.io/enforce=baseline \
     pod-security.kubernetes.io/warn=restricted pod-security.kubernetes.io/audit=restricted
   kubectl -n myskills create secret generic myskills-hub \
     --from-literal=HUB_SECRET="$(openssl rand -hex 32)" \
     --from-literal=HUB_GITLAB_SECRET="<secret de l'application OAuth>" \
     --from-literal=GITLAB_ACCESS_TOKEN="<jeton read_api d'un compte de service>"
     # facultatif, « Nouvelle mission » : --from-literal=GITLAB_CREATE_TOKEN="<jeton du groupe des missions, api>"
   kubectl -n myskills create secret generic myskills-session \
     --from-literal=LITELLM_API_KEY="<clé virtuelle LiteLLM>"
   # egress.enabled (sorties par nom de domaine) : clé des jetons, distincte de HUB_SECRET
   kubectl -n myskills create secret generic myskills-egress --from-literal=EGRESS_SECRET="$(openssl rand -hex 32)"
   # llm.provider: foundry : ANTHROPIC_FOUNDRY_API_KEY="<clé de la ressource>" à la place de LITELLM_API_KEY
   # autorité interne, si GitLab ou LiteLLM en ont une : --set caSecret=autorite-interne
   kubectl -n myskills create secret generic autorite-interne --from-file=interne.crt
   # certificats : missions-tls (hub.host) et sessions-tls (wildcard *.<hub.sessionsDomain>)
   ```

3. **Valeurs** (`values.yaml` du chart, à copier) : `image`, `hubImage`, `gitlab.url`, `gitlab.cidrs`,
   `gitlab.discovery` (`group` obligatoire : sans lui, `check` refuse un hub hors de la machine), `gitlab.creation` (facultatif), `gitlab.oauthClientId`, `hub.host`, `hub.sessionsDomain`, `hub.ingress`,
   `litellm.*` (ou `llm.provider: foundry` et `foundry.*`), `sessions.storageClass`,
   `kubernetes.apiCidrs` (`kubectl get endpoints kubernetes`).
4. **Installation** :

   ```bash
   helm upgrade --install myskills deploy/remote-mission/chart -n myskills -f mes-valeurs.yaml
   ```

   Le chart crée : la ConfigMap du hub (`hub.json`, validée au démarrage) et celle des sessions
   (`opencode.json`, `models.json`), le compte de service du hub et son Role, un `ResourceQuota`
   (sessions éveillées, volumes gardés), le hub (Deployment, Service, Ingress pour son hôte et le
   wildcard des sessions), le préchargement de l'image des sessions, les NetworkPolicy et, avec
   `egress.enabled`, le relais de sortie (Deployment, Service, NetworkPolicy). DNS : l'hôte
   du hub et `*.<sessionsDomain>` vers le contrôleur d'Ingress.

Le contenu des missions reste dans les volumes des sessions : réserver aux administrateurs le droit de
lire les volumes et d'entrer dans les pods du namespace.

## Déployer depuis GitLab CI (`.gitlab-ci.yml`)

Dans le projet GitLab qui porte ce dépôt : Paramètres > CI/CD > Pipelines généraux > Fichier de configuration
CI/CD = `deploy/remote-mission/.gitlab-ci.yml`. La variable `DEPLOY_TARGET` (`azure` ou `kubernetes`) choisit la
cible ; vide, le pipeline vérifie seulement le chart et le module OpenTofu.

| Étape | Job | Quand |
| --- | --- | --- |
| vérifier | `verifier:chart` (`helm lint`, rendu), `verifier:opentofu` (`fmt`, `validate`, `test`) | changement du chart ou du module, ou cible choisie |
| images | `images` (hub, session, session-bmad, en parallèle) et, pour Azure, `images:porte` : `ci/kaniko.sh`, poussées vers `REGISTRY_IMAGE` (registre du projet GitLab par défaut) et, pour Azure, vers l'ACR existant `AZURE_ACR` | cible choisie, branche par défaut protégée (et tags protégés pour Kubernetes) |
| plan | `azure:plan` : `tofu plan`, plan chiffré gardé un jour | Azure, branche par défaut protégée |
| déployer | `azure:apply` (applique ce plan) ou `kubernetes:deploy` (`helm upgrade --install --wait`) | manuel, environnement GitLab `missions-azure` ou `missions-kubernetes` |

Les images sont construites par [kaniko](https://github.com/osscontainertools/kaniko) (suite maintenue du projet
de Google, archivé en 2025), sans démon Docker ni conteneur privilégié, une par job (journal complet de chaque
étape du Dockerfile, durée et empreinte à la fin). Couches en cache dans `<registre>/cache`. L'empreinte de chaque
image passe aux jobs suivants (rapport dotenv) : le déploiement tire `image:étiquette@sha256:...`, jamais une
étiquette seule, et `azure:plan` refuse une image myskills de `TOFU_VARS` qui n'a pas été construite par le
pipeline.

### Chaîne d'approvisionnement

| Risque | Parade |
| --- | --- |
| Image d'outil remplacée sous la même étiquette | images d'outils de la CI (`ALPINE_IMAGE`, `HELM_IMAGE`, `KANIKO_IMAGE`) et images de base des Dockerfiles épinglées par empreinte |
| Binaire téléchargé altéré | OpenTofu et kubectl vérifiés contre une empreinte écrite dans le pipeline (`TOFU_SHA256`, `KUBECTL_SHA256`), pas contre un fichier servi avec eux ; draw.io de même (`DRAWIO_SHA256`) ; uv copié de son image officielle épinglée, sans script d'installation |
| Fournisseur OpenTofu altéré | `tofu init -lockfile=readonly` : empreintes de `.terraform.lock.hcl` |
| Paquet tiré à sa dernière version | versions fixées dans le Dockerfile (LikeC4, graphify, OpenCode, BMAD...) |
| Image déployée différente de celle construite | déploiement par empreinte |
| Constructeur privilégié | kaniko, sans `privileged` ni socket Docker |

Mettre à jour un outil, c'est changer sa version **et** son empreinte, dans la même revue.

### Identifiants

Aucun secret Azure : une identité Entra ID (inscription d'application ou identité managée affectée par
l'utilisateur) construit, pousse vers l'ACR et déploie. Elle a un identifiant fédéré pour ce projet GitLab et la
branche par défaut (audience `api://AzureADTokenExchange`) : chaque job Azure reçoit un `id_token` GitLab, le
federated token, qu'il échange lui-même. OpenTofu par `ARM_USE_OIDC` et `ARM_OIDC_TOKEN` ; kaniko par son assistant
`acr-env` (`AZURE_FEDERATED_TOKEN`), qui obtient un jeton de l'ACR au moment de pousser : aucun mot de passe Azure
n'est écrit dans un fichier. L'`id_token` vit jusqu'au timeout du job, gardé au plus juste (2 h pour une image,
30 min pour OpenTofu) ; le jeton Entra ID obtenu vit environ une heure, celui de l'ACR environ 3 h. Entra ID doit pouvoir lire la découverte OIDC de GitLab
(`https://<gitlab>/.well-known/openid-configuration`).

Rôles de l'identité : `AcrPush` sur l'ACR existant (avec le droit d'y attribuer `AcrPull` et d'y approuver un lien
privé), « Key Vault Crypto User » sur le coffre, création
du groupe des missions et de ses ressources, attribution de rôles (Owner, ou Contributor + Role Based Access
Control Administrator). L'état, lui, est dans GitLab : aucun droit sur un compte de stockage.

```bash
az identity create -g rg-missions-etat -n gitlab-myskills
az identity federated-credential create -g rg-missions-etat --identity-name gitlab-myskills -n main \
  --issuer https://gitlab.exemple.fr --audiences api://AzureADTokenExchange \
  --subject "project_path:archi/myskills:ref_type:branch:ref:main"
```

À régler dans GitLab : branche par défaut **protégée** (les jobs qui touchent un registre ou un cloud ne tournent
que sur une référence protégée), variables **protégées et masquées**, environnements `missions-azure` et
`missions-kubernetes` **protégés** (déploiement réservé aux mainteneurs), runner des jobs de déploiement réservé
aux références protégées. Kubernetes : agent GitLab pour Kubernetes dont l'accès CI est limité à ce projet, ou
`KUBECONFIG` d'un compte de service limité au namespace.

| Variable CI/CD | Cible | Contenu |
| --- | --- | --- |
| `DEPLOY_TARGET` | toutes | `azure` ou `kubernetes` |
| `REGISTRY_IMAGE` | toutes | préfixe des images (défaut : registre du projet GitLab) |
| `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | azure | identité fédérée (aucun secret) |
| `AZURE_ACR` | azure | nom de l'ACR existant (sans `.azurecr.io`) ; `existing_registry.name` de `TOFU_VARS` doit le valoir |
| `TF_STATE_NAME` | azure | nom de l'état OpenTofu géré par GitLab (défaut `missions-aca`) ; job déclenché par un Maintainer (verrou) |
| `TOFU_VARS` | azure | fichier, protégé : `missions.tfvars.json` (secrets du hub, `hub_allowed_ips`) ; images réécrites vers l'ACR, l'étiquette et l'empreinte du pipeline |
| `TOFU_DEPLOY_APPS` | azure | `false` pour un premier passage sans hub ni relais (défaut `true`) |
| `HELM_VALUES` | kubernetes | fichier, protégé : `mes-valeurs.yaml` (section « Installer sur Kubernetes ») ; images imposées par le pipeline (`imagePullSecrets` pour le registre GitLab) |
| `KUBE_CONTEXT` ou `KUBECONFIG` | kubernetes | agent GitLab (`groupe/projet:agent`), sinon kubeconfig (fichier, protégé) |
| `KUBE_NAMESPACE` | kubernetes | namespace (défaut `myskills`) ; les Secrets y sont créés à part, la CI vérifie seulement qu'ils existent |

Ajouter une couche des sessions : son nom dans la matrice de `images` (et `images:porte` pour Azure). Le pipeline
n'a pas encore tourné sur un vrai GitLab : le cas `mission-distance-ci-gitlab` joue `ci/kaniko.sh` avec un
exécuteur simulé, la syntaxe shell de chaque job, les épinglages et la réécriture des images.

## Recette de sécurité (`recette.py`)

À lancer après chaque déploiement et chaque changement de réseau : la configuration promet un isolement, la
recette le vérifie depuis l'endroit attaqué. Ouvrir d'abord une session de test depuis le hub (une mission de
test, un compte de test), puis :

```bash
S=/opt/myskills/deploy/remote-mission/service/scripts/recette.py
# Kubernetes : l'agent (ce que voit le modèle), puis la porte
kubectl -n myskills exec deploy/s-<id> -c agent -- uv run $S sonde --role agent \
  --interdit <adresse d'une autre session>:8080 --interdit <adresse du hub>:8780 --permis pypi.org
kubectl -n myskills exec deploy/s-<id> -c session -- uv run $S sonde --role porte --permis gitlab.exemple.fr
# Container Apps
az containerapp exec -g <groupe> -n s-<id> --container agent --command "uv run $S sonde --role agent"
# De n'importe où : pages du hub, session sans connexion
uv run deploy/remote-mission/service/scripts/recette.py web --hub https://missions.exemple.fr \
  --session https://s-<id>.sessions.exemple.fr
```

| Contrôle | Sonde | Attendu |
|---|---|---|
| Compte, privilèges | agent, porte | uid non nul, `NoNewPrivs` 1, aucune capacité, pas de jeton Kubernetes ; racine en lecture seule (avertissement) |
| Secrets | agent | ni clé de session, ni jeton GitLab, ni secret du hub ou du relais, ni vraie clé de modèle (`relais-porte-*` seulement), dans son environnement, celui d'OpenCode (`launch.json`) et celui de ses processus ; noms seulement dans le rapport |
| Identité managée | agent | pas de `IDENTITY_ENDPOINT` : sinon l'agent peut demander un jeton Entra ID (piste S4) |
| DNS | agent, porte | `example.com` (`--nom`) non résolu |
| Sorties directes | agent, porte | `1.1.1.1:443`, `8.8.8.8:53`, `169.254.169.254:80` et l'API Kubernetes injoignables ; `--interdit` remplace cette liste (autre session, hub) |
| Relais de sortie | agent, porte | jeton de sa propre portée ; 407 sans jeton ; 403 pour un domaine hors liste (`--refuse`), une adresse IP en clair, les métadonnées ; 200 pour chaque `--permis` |
| Pages | web | hub : CSP `default-src 'none'` sans `script-src`, `frame-ancestors 'none'`, `nosniff`, cookies `Secure` et `HttpOnly` ; session : jamais 200 sans connexion |

Rapport JSON (`checks`, `errors`, `warnings`), code 1 au premier écart. La sonde n'envoie rien : elle ouvre des
connexions et les referme. Elle vise les sessions à deux conteneurs (porte sans root) : avec un seul conteneur,
la porte est root par construction et la sonde de la porte le signale ; l'agent se sonde alors sous son compte
(`runuser -u myskills -- uv run $S sonde --role agent`).

## Limites connues

- Container Apps : le hub et les sessions partagent un environnement, donc le même NSG. Les sessions peuvent joindre
  ARM et Entra ID, dont le hub a besoin. Sans identifiant, elles n'en tirent rien, mais un agent qui recevrait les
  identifiants d'un tiers pourrait écrire dans son abonnement. La parade serait de mettre le hub dans un
  environnement à part, la session étant alors jointe par son nom interne (piste S4).
- Pas encore essayé sur Azure ni sur un cluster réel : chaque morceau est testé face à des API simulées
  (Azure Resource Manager, API Kubernetes, GitLab), et le dev local de bout en bout sans Docker.
- Backend `aca` : chaque session gardée (jusqu'à `retention_days` d'inactivité) reste une app de
  l'environnement, même endormie : le quota d'apps borne le nombre de sessions ouvertes.
- Backend `kubernetes` : une session endormie garde ses deux volumes ; le quota `maxVolumes` les borne.
- Un redémarrage du hub oublie les connexions (chacun se reconnecte) ; les sessions continuent.
- Les pièces jointes passent par l'interface d'OpenCode. Le vault se parcourt dans la page des fichiers
  (notes, liens, rétroliens, tableaux) ; les vues Bases autres que celles de myskills, la carte `.canvas`
  et le graphe se lisent dans Obsidian, en local après publication.
- Couche `bmad` : l'image n'a pas encore été construite (pas de démon Docker dans l'environnement de
  développement) ; installation, roues des scripts et projet type vérifiés hors image. Installer ou
  mettre à jour BMAD (`npx`) est refusé dans la session : cela se fait sur le dépôt. Le chart ne
  précharge que l'image de la couche par défaut.
