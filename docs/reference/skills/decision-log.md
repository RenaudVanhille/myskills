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

- workflow.json : étapes dans l'ordre (d'une définition JSON : un workflow livré de workflows/ ou fournie), statut, empreintes SHA-256 des fichiers soumis, entrées du journal
- journal.md : version lisible (étapes, schéma Mermaid d'avancement avec chaque étape obligatoire ou facultative et son statut, décisions et revues, questions), réécrite à chaque commande ; fichiers soumis, entrées, exigences et options y sont des liens Markdown vers le fichier ou la note du vault
- Livrables Markdown soumis (options.md, chiffrage.md, tracabilite.md...) : chaque identifiant d'exigence y devient un lien Markdown vers sa note du vault, sans changer le texte ni l'empreinte du fichier ; markdown-publish retire ces liens à l'export
- Avec un vault Obsidian : VAULT/&lt;dossier&gt;/ avec une note d'index, Exigences/, Documents/, Glossaire/, Options/, l'ADR et Étapes/&lt;étape&gt;.md avec ses livrables et ses décisions (sections D-xxx) (vault dans le dossier du projet : liens vers les originaux, une seule version de chaque fichier ; sinon copies dans Fichiers/)
- lecons.md et lecons.json : leçons par mission et par étape, retours récurrents entre missions, règles de complétude proposées (postes attendus du chiffrage, scénarios attendus de la revue) ; avec --apply, les règles retenues ajoutées au fichier de règles de la mission ou de l'utilisateur

## Scripts

### `journal.py`

Fait respecter l'ordre des étapes et les portes de revue (démarrage seulement après validation des étapes dont l'étape dépend, la précédente ou celles de son champ after, validation seulement d'une étape en revue dont les fichiers n'ont pas changé, retour qui remet à reprendre l'étape, puis, à sa nouvelle validation, les seules étapes qui en dépendent dont une entrée a changé), donne les étapes prêtes à mener en parallèle (ready), sérialise les commandes d'un même dossier (verrou), note comme décisions (D-xxx) chaque choix, hypothèse, question, réponse, retour et saut, et comme événements d'étape (E-xxx, historique replié, sans note dans le vault) soumissions, validations, passages et rapports, et détecte un fichier validé modifié depuis ; chaque version validée est gardée dans .historique/ETAPE/DATE/ (dans une mission avec son dépôt git, un commit local valide(ETAPE) à la place ; une étape reprise se refait sur place, sans copie à côté) ; à sa validation, les entrées des versions remplacées passent à l'archive (section repliée de journal.md). Quand plus aucune étape n'est en cours, submit vide .myskills-tmp/ (fichiers de travail des agents) du dossier et de ses sous-dossiers directs. Avec un vault, réécrit après chaque commande la mémoire partagée dans Obsidian (vault_sync.py). upgrade remet un workflow ouvert avec une version antérieure au niveau des scripts actuels (définition livrée reprise sans perdre l'avancement, vault de la mission retrouvé, journal.md, liens des livrables, mémoire), à blanc sauf --apply. En mode hypothèses, choisi par l'utilisateur (mode), l'agent avance sans attendre : étapes facultatives selon leur règle auto, questions refusées au profit d'hypothèses à valider, portes validées provisoirement (review --decision hypothese), puis revue des hypothèses par l'utilisateur, les plus lourdes d'abord (confirm).

```text
uv run scripts/journal.py init|start|skip|log|submit|review|check|status|upgrade|mode|confirm DOSSIER [ETAPE] [--title T] [--stages a,b | --definition NOM|DEF.json] [--vault VAULT] [--folder F] [--kind choix|hypothese|question] [--text T] [--why J] [--refs A,B] [--by agent|utilisateur] [--files F ...] [--decision valide|retour|hypothese] [--from-vault] [--submit] [--apply] [--keep-definition] | --schema
```

