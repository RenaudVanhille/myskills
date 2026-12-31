---
name: decision-log
description: "Tient l'état d'un workflow à étapes avec portes de revue humaine et trace chaque choix, hypothèse, question, retour et validation dans un journal (workflow.json et journal.md). Une étape ne démarre qu'après validation de celles dont elle dépend, et des étapes indépendantes se mènent en parallèle ; un fichier validé puis modifié est détecté. À utiliser pour piloter un workflow prédictible où l'utilisateur relit chaque étape et où toutes les décisions doivent être tracées."
---

# decision-log

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Le script
tient l'état et applique les règles ; vous n'écrivez jamais `workflow.json`
ni `journal.md` à la main.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : simple (modèle léger).
- **Entrées** : Dossier du workflow ; Commande (init, start, log, check, submit, review, status, upgrade, mode, confirm, handoff, report), avec l'étape, le texte et les références (exigences, options, entrées) ; Facultatif : un vault Obsidian, mémoire partagée entre agents, sessions et utilisateur ; Pour capitaliser : une ou plusieurs missions (ou dossiers de workflow), dont les retours du journal sont lus ; puis les règles retenues par l'utilisateur (schéma shared/schemas/rules.schema.json).
- **Sorties** : workflow.json : étapes, statuts, empreintes SHA-256 des fichiers soumis, entrées du journal ; journal.md : version lisible réécrite à chaque commande (étapes, schéma Mermaid d'avancement, décisions, revues, questions, liens vers les fichiers et notes) ; Livrables soumis : identifiants d'exigence liés à leur note du vault, texte et empreinte inchangés (liens retirés à l'export) ; Avec un vault Obsidian : index, Exigences/, Documents/, Glossaire/, Options/, ADR et Étapes/ (originaux liés si le vault est dans le dossier du projet) ; lecons.md et lecons.json : leçons par mission et par étape, retours récurrents, règles de complétude proposées.
- **`journal.py`** : Fait respecter l'ordre des étapes et les portes de revue : démarrage après validation des étapes dont l'étape dépend (précédente ou champ after), validation d'une étape en revue dont les fichiers n'ont pas changé, retour qui fait reprendre l'étape puis les seules étapes dépendantes dont une entrée a changé ; donne les étapes prêtes en parallèle (ready) sous verrou ; note décisions (D-xxx) et événements (E-xxx) ; garde chaque version validée (commit local dans une mission avec dépôt git, sinon .historique/) et archive les entrées remplacées ; submit vide .myskills-tmp/ ; réécrit le vault après chaque commande ; upgrade met un workflow ancien au niveau des scripts (à blanc sauf --apply) ; mode hypothèses : portes validées provisoirement puis revue des hypothèses (confirm) ; init --from reprend les étapes déjà validées d'un autre workflow de la mission, integrate reporte une évolution terminée dans le dossier validé. Détail : references/moteur.md. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **`vault_sync.py`** : Écrit la mémoire partagée du workflow dans le vault Obsidian (notes d'exigence, option, décision, document source, étape, index et ADR, typées selon l'ontologie et vérifiées avant écriture), supprime les notes générées orphelines et vérifie chaque lien ; lancé par journal.py quand le vault est connu. Rapport JSON (0 succès, 1 erreur).
- **`lessons.py`** : Capitalise les retours de revue sans modèle : regroupe par mission et par étape ceux qui disent la même chose, repère ceux qui reviennent d'une mission à l'autre et propose la règle de complétude qui les attraperait (chiffrage, revue) ; écrit lecons.md et lecons.json ; --apply ajoute les règles retenues au fichier de règles de la mission ou de l'utilisateur, validé avant écriture. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `requirements-catalog` (`req_build.py`, facultatif : sans lui, avertissement) : valider le catalogue d'exigences avant d'en écrire les notes.
- **Dépend de** `architecture-options` (`options_build.py`, facultatif : sans lui, avertissement) : valider options.json et decision.json avant d'en écrire les notes.
- **Dépend de** `solution-estimate` (`estimate_build.py`, facultatif : sans lui, avertissement) : lire les postes attendus en place pour ne pas reproposer une règle qui couvre déjà un retour.
- **Dépend de** `architecture-review` (`arch_review.py`, facultatif : sans lui, avertissement) : lire les scénarios attendus en place pour ne pas reproposer une règle qui couvre déjà un retour.
- **Dépend de** `markdown-to-obsidian` (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- **Dépend de** `mission-workspace` (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- **Dépend de** `requirements-catalog` (`phases_build.py`, facultatif : sans lui, avertissement) : vault_sync.py : valider phases.json (clé de mémoire phases) avant d'écrire les notes phase.
- **Vault Obsidian** : écrit les notes de type `workflow`, `etape`, `revue`, `exigence`, `terme`, `document`, `option-architecture`, `decision`, `adr`, `phase`, selon l'ontologie du vault (`vault_ontology.py` du skill markdown-to-obsidian).
- **Passe la main** à l'utilisateur : une étape est soumise : l'utilisateur la valide ou fait un retour.
- **Passe la main** au skill `markdown-to-obsidian` : choisir le dossier et les tags du vault (vault_profile.py) avant journal.py init --vault.

## 1. Le cycle d'une étape

```text
a-faire --start--> en-cours --submit--> en-revue --review valide--> validee
                                            |
                                            +--review retour--> a-reprendre --start--> en-cours ...
```

| Commande | Quand | Le script refuse si |
| --- | --- | --- |
| `init DOSSIER [--definition NOM\|DEF.json \| --stages a,b,c] [--title T] [--vault VAULT --folder F]` | une fois, au début | `workflow.json` existe déjà, définition introuvable ou non conforme, vault introuvable |
| `start DOSSIER ETAPE [--submit]` | avant de travailler sur l'étape ; avec `--submit`, pour une étape que ses scripts produisent entièrement : contrôles et soumission dans le même appel | une étape dont elle dépend n'est pas validée, ou un de ses livrables a changé depuis |
| `log DOSSIER ETAPE --kind choix\|hypothese\|question\|reponse --text T --why J --refs EF-001,A` | à chaque choix qui demande du jugement ; `reponse --refs D-xxx` : la réponse de l'utilisateur, qui close la question | l'étape n'est pas en cours (sauf question et réponse) ; une réponse ne cite aucune question ouverte |
| `check DOSSIER ETAPE [--submit]` | descriptions de l'étape écrites, si sa définition a un champ `run` : tous ses contrôles en un appel ; avec `--submit`, soumission dans le même appel à zéro erreur | l'étape n'est pas démarrée, pas de `run` ; une erreur par contrôle en échec |
| `submit DOSSIER ETAPE [--files F ...]` | livrables vérifiés par leurs scripts | l'étape n'est ni en cours ni en revue (une étape en revue se soumet à nouveau si ses livrables changent), fichier introuvable, livrable attendu par la définition absent |
| `review DOSSIER ETAPE --decision valide\|retour --text "..."` | quand l'utilisateur a répondu | validation : étape pas en revue, ou fichiers modifiés depuis la soumission |
| `review DOSSIER ETAPE --from-vault` | l'utilisateur a rempli sa note de revue dans Obsidian | pas de vault, note sans propriété `revue` |
| `handoff DOSSIER --file M.json` | avant d'envoyer un message de passage | message non conforme, fichier introuvable |
| `report DOSSIER --file R.json` | avant de rendre le rapport final d'un agent | rapport non conforme, fichier introuvable |
| `status DOSSIER` | pour reprendre un workflow | - |
| `upgrade DOSSIER [--apply] [--keep-definition]` | workflow d'une version antérieure : à blanc, puis `--apply` (dans une mission : `mission.py upgrade`, qui garde l'état d'avant) | définition introuvable ou invalide |

Le rapport donne toujours `current` (étape courante) et `next` (prochaine
action) : suivez `next`, ne le déduisez pas vous-même. À une nouvelle
soumission, `changes` liste les exigences, options et fichiers ajoutés,
retirés ou modifiés depuis la version relue : présentez-les à l'utilisateur
pour qu'il ne relise que ce qui a changé.

Avec une définition, le rapport de `init`, `start` et `status` donne aussi
`stage` : l'étape à produire (skills, agent, entrées, livrables attendus,
contrôles à lancer, consignes). Suivez-le ; si l'étape a un champ `run`,
écrivez toutes ses descriptions puis lancez `check` une fois, au lieu de
chaque contrôle à part (un tour au lieu d'un par script), avec `--submit`
pour soumettre dans le même appel ; `submit` sans `--files` soumet
les livrables de la définition. `ready` liste les étapes qui peuvent
démarrer maintenant : quand il y en a plusieurs, elles se mènent en
parallèle (section 2).

`handoff` et `report` (`--json '<une ligne>'` au lieu de `--file`)
fonctionnent aussi hors workflow : ils valident alors sans tracer.

## 2. Workflows décrits en JSON

`--definition` prend un workflow livré dans `workflows/` ou un fichier JSON
de même forme (`--schema` : `$defs.definition`). Étapes de chacun et
exemple de définition : `references/workflows.md`, à lire seulement pour
en choisir ou en écrire un. Étapes en parallèle, retour sur une étape
validée et mission : `references/moteur.md`, à lire quand le cas se
présente.

Par défaut, une étape dépend de la précédente ; `after` donne celles dont
elle dépend vraiment, et quand `ready` en donne plusieurs, elles se mènent
en parallèle. Champs d'une définition (`deliverables`, `optional`, `after`,
`phase`) : `references/workflows.md`.

## 3. Règles

- **Revue humaine** : n'appelez `review` qu'avec la réponse explicite de
  l'utilisateur, et mettez ses mots dans `--text`. Une validation n'est
  jamais déduite d'un silence.
- **Mode hypothèses** : seulement à la demande de l'utilisateur (`mode
  DOSSIER hypotheses --text "<ses mots>"`), avec les arrêts de la
  définition ou les siens (`--stops`) ; déroulé dans
  `references/moteur.md`, à lire alors.
- **Retour** : `review --decision retour` remet l'étape à reprendre, elle
  seule, même déjà validée : c'est la seule façon de revenir en arrière. À
  sa nouvelle validation, seules les étapes dont une entrée a changé sont
  remises à reprendre (`impacts.redo`) ; les autres restent validées
  (`impacts.kept`). Déroulé : `references/moteur.md`.
- **Choix tracés** : notez avec `log` chaque décision prise sans
  l'utilisateur (outil choisi, exigence déduite, phrase écartée, note
  attribuée, hypothèse), en une phrase, avec sa justification (`--why`) et
  les identifiants concernés (`--refs`). Une question que seul l'utilisateur
  peut trancher se note `--kind question` et se pose à la revue ; sa
  réponse se note `--kind reponse --refs D-xxx` (ses mots), ce qui la close.
  `status` ne compte que les questions ouvertes, et valider une étape qui en
  a encore donne un avertissement.
- **Fichiers figés** : `submit` enregistre l'empreinte de chaque fichier. Si
  un fichier validé change, `status` l'avertit : faites revoir l'étape
  (`review --decision retour`) plutôt que de continuer.

`journal.md` est la version lisible, à joindre au dossier livré. Son schéma
« Avancement » (Mermaid, repris dans la note d'index du vault) montre chaque étape,
obligatoire ou facultative (tirets), colorée selon son statut : ne pas le recopier.

**Capitaliser les retours** (fin de mission, ou à la demande) :
`lessons.py`, jamais sans l'accord de l'utilisateur sur les règles gardées ;
déroulé dans `references/lecons.md`.

## 4. Mémoire partagée dans Obsidian

Avec `init --vault VAULT` (et `--folder`, défaut `Workflows/<titre>`),
chaque commande réécrit dans le vault les notes du workflow (exigences,
documents, glossaire, options, décisions, ADR, index), typées selon
l'ontologie du vault. C'est la mémoire commune des agents, des sessions et
de l'utilisateur : pour reprendre un workflow ou retrouver une décision,
interrogez-la avec `vault_query.py` (skill `markdown-to-obsidian` : `--type
decision`, `--related "Option A"`, `--where statut=ouvert`), qui rend un JSON
court, plutôt que de lire les notes.

L'utilisateur peut valider dans Obsidian (`review --from-vault`) et écrire
sous « Mes notes » : ses callouts `[!question]` et `[!retour]` arrivent dans
le champ `annotations` du rapport, à prendre en compte. Notes écrites, revue
dans le vault, choix du dossier : `references/vault.md`, à lire seulement
dans ces cas. Hors journal, `vault_sync.py DOSSIER --vault VAULT` refait la
synchronisation.
