<!-- Fichier généré par scripts/build.py depuis skills/decision-log/workflows/evolution.json : ne pas le modifier à la main. -->

# Évolution d'une solution validée : écarts, impacts, décision et chiffrage du changement

Workflow `evolution` : 11 étapes, dont 8 facultatives. Point de départ : dossier validé. [Tous les workflows](README.md).

## À quoi il sert

Workflow d'évolution de l'agent architecture-workflow, mené dans un sous-dossier d'un dossier aux étapes validées : demande de changement en Markdown, copie de travail du catalogue d'exigences et écart calculé (ajoutées, modifiées, retirées, contextes bornés touchés), au choix l'écart de contrat d'interface (ruptures et version à monter) et le modèle de données modifié, au choix 2 options de mise en œuvre situées dans le SI et la décision (ADR), au choix les schémas, la revue et la recette du changement, au choix le chiffrage du seul changement, puis le dossier d'évolution ; une porte de revue par étape.

## Ce que le moteur demande au départ

- Le dossier validé qui évolue (défaut : le dossier parent) ; évolution menée dans son sous-dossier evolution/ (ou evolution-<nom>/ s'il y en a plusieurs)
- Le vault Obsidian qui sert de mémoire partagée (sans réponse : workflow sans vault)

## Déroulé

```mermaid
---
title: "Évolution d'une solution validée : écarts, impacts, décision et chiffrage du changement"
---
flowchart TD
  subgraph z_lecture["Lecture du dossier"]
    s_documents["1. Demande en Markdown<br/><small>document-extractor</small>"]
  end
  style z_lecture fill:#f8fafc,stroke:#94a3b8,color:#0f172a
  subgraph z_cadrage["Cadrage"]
    s_exigences["2. Écart d'exigences<br/><small>architecture-workflow</small>"]
  end
  style z_cadrage fill:#f0f9ff,stroke:#94a3b8,color:#0f172a
  subgraph z_solutioning["Solutioning"]
    s_contrats["3. Écart de contrat d'interface<br/><small>architecture-workflow</small>"]
    s_donnees["4. Modèle de données modifié<br/><small>architecture-workflow</small>"]
    s_options["5. Options de mise en œuvre<br/><small>architecture-workflow</small>"]
    s_decision["6. Décision<br/><small>architecture-workflow</small>"]
    s_schemas["7. Schémas du changement<br/><small>schema-designer</small>"]
    s_revue["8. Revue du changement<br/><small>architecture-reviewer</small>"]
    s_recette["9. Recette du changement<br/><small>architecture-workflow</small>"]
  end
  style z_solutioning fill:#f5f3ff,stroke:#94a3b8,color:#0f172a
  subgraph z_chiffrage["Chiffrage"]
    s_chiffrage["10. Chiffrage du changement<br/><small>solution-estimator</small>"]
  end
  style z_chiffrage fill:#fefce8,stroke:#94a3b8,color:#0f172a
  subgraph z_restitution["Restitution"]
    s_dossier["11. Dossier d'évolution<br/><small>architecture-workflow</small>"]
  end
  style z_restitution fill:#f0fdf4,stroke:#94a3b8,color:#0f172a
  s_documents --> s_exigences
  s_exigences --> s_contrats
  s_exigences --> s_donnees
  s_exigences --> s_options
  s_options --> s_decision
  s_decision --> s_schemas
  s_decision --> s_revue
  s_schemas --> s_revue
  s_contrats --> s_revue
  s_exigences --> s_recette
  s_decision --> s_chiffrage
  s_contrats --> s_chiffrage
  s_donnees --> s_chiffrage
  s_schemas --> s_chiffrage
  s_revue --> s_chiffrage
  s_recette --> s_chiffrage
  s_chiffrage --> s_dossier
  s_documents ~~~ s_exigences
  s_exigences ~~~ s_contrats
  s_recette ~~~ s_chiffrage
  s_chiffrage ~~~ s_dossier
  classDef moteur fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  classDef agent fill:#ffedd5,stroke:#c2410c,color:#1f2937
  classDef facultative stroke-dasharray:5 5
  class s_exigences,s_contrats,s_donnees,s_options,s_decision,s_recette,s_dossier moteur
  class s_documents,s_schemas,s_revue,s_chiffrage agent
  class s_contrats,s_donnees,s_options,s_decision,s_schemas,s_revue,s_recette,s_chiffrage facultative
```

En bleu, les étapes menées par le moteur `architecture-workflow` ; en orange, celles qu'il confie à un agent spécialisé ; en tirets, les étapes facultatives (l'utilisateur peut les passer). Les étapes sont rangées par zone : lecture du dossier, cadrage, solutioning, chiffrage, restitution. Chaque étape s'arrête pour la revue de l'utilisateur avant la suite.

