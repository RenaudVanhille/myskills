<!-- Fichier généré par scripts/build.py depuis skills/decision-log/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `decision-log`

[Tous les agents et skills](../README.md)

Tient l'état d'un workflow à étapes avec portes de revue humaine et trace chaque choix, hypothèse, question, retour et validation dans un journal (workflow.json et journal.md). Une étape ne démarre qu'après validation de celles dont elle dépend, et des étapes indépendantes se mènent en parallèle ; un fichier validé puis modifié est détecté. À utiliser pour piloter un workflow prédictible où l'utilisateur relit chaque étape et où toutes les décisions doivent être tracées.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Dossier du workflow
- Commande (init, start, log, check, submit, review, status, upgrade, mode, confirm, handoff, report), avec l'étape, le texte et les références (exigences, options, entrées)
- Facultatif : un vault Obsidian, mémoire partagée entre agents, sessions et utilisateur
- Pour capitaliser : une ou plusieurs missions (ou dossiers de workflow), dont les retours du journal sont lus ; puis les règles retenues par l'utilisateur (schéma shared/schemas/rules.schema.json)

## Sorties

- workflow.json : étapes, statuts, empreintes SHA-256 des fichiers soumis, entrées du journal
- journal.md : version lisible réécrite à chaque commande (étapes, schéma Mermaid d'avancement, décisions, revues, questions, liens vers les fichiers et notes)
- Livrables soumis : identifiants d'exigence liés à leur note du vault, texte et empreinte inchangés (liens retirés à l'export)
- Avec un vault Obsidian : index, Exigences/, Documents/, Glossaire/, Options/, ADR et Étapes/ (originaux liés si le vault est dans le dossier du projet)
- lecons.md et lecons.json : leçons par mission et par étape, retours récurrents, règles de complétude proposées

## Scripts

### `journal.py`

Fait respecter l'ordre des étapes et les portes de revue : démarrage après validation des étapes dont l'étape dépend (précédente ou champ after), validation d'une étape en revue dont les fichiers n'ont pas changé, retour qui fait reprendre l'étape puis les seules étapes dépendantes dont une entrée a changé ; donne les étapes prêtes en parallèle (ready) sous verrou ; note décisions (D-xxx) et événements (E-xxx) ; garde chaque version validée (commit local dans une mission avec dépôt git, sinon .historique/) et archive les entrées remplacées ; submit vide .myskills-tmp/ ; réécrit le vault après chaque commande ; upgrade met un workflow ancien au niveau des scripts (à blanc sauf --apply) ; mode hypothèses : portes validées provisoirement puis revue des hypothèses (confirm) ; init --from reprend les étapes déjà validées d'un autre workflow de la mission, integrate reporte une évolution terminée dans le dossier validé. Détail : references/moteur.md.

```text
uv run scripts/journal.py init|start|skip|log|submit|review|check|status|upgrade|mode|confirm|plan|integrate DOSSIER [ETAPE] [--title T] [--stages a,b | --definition NOM|DEF.json] [--vault VAULT] [--folder F] [--from DOSSIER] [--kind choix|hypothese|question] [--text T] [--why J] [--refs A,B] [--by agent|utilisateur] [--effect prix|solution|engagement] [--stops a,b|aucun] [--files F ...] [--decision valide|retour|hypothese] [--from-vault] [--submit] [--start a,b] [--skip c,d] [--apply] [--keep-definition] | --schema
```

