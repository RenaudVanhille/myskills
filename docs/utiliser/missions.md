# Mener une mission

Pour qui mène une avant-vente, une revue ou tout autre workflow. Les étapes de
chaque workflow sont décrites dans [les pages des workflows](../workflows/README.md),
les mots maison dans le [glossaire](../glossaire.md). Pour un premier essai
guidé, voir [Votre première mission](../demarrer/premiere-mission.md).

## Une mission = un répertoire

Une mission vit dans un répertoire à elle : les documents reçus, le vault
Obsidian, le journal et les livrables. Les skills restent installés une fois
pour toutes ; seules les données vivent dans la mission.

L'agent `orientation` ouvre la mission au démarrage de tout workflow qui a sa nature. À la main, c'est
`mission.py init DOSSIER --nature NATURE --name NOM` (skill
`mission-workspace`), qui crée :

| Élément | Rôle |
| --- | --- |
| `mission.json` | nature, nom, client, échéance, workflows de la mission |
| `documents/` | les documents reçus, à déposer ici |
| `code/` ou `infra/` | le code à lire, pour une revue, une rétro-documentation ou un existant cloud |
| `vault/` | le vault Obsidian de la mission, mémoire partagée |
| `workflow.json`, `journal.md` | l'état du workflow de la nature, et sa version lisible |
| `.vscode/settings.json` | le [réglage VS Code](modeles-et-couts.md#un-niveau-un-modèle) qui laisse un sous-agent en lancer un autre |
| `donnees/` | les fichiers machine des scripts (JSON, CSV, Mermaid...) |

La nature choisit le workflow démarré : `avant-vente`, `revue` (workflow
`revue-dossier`), `cadrage`, `architecture`, `urbanisation`,
`migration-cloud`, `conformite`, `maquettes`, `documentation`, `retro-documentation`, `cloud-existant`.

## Ce qui reste à la racine

À la racine d'un workflow ne restent que les fichiers lisibles : Markdown,
schémas, documents. Une seule version de chaque livrable :

- `journal.py` garde chaque version validée dans `.historique/ETAPE/DATE/`
  (dans une mission avec son dépôt git, un commit `valide(ETAPE)`) ;
- `mission.py tidy DOSSIER` (à blanc, puis `--apply`) range dans
  `.historique/` les copies de sauvegarde (`.avant-*`, `.v1-*`,
  `.before-*`) et les dossiers de travail (`_tmp`) d'une mission existante.

## Après une mise à jour de myskills

L'agent `orientation` remet à niveau la mission où il entre, sans question :
`mission.py upgrade DOSSIER --apply` (à blanc sans `--apply`). Les workflows
suivent leur définition actuelle sans perdre l'avancement ; `journal.md`, les
liens des livrables, l'archive et la mémoire du vault sont refaits. L'état
d'avant reste dans le dépôt git de la mission : commit `before`, et
`git revert` du commit `upgrade(mission)` pour revenir.

## Reprendre dans une nouvelle session

Tout l'état d'un workflow est sur disque (`workflow.json`, journal, vault,
commit à chaque validation). Après la validation de n'importe quelle étape,
une nouvelle conversation de l'outil reprend le workflow par
`journal.py status` sans rien perdre.

C'est conseillé :

- après un retour ou une validation qui remet des étapes à reprendre (sinon
  la reprise relit l'ancienne version dans la conversation) ;
- quand une zone se termine (lecture, cadrage, solutioning, chiffrage) ;
- après une étape complexe (architectures, domaines).

L'agent le dit alors en une ligne, d'après le champ `session` du rapport de
revue. À éviter tant qu'une étape lancée en parallèle est encore en cours.

## Valider ou faire un retour

Chaque étape s'arrête sur une porte de revue : vous relisez ses livrables,
puis vous validez ou faites un retour, dans la conversation ou dans Obsidian
(voir [Le vault Obsidian](vault-obsidian.md)). Un retour remet l'étape à
reprendre ; à sa nouvelle validation, seules les étapes qui en dépendent et
dont une entrée a changé sont reprises. Chaque choix, hypothèse, question et
validation est noté au journal (`D-001`, `D-002`...).

## Chiffrer plusieurs scénarios de solution

Par défaut, seule l'option retenue est chiffrée. Pour comparer des coûts
avant de choisir, demandez-le : « chiffre-moi les trois scénarios » ou
« compare le coût du progiciel et du développement spécifique ». L'étape
« Scénarios chiffrés » (workflows `avant-vente` et `architecture`) se place
alors entre les options et la décision : chaque option est chiffrée avec les
mêmes taux et le même horizon, et `scenarios.md` compare réalisation,
fonctionnement, coût total et année où un scénario plus cher à construire
devient moins cher. Sans demande de votre part, l'étape est sautée sans
question. Après le chiffrage détaillé de l'option retenue, `variantes.md`
reprend la même comparaison avec ses chiffres définitifs.

## Enchaîner un second workflow

Une avant-vente gagnée, un cadrage à lancer ? Dites-le : l'agent ajoute le
workflow à la mission (`mission.py workflow DOSSIER --add cadrage`), dans son
sous-dossier. Les étapes du même nom que vous avez déjà validées (documents,
exigences, dimensionnement, options...) y sont copiées et reprises sans être
refaites ; si l'original change ensuite, l'agent vous le signale. Le point de
la mission suit tous ses workflows.

Une évolution terminée et adoptée se reporte dans le dossier validé, à votre
demande : exigences, contrat d'interface, modèle de données et plan de
recette y sont mis à jour, la version d'avant est gardée, et l'évolution suivante part de là.
Options, décision et chiffrage du changement restent dans `evolution/`.

## Choisir les étapes facultatives en une fois

Dans une avant-vente, l'agent ne vous demande pas chaque étape facultative à
son tour : après le go / no-go et les exigences, il vous les propose toutes
en une question, avec son avis sur chacune. Celles que vous refusez sont
sautées, celles que vous retenez démarrent sans nouvelle question. Vous
pouvez laisser une étape en suspens ou changer d'avis plus tard :
« finalement, ajoute le planning ».

## Avancer seul : le mode hypothèses

Pour obtenir vite une première version complète (une avant-vente par
exemple), demandez à l'agent d'avancer seul : « mène l'avant-vente en
semi-auto ». Il ne vous pose plus de question : chaque réponse manquante
(taux, volumétrie, étape facultative...) devient une hypothèse notée au
journal, et chaque étape est validée provisoirement.

Il s'arrête quand même là où une erreur coûterait cher. Dans une
avant-vente : go / no-go, options de solution, scénarios s'il y en a,
chiffrage. Vous choisissez : « arrête-toi seulement au chiffrage », ou
« jusqu'au bout sans question ». Un no-go vous est toujours soumis ; si vous
le confirmez, le workflow s'arrête là, et un retour sur la qualification le
reprend.

La règle de chaque étape facultative est sur la page de son workflow
(« En mode hypothèses »).

À la fin, l'agent s'arrête sur la **revue des hypothèses** : la liste, les
plus lourdes d'abord (engagement, prix, solution, puis les autres), et les
étapes facultatives faites ou sautées en une ligne, en tête de `journal.md`
et de la note d'index du vault. Vous pouvez aussi la faire en cours de route. Vous confirmez, corrigez une
hypothèse ou faites un retour sur une étape (seules les étapes touchées
sont reprises), puis vous confirmez le tout. D'ici là, les livrables sont
des brouillons : l'export Word, HTML ou PowerPoint est refusé.