Étapes prêtes en même temps, menées en parallèle :
- 3. Écart de contrat d'interface, 4. Modèle de données modifié, 5. Options de mise en œuvre, 9. Recette du changement

## Étapes

| Étape | Zone | Niveau | Menée par | Skills | Livrables | Après |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Demande en Markdown | Lecture du dossier | simple | `document-extractor` | `doc-to-markdown` | `sources/*.md` | début |
| 2. Écart d'exigences | Cadrage | moyen | `architecture-workflow` | `requirements-catalog` | `donnees/exigences.json`, `exigences.md`, `ecarts-exigences.md` | 1 |
| 3. Écart de contrat d'interface (facultative) | Solutioning | moyen | `architecture-workflow` | `api-contract` | `donnees/api.json`, `ecarts-api.md` | 2 |
| 4. Modèle de données modifié (facultative) | Solutioning | moyen | `architecture-workflow` | `data-model` | `donnees/modele.json`, `modele.md` | 2 |
| 5. Options de mise en œuvre (facultative) | Solutioning | complexe | `architecture-workflow` | `architecture-options`, `urbanization-map`, `well-architected-review` | `donnees/options.json`, `options.md` | 2 |
| 6. Décision (facultative) | Solutioning | simple | `architecture-workflow` | `architecture-options` | `donnees/decision.json`, `adr-architecture.md` | 5 |
| 7. Schémas du changement (facultative) | Solutioning | moyen | `schema-designer` | `drawio-diagram`, `cloud-architecture`, `urbanization-map`, `diagram-export` | `schemas/*.png` | 6 |
| 8. Revue du changement (facultative) | Solutioning | moyen | `architecture-reviewer` | `architecture-review`, `threat-model` | `donnees/revue.json`, `revue.md` | 6, 7, 3 |
| 9. Recette du changement (facultative) | Solutioning | moyen | `architecture-workflow` | `test-plan` | `donnees/recette.json`, `recette.md`, `donnees/recette.csv` | 2 |
| 10. Chiffrage du changement (facultative) | Chiffrage | complexe | `solution-estimator` | `solution-estimate`, `cloud-cost` | `donnees/chiffrage.json`, `chiffrage.md` | 6, 3, 4, 7, 8, 9 |
| 11. Dossier d'évolution | Restitution | simple | `architecture-workflow` | `architecture-dossier` | `synthese.md`, `dossier-evolution.md` | 10 |

### 1. Demande en Markdown

