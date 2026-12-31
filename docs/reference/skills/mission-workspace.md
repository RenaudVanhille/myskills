<!-- Fichier généré par scripts/build.py depuis skills/mission-workspace/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `mission-workspace`

[Tous les agents et skills](../README.md)

Ouvre et suit un espace de travail par mission : un répertoire, un vault Obsidian unique, pour une avant-vente (documents reçus, solution, chiffrage, schémas, POS) ou une revue d'architecture (documentation et code, un dépôt par service). Crée mission.json et l'arborescence, démarre le workflow de la nature, fige les commits revus, fait le point dans le vault et contrôle la cohérence entre livrables (exigences, option retenue, chiffrage, revue). À utiliser au début d'une mission, pour savoir où en est une mission ou avant de la livrer.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Un dossier par mission : avant-vente (documents reçus, souvent des PDF) ou revue d'architecture (documentation et code, un dépôt par service)
- Facultatif : la description de la mission en JSON (nature, client, échéance, workflows, dépôts, référentiels, écarts acceptés), schéma shared/schemas/mission.schema.json
- Facultatif : le référentiel du client partagé entre ses missions (referentiel.path de mission.json) : dossier de notes typées application, terme, adr

## Sorties

- mission.json à la racine de la mission, documents/, le vault Obsidian de la mission (et code/ pour une revue), le workflow de la nature démarré (workflow.json)
- Dans le vault : la note Mission (type mission) : workflows et étapes, dépôts et commits, référentiels, contrôles de cohérence
- Rapport : état de la mission et contrôles de cohérence entre livrables et entre workflows (MIS-01 à MIS-11)
- Avec referentiel.py : dans le vault de la mission, Référentiel/ (notes du référentiel du client) ; dans le référentiel, les notes versées par push --apply

## Scripts

### `mission.py`

