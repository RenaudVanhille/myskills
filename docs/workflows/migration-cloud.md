<!-- Fichier généré par scripts/build.py depuis skills/decision-log/workflows/migration-cloud.json : ne pas le modifier à la main. -->

# Migration d'un portefeuille d'applications vers le cloud

Workflow `migration-cloud` : 9 étapes, dont 5 facultatives. Point de départ : documents du projet. [Tous les workflows](README.md).

## À quoi il sert

D'un inventaire d'applications à la trajectoire de migration : exigences, évaluation 6R de chaque application et vagues calculées, architecture cible relue (Well-Architected, hébergeur), au choix la reprise des données, le chiffrage, le registre des risques et le dossier d'exploitation avec sa réversibilité, puis la feuille de route avec chemin critique et conduite du changement et, au choix, le dossier de migration.

## Ce que le moteur demande au départ

- Le vault Obsidian qui sert de mémoire partagée (sans réponse : workflow sans vault)
- L'inventaire des applications (CSV, POS d'urbanization-map ou documents), s'il n'est pas dans documents/
- L'hébergeur cible et l'échéance de la migration (sans réponse : hypothèses notées au journal)

## Déroulé

```mermaid
---
title: "Migration d'un portefeuille d'applications vers le cloud"
---
flowchart LR
  subgraph z_cadrage["Cadrage"]
    s_exigences["1. Catalogue des exigences<br/><small>architecture-workflow</small>"]
    s_evaluation["2. Évaluation 6R et vagues<br/><small>architecture-workflow</small>"]
  end
  style z_cadrage fill:#f0f9ff,stroke:#94a3b8,color:#0f172a
  subgraph z_solutioning["Solutioning"]
    s_cible["3. Architecture cible<br/><small>schema-designer</small>"]
    s_reprise["4. Reprise des données<br/><small>architecture-workflow</small>"]
    s_exploitation["5. Exploitation et réversibilité<br/><small>architecture-workflow</small>"]
    s_feuille_de_route["6. Feuille de route de transition<br/><small>architecture-workflow</small>"]
  end
  style z_solutioning fill:#f5f3ff,stroke:#94a3b8,color:#0f172a
  subgraph z_chiffrage["Chiffrage"]
    s_chiffrage["7. Chiffrage de la migration<br/><small>solution-estimator</small>"]
    s_risques["8. Registre des risques et provision<br/><small>solution-estimator</small>"]
  end
  style z_chiffrage fill:#fefce8,stroke:#94a3b8,color:#0f172a
  subgraph z_restitution["Restitution"]
    s_dossier["9. Dossier de migration<br/><small>architecture-workflow</small>"]
  end
  style z_restitution fill:#f0fdf4,stroke:#94a3b8,color:#0f172a
  s_exigences --> s_evaluation
  s_evaluation --> s_cible
  s_cible --> s_reprise
  s_cible --> s_exploitation
  s_evaluation --> s_feuille_de_route
  s_cible --> s_chiffrage
  s_reprise --> s_chiffrage
  s_exploitation --> s_chiffrage
  s_chiffrage --> s_risques
  s_feuille_de_route --> s_risques
  s_chiffrage --> s_dossier
  s_feuille_de_route --> s_dossier
  s_exploitation --> s_dossier
  s_reprise --> s_dossier
  s_risques --> s_dossier
  s_evaluation ~~~ s_cible
  s_feuille_de_route ~~~ s_chiffrage
  s_risques ~~~ s_dossier
  classDef moteur fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  classDef agent fill:#ffedd5,stroke:#c2410c,color:#1f2937
  classDef facultative stroke-dasharray:5 5
  class s_exigences,s_evaluation,s_reprise,s_exploitation,s_feuille_de_route,s_dossier moteur
  class s_cible,s_chiffrage,s_risques agent
  class s_reprise,s_exploitation,s_chiffrage,s_risques,s_dossier facultative
```

En bleu, les étapes menées par le moteur `architecture-workflow` ; en orange, celles qu'il confie à un agent spécialisé ; en tirets, les étapes facultatives (l'utilisateur peut les passer). Les étapes sont rangées par zone : lecture du dossier, cadrage, solutioning, chiffrage, restitution. Chaque étape s'arrête pour la revue de l'utilisateur avant la suite.

Étapes prêtes en même temps, menées en parallèle :
- 3. Architecture cible, 6. Feuille de route de transition
- 4. Reprise des données, 5. Exploitation et réversibilité