- **Entrées** : `documents/*`
- **Livrables** : `sources/*.md`
- **Contrôle** : doc-to-markdown : convert.py <documents> --out sources (--triage TRI.json si l'utilisateur veut le tri, voir classify.py --candidates), puis validate.py sources

Documents de la demande de changement (évolution, nouvelle réglementation, retour d'usage) nommés par l'utilisateur, sinon ceux de documents/ du sous-dossier, convertis en une commande ; un document déjà en Markdown est copié tel quel dans sources/. Une demande dite oralement s'écrit dans sources/demande.md avec les mots de l'utilisateur. Un document écarté se note au journal avec sa raison.

### 2. Écart d'exigences

- **Entrées** : `sources/*.md`, `../donnees/exigences.json`, `../donnees/domaines.json`
- **Livrables** : `donnees/exigences.json`, `exigences.md`, `ecarts-exigences.md`
- **Livrables possibles** : `donnees/exigences.csv`
- **Contrôle** : requirements-catalog : req_diff.py ../donnees/exigences.json donnees/exigences.json --start (copie de travail), puis req_build.py donnees/exigences.json et req_diff.py ../donnees/exigences.json donnees/exigences.json --out ecarts-exigences.md, avec --domains ../donnees/domaines.json si le dossier a un découpage

Ne jamais modifier ../donnees/exigences.json, validé. Dans la copie de travail : chaque exigence ajoutée cite la demande (sources/), chaque modification garde son identifiant, une exigence abandonnée passe en status écartée avec sa raison. À la revue, présenter l'écart (ajoutées, modifiées, retirées) et les contextes touchés ; une exigence ajoutée sans contexte se rattache à un contexte ou se signale comme nouveau périmètre.

### 3. Écart de contrat d'interface

- **Entrées** : `ecarts-exigences.md`, `../donnees/api.json`, `../api/api.json`
- **Livrables** : `donnees/api.json`, `ecarts-api.md`
- **Livrables possibles** : `donnees/api.openapi.yaml`, `donnees/api.asyncapi.yaml`, `api.api.md`
- **Contrôle** : api-contract : api_diff.py <contrat validé : ../donnees/api.json ou ../api/api.json> donnees/api.json --start, puis api_build.py donnees/api.json et api_diff.py <contrat validé> donnees/api.json --out ecarts-api.md (ruptures et version à monter)

Étape facultative, proposée si le dossier a un contrat d'interface et que la demande touche une exigence portée par une opération ou un événement : l'utilisateur dit s'il la veut (start) ou non (skip). Dans la copie, requirements vise donnees/exigences.json (la copie de travail) et source.options ../donnees/options.json. Une rupture s'évite d'abord (opération ajoutée, champ facultatif, ancienne version gardée) ; une rupture gardée se justifie au journal et la version majeure monte.

### 4. Modèle de données modifié

- **Entrées** : `ecarts-exigences.md`, `../donnees/modele.json`, `../donnees/domaines.json`
- **Livrables** : `donnees/modele.json`, `modele.md`
- **Livrables possibles** : `donnees/modele.mmd`, `donnees/modele.sql`
- **Contrôle** : data-model : model_build.py donnees/modele.json (copie du modèle validé modifiée ; avec domains, aucune clé étrangère entre contextes)

Étape facultative, proposée si la demande ajoute ou change des données : l'utilisateur dit s'il la veut (start) ou non (skip). Copier le modèle validé (python -c "import shutil; shutil.copy('../donnees/modele.json', 'donnees/modele.json')"), puis ne changer que les entités et champs de la demande, chacun avec la référence de son exigence ; requirements vise donnees/exigences.json et domains ../donnees/domaines.json. Une donnée personnelle nouvelle se signale à la revue (registre, AIPD : data-protection).

### 5. Options de mise en œuvre

- **Entrées** : `donnees/exigences.json`, `ecarts-exigences.md`, `../donnees/options.json`, `../donnees/decision.json`, `documents/pos*`
- **Livrables** : `donnees/options.json`, `options.md`
- **Livrables possibles** : `tracabilite.md`, `schemas/pos-option-*.json`
- **Contrôle** : architecture-options : options_build.py donnees/options.json (placement dans le POS si le dossier en a un)

Étape facultative, proposée quand le changement peut se faire de plusieurs façons (faire évoluer un composant existant, ajouter un service, acheter) : l'utilisateur dit s'il la veut (start) ou non (skip). 2 options au plus, chacune partant des composants de l'option retenue (../donnees/options.json, ../donnees/decision.json) avec ce qui change ; requirements vise donnees/exigences.json. Critères tirés des exigences ajoutées ou modifiées, plus l'effort de non-régression. À la revue, présenter l'option recommandée et le choix à faire.

### 6. Décision

- **Entrées** : `donnees/options.json`
- **Livrables** : `donnees/decision.json`, `adr-architecture.md`
- **Livrables possibles** : `tracabilite.md`, `donnees/tracabilite.csv`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --decision donnees/decision.json

donnees/decision.json reprend le choix fait par l'utilisateur à la revue des options : option, by, ses mots dans why, date, refs. Sautée si l'étape options l'a été.

### 7. Schémas du changement

- **Entrées** : `ecarts-exigences.md`, `donnees/options.json`, `donnees/decision.json`, `../schemas/architectures.json`, `../schemas/option-*.cloud.json`
- **Livrables** : `schemas/*.png`
- **Livrables possibles** : `schemas/*.drawio`, `schemas/architectures.json`, `schemas/option-*.cloud.json`
- **Contrôle** : drawio-diagram : drawio_build.py schemas/architectures.json --export png
- **Contrôle** : cloud-architecture : cloud_build.py schemas/option-<id>.cloud.json --export png (solution cloud)
- **Contrôle** : urbanization-map : pos_build.py schemas/pos-option-<id>.json (si le dossier a un POS), puis diagram-export : export.py en PNG, puis relire chaque image une fois
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le changement ajoute, retire ou déplace un composant ou un flux)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots) ; sans objet si aucun composant ni flux ne change. Partir d'une copie des descriptions validées (../schemas/), n'y changer que ce que le changement touche, et le dire dans le titre du schéma. Les constructions sont mécaniques et restent à l'agent du workflow ; un schéma C4 ou cloud détaillé demandé par l'utilisateur passe à schema-designer.