| Option | Effet |
| --- | --- |
| `init DOSSIER` | crée workflow.json ; --definition (nom d'un workflow livré dans workflows/ : architecture, cloud-existant, revue-dossier, conformite, migration-cloud ; ou fichier JSON de définition : étapes, skills, livrables, contrôles) ou --stages (défaut : documents,exigences,architectures,schemas), --title, --vault (vault Obsidian de la mémoire partagée) et --folder (dossier des notes, défaut Workflows/&lt;titre&gt;) |
| `start DOSSIER ETAPE` | démarre l'étape si toutes les précédentes sont validées et que leurs livrables n'ont pas changé depuis |
| `log DOSSIER ETAPE` | note un choix, une hypothèse, une question ou la réponse de l'utilisateur à une question (--kind reponse --refs D-xxx : la question est close) : --kind, --text, --why (justification), --refs, --by |
| `submit DOSSIER ETAPE` | soumet les livrables à la revue : --files, chemins relatifs au dossier ; avec une définition, --files est facultatif (livrables pris dans la définition) et chaque livrable attendu doit être présent ; à une nouvelle soumission, liste dans changes les éléments ajoutés, retirés, modifiés et les fichiers changés |
| `review DOSSIER ETAPE` | réponse de l'utilisateur : --decision valide/retour et --text (ses mots), ou --from-vault (propriété revue et section « Votre retour » de sa note de revue dans le vault) ; --refs ; un retour ne remet à reprendre que l'étape ; sa nouvelle validation remet à reprendre les étapes commencées qui en dépendent dont une entrée (fichier lu d'une étape amont) a changé, les autres restent validées (impacts) ; --decision hypothese : validation provisoire en mode hypothèses (sans attendre l'utilisateur) |
| `status DOSSIER` | état, étape courante, prochaine action, fichiers validés modifiés |
| `--schema` | affiche le schéma de workflow.json sur une ligne |
| `skip DOSSIER ETAPE` | saute une étape facultative de la définition, à la demande de l'utilisateur (--text : ses mots) ; les étapes suivantes peuvent démarrer |
| `--submit` | avec check : si tous les contrôles passent, soumet l'étape dans le même appel (livrables de la définition, comme submit sans --files) ; avec start : démarre l'étape, lance ses contrôles run puis la soumet de même, pour une étape que ses scripts produisent entièrement ; le rapport est alors celui de submit (command submit, checks gardés) |
| `check DOSSIER ETAPE` | lance en un appel les contrôles mécaniques du champ run de l'étape (une fois par fichier pour foreach, sautés si if ne trouve rien, avec --vault et --folder du workflow pour vault), depuis le dossier du workflow ; checks donne chaque commande et son résultat, errors les premières erreurs de chaque commande en échec, et toute commande qui a modifié le livrable d'une étape validée ; n'écrit rien dans workflow.json, sauf avec --submit |
| `upgrade DOSSIER` | remet le workflow au niveau des scripts actuels : définition livrée du même nom reprise (étapes nouvelles à faire, étapes retirées gardées si déjà menées, statuts, fichiers et entrées intacts), entrées des versions remplacées des étapes franchies passées à l'archive (superseded), vault de la mission retrouvé si le dossier a bougé, exigences non fonctionnelles ENF- renumérotées par catégorie (SECU-01, PERF-01... ; fichiers, journal et vault suivent, correspondance gardée dans le catalogue), journal.md réécrit, liens des livrables posés, mémoire du vault refaite ; à blanc par défaut (rapport upgrade), rejouable |
| `--apply` | avec upgrade : écrire les changements (défaut : à blanc, rien n'est écrit) |
| `--keep-definition` | avec upgrade : garder les étapes et consignes d'origine du workflow (refusé si l'ancienne définition n'est plus valide) |
| `--definition` | avec init : workflow livré ou fichier de définition ; avec upgrade : définition à suivre désormais (défaut : celle livrée du même nom) |
| `mode DOSSIER hypotheses|revue` | mode choisi par l'utilisateur, avec ses mots (--text) : hypotheses, l'agent avance seul (étapes facultatives selon leur règle auto, questions remplacées par des hypothèses à valider, portes validées provisoirement par review --decision hypothese) ; revue, retour à une porte par étape |
| `confirm DOSSIER` | revue des hypothèses, une fois toutes les étapes validées ou sautées : les mots de l'utilisateur (--text) confirment les hypothèses encore ouvertes et rendent définitives les validations provisoires ; refusé si un livrable a changé depuis |

Codes de sortie : 0 commande appliquée ; 1 commande ou message refusé (étape inconnue, ordre ou porte de revue non respectés, livrable validé modifié, fichier introuvable, définition ou workflow.json non conforme à son schéma) ; workflow.json inchangé.

### `vault_sync.py`

Écrit la mémoire partagée du workflow dans un vault Obsidian : une note par exigence, option, entrée du journal et document source (relation extrait-de), une note par étape soumise avec ses livrables, une note d'index et l'ADR, typées selon l'ontologie du vault et vérifiées avant l'écriture, depuis workflow.json et les livrables nommés dans memory ; supprime les notes générées orphelines et vérifie chaque lien. Lancé par journal.py après chaque commande quand le vault est connu. Rapport JSON (0 succès, 1 erreur).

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

Capitalise les retours de revue sans modèle : lit les retours du journal de chaque workflow des missions données, les regroupe par mission et par étape en rapprochant ceux qui disent la même chose (mots significatifs communs), repère ceux qui reviennent dans plusieurs missions et, pour une étape de chiffrage ou de revue, propose la règle de complétude qui les attraperait (poste attendu de solution-estimate, scénario attendu d'architecture-review) sauf si une règle en place les couvre déjà ; écrit lecons.md et lecons.json, relus. Avec --apply, ajoute les règles retenues par l'utilisateur au fichier de règles de la mission (references.regles de mission.json) ou de l'utilisateur (MYSKILLS_REGLES, sinon ~/.myskills/regles.json), validé avant l'écriture.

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
- **workflow-hypotheses** : Mode hypothèses : règle auto refusée sur une étape obligatoire, validation provisoire refusée hors du mode ; dans le mode, question refusée au profit d'une hypothèse à valider, porte validée provisoirement, règle auto de l'étape facultative dans next, export refusé (publish.py), revue des hypothèses par impact, confirmation ponctuelle puis globale.
- **workflow-facultative** : Étape facultative d'une définition : proposée à l'utilisateur, sautée avec ses mots (skip) ; une étape obligatoire ne se saute pas ; la suivante démarre après le saut ; un retour antérieur ne touche ni l'étape sautée ni l'étape en cours, et sa nouvelle validation ne remet pas à reprendre une étape dont l'entrée n'a pas changé.
- **workflow-entrees** : Retour sur le modèle de données : à la nouvelle validation, seules les étapes qui lisent un fichier changé (inputs de la définition) sont remises à reprendre ; architectures et schémas restent validés, leurs fichiers intacts ; une nouvelle session est conseillée après le retour et après les invalidations, et start ou status redonnent le texte du retour ou de l'invalidation (rework).

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/decision-log/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/decision-log/contract.json)
