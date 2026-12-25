<!-- Fichier généré par scripts/build.py depuis skills/decision-log/workflows/urbanisation.json : ne pas le modifier à la main. -->

# Urbanisation d'un SI et schéma directeur

Workflow `urbanisation` : 7 étapes, dont 2 facultatives. Point de départ : documents du projet. [Tous les workflows](README.md).

## À quoi il sert

De l'inventaire des applications d'un SI entier à son schéma directeur : plan d'occupation des sols de l'existant, diagnostic calculé (doublons, fonctions non couvertes, obsolescence, données de référence, flux et couplage) qui dit quand l'inventaire ne permet pas de conclure, cible avec ses règles d'urbanisme et le sort de chaque application, trajectoire par paliers et conduite du changement, au choix le chiffrage et le registre des risques, puis le dossier du schéma directeur ; une porte de revue par étape.

## Ce que le moteur demande au départ

- Le vault Obsidian qui sert de mémoire partagée (sans réponse : workflow sans vault)
- L'inventaire des applications (tableur, CSV, POS ou documents) et la liste des flux, s'ils ne sont pas dans documents/
- Les objectifs stratégiques et l'horizon du schéma directeur (sans réponse : hypothèses notées au journal)

## Déroulé

```mermaid
---
title: "Urbanisation d'un SI et schéma directeur"
---
flowchart LR
  subgraph z_lecture["Lecture du dossier"]
    s_inventaire["1. Inventaire et POS de l'existant<br/><small>architecture-workflow</small>"]
  end
  style z_lecture fill:#f8fafc,stroke:#94a3b8,color:#0f172a
  subgraph z_cadrage["Cadrage"]
    s_diagnostic["2. Flux, données de référence et diagnostic<br/><small>architecture-workflow</small>"]
  end
  style z_cadrage fill:#f0f9ff,stroke:#94a3b8,color:#0f172a
  subgraph z_solutioning["Solutioning"]
    s_cible["3. SI cible, règles d'urbanisme et paliers<br/><small>architecture-workflow</small>"]
    s_trajectoire["4. Trajectoire et feuille de route<br/><small>architecture-workflow</small>"]
  end
  style z_solutioning fill:#f5f3ff,stroke:#94a3b8,color:#0f172a
  subgraph z_chiffrage["Chiffrage"]
    s_chiffrage["5. Chiffrage de la trajectoire<br/><small>solution-estimator</small>"]
    s_risques["6. Registre des risques et provision<br/><small>solution-estimator</small>"]
  end
  style z_chiffrage fill:#fefce8,stroke:#94a3b8,color:#0f172a
  subgraph z_restitution["Restitution"]
    s_dossier["7. Dossier du schéma directeur<br/><small>architecture-workflow</small>"]
  end
  style z_restitution fill:#f0fdf4,stroke:#94a3b8,color:#0f172a
  s_inventaire --> s_diagnostic
  s_diagnostic --> s_cible
  s_cible --> s_trajectoire
  s_cible --> s_chiffrage
  s_trajectoire --> s_chiffrage
  s_chiffrage --> s_risques
  s_trajectoire --> s_risques
  s_trajectoire --> s_dossier
  s_chiffrage --> s_dossier
  s_risques --> s_dossier
  s_inventaire ~~~ s_diagnostic
  s_diagnostic ~~~ s_cible
  s_trajectoire ~~~ s_chiffrage
  s_risques ~~~ s_dossier
  classDef moteur fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  classDef agent fill:#ffedd5,stroke:#c2410c,color:#1f2937
  classDef facultative stroke-dasharray:5 5
  class s_inventaire,s_diagnostic,s_cible,s_trajectoire,s_dossier moteur
  class s_chiffrage,s_risques agent
  class s_chiffrage,s_risques facultative
```

En bleu, les étapes menées par le moteur `architecture-workflow` ; en orange, celles qu'il confie à un agent spécialisé ; en tirets, les étapes facultatives (l'utilisateur peut les passer). Les étapes sont rangées par zone : lecture du dossier, cadrage, solutioning, chiffrage, restitution. Chaque étape s'arrête pour la revue de l'utilisateur avant la suite.

## Étapes