| Option | Effet |
| --- | --- |
| `init DOSSIER` | crée workflow.json ; --definition (nom d'un workflow livré dans workflows/ : architecture, cloud-existant, revue-dossier, conformite, migration-cloud, urbanisation ; ou fichier JSON de définition : étapes, skills, livrables, contrôles) ou --stages (défaut : documents,exigences,architectures,schemas), --title, --vault (vault Obsidian de la mémoire partagée) et --folder (dossier des notes, défaut Workflows/&lt;titre&gt;) |
| `start DOSSIER ETAPE` | démarre l'étape si toutes les précédentes sont validées et que leurs livrables n'ont pas changé depuis |
| `log DOSSIER ETAPE` | note un choix, une hypothèse, une question ou la réponse de l'utilisateur à une question (--kind reponse --refs D-xxx : la question est close) : --kind, --text, --why (justification), --refs, --by |
| `submit DOSSIER ETAPE` | soumet les livrables à la revue : --files, chemins relatifs au dossier ; avec une définition, --files est facultatif (livrables pris dans la définition) et chaque livrable attendu doit être présent ; à une nouvelle soumission, liste dans changes les éléments ajoutés, retirés, modifiés et les fichiers changés |
| `review DOSSIER ETAPE` | réponse de l'utilisateur : --decision valide/retour et --text (ses mots), ou --from-vault (propriété revue et section « Votre retour » de sa note de revue dans le vault) ; --refs ; un retour ne remet à reprendre que l'étape ; sa nouvelle validation remet à reprendre les étapes commencées qui en dépendent dont une entrée (fichier lu d'une étape amont) a changé, les autres restent validées (impacts) ; --decision hypothese : validation provisoire en mode hypothèses (sans attendre l'utilisateur) |
| `status DOSSIER` | état, étape courante, prochaine action, fichiers validés modifiés |
| `--schema` | affiche le schéma de workflow.json sur une ligne |
| `skip DOSSIER ETAPE` | saute une étape facultative de la définition, même commencée, à la demande de l'utilisateur (--text : ses mots) ; les étapes suivantes peuvent démarrer |
| `--submit` | avec check : si tous les contrôles passent, soumet l'étape dans le même appel (livrables de la définition, comme submit sans --files) ; avec start : démarre l'étape, lance ses contrôles run puis la soumet de même, pour une étape que ses scripts produisent entièrement ; le rapport est alors celui de submit (command submit, checks gardés) |
| `check DOSSIER ETAPE` | lance en un appel les contrôles mécaniques du champ run de l'étape (une fois par fichier pour foreach, sautés si if ne trouve rien, avec --vault et --folder du workflow pour vault), depuis le dossier du workflow ; checks donne chaque commande et son résultat, errors les premières erreurs de chaque commande en échec, et toute commande qui a modifié le livrable d'une étape validée ; n'écrit rien dans workflow.json, sauf avec --submit |
| `upgrade DOSSIER` | remet le workflow au niveau des scripts actuels : définition livrée du même nom reprise (étapes nouvelles à faire, étapes retirées gardées si déjà menées, statuts, fichiers et entrées intacts), entrées des versions remplacées des étapes franchies passées à l'archive (superseded), vault de la mission retrouvé si le dossier a bougé, exigences non fonctionnelles ENF- renumérotées par catégorie (SECU-01, PERF-01... ; fichiers, journal et vault suivent, correspondance gardée dans le catalogue), journal.md réécrit, liens des livrables posés, mémoire du vault refaite ; à blanc par défaut (rapport upgrade), rejouable |
| `--apply` | avec upgrade : écrire les changements (défaut : à blanc, rien n'est écrit) |
| `--keep-definition` | avec upgrade : garder les étapes et consignes d'origine du workflow (refusé si l'ancienne définition n'est plus valide) |
| `--definition` | avec init : workflow livré ou fichier de définition ; avec upgrade : définition à suivre désormais (défaut : celle livrée du même nom) |
| `mode DOSSIER hypotheses|revue` | mode choisi par l'utilisateur, avec ses mots (--text) : hypotheses, l'agent avance seul (étapes facultatives selon leur règle auto, questions remplacées par des hypothèses à valider, portes validées provisoirement par review --decision hypothese) ; revue, retour à une porte par étape ; peut changer les arrêts d'un mode hypothèses déjà choisi |
| `confirm DOSSIER` | revue des hypothèses, à la fin ou en cours de route : les mots de l'utilisateur (--text) confirment les hypothèses encore ouvertes des étapes soumises et rendent définitives les validations provisoires ; le mode continue s'il reste des étapes ; refusé si un livrable a changé depuis |
| `plan DOSSIER` | choix groupé des étapes facultatives : sans option, liste celles qui restent à décider avec leur règle (plan.choices), sans rien écrire ; avec --start, --skip et --text, note les choix de l'utilisateur ; une étape non citée se décidera à son tour (plan.later) |
| `--start` | avec plan : étapes facultatives retenues, séparées par des virgules ; elles démarreront sans nouvelle question |
| `--skip` | avec plan : étapes facultatives refusées, sautées tout de suite (start pour y revenir) |
| `--from` | avec init : autre workflow de la mission dont chaque étape du même identifiant, validée par l'utilisateur et inchangée, est copiée et reprise comme validée (reused) ; un original modifié ensuite est signalé par status. Avec integrate : dossier de l'évolution |
| `integrate DOSSIER` | reporte dans le dossier validé DOSSIER les livrables complets (champ integrates des étapes) d'une évolution dont toutes les étapes sont franchies, à la demande de l'utilisateur (--text : ses mots) : l'ancienne version est gardée, les étapes restent validées ; refusé si le dossier a changé depuis le début de l'évolution |
| `--stops` | avec mode hypotheses : étapes où l'agent s'arrête pour la revue de l'utilisateur, séparées par des virgules, ou aucun (défaut : champ stops de la définition ; avant-vente : qualification, architectures, scenarios, chiffrage) |
| `--effect` | avec log --kind hypothese : ce que l'hypothèse change dans l'offre (engagement, prix, solution ; défaut : celui de l'étape), pour l'ordre de la revue des hypothèses |

Codes de sortie : 0 commande appliquée ; 1 commande ou message refusé (étape inconnue, ordre ou porte de revue non respectés, livrable validé modifié, fichier introuvable, définition ou workflow.json non conforme à son schéma) ; workflow.json inchangé.

### `vault_sync.py`

Écrit la mémoire partagée du workflow dans le vault Obsidian (notes d'exigence, option, décision, document source, étape, index et ADR, typées selon l'ontologie et vérifiées avant écriture), supprime les notes générées orphelines et vérifie chaque lien ; lancé par journal.py quand le vault est connu.

```text
uv run scripts/vault_sync.py DOSSIER [--vault VAULT] [--folder DOSSIER_DU_VAULT] [--data DOSSIER_DES_LIVRABLES]
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow |
| `--vault` | vault Obsidian (défaut : celui donné à journal.py init) |
| `--folder` | dossier des notes dans le vault (défaut : celui de workflow.json, sinon Workflows/&lt;titre&gt;) |
| `--data` | dossier des livrables (exigences.json, options.json, decision.json, adr-architecture.md), défaut : DOSSIER |

Codes de sortie : 0 notes écrites, tous les liens résolus ; 1 workflow.json ou vault introuvable, fichier lu non conforme au schéma du skill qui l'écrit (workflow.json, exigences.json, options.json, decision.json), note hors ontologie du vault, dont une exigence sans lien vers son document source ni déduction (rien n'est écrit), ou lien cassé.

### `lessons.py`

Capitalise les retours de revue sans modèle : regroupe par mission et par étape ceux qui disent la même chose, repère ceux qui reviennent d'une mission à l'autre et propose la règle de complétude qui les attraperait (chiffrage, revue) ; écrit lecons.md et lecons.json ; --apply ajoute les règles retenues au fichier de règles de la mission ou de l'utilisateur, validé avant écriture.

```text
uv run scripts/lessons.py DOSSIER [DOSSIER...] [--min-missions 2] [--out-dir DOSSIER] | --apply retenues.json --to mission|utilisateur [--mission DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | racine d'une mission (tous ses workflows) ou dossier d'un workflow (workflow.json) |
| `--min-missions` | nombre de missions où un retour doit revenir pour proposer une règle (défaut : 2) |
| `--out-dir` | dossier de lecons.md et lecons.json (défaut : le premier DOSSIER) |
| `--apply` | règles retenues par l'utilisateur, relues et corrigées depuis lecons.json, au schéma des règles de complétude |
| `--to` | avec --apply : mission (règles de la mission) ou utilisateur (communes à ses missions) |
| `--mission` | avec --apply --to mission : dossier de la mission (défaut : celui du fichier des règles retenues) |
| `--schema` | affiche le schéma JSON des règles retenues sur une ligne, puis s'arrête |

Codes de sortie : 0 leçons écrites, ou règles retenues ajoutées ; 1 dossier sans mission ni workflow, journal illisible, règles en place invalides, ou règles retenues invalides (chemin, valeur, expression) : rien n'est écrit.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider le catalogue d'exigences avant d'en écrire les notes.
- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : valider options.json et decision.json avant d'en écrire les notes.
- Utilise [`solution-estimate`](solution-estimate.md) (`estimate_build.py`, facultatif) : lire les postes attendus en place pour ne pas reproposer une règle qui couvre déjà un retour.
- Utilise [`architecture-review`](architecture-review.md) (`arch_review.py`, facultatif) : lire les scénarios attendus en place pour ne pas reproposer une règle qui couvre déjà un retour.
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Utilise [`requirements-catalog`](requirements-catalog.md) (`phases_build.py`, facultatif) : vault_sync.py : valider phases.json (clé de mémoire phases) avant d'écrire les notes phase.
- Passe la main à `utilisateur` : une étape est soumise : l'utilisateur la valide ou fait un retour.
- Passe la main à [`markdown-to-obsidian`](markdown-to-obsidian.md) : choisir le dossier et les tags du vault (vault_profile.py) avant journal.py init --vault.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **journal** : Portes de revue : ordre des étapes imposé, soumission, validation par l'utilisateur, retour qui ne remet à reprendre que l'étape revue.
- **workflow-delegation** : start nomme l'agent à qui confier l'étape : stage-expert pour une étape complexe sans agent, l'agent de la définition sinon, mode hypothèses compris ; rien pour une étape moyenne ni une fois l'étape soumise.
- **workflow-hypotheses** : Mode hypothèses : règle auto refusée sur une étape obligatoire, validation provisoire refusée hors du mode ; dans le mode, question refusée au profit d'une hypothèse à valider, porte validée provisoirement, règle auto de l'étape facultative dans next, export refusé (publish.py), revue des hypothèses par impact, confirmation ponctuelle puis globale.
- **workflow-arrets** : Mode hypothèses semi-automatique : arrêts de la définition ou choisis (--stops, aucun), porte tenue à l'arrêt, rien de nouveau ne démarre ; no-go soumis à l'utilisateur même sans arrêt, qui arrête le workflow une fois validé et se reprend par un retour ; hypothèses triées par effet, étapes facultatives en une ligne, confirmation en cours de route, rappel au retour en mode revue.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/decision-log/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/decision-log/contract.json)
