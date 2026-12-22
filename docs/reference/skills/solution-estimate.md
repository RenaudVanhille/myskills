<!-- Fichier généré par scripts/build.py depuis skills/solution-estimate/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `solution-estimate`

[Tous les agents et skills](../README.md)

Chiffre une solution à partir du catalogue d'exigences et de l'option d'architecture retenue : charge de réalisation par lot, phase et profil (estimation à trois points, fourchette calculée), pilotage et provision, coût d'infrastructure, maintenance et exploitation, coût total sur plusieurs années, budget tenu ou dépassé, le tout en trois hypothèses de production comparées (sans IA, avec IA, dev IA natif), et un plan de charge par tâche (complexité, jours, heures), seul produit sans taux journaliers. Les calculs et les contrôles de couverture sont faits par script. À utiliser pour chiffrer un projet, estimer une charge, un budget, un coût d'infrastructure, un coût total de possession ou le gain d'un développement assisté par l'IA.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Catalogue d'exigences validé (exigences.json de requirements-catalog)
- Options d'architecture (options.json d'architecture-options), avec la décision ou la recommandation
- Description JSON du chiffrage : title, context, requirements, architecture, option, currency, horizon, hosting (provider, qualifications, refs), providers, rates (facultatif), hours_per_day, work (id, name, phase : activité, component, refs, effort, complexity, ai, release : phase de livraison), overheads, contingency, infra (id, name, component, environment, kind, provider, quantity, unit_cost, period, basis), run, scenarios (avec-ia, ia-natif : factors, gain_uncertainty, setup_percent, tooling_per_day, run_factor, contingency, basis), ai_cost (tokens_per_day, phases, complexity, levels, models, prices, mix, exchange_rate, measured, basis), budget (dont ai), releases (phases.json de phases_build.py, facultatif), assumptions, exclusions
- Catalogue des hébergeurs (shared/providers.json, commun aux skills cloud : AWS, Azure, Google Cloud, OVHcloud, Cloud Temple, Outscale, S3NS, Bleu, NumSpot, Scaleway, interne ; juridiction, qualifications SecNumCloud, HDS), complété par un catalogue propre au projet
- Hypothèses de production par défaut (references/hypotheses-ia.json : facteurs par phase, incertitude, adoption, outillage IA, run, avec leurs sources), lues par le script
- Grille du coût IA du développement (references/jetons-ia.json, versionnée et datée : millions de jetons par jour de l'équipe en fourchette, poids des phases et des complexités, part de chaque niveau de travail, modèle par niveau, tarifs par modèle, mélange entrée, cache, sortie mesuré sur le dépôt, taux de change), lue par le script, jamais de tarif en ligne
- Règles de complétude (postes attendus) : references/postes-attendus.json, complétées par celles de l'utilisateur (MYSKILLS_REGLES, sinon ~/.myskills/regles.json) et de la mission (references.regles de mission.json), schéma shared/schemas/rules.schema.json
- Pour la calibration : missions passées comparables désignées dans mission.json (analogues), lues seulement, mission par mission
- Abaques donnés avant le lancement (shared/schemas/abaques.schema.json) : ~/.myskills/abaques.json ou MYSKILLS_ABAQUES, references.abaques de mission.json, --abaques ; section challenge pour les seuils des points à challenger ; sans eux, seuils par défaut à calibrer
- Si plusieurs scénarios de solution sont demandés : une description scenario-&lt;id&gt;.json par option à comparer, au même format

## Sorties

- &lt;nom&gt;.md : chiffrage pour la revue (synthèse, budget, hypothèses sans IA, avec IA et IA natif, coût IA du développement, lots, phases, profils, infrastructure, run, coût total par année, points à challenger et réemploi, couverture, hypothèses, exclusions)
- &lt;nom&gt;.csv : lignes détaillées (lots, pilotage, infrastructure, run), séparateur point-virgule, relu par le script
- &lt;nom&gt;.hypotheses.csv : lignes de chaque hypothèse de production (sans IA, avec IA, IA natif : lots avec leur facteur, adoption, pilotage, outillage IA, run), relu par le script
- &lt;nom&gt;.charges.md et &lt;nom&gt;.charges.csv : plan de charge sans montant (chaque tâche avec sa complexité, ses jours et ses heures, sans IA, avec IA et IA natif ; par phase et par profil ; coût IA du développement en jetons et en dollars), relu par le script ; seuls produits sans rates
- &lt;nom&gt;.ia.json : coût IA du développement (jetons des agents et assistants, en dollars et dans la devise : médiane et fourchette P10-P90 à 80 %, par hypothèse et par lot, fiabilité des hypothèses, confiance de tenir le budget IA), relu par le script ; repris par spec-pack dans livraison.md
- &lt;nom&gt;.parcours.json (avec journeys) : coût par parcours, hypothèse et poste, avec références, relu par le script, aussi en section du chiffrage ; parcours.md (journeys_view.py) : workflow, coût et points d'attention par parcours, pour la restitution
- &lt;nom&gt;.phases.json (avec releases) : réalisation par phase de livraison et par hypothèse, tâches de chaque phase, relu par le script, aussi en section du chiffrage et du plan de charge ; repris par le planning (transition-roadmap)
- &lt;nom&gt;.totaux.json (avec rates) : réalisation (dont provision, contingency), fonctionnement mensuel et coût complet sur l'horizon par hypothèse de production, relu par le script ; repris par la restitution (readout.py --totals) pour le coût complet et le retour sur investissement
- scenarios.md (solutions_compare.py) : comparaison chiffrée des scénarios de solution, détail de chacun dans scenarios/ ; variantes.md avec --final, une fois l'option retenue chiffrée

## Scripts

### `estimate_build.py`

Vérifie profils, composants de l'option (options.json), exigences (exigences.json) et hébergeur de chaque ligne d'infrastructure (catalogue, qualifications SecNumCloud, HDS...) ; calcule charge espérée par lot (trois points), fourchette P10-P90, pilotage, provision, infrastructure, run et coût total, pour trois hypothèses de production (sans IA, avec IA, dev IA natif) et le coût IA du développement (jetons : médiane et P10-P90 par hypothèse et par lot, fiabilité, budget IA) ; signale exigences sans lot, composants non chiffrés, postes attendus absents (règles de complétude), estimations incertaines, budget dépassé, écarts aux missions analogues ; applique le réemploi déclaré et relève les points à challenger (seuils des abaques, sinon par défaut) ; avec journeys, répartit la réalisation par parcours utilisateur et par poste, avec ses références, postes partagés au prorata, somme contrôlée ; avec releases (phases de livraison), répartit la réalisation par phase (phase de la tâche, sinon celles de ses exigences ; tâches partagées, pilotage, provision et IA au prorata), somme contrôlée ; écrit chiffrage, CSV, plan de charge sans montant (seul sans taux), &lt;nom&gt;.ia.json et &lt;nom&gt;.parcours.json, puis les relit. Avec --grid : la grille de chiffrage en vigueur, à rappeler avant le chiffrage. Avec --draft : brouillon de la description (lots par composant, transverses, valeurs usuelles, budget, infrastructure de cloud-cost, lots des experts --lots, transverses par ratio) ; le modèle n'écrit que les charges.

```text
uv run scripts/estimate_build.py chiffrage.json [--out-dir DOSSIER] [--abaques ABAQUES.json] [--vault VAULT --folder DOSSIER_DU_VAULT] | chiffrage.json --draft [--option ID] [--infra couts.infra.json] [--lots LOTS.json ...] [--like scenario-a.json] | chiffrage.json --grid [--abaques ABAQUES.json] | --schema
```

| Option | Effet |
| --- | --- |
| `chiffrage.json` | description du chiffrage ; requirements, architecture et providers sont relatifs à ce fichier |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--draft` | écrire le brouillon de la description, sans réécrire un fichier existant : un lot par composant de l'option, lots transverses, pilotage, provision et run usuels, budget tiré des exigences de coût ; charges (effort) à estimer |
| `--option` | avec --draft : option à chiffrer (défaut : décision, sinon recommandation) |
| `--infra` | avec --draft : lignes d'infrastructure écrites par cost_build.py --infra (skill cloud-cost) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--vault` | vault Obsidian où écrire aussi le chiffrage, selon son ontologie : une note chiffrage (évalue l'option) et une note par lot (porte sur ses exigences) |
| `--folder` | dossier des notes dans le vault, celui du workflow (Workflows/&lt;titre&gt;) ; avec --vault |
| `--lots` | avec --draft : lots d'un expert au format des lots (work), répétable : frontend de ui_breakdown.py (mockup-to-html), backend d'api_breakdown.py (api-contract) ; ils remplacent le lot global de chaque composant qu'ils couvrent, leurs réemplois (reuse.from) suivent la renumérotation |
| `--like` | avec --draft : chiffrage d'une autre option (scenario-a.json), dont le brouillon reprend les valeurs communes (taux, horizon, budget, pilotage, provision, run) et les lots des composants identiques, pour des scénarios comparables |
| `--frontend` | avec --draft : comme --lots (lots frontend de ui_breakdown.py), gardé pour les appels existants |
| `--abaques` | abaques propres (shared/schemas/abaques.schema.json, section challenge : seuils des points à challenger), après ceux de l'utilisateur (~/.myskills/abaques.json ou MYSKILLS_ABAQUES) et de la mission (references.abaques) |
| `--grid` | grille de chiffrage en vigueur (abaques lus ou valeurs par défaut, postes attendus, dates des hypothèses IA et des jetons, taux, horizon, budget de chiffrage.json s'il existe) en une phrase (summary), à rappeler et faire confirmer à l'utilisateur avant le chiffrage ; ne chiffre rien |

Codes de sortie : 0 chiffrage produit et CSV vérifié (avertissements possibles) ; 1 description invalide, profil, composant ou exigence inconnu, estimation hors ordre, CSV qui ne redonne pas les totaux ; aucun fichier produit sauf dans ce dernier cas.

### `journeys_view.py`

Écrit parcours.md pour une restitution depuis &lt;nom&gt;.parcours.json : synthèse du coût par parcours, découpage en lots (lots propres et parcours qu'ils servent, lots partagés), puis par parcours son workflow (Mermaid : persona et étapes, sinon composants touchés), son coût et ses principaux postes dans l'hypothèse choisie, ses points d'attention (risques, hypothèses, dépendances, contrôles) ; recontrôle la somme, ne recalcule rien ; --export rend les workflows en image (diagram-export).

```text
uv run scripts/journeys_view.py chiffrage.parcours.json [--out parcours.md] [--scenario ID] [--export png|svg] | --schema
```

| Option | Effet |
| --- | --- |
| `chiffrage.parcours.json` | vue par parcours écrite par estimate_build.py (chiffrage avec journeys) |
| `--out` | Markdown produit (défaut : parcours.md à côté de l'entrée) |
| `--scenario` | hypothèse montrée : sans-ia (défaut), avec-ia ou ia-natif |
| `--export` | rend aussi chaque workflow en image (png ou svg, skill diagram-export) dans parcours/, cité par parcours.md |
| `--schema` | affiche le schéma JSON de l'entrée sur une ligne, puis s'arrête |

Codes de sortie : 0 parcours.md écrit et relu ; 1 entrée invalide, somme des parcours différente de la réalisation, hypothèse inconnue ou export en échec.

### `solutions_compare.py`

Sur demande de plusieurs scénarios de solution : chiffre chaque scenario-&lt;id&gt;.json (une option, même calcul qu'estimate_build.py), refuse des scénarios non comparables (devise, horizon, taux), signale un même travail chiffré différemment, des marges différentes ou une note de coût contredite, puis écrit la comparaison : réalisation, fonctionnement, coût total, écarts, année de bascule, hypothèses de production, exigences non couvertes. Avec --final : même comparaison où l'option retenue porte son chiffrage final.

```text
uv run scripts/solutions_compare.py DOSSIER [--final chiffrage.json] [--out scenarios.md] | --schema
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier des scenario-*.json (donnees/ d'un workflow) ; les descriptions peuvent aussi être citées une à une, de 2 à 5 |
| `--final` | chiffrage final de l'option retenue : remplace son scénario et impose ses taux, son horizon et sa devise aux autres, sans réécrire leurs fichiers |
| `--out` | Markdown produit (défaut : scenarios.md, ou variantes.md avec --final ; depuis donnees/, à la racine du workflow) |
| `--schema` | affiche le schéma JSON d'un scénario sur une ligne, puis s'arrête |

Codes de sortie : 0 comparaison écrite (avertissements possibles) ; 1 moins de deux scénarios, description invalide, scénarios non comparables ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : valider options.json contre son schéma.
- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Utilise [`cloud-architecture`](cloud-architecture.md) (`lib/providers.json`, obligatoire) : catalogue commun des hébergeurs.
- Utilise [`diagram-export`](diagram-export.md) (`export.py`, facultatif) : journeys_view.py --export : rendre le workflow de chaque parcours en image dans le même appel.
- Utilise [`requirements-catalog`](requirements-catalog.md) (`phases_build.py`, facultatif) : valider phases.json (releases) contre son schéma.
- Passe la main à [`decision-log`](decision-log.md) : noter les hypothèses de chiffrage, soumettre le chiffrage à la revue.
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : le chiffrage doit être livré en Word, HTML ou XWiki.
- Passe la main à [`architecture-options`](architecture-options.md) : le coût chiffré contredit la note du critère coût d'une option : revoir sa note.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **chiffrage** : Chiffrage de l'option recommandée : charge espérée et fourchette P10-P90, pilotage, provision, infrastructure, run, coût total sur 3 ans, budget tenu, couverture par les composants, lot incertain signalé, CSV relu. Coût IA du développement (jetons des agents) par hypothèse et par lot, médiane et P10-P90, fiabilité faible avec la grille par défaut, ajouté à la réalisation, résumé relu.
- **chiffrage-charges** : Plan de charge sans taux journalier : chaque tâche avec sa complexité (donnée ou déduite), ses jours et ses heures, sans IA, avec IA et IA natif ; aucun montant ni fichier de coût ; note chiffrage du vault sans coût, lots avec leur complexité.
- **chiffrage-hypotheses-ia** : Trois hypothèses de production avec des valeurs propres au projet : facteur mesuré par l'équipe, facteur propre à un lot, profil d'adoption, provision propre ; valeurs sans base signalées ; scénario, clé ou facteur invalides refusés sans fichier.
- **chiffrage-cout-ia** : Coût IA du développement étalonné : jetons par jour mesurés sur un lot pilote (fiabilité bonne), budget IA et confiance de le tenir ; grille sans base signalée ; tranche de jetons incomplète, parts des niveaux de somme différente de 1 et modèle sans tarif refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/solution-estimate/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/solution-estimate/contract.json)