| Étape | Zone | Niveau | Menée par | Skills | Livrables | Après |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Inventaire et POS de l'existant | Lecture du dossier | moyen | `architecture-workflow` | `doc-to-markdown`, `urbanization-map`, `diagram-export` | `donnees/inventaire.csv`, `schemas/pos-existant.drawio`, `schemas/pos-existant*.png` | début |
| 2. Flux, données de référence et diagnostic | Cadrage | complexe | `architecture-workflow` | `landscape-diagnosis` | `donnees/si.json`, `si.md` | 1 |
| 3. SI cible, règles d'urbanisme et paliers | Solutioning | complexe | `architecture-workflow` | `landscape-diagnosis`, `urbanization-map`, `diagram-export` | `donnees/cible.json`, `cible.md`, `donnees/cible.waves.json`, `schemas/pos-cible.json`, `schemas/pos-cible.drawio`, `schemas/pos-cible*.png` | 2 |
| 4. Trajectoire et feuille de route | Solutioning | moyen | `architecture-workflow` | `transition-roadmap`, `diagram-export` | `donnees/feuille-de-route.json`, `feuille-de-route.md` | 3 |
| 5. Chiffrage de la trajectoire (facultative) | Chiffrage | complexe | `solution-estimator` | `solution-estimate` | `donnees/chiffrage.json`, `chiffrage*.md` | 3, 4 |
| 6. Registre des risques et provision (facultative) | Chiffrage | moyen | `solution-estimator` | `risk-register` | `donnees/risques.json`, `risques.md`, `donnees/risques.provision.json` | 5, 4 |
| 7. Dossier du schéma directeur | Restitution | simple | `architecture-workflow` | `architecture-dossier` | `synthese.md`, `schema-directeur.md` | 4, 5, 6 |

### 1. Inventaire et POS de l'existant

- **Entrées** : `documents/*`, `sources/*.md`
- **Livrables** : `donnees/inventaire.csv`, `schemas/pos-existant.drawio`, `schemas/pos-existant*.png`
- **Livrables possibles** : `donnees/flux.csv`, `sources/*.md`
- **Contrôle** : doc-to-markdown : convert.py <documents> --out sources, puis validate.py sources (documents hors Markdown et CSV seulement)
- **Contrôle** : urbanization-map : pos_build.py donnees/inventaire.csv --title "POS de l'existant" --zoom --out schemas/pos-existant.drawio (zéro erreur)
- **Contrôle** : diagram-export : export.py schemas/pos-existant.drawio --format png, puis relire la vue d'ensemble une fois

Une ligne par application dans donnees/inventaire.csv, sans en inventer : application, zone, quartier, ilot, statut, et si les documents le disent propriétaire, criticité, technologie, fin de support, coût annuel, fonctions, adéquation métier, état technique, référence pour, plateforme d'échange. Une case inconnue reste vide. Un inventaire déjà en CSV se reprend tel quel, avec une zone pour chaque application. Le classement en zones et quartiers qui n'est pas dans les documents se note au journal comme hypothèse. Flux trouvés dans donnees/flux.csv : source, cible, données, mode, via.

### 2. Flux, données de référence et diagnostic

- **Entrées** : `donnees/inventaire.csv`, `donnees/flux.csv`, `sources/*.md`, `documents/*`
- **Livrables** : `donnees/si.json`, `si.md`
- **Contrôle** : landscape-diagnosis : landscape_build.py donnees/si.json --draft --from donnees/inventaire.csv (--flows donnees/flux.csv s'il existe), compléter la description, puis landscape_build.py donnees/si.json : zéro erreur, axes non concluants dits à l'utilisateur

Compléter le brouillon : objectifs, fonctions attendues y compris non couvertes (functions_source), données partagées avec l'application qui fait foi, flux, horizon. Une source de vérité, une note métier ou technique absente des documents ne s'invente pas. Présenter d'abord ce que l'inventaire ne permet pas de conclure et demander en une fois l'information qui manque le plus ; à la revue, l'utilisateur confirme les applications qui font foi et les constats de gravité haute. Une correction de l'inventaire après le brouillon se reporte dans donnees/si.json.

### 3. SI cible, règles d'urbanisme et paliers

- **Entrées** : `donnees/si.json`, `si.md`
- **Livrables** : `donnees/cible.json`, `cible.md`, `donnees/cible.waves.json`, `schemas/pos-cible.json`, `schemas/pos-cible.drawio`, `schemas/pos-cible*.png`
- **Livrables possibles** : `donnees/cible.csv`
- **Contrôle** : landscape-diagnosis : landscape_target.py donnees/cible.json --pos schemas/pos-cible.json --strict (zéro erreur : aucun constat haut ni règle enfreinte sans acceptation)
- **Contrôle** : urbanization-map : pos_build.py schemas/pos-cible.json --zoom
- **Contrôle** : diagram-export : export.py schemas/pos-cible.drawio --format png, puis relire la vue d'ensemble une fois

Décrire les seuls changements, base si.json : règles d'urbanisme (principles, avec les constats qui les contrôlent), applications retirées et leur remplaçante, créées, changées, sources de vérité, flux passés par la plateforme d'échange, chacun à un palier nommé. Chaque règle d'urbanisme et chaque retrait se note au journal (log --kind choix) avec sa raison ; un choix contraire à l'orientation du diagnostic se justifie dans why. Un constat gardé (accepted) demande les mots de l'utilisateur. Présenter à la revue le sort de chaque application et ce qui reste ouvert à chaque palier.

### 4. Trajectoire et feuille de route

- **Entrées** : `donnees/cible.waves.json`, `cible.md`
- **Livrables** : `donnees/feuille-de-route.json`, `feuille-de-route.md`
- **Livrables possibles** : `donnees/feuille-de-route.csv`, `feuille-de-route-*.png`, `donnees/changement.json`, `changement.md`, `donnees/changement.csv`
- **Contrôle** : transition-roadmap : roadmap_build.py donnees/feuille-de-route.json (zéro erreur ; chemin critique et échéance)
- **Contrôle** : si l'utilisateur veut une image : diagram-export : export.py feuille-de-route.md
- **Contrôle** : si le programme change le travail d'utilisateurs : transition-roadmap : change_build.py donnees/changement.json (zéro erreur ; trous CHG-01 à CHG-08)

Reprendre les paliers (waves.file : cible.waves.json, chantiers P1, P2...) et ajouter les chantiers transverses : gouvernance de l'urbanisme, reprise des données, conduite du changement, décommissionnement après le palier qui remplace, jalons de comité. Échéance : l'horizon du schéma directeur. Chaque durée prise sans source se note au journal comme hypothèse. Si un palier change le travail d'utilisateurs, proposer dans la même revue le plan de conduite du changement (donnees/changement.json : publics et effectifs donnés par l'utilisateur, jamais inventés ; dates de mise en service de la feuille de route).