## Étapes

| Étape | Zone | Niveau | Menée par | Skills | Livrables | Après |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Catalogue des exigences | Cadrage | moyen | `architecture-workflow` | `doc-to-markdown`, `requirements-catalog` | `donnees/exigences.json`, `exigences.md` | début |
| 2. Évaluation 6R et vagues | Cadrage | complexe | `architecture-workflow` | `migration-assessment`, `urbanization-map` | `donnees/migration.json`, `migration.md`, `donnees/migration.waves.json` | 1 |
| 3. Architecture cible | Solutioning | complexe | `schema-designer` | `cloud-architecture`, `well-architected-review`, `diagram-export` | `schemas/cible.json`, `schemas/cible.drawio`, `schemas/*.png`, `schemas/cible.wa.md` | 2 |
| 4. Reprise des données (facultative) | Solutioning | complexe | `architecture-workflow` | `data-migration` | `donnees/reprise.json`, `reprise.md` | 3 |
| 5. Exploitation et réversibilité (facultative) | Solutioning | moyen | `architecture-workflow` | `operations-dossier` | `donnees/exploitation.json`, `exploitation.md` | 3 |
| 6. Feuille de route de transition | Solutioning | moyen | `architecture-workflow` | `transition-roadmap`, `diagram-export` | `donnees/feuille-de-route.json`, `feuille-de-route.md` | 2 |
| 7. Chiffrage de la migration (facultative) | Chiffrage | complexe | `solution-estimator` | `solution-estimate`, `cloud-cost` | `donnees/chiffrage.json`, `chiffrage.md` | 3, 4, 5 |
| 8. Registre des risques et provision (facultative) | Chiffrage | moyen | `solution-estimator` | `risk-register` | `donnees/risques.json`, `risques.md`, `donnees/risques.provision.json` | 7, 6 |
| 9. Dossier de migration (facultative) | Restitution | simple | `architecture-workflow` | `architecture-dossier` | `synthese.md`, `dossier-migration.md` | 7, 6, 5, 4, 8 |

### 1. Catalogue des exigences

- **Entrées** : `documents/*`, `sources/*.md`
- **Livrables** : `donnees/exigences.json`, `exigences.md`
- **Livrables possibles** : `donnees/exigences.candidats.json`, `donnees/exigences.csv`, `donnees/exigences.tri.json`, `sources/*.md`
- **Contrôle** : doc-to-markdown : convert.py <documents> --out sources, puis validate.py sources (documents hors Markdown seulement)
- **Contrôle** : requirements-catalog : req_build.py donnees/exigences.json --candidates, tri des phrases par un sous-agent de niveau simple (donnees/exigences.tri.json), puis req_build.py donnees/exigences.json : zéro erreur et zéro phrase d'exigence non reprise

Convertir d'abord les documents qui ne sont pas en Markdown (vision ou plus de 5 documents : document-extractor). Garder les exigences de migration : échéances, hébergement, réversibilité, continuité, contraintes de licence ; chaque exigence déduite se note au journal.

### 2. Évaluation 6R et vagues

- **Entrées** : `documents/inventaire*`, `documents/pos*`, `donnees/exigences.json`, `../donnees/inventaire.csv`, `../donnees/si.json`, `../donnees/cible.json`
- **Livrables** : `donnees/migration.json`, `migration.md`, `donnees/migration.waves.json`
- **Livrables possibles** : `donnees/migration.csv`
- **Contrôle** : migration-assessment : assess_build.py donnees/migration.json (zéro erreur ; dépendances, retraits et hébergeur cible contrôlés, vagues calculées)

Une entrée par application de l'inventaire, sans en inventer ; stratégie 6R, raison en une phrase, effort et risque. Chaque retrait et la stratégie de chaque application critique se présentent à la revue. Un avertissement gardé (refactor d'effort S, socle hors support réhébergé) se note au journal avec sa raison. Après une urbanisation dans la même mission, partir de ../donnees/inventaire.csv et du sort des applications de ../donnees/cible.json, sans les redemander : une application retirée ou remplacée par le schéma directeur n'est pas migrée, un écart avec ses paliers se justifie au journal.

### 3. Architecture cible