### 8. Revue du changement

- **Entrées** : `donnees/options.json`, `donnees/exigences.json`, `donnees/decision.json`, `adr-architecture.md`, `ecarts-exigences.md`, `ecarts-api.md`, `../donnees/revue.json`
- **Livrables** : `donnees/revue.json`, `revue.md`
- **Livrables possibles** : `schemas/option-*.threats.md`
- **Contrôle** : architecture-review : arch_review.py donnees/revue.json --vault <vault> --folder <dossier> si le workflow a un vault (constat de gravité haute traité ou accepté avec la raison de l'utilisateur)
- **Contrôle** : si le changement ajoute un flux ou un composant exposé et que l'utilisateur veut les menaces : threat-model : stride.py schemas/option-<id>.cloud.json
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si une option a été retenue et que le changement touche la sécurité, les données ou un contrat public)

Étape facultative, proposée quand l'étape options est faite (sinon skip) : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). donnees/revue.json porte sur l'option retenue du changement : architecture-reviewer, au niveau de l'étape, part du brouillon arch_review.py donnees/revue.json --draft et garde les scénarios que le changement touche ; un risque déjà accepté dans ../donnees/revue.json n'est pas rouvert sans raison nouvelle. Un écart n'est accepté qu'avec la raison donnée par l'utilisateur, notée au journal.

### 9. Recette du changement