### 5. Chiffrage de la trajectoire

- **Entrées** : `donnees/cible.json`, `donnees/cible.waves.json`, `donnees/feuille-de-route.json`
- **Livrables** : `donnees/chiffrage.json`, `chiffrage*.md`
- **Livrables possibles** : `donnees/chiffrage*.csv`, `donnees/chiffrage.totaux.json`
- **Contrôle** : solution-estimate : estimate_build.py donnees/chiffrage.json, avec --vault <vault> --folder <dossier> si le workflow a un vault

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Grille de chiffrage : avant toute estimation, estimate_build.py donnees/chiffrage.json --grid (sans chiffrer) ; rappeler sa phrase summary à l'utilisateur (abaques lus ou valeurs par défaut non étalonnées, postes attendus, taux, horizon, budget) et lui demander, dans la même et unique question que les taux journaliers, l'horizon et le budget, s'il garde cette grille ou en donne une autre (abaques : references.abaques de mission.json, ~/.myskills/abaques.json ou --abaques) ; sa réponse se note au journal, sans réponse la grille rappelée est une hypothèse notée au journal. Sans options.json ni catalogue d'exigences, le périmètre se décrit dans scope : un composant par application créée, changée ou retirée. Un lot par application créée, changée ou retirée, groupé par palier ; les efforts S à XL de donnees/cible.json servent de base aux estimations à trois points. À ce stade c'est un ordre de grandeur : le dire.

### 6. Registre des risques et provision

- **Entrées** : `donnees/si.json`, `donnees/cible.json`, `donnees/feuille-de-route.json`, `donnees/chiffrage.json`, `donnees/chiffrage.totaux.json`
- **Livrables** : `donnees/risques.json`, `risques.md`, `donnees/risques.provision.json`
- **Livrables possibles** : `donnees/risques.csv`
- **Contrôle** : risk-register : risk_build.py donnees/risques.json --totals donnees/chiffrage.totaux.json (si le chiffrage est fait) : zéro erreur ; provision (P80) et percent lus dans le rapport
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le programme est chiffré ou si une application critique change)

Étape facultative, proposée après le chiffrage : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). donnees/risques.json tient un risque par cause, tiré des constats du diagnostic (obsolescence, couplage, axes non concluants), des applications critiques remplacées ou retirées, du chemin critique et des hypothèses du chiffrage ; rate est le taux moyen du chiffrage ou celui que l'utilisateur donne. À la revue, présenter les cinq risques les plus exposés et la provision calculée ; si elle diffère de contingency du chiffrage, proposer de la reporter : retour sur chiffrage (review --decision retour), puis risques est repassé au contrôle, un seul aller-retour.

### 7. Dossier du schéma directeur

- **Entrées** : `si.md`, `cible.md`, `feuille-de-route.md`, `schemas/*.png`, `chiffrage*.md`, `journal.md`, `risques.md`, `changement.md`
- **Livrables** : `synthese.md`, `schema-directeur.md`
- **Contrôle** : architecture-dossier : dossier_build.py . --template urbanisation --out schema-directeur.md --strict
- **Contrôle** : si l'utilisateur veut un Word ou un PDF : passer schema-directeur.md à document-publisher ; une présentation PowerPoint pour la direction : lui passer synthese.md et les POS

Écrire synthese.md (une page pour la direction : objectifs, constats majeurs, cible en trois idées, paliers et échéances, coût s'il est chiffré, risques, décisions attendues, et ce que l'inventaire n'a pas permis de conclure) à partir des rapports des étapes ; le reste est assemblé par le script.