- **Entrées** : `donnees/migration.json`, `donnees/exigences.json`
- **Livrables** : `schemas/cible.json`, `schemas/cible.drawio`, `schemas/*.png`, `schemas/cible.wa.md`
- **Contrôle** : cloud-architecture : cloud_build.py schemas/cible.json --matrix --export png (construit, vérifie et exporte en un appel), puis relire l'image une fois
- **Contrôle** : well-architected-review : wa_check.py schemas/cible.json --fail-on moyenne, avec --vault <vault> --folder <dossier> si le workflow a un vault

Décrire la cible des applications migrées avec l'hébergeur de donnees/migration.json : services cibles (target_service), réseau, identité, sauvegardes. Un constat Well-Architected de gravité haute se corrige ou s'accepte avec la raison de l'utilisateur.

### 4. Reprise des données

- **Entrées** : `donnees/migration.json`, `donnees/exigences.json`, `schemas/cible.json`
- **Livrables** : `donnees/reprise.json`, `reprise.md`
- **Livrables possibles** : `donnees/reprise.csv`
- **Contrôle** : data-migration : migration_build.py donnees/reprise.json --draft --source <id>=donnees/modele-<id>.json --target donnees/modele.json (sans modèle de données : décrire depuis --schema), puis migration_build.py donnees/reprise.json : zéro erreur, aucun champ oublié
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si la solution remplace une application dont il faut garder les données)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Correspondance des champs, règles, qualité, répétitions, bascule et retour arrière. Un volume, une fenêtre d'arrêt ou une règle absents des documents se demandent, sinon ce sont des hypothèses notées au journal. La charge de reprise va au chiffrage, le décommissionnement au planning.

### 5. Exploitation et réversibilité

- **Entrées** : `schemas/cible.json`, `donnees/migration.json`, `donnees/exigences.json`
- **Livrables** : `donnees/exploitation.json`, `exploitation.md`
- **Livrables possibles** : `donnees/reversibilite.json`, `reversibilite.md`, `donnees/reversibilite.csv`
- **Contrôle** : operations-dossier : ops_build.py donnees/exploitation.json (zéro erreur ; indisponibilité permise calculée, sauvegardes confrontées au RPO, trous de couverture OPS-01 à OPS-10)
- **Contrôle** : si une exigence demande la réversibilité ou la sortie de l'hébergeur : operations-dossier : exit_build.py donnees/reversibilite.json (zéro erreur ; trous REV-01 à REV-10)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si les exigences fixent une disponibilité, un RPO, un RTO, une astreinte ou une réversibilité)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Un service par composant de la cible qui porte un engagement ; disponibilité, RPO et RTO repris des exigences (requirements : donnees/exigences.json), jamais inventés : un engagement sans source se note au journal comme hypothèse. Un constat de gravité haute se corrige ou s'accepte avec la raison de l'utilisateur. Si une exigence demande la réversibilité ou la sortie de l'hébergeur cible, écrire aussi donnees/reversibilite.json ; préavis et période de transition viennent du contrat, sinon ce sont des hypothèses notées au journal.

### 6. Feuille de route de transition

- **Entrées** : `donnees/migration.waves.json`, `donnees/exigences.json`
- **Livrables** : `donnees/feuille-de-route.json`, `feuille-de-route.md`
- **Livrables possibles** : `donnees/feuille-de-route.csv`, `feuille-de-route-*.png`, `donnees/changement.json`, `changement.md`, `donnees/changement.csv`
- **Contrôle** : transition-roadmap : roadmap_build.py donnees/feuille-de-route.json (zéro erreur ; chemin critique et échéance)
- **Contrôle** : si l'utilisateur veut une image : diagram-export : export.py feuille-de-route.md
- **Contrôle** : si le programme change le travail d'utilisateurs : transition-roadmap : change_build.py donnees/changement.json (zéro erreur ; trous CHG-01 à CHG-08)

