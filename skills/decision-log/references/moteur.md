# Moteur de workflow : cas particuliers

À lire seulement quand l'agent `architecture-workflow` le dit : plusieurs
étapes prêtes en même temps, retour sur une étape validée, annotations,
livraison PowerPoint, mission.

## Choix groupé des étapes facultatives

Une définition avec un champ `plan` (`avant-vente`) fait choisir les étapes
facultatives en une fois, quand les étapes de `plan.after` sont franchies :

1. `plan DOSSIER` : `plan.choices` donne chaque étape, son libellé et sa
   `rule` (quand la faire).
2. Une seule question : la liste en deux groupes, « à faire » et « à
   laisser », selon ces règles et ce que disent le dépouillement et les
   exigences, une raison courte par étape. Une étape `on_request` se cite à
   part, sans avis.
3. `plan DOSSIER --start a,b --skip c,d --text "<ses mots>"` : les refusées
   sont sautées, les retenues démarrent à leur tour sans nouvelle question,
   celles qu'il laisse en suspens (`plan.later`) se demandent à leur tour.

Une étape retenue d'avance dont la `rule` n'est pas remplie (partie IA d'une
solution sans IA, par exemple) bloquerait celles qui en dépendent : avant de
la démarrer, demande s'il faut la sauter, en même temps que la prochaine
revue. Commencée et sans objet, elle se saute aussi (`skip`, avec ses mots).

Pendant l'attente, les étapes obligatoires prêtes avancent. Il change
d'avis : `plan` à nouveau pour une étape pas encore commencée, `start` pour
une étape sautée.

## Étapes en parallèle

Quand `ready` liste plusieurs étapes (par exemple revue et chiffrage après
les schémas) :

1. Demander en une seule question celles qui sont facultatives et pas
   encore choisies.
