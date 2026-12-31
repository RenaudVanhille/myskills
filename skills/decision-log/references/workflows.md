# Workflows livrés et forme d'une définition

À lire seulement pour choisir un workflow livré ou en écrire un.

`--definition` prend un workflow livré dans `workflows/` ou un fichier JSON
de même forme (`--schema` : `$defs.definition`) :

| Workflow | Étapes |
| --- | --- |
| `architecture` | documents, exigences, domaines (facultative), progiciel et solution-ia (sur demande), architectures, scenarios (sur demande), schemas, puis revue et chiffrage en parallèle, et dossier (facultatives) : des documents du projet au dossier d'architecture technique |
| `cloud-existant` | description, puis schemas et menaces en parallèle : du code d'infrastructure au schéma cloud et au modèle STRIDE |
| `revue-dossier` | documents, exigences, revue, avis (facultative) : instruire un dossier reçu pour un comité, sans concevoir d'options |
| `conformite` | exigences et description en parallèle, composants (facultative), menaces, puis rgpd et reglementaire (DORA, NIS2, Data Act, CRA..., facultative) en parallèle, plan : menaces STRIDE, qualification de l'hébergeur, registre et AIPD RGPD, puis plan d'actions et dossier de conformité |
| `migration-cloud` | exigences, evaluation, puis cible suivie de la reprise, du chiffrage et de l'exploitation (avec réversibilité), en parallèle de la feuille-de-route (avec conduite du changement), risques et dossier (reprise, chiffrage, exploitation, risques et dossier facultatifs) : évaluation 6R et vagues, architecture cible, trajectoire avec chemin critique |
| `urbanisation` | inventaire, diagnostic, cible, trajectoire (avec conduite du changement), chiffrage et risques (facultatives), dossier : du SI entier à son schéma directeur, POS de l'existant et de la cible, doublons, données de référence, couplage, sort de chaque application et paliers |
| `maquettes` | design-system, pages, ux, decoupage : des maquettes d'écrans aux pages HTML comparées, à la revue UX et aux lots du chiffrage frontend (constats UX retenus compris) |
| `avant-vente` | documents, depouillement, qualification, exigences, questions, domaines, secteur, progiciel, solution-ia (facultatives), architectures, scenarios (sur demande), schemas, reprise, maquettes, revue, exploitation, backend, chiffrage, risques, conformite, planning, ecoconception (facultatives), registre, note-offre, memoire, jury (facultatives), controle-offre, soutenance (facultative) : réponse à un appel d'offres, des documents reçus à l'offre |
| `cadrage` | documents, comptes-rendus, processus (facultative), exigences, domaines, secteur (facultatives), modele-donnees, progiciel et solution-ia (sur demande), architectures, decision, dimensionnement, interfaces, droits (facultative), recette, puis schemas, chiffrage, dossier et developpement (facultatives) : cadrage d'un projet : ateliers, processus, exigences, données, dimensionnement, interfaces et recette |
| `documentation` | documents, puis notes (facultative) et synthese en parallèle, schemas, document : de documents en vrac à une documentation pour un public donné |
| `restitution` | messages, puis schemas et presentation en parallèle, document : restitution de l'option retenue au comité ou aux décideurs, dans le sous-dossier restitution/ d'un dossier validé |
| `retro-documentation` | code, puis constat, infrastructure, composants et donnees (facultatives) en parallèle, processus (facultative), domaines, revue, trajectoire et dossier (facultatives) : d'une application existante (graphe graphify) à son architecture constatée et à sa trajectoire de modernisation |
| `evolution` | documents, exigences, puis contrats, donnees et options en parallèle, decision, schemas, revue, recette, chiffrage (toutes facultatives), dossier : demande de changement sur une solution validée, dans le sous-dossier evolution/, puis report dans le dossier validé (`integrate`) |

```json
{"name": "revue-code", "title": "Revue d'un dépôt", "stages": [
  {"id": "analyse", "skills": ["doc-to-markdown"], "deliverables": ["analyse.md"],
   "optional": ["annexes/*.md"], "checks": ["doc-to-markdown : validate.py analyse.md"],
   "instructions": "Une phrase de consigne."}]}
```

## Champs d'une étape

Chaque motif de `deliverables` doit correspondre à au moins un fichier à la
soumission ; ceux d'`optional` sont soumis s'ils existent.

Par défaut, une étape dépend de la précédente. `after` donne la liste des
étapes dont elle dépend vraiment, toutes placées avant elle (`[]` : aucune) :
dans `architecture`, revue et chiffrage dépendent des schémas et non l'une
de l'autre, et le dossier attend les deux. Quand `ready` donne plusieurs
étapes, elles se mènent en parallèle (`references/moteur.md`) ; les
commandes d'un même dossier attendent leur tour (verrou `workflow.lock`).
`phase` (lecture, cadrage, solutioning, chiffrage, restitution) range l'étape
dans sa zone du schéma d'avancement ; les étapes se listent zone par zone (leurs
numéros se suivent) et `after` ne vise pas une zone placée après.
`auto` (étape facultative seulement : `choice` start, skip ou agent, et
`why`) est la règle suivie en mode hypothèses à la place de la question à
l'utilisateur ; sans elle, l'agent décide (`agent`).
`stops` (au niveau du workflow) liste les étapes où ce mode s'arrête pour
l'utilisateur, sauf s'il en choisit d'autres ; `effect` (étape : engagement,
prix ou solution) classe ses hypothèses ; `halt` (étape : `file`, `field`,
`equals`) dit quelle décision, validée, arrête le workflow (un no-go).
`parent` (au niveau du workflow) marque celui qui se mène dans le
sous-dossier d'un dossier validé ; `integrates` (étape) liste les livrables
que `journal.py integrate` y reporte ; `reuse` (étape) écarte la reprise
d'une étape d'un autre workflow de la mission, `reuse_from` nomme celles
d'un autre identifiant qui la valent.
La définition est
copiée dans `workflow.json` : la modifier ensuite ne change pas un workflow
commencé.
