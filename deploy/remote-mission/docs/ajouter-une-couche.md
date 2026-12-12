# Ajouter un type de session (une couche)

Une session du hub, c'est l'image de base (OpenCode, uv, git, porte de la session, aperçu des fichiers)
plus **une couche** : la méthode de travail de la mission. Il en existe deux aujourd'hui :

| Couche | Ce que la mission devient | Skills |
| --- | --- | --- |
| `myskills` | un espace de mission myskills (vault, workflow de sa nature) | `install.py sync` depuis le dépôt |
| `bmad` | un projet BMAD 7 (modules method et tea), phases amont seulement | commités dans la mission (projet type posé à la première session) |

Ce guide décrit comment en ajouter une troisième (une autre méthode, un autre jeu de skills), avec la
liste de tous les fichiers à toucher. Les principes généraux de contribution sont dans
[`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

## 1. Avant de commencer : trois décisions

**Comment la session trouve-t-elle les skills ?** C'est le champ `skills.mode` du manifeste :

| Mode | Quand le choisir | Exemple |
| --- | --- | --- |
| `copy` | la méthode est un dossier de skills figé dans l'image ; la mission ne les embarque pas | jeu de skills tiers, épinglé |
| `project` | la méthode s'installe **dans** le projet et voyage avec lui (la version du dépôt fait foi, le projet se reprend en local tel quel) | `bmad` |
| `myskills` | réservé à la couche myskills | `myskills` |

En mode `project`, l'image garde un **projet type** (`seed`) que la porte copie et commite dans une mission
qui n'a pas encore le fichier `marker` (ex. `_bmad`), sans écraser les fichiers déjà là. `fill` liste les
fichiers du projet type où `{project}` prend le nom du projet GitLab.

**Quel périmètre dans la session ?** Ce que l'agent a le droit de faire en ligne : commandes du shell
(`shell`, en plus de la lecture commune), skills refusés (`deny_skills`, ex. l'implémentation pour BMAD).

**Que voit l'utilisateur à la création ?** Les natures proposées (`natures`, leurs cartes
`nature_cards`) et le squelette du projet GitLab créé (`skeleton`).

> [!IMPORTANT]
> **Règle permanente** : un projet de mission peut être récupéré et utilisé en local. Les restrictions de
> la session (consignes de la couche, shell, `deny_skills`) vivent dans le dossier de configuration de la
> porte, **jamais dans le dépôt de la mission**. Tout ce que la couche commite (projet type, `AGENTS.md`
> du projet, skills) reste neutre : aucune mention du type « pas de shell » ou « implémentation refusée ».

## 2. Le dossier de la couche : `layers/<id>/`

L'identifiant est en minuscules avec tirets (`^[a-z][a-z0-9-]{1,30}$`) et égal au nom du dossier.

```text
deploy/remote-mission/layers/<id>/
├── layer.json      manifeste (schéma layers/layer.schema.json)
├── regles.md       consignes de la session (AGENTS.md d'OpenCode, côté porte)
└── projet/         facultatif : fichiers ajoutés au projet type (mode project)
```

### `layer.json`

Exemple minimal d'une couche `atelier` en mode `copy` (méthode fictive) :

```json
{
  "$schema": "../layer.schema.json",
  "id": "atelier",
  "label": "Atelier",
  "description": "Ateliers de conception guidés : une phrase sur ce que la couche apporte.",
  "source": {"name": "atelier-skills", "version": "1.4.2", "license": "MIT",
             "url": "https://github.com/exemple/atelier-skills"},
  "skills": {"mode": "copy", "path": "/opt/layer/atelier/skills", "exclude": ["atelier-deploy"]},
  "deny_skills": ["atelier-code-*"],
  "rules": "regles.md",
  "shell": ["uv run *"],
  "kickoff": {
    "start": "Nouvelle mission créée depuis le hub par {user} : « {title} », {nature}, projet GitLab {project}.{description}\n\nPrésente la méthode et dis-moi quels documents déposer. N'écris aucun livrable sans mon accord.\n\nJe dépose mes documents avec le bouton « Déposer » en haut à droite : ils arrivent dans documents/. Je n'ai ni explorateur de fichiers ni terminal.",
    "resume": "Reprise de la mission « {title} » ({nature}) dans une nouvelle session. Fais le point et propose la prochaine action. N'écris rien sans mon accord."
  },
  "natures": {"atelier": "Atelier de conception"},
  "nature_cards": {
    "atelier": {"description": "Mener un atelier de conception guidé, du besoin aux décisions.",
                "steps": "3 à 5 étapes", "deliverables": "Compte rendu, décisions",
                "icon": "compass", "family": "Ateliers"}
  },
  "skeleton": {"mode": "files", "files": {
    "README.md": "# {title}\n\n{description}\n\nMission « {nature} » menée avec la méthode Atelier.\n",
    "documents/.gitkeep": ""
  }}
}
```

Points d'attention, tous contrôlés par `couches.check` ou par les tests :

- `source` : version **épinglée** et licence relue ; c'est elle qu'on relit à chaque montée de version.
- `shell` : motifs d'OpenCode, sans enchaînement ni redirection. La lecture (`ls`, `cat`, `rg`, `sed -n`...)
  vient déjà de `layers/lecture.json` (générée par `scripts/build.py`, ne pas l'éditer). Tout le reste est
  refusé. Ne pas y mettre `git`, `npx`, `node`, `python` : la session tient elle-même l'historique, et
  rien ne s'installe en ligne.
- `kickoff` : champs disponibles `{user}`, `{title}`, `{nature}`, `{project}`, `{description}`. `agent`
  est facultatif (défaut : l'agent par défaut d'OpenCode). Rappeler dans le texte que l'utilisateur dépose
  par le bouton « Déposer » et n'a pas de terminal.
- `nature_cards` : une carte par nature, rien de plus (une carte sans nature est refusée) ; icônes parmi
  celles du schéma. `where: "local"` pour une nature qui lit du code (le hub crée seulement le projet).
- `skeleton` : `files` (chemins dans la mission, sans `..`, champs `{title}`, `{description}`, `{nature}`)
  ou `mission-workspace` (réservé aux natures connues de `mission.py`).
- `follow_ups` (facultatif) : suites d'une mission existante montrées dans le catalogue, jamais des natures.

### `regles.md`

Les consignes que l'agent lit dans la session. S'inspirer de `layers/bmad/regles.md` : par où commencer,
périmètre de la session, commandes autorisées (et le message « Permission denied: shell » qui ne vise que
la commande refusée), pas de git, pas de réseau ni d'installation, `opencode.json` et `.opencode/` en
lecture seule, où vont les livrables, l'utilisateur sans terminal ni explorateur.

## 3. L'image : une cible du `Dockerfile`

Une cible par couche dans `deploy/remote-mission/Dockerfile`, entre `base` et `myskills` (qui doit rester
**la dernière** : c'est la cible par défaut).

```dockerfile
# Couche Atelier (layers/atelier/layer.json) : skills figés dans l'image, copiés par la porte.
FROM base AS atelier
ARG ATELIER_VERSION=1.4.2
RUN mkdir -p /opt/layer/atelier \
    && git clone --depth 1 --branch "v${ATELIER_VERSION}" https://github.com/exemple/atelier-skills /tmp/atelier \
    && cp -r /tmp/atelier/skills /opt/layer/atelier/skills \
    && test -f /opt/layer/atelier/skills/atelier/SKILL.md \
    && chown -R root:root /opt/layer && chmod -R go-w /opt/layer \
    && rm -rf /tmp/atelier
ENV SESSION_LAYER=atelier \
    UV_OFFLINE=1 \
    OPENCODE_DISABLE_AUTOUPDATE=true \
    OPENCODE_DISABLE_MODELS_FETCH=true \
    OPENCODE_DISABLE_LSP_DOWNLOAD=true
```

Règles de l'image :

- **Tout se prépare à la construction**, la session travaille hors ligne : paquets Python en roues
  (`UV_FIND_LINKS`, voir la cible `bmad`), modèles par `doctor.py --prefetch`, caches npm vidés.
- Versions **épinglées** (`ARG`, tag ou commit, empreinte quand c'est possible).
- Fichiers de la couche à **root** et non inscriptibles (`chmod -R go-w`) : l'agent ne peut pas changer
  ses propres règles ni ses skills.
- Vérifier à la construction ce qui doit exister (`test -f ...`) : une construction qui passe sans les
  skills ne doit pas arriver en production.
- `SESSION_LAYER=<id>` : c'est lui qui dit à la porte quelle couche charger.

## 4. Les endroits à mettre à jour

Le hub lit les manifestes depuis son image (`Dockerfile.service` copie tout `layers/`) ; chaque couche a
sa propre image de session. Une nouvelle couche touche donc :

| Fichier | Quoi ajouter |
| --- | --- |
| `layers/<id>/layer.json`, `regles.md` | le manifeste et les consignes (section 2) |
| `Dockerfile` | la cible `<id>` (section 3) |
| `.gitlab-ci.yml` | `session-<id>` dans la matrice `NOM` du job `images` (`ci/kaniko.sh` en déduit `--target=<id>`) |
| `.gitlab-ci.yml` (job de déploiement) et `ci/aks-deploy.sh` | la ligne `DIGEST_SESSION_<ID>` qui passe `layers.<id>.image` à Helm, sur le modèle de `DIGEST_SESSION_BMAD`, et la variable dans la boucle de contrôle des valeurs d'image |
| `chart/values.yaml` (ou vos valeurs, `HELM_VALUES`) | `layers.<id>: {image: ...}` ; `defaultLayer` si elle doit devenir la couche des missions sans topic |
| `dev/compose.yaml` | un service `session-<id>` (`target: <id>`, sa mission, ses deux volumes) et la dépendance du hub |
| `dev/hub.json` | une mission de démonstration (`"layer": "<id>"`) et `layers.<id>.upstream` |
| `dev/session_demarrer.sh` | le dépôt de démonstration de la couche, si son squelette diffère |
| `dev/k8s/values.yaml`, `dev/k8s/demarrer.sh` | l'image `myskills/session-<id>:dev` et sa construction |
| `README.md` (remote-mission) | une ligne dans le tableau « Couches des sessions » |

Dans `hub.json` (ou le chart), une couche peut aussi recevoir `session_env` : des variables propres à
ses sessions.

## 5. Tester

1. **Manifeste** : `uv run tests/run.py --only mission-distance-hub-interface` contrôle déjà chaque dossier
   de `layers/` (icônes connues, cartes cohérentes avec les natures, suites hors des natures).
2. **Comportement** : ajouter les contrôles propres à la couche dans `tests/fixtures/remote/couches.py`
   (comme ceux de `bmad`) : démarrage, règles shell, skills refusés, skills copiés ou projet type posé et
   commité sans écraser la mission, squelette, image dans le Deployment. Le cas `mission-distance-couches`
   les lance.
3. **CI** : si la matrice change, mettre à jour l'attendu de `tests/fixtures/remote/ci_gitlab.py`
   (cas `mission-distance-ci-gitlab`).
4. **Toute la suite** : `uv run tests/run.py` sans échec avant la PR.
5. **De bout en bout**, si vous avez Docker ou Podman : `docker compose up --build session-<id> hub` dans
   `dev/` (ou `dev/k8s/demarrer.sh`), créer une mission de la nouvelle méthode, vérifier le premier
   message, un dépôt de document et une publication.
6. **Recette de sécurité** (`service/scripts/recette.py`, voir le README) sur une session de la couche : shell refusé hors
   liste, configuration en lecture seule.

## 6. Déployer

- La PR fusionnée, le pipeline construit `session-<id>` ; le déploiement passe son image à Helm.
- Le hub doit être **redéployé** pour proposer la couche (les manifestes sont dans son image). Avec une
  seule réplique, chacun se reconnecte après le redémarrage ; les sessions en cours continuent.
- Le DaemonSet `prepull` ne précharge que l'image de la couche par défaut : la première session d'une
  nouvelle couche sur un nœud attend le téléchargement de son image.
- Une mission prend sa couche par son topic GitLab `couche-<id>`, posé à la création. Une mission sans
  topic prend `defaultLayer`, sinon myskills.

## 7. Liste de contrôle de la PR

- [ ] `layers/<id>/layer.json` valide, `source` épinglée, licence relue
- [ ] `regles.md` écrit ; rien de propre à la session dans ce qui est commité dans la mission
- [ ] cible `<id>` du `Dockerfile` hors ligne, fichiers à root, vérifications `test -f`
- [ ] CI (matrice, `DIGEST_SESSION_<ID>`), chart, dev compose et dev Kubernetes à jour
- [ ] contrôles dans `tests/fixtures/remote/couches.py`, `uv run tests/run.py` sans échec
- [ ] tableau des couches du README à jour
- [ ] titre de PR : `feat(remote-mission): couche <id> (...)`, vérifié par `scripts/check_commit.py`