Ouvre une mission dans un dossier (mission.json, documents/, vault, code/ pour une revue, workflow de sa nature lancé avec son vault ; refusé dans une mission existante), ajoute un second workflow dans son sous-dossier en reprenant les étapes déjà validées (workflow), ajoute ses dépôts et fige leur commit, fait le point (workflows, étape courante, dépôts, référentiels) et contrôle sans modèle la cohérence entre livrables : exigence indispensable hors de l'option retenue, composant non chiffré, exigence non fonctionnelle indispensable sans scénario de revue, livrable validé modifié, revue ou chiffrage d'une autre option, dépôt absent ou hors du commit figé, référentiel introuvable. Réécrit la note Mission du vault, vérifiée contre l'ontologie. upgrade remet une mission ouverte avec une version antérieure au niveau des scripts actuels, à blanc sauf --apply, qui garde l'état d'avant (commit git ou .historique/) : la mise à niveau se défait. Crée en dernier le dépôt git local de la mission (jamais poussé), où journal.py fait un commit par étape validée. tidy range les copies de sauvegarde laissées à côté des livrables et les dossiers de travail dans .historique/, à blanc sauf --apply ; tidy --remove retire seulement les chemins donnés (un agent sans commande de suppression range ainsi un fichier de travail). photo prend une photo d'étape nommée (commit du dépôt git de la mission ; dans une session à distance, demandée à la porte qui tient l'historique) pour y revenir en cas de problème.

```text
uv run scripts/mission.py init DOSSIER --nature NATURE --name NOM [--client C] [--echeance AAAA-MM-JJ] [--referentiel DOSSIER] [--file MISSION.json] [--no-git] | workflow [DOSSIER] --add WORKFLOW [--folder SOUS-DOSSIER] [--from DOSSIER] | repo [DOSSIER] --name NOM [--path P] [--url U] [--component C] [--alias A...] | freeze [DOSSIER] | status [DOSSIER] | check [DOSSIER] [--fail-on haute|moyenne|basse|aucune] | upgrade [DOSSIER] [--apply] [--keep-definition] | tidy [DOSSIER] [--apply] [--remove CHEMIN...] | photo [DOSSIER] --name NOM | --schema
```

| Option | Effet |
| --- | --- |
| `init DOSSIER` | ouvre la mission : mission.json, documents/, vault/, code/ (revue, retro-documentation) ou infra/ (cloud-existant), workflow de la nature démarré, réglage VS Code des sous-agents (.vscode/settings.json, réglages existants gardés) ; en dernier, dépôt git local de la mission (.gitignore, premier commit), jamais poussé |
| `--nature` | nature de la mission, qui choisit le workflow démarré : avant-vente, revue (workflow revue-dossier) ou le nom d'un workflow autonome (cadrage, architecture, urbanisation, migration-cloud, conformite, maquettes, documentation, retro-documentation, cloud-existant) |
| `--name` | init : nom court de la mission ; repo : nom du dépôt ; photo : nom parlant de la photo d'étape |
| `--client` | client |
| `--echeance` | date de remise ou de comité |
| `--referentiel` | init : dossier du référentiel du client (noté dans mission.json), copié dans le vault à l'ouverture |
| `--file` | description complète de la mission en JSON, validée contre son schéma (workflows, dépôts, référentiels, accept) |
| `repo` | ajoute ou met à jour un dépôt (--name, --path défaut code/&lt;name&gt;, --url, --component, --alias) |
| `freeze` | note dans mission.json le commit courant de chaque dépôt (git) |
| `status` | point de la mission et note Mission du vault |
| `check` | contrôles de cohérence entre livrables (accept de mission.json pour les écarts voulus) |
| `--fail-on` | check : code 1 dès un contrôle ouvert de cette gravité ou plus (défaut : haute) |
| `DOSSIER` | dossier de la mission ou un de ses sous-dossiers (défaut : dossier courant) |
| `--schema` | affiche le schéma de mission.json sur une ligne |
| `upgrade` | remet la mission au niveau des scripts actuels : chaque workflow (journal.py upgrade : définition, archive, empreintes ../, journal, liens), couleurs et modèles du vault s'ils y sont déjà, dépôt git de la mission s'il manque, puis le point de status ; à blanc par défaut, rejouable ; --apply garde d'abord l'état d'avant (commit git, sinon .historique/upgrade-DATE/) et fait le commit de l'état d'après ; range aussi la mission comme tidy (copies de sauvegarde et dossiers de travail dans .historique/rangement-DATE/) |
| `--apply` | upgrade : écrire les changements ; tidy : déplacer dans .historique/ (défaut : à blanc, rien n'est écrit) |
| `--keep-definition` | upgrade : garder les étapes et consignes d'origine de chaque workflow |
| `tidy` | range ce qui encombre la mission hors des livrables : copies de sauvegarde (chiffrage.avant-droits.csv, presentation.v1-sans-tjm.pptx, revue.json.bak : original présent à côté) et dossiers de travail (_tmp, .myskills-tmp) déplacés dans .historique/rangement-DATE/ ; fichiers soumis au journal, documents/, vault et code jamais touchés ; verrous Office (~$) signalés |
| `--no-git` | init : sans dépôt git local de la mission (défaut : git init, puis un commit par étape validée par journal.py) |
| `--remove` | tidy : ne range que ces fichiers ou dossiers (fichier de travail d'un agent, comme passage.json), déplacés dans .historique/rangement-DATE/ avec --apply ; refusés : hors de la mission, mission.json, état d'un workflow, livrable soumis au journal, .git, .historique |
| `photo` | prend une photo d'étape : état de toute la mission, nommé, pour y revenir (commit photo: NOM du dépôt git de la mission, vide si rien n'a changé ; dans une session à distance, demande à la porte, qui la montre dans « Photos d'étape ») |
| `workflow` | ajoute un workflow à une mission ouverte : inscrit dans mission.json, démarré dans son sous-dossier avec le vault de la mission, étapes du même nom déjà validées reprises (started.0.reused) |
| `--add` | workflow : nom du workflow livré (cadrage, conformite, migration-cloud, evolution, restitution...) |
| `--folder` | workflow : sous-dossier de la mission (défaut : le nom du workflow) ; déjà ouvert, il est seulement inscrit |
| `--from` | workflow : dossier du workflow dont reprendre les étapes validées (défaut : celui de la racine) |

Codes de sortie : 0 commande appliquée (check : aucun contrôle ouvert au niveau de --fail-on) ; 1 mission introuvable ou invalide (chemin, valeur hors liste, chemin hors de la mission), mission dans une mission, workflow non démarré, ou check avec un contrôle ouvert au niveau de --fail-on.

### `referentiel.py`

Partage le référentiel du client entre ses missions (applications du SI, glossaire, ADR) : pull copie ses notes typées dans le vault de la mission (Référentiel/, liens réécrits, notes retirées du référentiel retirées) ; push verse les notes de la mission de ces types dans le référentiel (titre, propriétés, texte d'introduction, liens vers des notes non partagées réduits à leur libellé), sans jamais écraser une note présente (même id, titre ou alias) : alias complétés, différence de texte signalée en conflit ; à blanc sans --apply. Notes vérifiées contre l'ontologie, sous le verrou du vault.

```text
uv run scripts/referentiel.py pull|push [DOSSIER] [--ref REFERENTIEL] [--types application,terme,adr] [--apply]
```

| Option | Effet |
| --- | --- |
| `pull|push` | copier le référentiel dans la mission, ou y verser les notes de la mission |
| `DOSSIER` | dossier de la mission (défaut : dossier courant, mission.json cherché au-dessus) |
| `--ref` | dossier du référentiel (défaut : referentiel.path de mission.json) |
| `--types` | types partagés parmi application, terme, adr (défaut : referentiel.types, sinon les trois) |
| `--apply` | push : écrire dans le référentiel (sinon à blanc) |

Codes de sortie : 0 fait (ou à blanc) ; 1 pas de mission, référentiel ou vault introuvable, type non partageable, vault occupé.

## Liens avec les autres skills et agents

- Utilise [`decision-log`](decision-log.md) (`journal.py`, obligatoire) : démarrer le workflow de la mission (init), lire son état (status) et le mettre à niveau (upgrade).
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Passe la main à [`architecture-workflow`](../agents/architecture-workflow.md) : la mission est ouverte : dérouler son workflow (avant-vente pour une avant-vente, revue-dossier pour une revue).
- Passe la main à [`architecture-reviewer`](../agents/architecture-reviewer.md) : revue d'architecture de la mission, dépôts de code compris.
- Passe la main à `utilisateur` : un contrôle ouvert demande une décision : corriger le livrable, ou accepter l'écart avec sa raison (accept).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **referentiel-client** : Référentiel du client entre missions : push à blanc puis appliqué (note tenue à la main jamais écrasée, conflit signalé), pull dans le vault de la mission conforme à l'ontologie, types non partageables et référentiel absent refusés ; référentiel déclaré à l'ouverture d'une mission (--referentiel) copié d'office, reste à verser compté par status.
- **mission** : Mission d'avant-vente : dossier, vault et workflow avant-vente ouverts d'un coup ; mission dans une mission refusée ; description invalide ou chemin hors de la mission refusés ; vault de la mission pris par défaut par stride.py, autre vault refusé ; contrôles de cohérence (composant non chiffré, exigence sans scénario, écart accepté, livrable validé modifié) ; note Mission conforme à l'ontologie.
- **mission-vscode** : Réglage VS Code qui laisse un sous-agent en lancer un autre : écrit à l'ouverture d'une mission, par upgrade et par une installation Copilot dans un projet ; commentaires et réglages gardés, false de l'utilisateur respecté, fichier illisible signalé et laissé tel quel.
- **mission-natures** : Une nature par workflow autonome (catalogue du hub) : cadrage ouvert avec son workflow, sans dossier de code, note Mission conforme à l'ontologie ; rétro-documentation avec code/ et rappel de déclarer les dépôts ; infrastructure existante avec infra/.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/mission-workspace/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/mission-workspace/contract.json)