- **Entrées** : `donnees/exigences.json`, `ecarts-exigences.md`, `../donnees/recette.json`
- **Livrables** : `donnees/recette.json`, `recette.md`, `donnees/recette.csv`
- **Livrables possibles** : `donnees/recette.lots.json`
- **Contrôle** : test-plan : test_build.py donnees/recette.json (sans ../donnees/recette.json : --draft --requirements donnees/exigences.json d'abord) : zéro erreur, toute exigence indispensable couverte
- **En mode hypothèses** : faite (un changement livré sans cas de non-régression n'est pas vérifiable)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Partir d'une copie de ../donnees/recette.json s'il existe : ajouter un cas par exigence ajoutée, reprendre ceux des exigences modifiées, retirer ceux des exigences retirées ; les autres restent, ce sont les cas de non-régression. À la revue, dire combien de cas changent et lesquels rejouer. Le plan complet revient au dossier validé avec les exigences (integrate).

### 10. Chiffrage du changement

- **Entrées** : `donnees/exigences.json`, `ecarts-exigences.md`, `ecarts-api.md`, `donnees/options.json`, `donnees/decision.json`, `donnees/revue.json`, `donnees/recette.json`
- **Livrables** : `donnees/chiffrage.json`, `chiffrage.md`
- **Livrables possibles** : `donnees/chiffrage.csv`, `donnees/couts.json`, `couts.md`, `donnees/couts.csv`, `donnees/chiffrage.totaux.json`
- **Contrôle** : cloud-cost : cost_build.py donnees/couts.json --infra <option> pour une option cloud (coût de run calculé sur la grille locale ; ses lignes vont dans infra de donnees/chiffrage.json)
- **Contrôle** : solution-estimate : estimate_build.py donnees/chiffrage.json, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; hébergeur et qualifications exigées vérifiés)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Grille de chiffrage : avant toute estimation, estimate_build.py donnees/chiffrage.json --grid (sans chiffrer) ; rappeler sa phrase summary à l'utilisateur (abaques lus ou valeurs par défaut non étalonnées, postes attendus, taux, horizon, budget) et lui demander, dans la même et unique question que les taux journaliers, l'horizon et le budget, s'il garde cette grille ou en donne une autre (abaques : references.abaques de mission.json, ~/.myskills/abaques.json ou --abaques) ; sa réponse se note au journal, sans réponse la grille rappelée est une hypothèse notée au journal. Sans réponse sur les taux, l'horizon ou le budget, chaque valeur prise est une hypothèse notée au journal. Seul le changement se chiffre : un lot par exigence ajoutée ou modifiée et par rupture de contrat à gérer (ancienne version gardée, clients à migrer), plus la recette de non-régression (cas ajoutés, modifiés et à rejouer de donnees/recette.json si l'étape est faite, pas donnees/recette.lots.json qui porte sur tout le plan) ; les exigences inchangées n'entrent pas. Demander une seule fois les taux journaliers ; sans réponse, chaque valeur prise est une hypothèse notée au journal. Le découpage et les estimations à trois points passent à solution-estimator ; totaux et fourchette sont calculés par le script.

### 11. Dossier d'évolution

- **Entrées** : `ecarts-exigences.md`, `ecarts-api.md`, `modele.md`, `options.md`, `adr-architecture.md`, `chiffrage.md`, `journal.md`, `schemas/*.png`, `revue.md`, `recette.md`
- **Livrables** : `synthese.md`, `dossier-evolution.md`
- **Contrôle** : architecture-dossier : dossier_build.py . --template evolution --out dossier-evolution.md --strict
- **Contrôle** : si l'utilisateur veut un Word ou un PDF : passer dossier-evolution.md à document-publisher

Écrire synthese.md (une page : la demande, les exigences touchées, les impacts sur les contrats, les données et le SI, l'option retenue, le coût du changement, les ruptures et leurs conditions) à partir des rapports des étapes, sans relire les livrables ; le reste est assemblé par le script. À la revue, demander si le changement est adopté : si oui, une fois l'étape validée, journal.py integrate .. --from . --text "<ses mots>" reporte exigences, contrat, modèle et recette dans le dossier validé, qui sert alors de base à l'évolution suivante ; options, décision et chiffrage du changement restent ici.

## Mémoire partagée

Fichiers que le moteur reporte dans le vault Obsidian, quand le workflow en a un :

- requirements : `donnees/exigences.json`
- options : `donnees/options.json`
- decision : `donnees/decision.json`
- adr : `adr-architecture.md`
