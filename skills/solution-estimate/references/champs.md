# Champs du chiffrage

Détail de chaque champ de `chiffrage.json` (`estimate_build.py --schema` en donne la forme).

- **Tâches** (`work`, appelées lots dans les messages du script) : une par
  composant de l'option à construire ou à modifier, plus les transverses
  (cadrage, tests, déploiement, reprise de données, conduite du
  changement) ; `phase` est leur activité, parmi cadrage, conception,
  realisation, integration, tests, deploiement, migration,
  conduite-changement, pilotage. `component` reprend l'identifiant du
  composant dans `options.json` ; `refs` ajoute les exigences que le lot
  porte en plus de celles du composant.
- **Taux** : `rates` est facultatif. Sans lui, seules les charges sont
  produites (jours et heures, sans montant) : la valorisation reste au
  chef de projet. `hours_per_day` (défaut 7) convertit les jours en heures.
- **Complexité** : `complexity` par lot (faible, moyenne, elevee,
  tres-elevee) quand elle tient à autre chose que la taille (technologie
  nouvelle, dépendance externe, sujet réglementé) ; sans elle, le script
  la déduit de la charge espérée et le signale.
- **Charge** : jours par profil, un nombre si la charge est sûre, sinon
  `[mini, probable, maxi]`. Le script calcule l'espérance (mini + 4
  probable + maxi) / 6 et la fourchette P10-P90 : ne les écrivez pas. Un
  lot dont l'écart mini-maxi dépasse le probable est signalé : découpez-le
  ou levez l'hypothèse.
- **Pilotage** : `overheads` en pourcentage de la charge des lots, au taux
  d'un profil. **Provision** : `contingency`, en % du coût de réalisation.
- **Infrastructure** : une ligne par poste (`kind` cloud, licence,
  materiel, service, autre ; `period` mois, an ou unique), avec `basis`
  obligatoire : grille tarifaire et sa date, devis, ou hypothèse de
  dimensionnement. Aucun tarif ne se cherche en ligne : un prix inconnu est
  une hypothèse à faire valider, notée comme telle.
- **Hébergeur** : `hosting` (hébergeur par défaut, qualifications exigées
  et leurs `refs`), contrôlé ligne par ligne ; détail dans
  `references/hebergeur-et-ia.md`, à lire seulement pour un hébergeur imposé.
- **Run** : par an, `days_per_year` avec `profile`, ou `percent_of_build`
  (part du coût de réalisation hors provision).
- **Budget** : plafonds `build`, `monthly` (infrastructure et run par
  mois), `tco`, `ai` (coût IA du développement), avec les exigences qui les fixent (`refs`). Un dépassement
  est signalé.
- **Hypothèses de production** : la charge saisie est celle d'une équipe
  sans IA ; le script la recalcule toujours sans IA, avec IA et en dev IA
  natif. Un lot où l'IA aide peu ou beaucoup prend son facteur
  (`"ai": {"avec-ia": 0.95}`, raison dans `note`) ; les valeurs par défaut
  ne changent que sur une base (`scenarios`, voir
  `references/hebergeur-et-ia.md`).
- **Coût IA du développement** : jetons consommés par les assistants et
  les agents pour développer (pas pour exploiter), calculés par le script
  pour les hypothèses avec IA et dev IA natif : jours de l'équipe du lot x
  millions de jetons par jour (fourchette) x poids de la phase et de la
  complexité, au prix moyen du million (part de chaque niveau de travail,
  un modèle par niveau, mélange entrée, cache, sortie). Grille par défaut
  versionnée et datée : `references/jetons-ia.json` ; aucun tarif en ligne.
  Résultat : médiane et fourchette P10-P90 (80 % de confiance) en jetons,
  en dollars et dans la devise (taux de la grille ou `exchange_rate`), par
  lot ; la médiane s'ajoute à la réalisation de l'hypothèse (les licences
  restent dans `tooling_per_day`). Fiabilité : faible avec la grille par
  défaut, moyenne avec `tokens_per_day` du projet, bonne avec
  `"measured": true` (lot pilote). `budget.ai` donne la confiance de tenir
  le budget IA. Exemple : `"ai_cost": {"tokens_per_day": {"ia-natif": [20,
  30, 45]}, "measured": true, "basis": "lot pilote de 10 jours"}`.
- **Réemploi** : un lot qui réutilise un autre lot ou un existant le déclare,
  `"reuse": {"from": "L3", "percent": 40, "basis": "même gabarit que L3"}`
  (`from` absent : existant du client). La charge saisie est celle sans
  réemploi ; le script la réduit et donne le taux de réemploi.
  Pas de marge dans un lot : pilotage et provision s'ajoutent une fois.
- **Hypothèses et exclusions** : chacune en une phrase ; elles vont dans
  le chiffrage et, dans un workflow, au journal.
- **Parcours utilisateurs** : `journeys` (id, title, persona, refs, et au
  besoin screens, work, path, risks, assumptions, dependencies) donne le
  coût de chaque parcours, poste par poste (front, back, données, tests,
  transverse, pilotage, IA, provision). Un lot va aux parcours qui le citent
  (`work`), sinon à ceux dont il nomme un écran (`screens`, lots frontend),
  sinon à ceux qui partagent ses exigences (du lot et de son composant), au
  prorata des exigences communes ; un lot sans parcours est partagé, réparti
  au prorata du coût propre de chaque parcours, comme le pilotage et
  l'outillage IA. Le poste se déduit de la phase et du composant ; `post`
  sur un lot le force. Les étapes (`path`, reprises des parcours UJ de
  spec-pack) dessinent le workflow de `journeys_view.py`.
- **Phases de livraison** (facultatives, à la demande de l'utilisateur) :
  `releases` cite `phases.json` de `phases_build.py` (requirements-catalog).
  Une tâche va à sa phase (`release`), sinon aux phases de ses exigences (de
  la tâche et de son composant), au prorata du nombre d'exigences ; une tâche
  sans exigence (cadrage, recette, mise en production) est partagée, comme le
  pilotage, la provision et le coût IA, au prorata de la charge propre de
  chaque phase. La somme des phases redonne la réalisation de chaque
  hypothèse (`<nom>.phases.json`, section « Par phase de livraison ») ; une
  phase sans tâche propre est signalée.