Reprendre les vagues (waves.file : donnees/migration.waves.json) et ajouter les chantiers transverses : cadrage, socle, sécurité et AIPD, formation, décommissionnement, jalons. Échéance d'une exigence dans deadline. Une échéance dépassée se présente à la revue avec le chemin critique ; chaque durée prise sans source se note au journal comme hypothèse. Si la migration change le travail d'utilisateurs, proposer dans la même revue le plan de conduite du changement (donnees/changement.json : publics et effectifs donnés par l'utilisateur, jamais inventés ; dates de mise en service de la feuille de route).

### 7. Chiffrage de la migration

- **Entrées** : `donnees/migration.json`, `schemas/cible.json`, `donnees/exigences.json`, `donnees/reprise.json`, `donnees/exploitation.json`
- **Livrables** : `donnees/chiffrage.json`, `chiffrage.md`
- **Livrables possibles** : `donnees/chiffrage.csv`, `donnees/couts.json`, `couts.md`, `donnees/couts.csv`, `donnees/chiffrage.totaux.json`
- **Contrôle** : cloud-cost : cost_build.py donnees/couts.json --infra <option> pour une option cloud (coût de run calculé sur la grille locale ; ses lignes vont dans infra de donnees/chiffrage.json)
- **Contrôle** : solution-estimate : estimate_build.py donnees/chiffrage.json, avec --vault <vault> --folder <dossier> si le workflow a un vault

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Grille de chiffrage : avant toute estimation, estimate_build.py donnees/chiffrage.json --grid (sans chiffrer) ; rappeler sa phrase summary à l'utilisateur (abaques lus ou valeurs par défaut non étalonnées, postes attendus, taux, horizon, budget) et lui demander, dans la même et unique question que les taux journaliers, l'horizon et le budget, s'il garde cette grille ou en donne une autre (abaques : references.abaques de mission.json, ~/.myskills/abaques.json ou --abaques) ; sa réponse se note au journal, sans réponse la grille rappelée est une hypothèse notée au journal. Sans options.json, le périmètre se décrit dans scope : un composant par application migrée. Un lot par vague ; les efforts S à XL de donnees/migration.json servent de base aux estimations à trois points. Exploitation, si l'étape est faite : astreinte, support et supervision de donnees/exploitation.json ont leurs postes de run, sans les compter deux fois ; estimate_build.py avertit d'une astreinte promise sans ligne.

### 8. Registre des risques et provision

- **Entrées** : `donnees/exigences.json`, `donnees/migration.json`, `donnees/feuille-de-route.json`, `donnees/chiffrage.json`, `donnees/chiffrage.totaux.json`, `schemas/cible.wa.md`, `donnees/reprise.json`
- **Livrables** : `donnees/risques.json`, `risques.md`, `donnees/risques.provision.json`
- **Livrables possibles** : `donnees/risques.csv`
- **Contrôle** : risk-register : risk_build.py donnees/risques.json --requirements donnees/exigences.json --totals donnees/chiffrage.totaux.json (si le chiffrage est fait) : zéro erreur ; provision (P80) et percent lus dans le rapport
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le programme est chiffré ou si une application critique change)

Étape facultative, proposée après le chiffrage : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). donnees/risques.json tient un risque par cause, tiré des applications critiques et des efforts L ou XL de donnees/migration.json, du chemin critique, des constats Well-Architected acceptés, de la reprise des données et des hypothèses du chiffrage ; rate est le taux moyen du chiffrage ou celui que l'utilisateur donne. À la revue, présenter les cinq risques les plus exposés et la provision calculée ; si elle diffère de contingency du chiffrage, proposer de la reporter : retour sur chiffrage (review --decision retour), puis risques est repassé au contrôle, un seul aller-retour.

### 9. Dossier de migration

- **Entrées** : `migration.md`, `feuille-de-route.md`, `schemas/*.png`, `schemas/cible.wa.md`, `chiffrage.md`, `exploitation.md`, `journal.md`, `reprise.md`, `risques.md`, `changement.md`, `reversibilite.md`
- **Livrables** : `synthese.md`, `dossier-migration.md`
- **Livrables possibles** : `plan-actions.md`, `donnees/plan-actions.csv`
- **Contrôle** : architecture-dossier : actions.py . si une revue, des menaces ou une AIPD ont été faites (plan d'actions repris par le dossier)
- **Contrôle** : architecture-dossier : dossier_build.py . --template migration --out dossier-migration.md --strict
- **Contrôle** : si l'utilisateur veut un Word ou un PDF : passer dossier-migration.md à document-publisher

Étape facultative, proposée en dernier. Écrire synthese.md (une page : périmètre, répartition 6R, cible, coût, échéance et chemin critique, décisions attendues) à partir des rapports des étapes précédentes ; le reste est assemblé par le script.

## Mémoire partagée

Fichiers que le moteur reporte dans le vault Obsidian, quand le workflow en a un :

- requirements : `donnees/exigences.json`