2. `start` chacune de celles retenues.
3. Lancer en même temps un sous-agent par étape : l'agent de `delegate`
   (rapport de `start`), sinon un sous-agent au modèle du niveau de l'étape
   (`level`). Une étape moyenne confiée à un agent complexe tourne au modèle
   standard, si l'outil accepte un modèle par appel. Il reçoit le seul `stage` de son `start`, le
   dossier et les chemins des scripts de ses skills ; il produit les
   livrables, lance les `checks` (`check --submit` s'il y a un `run`) et
   note ses choix au journal (`journal.py` attend son tour, rien ne se
   perd).
4. Soumettre les étapes qui ne le sont pas encore et présenter leurs revues
   ensemble.

Sans outil de sous-agent, les mener l'une après l'autre.

## Retour sur une étape validée

`review --decision retour` remet à reprendre l'étape seule : la reprendre
par éditions ciblées en gardant les identifiants, puis la soumettre. À sa
validation, `impacts.redo` liste les étapes dont une entrée a changé, déjà
remises à reprendre : les reprendre dans l'ordre, chacune avec sa revue.
Les étapes de `impacts.kept` restent validées : ne pas les relancer ni
réécrire leurs livrables (schémas compris). Chaque version validée est
gardée : dans une mission qui a son dépôt git, par le commit
`valide(ETAPE)` (`git log`, `git diff` pour comparer) ; sinon dans
`.historique/ETAPE/DATE/`. Les livrables se reprennent sur place, jamais de
copie `.avant-*` ou `.v1` à côté. Les fichiers machine (JSON, CSV, Mermaid,
SQL, YAML) s'écrivent dans `donnees/` comme le dit la définition ; les
scripts mettent leurs sorties lisibles (`.md`, `.drawio`, `.png`...) à la
racine du workflow. Ce dépôt reste local : ne le poussez
jamais.

Seules les décisions sont numérotées D-xxx et ont une ligne du tableau
« Décisions » de journal.md et une note dans le vault : choix, hypothèses,
questions et réponses, retours, sauts, annotations. Les soumissions,
validations, invalidations, passages de main et rapports d'agent sont des
événements E-xxx, gardés dans workflow.json (statuts, empreintes, retours
y renvoient) et listés dans la section repliée « Historique des étapes ».
Ne notez pas de `log` pour une simple validation ou un message de suivi.
Un journal tenu avant cette règle perd ce bruit à `upgrade --apply`
(`upgrade.noise`, repris par `mission.py upgrade`) : seules restent, par
étape, la dernière soumission et la dernière validation ou invalidation,
renumérotées E-xxx ; l'état d'avant reste dans le commit git de la mission.

Le journal reste compact sur un workflow rejoué : à la validation (ou au
saut) d'une étape, les entrées de ses versions précédentes (choix,
hypothèses, passages, soumissions, retour ou invalidation qui l'a rouverte)
et ses soumissions remplacées passent à `archive` dans `workflow.json`, avec
l'entrée qui les remplace (`superseded_by`, rapport `superseded`). Rien
n'est supprimé : `journal.md` les range dans une section « Archives »
repliée, le vault n'en garde pas de note, `lessons.py` en lit toujours les
retours. Une question ouverte, ou dont la réponse est active, reste active.
Les identifiants ne sont jamais réattribués. Un journal
rejoué avant cette règle s'allège par `upgrade DOSSIER --apply`.

## Annotations et réponses

- `annotations` du rapport (écrites par l'utilisateur dans Obsidian) :
  répondre à chaque question, tenir compte de chaque retour dans l'étape en
  cours, et le tracer (`log --refs D-xxx`).
- Réponse de l'utilisateur à une question du journal : `log --kind reponse
  --refs D-xxx --by utilisateur --text "<ses mots>"` ; la question est close.

## Livraison PowerPoint

`document-publisher` rend un `next` vers l'agent externe `concepteur-deck` :
le lancer avec ce message, puis rendre la main à `document-publisher` pour
le `--check` de son `todo`.

## Entrées d'un autre workflow

Un motif `../` du champ `inputs` (exigences ou options du workflow parent,
lues par une restitution) est pris en empreinte au démarrage de l'étape.
S'il change ensuite, `status` avertit (« fichiers extérieurs modifiés après
validation », repris par `mission.py status`) : montrez-le à l'utilisateur,
qui décide du retour.

## Document reçu en cours de route

`status` compare `documents/` à ce que chaque étape a lu à son démarrage
(« documents reçus changés ») : rectificatif, réponses de l'acheteur, pièce
remplacée. Dites-le tout de suite à l'utilisateur ; s'il en tient compte,
`review --decision retour` sur l'étape citée la première (`documents` le plus
souvent) : convertir le seul document changé, puis suivre `impacts.redo`.

## Mission

- Nouvelle avant-vente ou revue hors mission : `mission.py init DOSSIER
  --nature avant-vente|revue --name "<projet>"` (skill `mission-workspace`)
  démarre le workflow de sa nature, vault compris ; si l'utilisateur cite
  le référentiel de son client, ajoute `--referentiel DOSSIER` (ses notes
  sont copiées dans le vault).
- Second workflow dans une mission ouverte (cadrage après une avant-vente
  gagnée, conformité, évolution, restitution...) : `mission.py workflow
  DOSSIER --add <workflow> [--folder <sous-dossier>]`, jamais `journal.py
  init` seul, qui le laisserait hors du point de la mission. Les étapes du
  même nom déjà validées sont copiées et reprises (`started.0.reused`) :
  dites lesquelles, et continuez dans le sous-dossier. L'original reste la
  référence : s'il change, `status` le signale.
- Évolution adoptée : `journal.py integrate DOSSIER --from evolution --text
  "<ses mots>"` reporte exigences, contrat, modèle et recette dans le dossier validé,
  seulement à la demande de l'utilisateur. Une exigence nouvelle hors de
  l'option d'origine (`MIS-01` de `mission.py check`) s'accepte en citant
  l'ADR de l'évolution.
- Hors mission, avec un vault : le dossier du vault est choisi par
  `vault_profile.py` (skill `markdown-to-obsidian`) avant `journal.py init
  --vault VAULT --folder <dossier>`.
- Avant de livrer un dossier ou une offre d'une mission : `mission.py check
  DOSSIER` (cohérence entre livrables, à corriger ou à faire accepter avec
  la raison de l'utilisateur). Un `next` qui propose de verser des notes au
  référentiel du client : montre le `referentiel.py push` à blanc, `--apply`
  seulement avec son accord.
- Un avertissement de `mission.py status` sur des copies de sauvegarde ou
  des dossiers de travail à ranger : montre `mission.py tidy DOSSIER` à
  blanc, puis `--apply` avec l'accord de l'utilisateur.

## Mode hypothèses

À la seule demande de l'utilisateur (« avance seul », « semi-auto », « pose
des hypothèses »), `journal.py mode DOSSIER hypotheses --text "<ses mots>"`
(`mode DOSSIER revue` pour en sortir). Il s'arrête alors aux étapes `stops`
de la définition (avant-vente : go / no-go, options, scénarios, chiffrage).
« Sans aucune question », « jusqu'au bout » : `--stops aucun` ; des arrêts
nommés par l'utilisateur : `--stops a,b`, modifiables en cours de route par
la même commande. Dis en une phrase où tu t'arrêteras. Ensuite :

- `log --kind question` est refusé : notez l'hypothèse retenue (`log
  --kind hypothese --why`), marquée à valider.
- `next` donne la règle `auto` de chaque étape facultative (faire, sauter,
  ou à l'agent de juger) ; le choix devient une hypothèse à valider.
- Une hypothèse qui change un engagement, le prix ou la solution le dit
  (`log ... --effect engagement|prix|solution`, sinon l'effet de son étape) :
  elle passe en tête de la revue.
- Une porte se franchit par `review --decision hypothese` : validation
  provisoire (statut `validee`, `provisional` dans le rapport), qui libère
  les étapes suivantes.
- À un arrêt, ou devant un no-go (toujours soumis à l'utilisateur), rien de
  nouveau ne démarre : présente les livrables, `hypotheses` et `choices`.
  Sa validation (`review --decision valide`) confirme aussi les hypothèses de
  l'étape ; `confirm` confirme celles d'avant s'il les valide. Le mode
  continue ensuite jusqu'au prochain arrêt.
- Un no-go validé arrête le workflow, dans tous les modes ; un retour sur la
  qualification le reprend.
- `delegate` vaut aussi dans ce mode : chaque étape complexe part à son
  agent, avec « mode hypothèses » dans la consigne. Avancer seul ne veut pas
  dire tout faire au modèle du moteur.
- Où une consigne attend la réponse de l'utilisateur, prenez la
  recommandation ou le repli « sans réponse », noté en hypothèse.
- Une fois toutes les étapes menées, `next` demande la revue des
  hypothèses : arrêtez-vous et présentez le champ `hypotheses`, classé par
  effet puis par étapes en aval, et `choices` (étapes facultatives faites ou
  sautées) en une seule ligne ; les livrables sont des brouillons. L'utilisateur confirme ou corrige une hypothèse (`log --kind
  reponse --refs D-xxx --by utilisateur`), fait un retour sur une étape
  (`review --decision retour`, reprise sélective), puis valide le tout :
  `confirm DOSSIER --text "<ses mots>"`, refusé si un livrable a changé
  depuis sa validation provisoire. `confirm` marche aussi avant la fin,
  quand il relit en cours de route.
- Avant `confirm`, `publish.py` et `pptx_publish.py` (skill
  `markdown-publish`) refusent d'exporter, sauf brouillon interne
  demandé par l'utilisateur (`--draft`).

