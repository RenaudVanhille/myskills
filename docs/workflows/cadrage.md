<!-- Fichier généré par scripts/build.py depuis skills/decision-log/workflows/cadrage.json : ne pas le modifier à la main. -->

# Cadrage d'un projet : ateliers, processus, exigences, données, dimensionnement, interfaces et recette

Workflow `cadrage` : 19 étapes, dont 11 facultatives. Point de départ : documents du projet. [Tous les workflows](README.md).

## À quoi il sert

Workflow de cadrage de l'agent architecture-workflow : comptes rendus des ateliers et documents, au choix processus métier en couloirs, catalogue d'exigences, découpage en domaines facultatif, puis modèle de données par contexte et options d'architecture en parallèle, dimensionnement, décision, au choix les schémas de l'option retenue, contrats d'interface avec leurs séquences et plan de recette, puis au choix le chiffrage, le dossier de cadrage et les spécifications pour le développement ; une porte de revue par étape.

## Ce que le moteur demande au départ

- Le vault Obsidian qui sert de mémoire partagée (sans réponse : workflow sans vault)

## Déroulé

```mermaid
---
title: "Cadrage d'un projet : ateliers, processus, exigences, données, dimensionnement, interfaces et recette"
---
flowchart TD
  subgraph z_lecture["Lecture du dossier"]
    s_documents["1. Documents en Markdown<br/><small>document-extractor</small>"]
    s_comptes_rendus["2. Comptes rendus des ateliers<br/><small>architecture-workflow</small>"]
  end
  style z_lecture fill:#f8fafc,stroke:#94a3b8,color:#0f172a
  subgraph z_cadrage["Cadrage"]
    s_processus["3. Processus métier<br/><small>schema-designer</small>"]
    s_exigences["4. Catalogue des exigences<br/><small>architecture-workflow</small>"]
    s_dimensionnement["5. Dimensionnement<br/><small>architecture-workflow</small>"]
    s_domaines["6. Domaines et style d'architecture<br/><small>architecture-workflow</small>"]
    s_secteur["7. Référentiel du secteur<br/><small>architecture-workflow</small>"]
  end
  style z_cadrage fill:#f0f9ff,stroke:#94a3b8,color:#0f172a
  subgraph z_solutioning["Solutioning"]
    s_modele_donnees["8. Modèle de données<br/><small>architecture-workflow</small>"]
    s_progiciel["9. Choix de progiciel<br/><small>architecture-workflow</small>"]
    s_solution_ia["10. Partie IA de la solution<br/><small>architecture-workflow</small>"]
    s_architectures["11. Options d'architecture<br/><small>architecture-workflow</small>"]
    s_decision["12. Décision d'architecture<br/><small>architecture-workflow</small>"]
    s_schemas["13. Schémas de l'option retenue<br/><small>schema-designer</small>"]
    s_interfaces["14. Interfaces et séquences<br/><small>architecture-workflow</small>"]
    s_droits["15. Matrice des droits<br/><small>architecture-workflow</small>"]
    s_recette["16. Plan de recette<br/><small>architecture-workflow</small>"]
  end
  style z_solutioning fill:#f5f3ff,stroke:#94a3b8,color:#0f172a
  subgraph z_chiffrage["Chiffrage"]
    s_chiffrage["17. Chiffrage de l'option retenue<br/><small>solution-estimator</small>"]
  end
  style z_chiffrage fill:#fefce8,stroke:#94a3b8,color:#0f172a
  subgraph z_restitution["Restitution"]
    s_dossier["18. Dossier de cadrage<br/><small>architecture-workflow</small>"]
    s_developpement["19. Passage au développement (spécifications)<br/><small>architecture-workflow</small>"]
  end
  style z_restitution fill:#f0fdf4,stroke:#94a3b8,color:#0f172a
  s_documents --> s_processus
  s_comptes_rendus --> s_processus
  s_documents --> s_exigences
  s_comptes_rendus --> s_exigences
  s_exigences --> s_dimensionnement
  s_exigences --> s_domaines
  s_exigences --> s_secteur
  s_exigences --> s_modele_donnees
  s_domaines --> s_modele_donnees
  s_exigences --> s_progiciel
  s_exigences --> s_solution_ia
  s_dimensionnement --> s_solution_ia
  s_exigences --> s_architectures
  s_domaines --> s_architectures
  s_dimensionnement --> s_architectures
  s_secteur --> s_architectures
  s_progiciel --> s_architectures
  s_solution_ia --> s_architectures
  s_architectures --> s_decision
  s_decision --> s_schemas
  s_decision --> s_interfaces
  s_modele_donnees --> s_interfaces
  s_interfaces --> s_droits
  s_exigences --> s_recette
  s_decision --> s_chiffrage
  s_interfaces --> s_chiffrage
  s_recette --> s_chiffrage
  s_solution_ia --> s_chiffrage
  s_progiciel --> s_chiffrage
  s_schemas --> s_dossier
  s_chiffrage --> s_dossier
  s_interfaces --> s_dossier
  s_droits --> s_dossier
  s_recette --> s_dossier
  s_modele_donnees --> s_dossier
  s_processus --> s_dossier
  s_modele_donnees --> s_developpement
  s_interfaces --> s_developpement
  s_recette --> s_developpement
  s_droits --> s_developpement
  s_solution_ia --> s_developpement
  s_comptes_rendus ~~~ s_processus
  s_secteur ~~~ s_modele_donnees
  s_recette ~~~ s_chiffrage
  s_chiffrage ~~~ s_dossier
  classDef moteur fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  classDef agent fill:#ffedd5,stroke:#c2410c,color:#1f2937
  classDef facultative stroke-dasharray:5 5
  class s_comptes_rendus,s_exigences,s_dimensionnement,s_domaines,s_secteur,s_modele_donnees,s_progiciel,s_solution_ia,s_architectures,s_decision,s_interfaces,s_droits,s_recette,s_dossier,s_developpement moteur
  class s_documents,s_processus,s_schemas,s_chiffrage agent
  class s_comptes_rendus,s_processus,s_domaines,s_secteur,s_progiciel,s_solution_ia,s_schemas,s_droits,s_chiffrage,s_dossier,s_developpement facultative
```

En bleu, les étapes menées par le moteur `architecture-workflow` ; en orange, celles qu'il confie à un agent spécialisé ; en tirets, les étapes facultatives (l'utilisateur peut les passer ; une étape sur demande est sautée s'il n'en parle pas). Les étapes sont rangées par zone : lecture du dossier, cadrage, solutioning, chiffrage, restitution. Chaque étape s'arrête pour la revue de l'utilisateur avant la suite.

Étapes prêtes en même temps, menées en parallèle :
- 1. Documents en Markdown, 2. Comptes rendus des ateliers
- 3. Processus métier, 4. Catalogue des exigences
- 5. Dimensionnement, 6. Domaines et style d'architecture, 7. Référentiel du secteur, 9. Choix de progiciel, 16. Plan de recette
- 8. Modèle de données, 10. Partie IA de la solution
- 13. Schémas de l'option retenue, 14. Interfaces et séquences
- 15. Matrice des droits, 17. Chiffrage de l'option retenue
- 18. Dossier de cadrage, 19. Passage au développement (spécifications)

## Étapes

| Étape | Zone | Niveau | Menée par | Skills | Livrables | Après |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Documents en Markdown | Lecture du dossier | simple | `document-extractor` | `doc-to-markdown` | `sources/*.md` | début |
| 2. Comptes rendus des ateliers (facultative) | Lecture du dossier | moyen | `architecture-workflow` | `meeting-notes` | `comptes-rendus/*.json`, `comptes-rendus/*.md` | début |
| 3. Processus métier (facultative) | Cadrage | moyen | `schema-designer` | `process-diagram`, `diagram-export` | `processus/*.json`, `processus/*.drawio`, `processus/*.processus.md` | 1, 2 |
| 4. Catalogue des exigences | Cadrage | moyen | `architecture-workflow` | `requirements-catalog` | `donnees/exigences.json`, `exigences.md`, `donnees/exigences.csv` | 1, 2 |
| 5. Dimensionnement | Cadrage | moyen | `architecture-workflow` | `capacity-sizing`, `cloud-cost` | `donnees/dimensionnement.json`, `dimensionnement.md`, `donnees/dimensionnement.result.json` | 4 |
| 6. Domaines et style d'architecture (facultative) | Cadrage | complexe | `architecture-workflow` | `domain-design` | `donnees/domaines.json`, `domaines.md`, `donnees/domaines.styles.json`, `domaines.carte.drawio` | 4 |
| 7. Référentiel du secteur (facultative) | Cadrage | moyen | `architecture-workflow` | `sector-reference` | `secteur.md`, `donnees/secteur.termes.json` | 4 |
| 8. Modèle de données | Solutioning | moyen | `architecture-workflow` | `data-model` | `donnees/modele.json`, `donnees/modele.mmd`, `modele.md`, `donnees/modele.sql` | 4, 6 |
| 9. Choix de progiciel (sur demande) | Solutioning | complexe | `architecture-workflow` | `software-selection` | `donnees/progiciels.json`, `progiciels.md` | 4 |
| 10. Partie IA de la solution (sur demande) | Solutioning | complexe | `architecture-workflow` | `ai-solution` | `donnees/ia.json`, `ia.md` | 4, 5 |
| 11. Options d'architecture | Solutioning | complexe | `architecture-workflow` | `architecture-options`, `urbanization-map`, `well-architected-review` | `donnees/options.json`, `options.md` | 4, 6, 5, 7, 9, 10 |
| 12. Décision d'architecture | Solutioning | simple | `architecture-workflow` | `architecture-options` | `donnees/decision.json`, `adr-architecture.md` | 11 |
| 13. Schémas de l'option retenue (facultative) | Solutioning | moyen | `schema-designer` | `drawio-diagram`, `cloud-architecture`, `well-architected-review`, `urbanization-map`, `diagram-export` | `schemas/architectures.drawio`, `schemas/*.png` | 12 |
| 14. Interfaces et séquences | Solutioning | moyen | `architecture-workflow` | `api-contract`, `mermaid-diagram` | `donnees/api.json`, `donnees/api.openapi.yaml`, `api.api.md`, `api.sequences.md` | 12, 8 |
| 15. Matrice des droits (facultative) | Solutioning | moyen | `architecture-workflow` | `access-matrix` | `donnees/droits.json`, `droits.md`, `donnees/droits.recette.json` | 14 |
| 16. Plan de recette | Solutioning | moyen | `architecture-workflow` | `test-plan` | `donnees/recette.json`, `recette.md`, `donnees/recette.csv` | 4 |
| 17. Chiffrage de l'option retenue (facultative) | Chiffrage | moyen | `solution-estimator` | `solution-estimate`, `capacity-sizing`, `cloud-cost` | `donnees/chiffrage.json`, `chiffrage.md` | 12, 14, 16, 10, 9 |
| 18. Dossier de cadrage (facultative) | Restitution | simple | `architecture-workflow` | `architecture-dossier` | `synthese.md`, `dossier-cadrage.md` | 13, 17, 14, 15, 16, 8, 3 |
| 19. Passage au développement (spécifications) (facultative) | Restitution | simple | `architecture-workflow` | `spec-pack` | `specs/README.md`, `specs/fonctionnel.md`, `specs/tests.md`, `specs/livraison.md` | 8, 14, 16, 15, 10 |

### 1. Documents en Markdown

- **Entrées** : `documents/*`
- **Livrables** : `sources/*.md`
- **Contrôle** : doc-to-markdown : convert.py <documents> --out sources (--triage TRI.json si l'utilisateur veut le tri, voir classify.py --candidates), puis validate.py sources

Documents nommés par l'utilisateur, sinon ceux de documents/, convertis en une commande ; un document déjà en Markdown est copié tel quel dans sources/. Les pages de vision_pages sont transcrites par la vision ; à partir de 5 documents à transcrire, passer la main à document-extractor. Un document écarté se note au journal avec sa raison.

### 2. Comptes rendus des ateliers

- **Entrées** : `reunions/*`
- **Livrables** : `comptes-rendus/*.json`, `comptes-rendus/*.md`
- **Livrables possibles** : `comptes-rendus/*.actions.csv`
- **Contrôle** : meeting-notes : notes_build.py comptes-rendus/<réunion>.json pour chaque atelier (citations retrouvées dans la transcription, actions en CSV relu)

Étape facultative, à faire dès qu'il y a des notes ou transcriptions d'ateliers dans reunions/ (sinon skip, avec les mots de l'utilisateur) ; elle ne dépend pas des documents et se mène en parallèle. Un compte rendu par réunion : décisions, actions avec porteur et échéance, questions ouvertes, exigences exprimées citées mot pour mot. Une action sans porteur ou une décision déduite se note au journal.

### 3. Processus métier

- **Entrées** : `sources/*.md`, `comptes-rendus/*.md`
- **Livrables** : `processus/*.json`, `processus/*.drawio`, `processus/*.processus.md`
- **Livrables possibles** : `processus/*.drawio.png`
- **Contrôle** : process-diagram : process_build.py processus/<processus>.json --export png pour chaque processus (zéro erreur : ni impasse ni décision sans libellé ; fiche du déroulé écrite), puis relire l'image une fois

Étape facultative, à faire quand les documents ou les ateliers décrivent un parcours métier à plusieurs acteurs (sinon skip, avec les mots de l'utilisateur) ; elle se mène en parallèle des exigences. Un processus par parcours, trois au plus : acteurs en couloirs, tâches, décisions avec le libellé de chaque branche, points de douleur cités des sources. Une étape ou un acteur déduit se note au journal comme hypothèse.

### 4. Catalogue des exigences

- **Entrées** : `sources/*.md`, `comptes-rendus/*.md`
- **Livrables** : `donnees/exigences.json`, `exigences.md`, `donnees/exigences.csv`
- **Livrables possibles** : `donnees/exigences.candidats.json`, `donnees/exigences.tri.json`
- **Contrôle** : requirements-catalog : req_build.py donnees/exigences.json --candidates, tri des phrases par un sous-agent de niveau simple (donnees/exigences.tri.json), puis req_build.py donnees/exigences.json : zéro erreur et zéro phrase d'exigence non reprise

req_build.py donnees/exigences.json --draft écrit d'abord une exigence par phrase normative (citation exacte, numérotation des documents, catégorie, priorité et mesure déduites) ; lire chaque sources/*.md une seule fois pour trier ce brouillon (retirer, fusionner, corriger, passer en ignored avec sa raison), ajouter les exigences sans verbe normatif et le glossaire des termes métier et sigles employés. Chaque exigence déduite, priorité non explicite ou phrase écartée se note au journal. Les exigences X- des comptes rendus validés entrent au catalogue avec leur citation et la réunion pour source. Une dimension de volumétrie absente (volumetry_missing du rapport : utilisateurs, pic, débit, données, croissance, conservation) devient une question dans l'exigence la plus proche, présentée à cette revue ; une dimension sans objet se déclare dans volumetry avec sa raison.

### 5. Dimensionnement

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/dimensionnement.json`, `dimensionnement.md`, `donnees/dimensionnement.result.json`
- **Contrôle** : capacity-sizing : size_build.py donnees/dimensionnement.json : pointe, stockage, sauvegardes et trafic calculés, zéro erreur ; chaque avertissement (pic faible, capacité par défaut) justifié ou noté au journal

Juste après les exigences, avant toute option : utilisateurs, charge et pointe, débits, données et fichiers, croissance, conservation et disponibilité repris des exigences (section Volumétrie d'exigences.md, mesures citées) et des réponses notées au journal ; pas encore de composants. Le rapport donne la pointe, le stockage à l'horizon, les sauvegardes et le trafic, que les options d'architecture doivent tenir. Un volume sans source est une hypothèse notée au journal, ou une question pour l'utilisateur si elle change le résultat.

### 6. Domaines et style d'architecture

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/domaines.json`, `domaines.md`, `donnees/domaines.styles.json`, `domaines.carte.drawio`
- **Livrables possibles** : `donnees/domaines.carte.json`, `domaines.carte.drawio.png`
- **Contrôle** : domain-design : domain_build.py donnees/domaines.json --export png, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; style recommandé, contextes à extraire et confiance)

Étape facultative, proposée après les exigences quand la solution couvre plusieurs domaines fonctionnels : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Sous-domaines, contextes bornés, langage et carte des contextes tirés des exigences, du glossaire et des processus métier, pas des données : le modèle de données de chaque contexte vient après, à l'étape modele-donnees ; un facteur de la grille inconnu (équipes, maturité DevOps, cohérence exigée) se demande une seule fois, sans réponse il reste absent et la confiance baisse. À la revue, présenter le style recommandé (monolithe modulaire, mixte ou microservices), les contextes à extraire et la carte ; le style retenu par l'utilisateur va dans decision de donnees/domaines.json et se note au journal.

### 7. Référentiel du secteur

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `secteur.md`, `donnees/secteur.termes.json`
- **Livrables possibles** : `donnees/secteur.pos.json`
- **Contrôle** : sector-reference : sector_build.py <secteur> --requirements donnees/exigences.json --out-dir donnees --name secteur : zéro erreur ; to_ask et covered lus dans le rapport
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si un secteur fourni (sector_build.py --list) correspond au client)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). À proposer seulement si sector_build.py --list donne le secteur du client, sinon skip. Écarter les questions sans objet pour la mission, présenter les autres en une fois à la revue. Une question du référentiel n'est pas une exigence : elle n'entre au catalogue (requirements-catalog) qu'avec la réponse du client et sa source ; sans réponse, elle va aux questions au client ou aux hypothèses. Les pointes de charge se comparent à donnees/dimensionnement.json.

### 8. Modèle de données

- **Entrées** : `donnees/exigences.json`, `donnees/domaines.json`
- **Livrables** : `donnees/modele.json`, `donnees/modele.mmd`, `modele.md`, `donnees/modele.sql`
- **Contrôle** : data-model : model_build.py donnees/modele.json (clés, relations, contexte de chaque entité si donnees/domaines.json existe, liens entre contextes, données personnelles et de santé signalées, diagramme relu)

Après le découpage : avec donnees/domaines.json (étape domaines menée), domains dans donnees/modele.json et le context de chaque entité, un schéma par contexte et aucune clé étrangère entre contextes ; un lien entre contextes sans relation de la carte se corrige dans le découpage (retour à domaines) ou se justifie au journal. Sans découpage, un seul modèle. Entités tirées du glossaire et des exigences fonctionnelles, refs vers les exigences ; champs personnels marqués. Une donnée de santé ou une entité sans exigence se note au journal.

### 9. Choix de progiciel

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/progiciels.json`, `progiciels.md`
- **Livrables possibles** : `donnees/candidats.json`, `candidats.md`, `donnees/progiciels.csv`
- **Contrôle** : software-selection : shortlist_build.py donnees/candidats.json --draft --requirements donnees/exigences.json, fiche écrite puis relue par l'utilisateur, recherche (agent product-scout avec le seul champ brief, ou l'utilisateur), puis shortlist_build.py donnees/candidats.json --answer .myskills-tmp/reponse.json : zéro erreur
- **Contrôle** : software-selection : selection_build.py donnees/progiciels.json --draft --requirements donnees/exigences.json --products <retenus>, puis selection_build.py donnees/progiciels.json : zéro erreur, chaque couverture prouvée ou inconnue
- **En mode hypothèses** : faite ou sautée par l'agent (à faire seulement si l'utilisateur ou les documents demandent un progiciel ou un SaaS)

Étape sur demande : faite seulement si l'utilisateur ou les documents parlent d'un progiciel, d'un SaaS ou d'acheter plutôt que développer ; sinon la sauter sans poser la question. La recherche web passe seulement par l'agent product-scout, lancé par l'agent du workflow lui-même et jamais par le sous-agent de l'étape (Claude Code limite les niveaux de sous-agents) : un sous-agent écrit la fiche et la rend, l'utilisateur la relit et l'accepte, product-scout ne reçoit que le champ brief, puis l'étape reprend avec --answer. Jamais un document, un chemin ni un nom du client ; sans cet agent ou sans accord, la fiche va à l'utilisateur. En mode hypothèses, aucune recherche web : la fiche attend la revue, noter au journal que les candidats restent à confirmer. Ce que le modèle croit savoir d'un produit reste inconnu tant que rien ne le prouve. À la revue, présenter le classement, les inconnus et le critère qui le renverserait. Le produit retenu devient une option de donnees/options.json, à côté d'au moins une autre ; ses inconnus vont aux questions ou au registre des hypothèses.

### 10. Partie IA de la solution

- **Entrées** : `donnees/exigences.json`, `donnees/dimensionnement.result.json`
- **Livrables** : `donnees/ia.json`, `ia.md`
- **Livrables possibles** : `donnees/ia.couts.csv`
- **Contrôle** : ai-solution : ai_build.py donnees/ia.json --draft (--profile et --users si volumes ou tarifs manquent, --cloud, --sources, --actions, --memory selon la solution), puis ai_build.py donnees/ia.json --requirements donnees/exigences.json : zéro erreur, chaque constat de gravité haute traité ou présenté
- **En mode hypothèses** : faite ou sautée par l'agent (à faire seulement si l'utilisateur ou les documents demandent un modèle d'IA générative (assistant, recherche documentaire, agent))

Étape sur demande : faite seulement si l'utilisateur ou les documents demandent un modèle d'IA générative (assistant, recherche documentaire, agent) ; sinon la sauter sans poser la question. Avant les options d'architecture, comme le progiciel : approche, sources et déploiement du modèle changent les composants. Comparer les trois déploiements (deployments) : modèle auto-hébergé, service du cloud de la solution, partenaire (éditeur ou hébergeur spécialisé) ; hébergement, qualifications et droit applicable viennent des exigences. Fournisseur cloud pas encore choisi : une ligne par fournisseur envisagé. À la revue, présenter le déploiement conseillé, le coût mensuel des autres et ce qui renverserait le choix. Volumes, jetons, tarifs et serveurs GPU non fournis : --profile les prend dans la grille de run IA, chacun marqué comme hypothèse ; présenter les principales à la revue et les noter au journal. Un tarif absent de la grille se relève sur la page du fournisseur ou se demande. Les seuils d'évaluation se fixent avec l'utilisateur ; ce qui n'est pas encore mesuré le dit.

### 11. Options d'architecture

- **Entrées** : `donnees/exigences.json`, `documents/pos*`, `donnees/domaines.json`, `donnees/domaines.styles.json`, `donnees/dimensionnement.result.json`, `donnees/progiciels.json`, `donnees/ia.json`
- **Livrables** : `donnees/options.json`, `options.md`
- **Livrables possibles** : `tracabilite.md`, `donnees/tracabilite.csv`, `schemas/option-*.cloud.json`, `schemas/option-*.wa.md`, `schemas/pos-option-*.json`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --draft d'abord (critères, qualifications exigées, hébergeurs qualifiés), puis options_build.py donnees/options.json (placement dans le POS et revue Well-Architected des piliers de chaque option cloud inclus)

2 ou 3 options notées et justifiées, refs des composants ; provider et type pour une option cloud ; avec le POS du SI (pos, ou vault:<chemin>), le placement de chaque option et la note du critère urbanisation. Une redondance signalée se corrige (remplacer l'existant) ou se justifie (coexists), et ce choix se note au journal. Un constat Well-Architected d'une option cloud nourrit ses notes : composant ajouté, ou écart accepté avec sa raison dans wa_accept ; une gravité haute ne reste jamais sans réponse. Après l'étape domaines, une option reprend les components et flows du style retenu ou recommandé (donnees/domaines.styles.json), une autre l'alternative la plus proche ; leurs composants gardent contexts. À la revue, présenter l'option recommandée et le choix à faire. Les options tiennent le dimensionnement (donnees/dimensionnement.result.json : pointe, stockage, disponibilité) : les notes de performance et de coût le citent, une option qui ne le tient pas le dit. Si l'étape solution-ia est faite, chaque option contenant le modèle montre ses composants (modèle, index, filtre des droits, repli) et nomme le déploiement pris dans donnees/ia.json ; si le déploiement du modèle est un vrai choix, deux options le portent. Une option qui demande un déploiement absent de donnees/ia.json l'y fait ajouter par un retour sur l'étape solution-ia.

### 12. Décision d'architecture

- **Entrées** : `donnees/options.json`, `../donnees/decision.json`
- **Livrables** : `donnees/decision.json`, `adr-architecture.md`
- **Livrables possibles** : `tracabilite.md`, `donnees/tracabilite.csv`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --decision donnees/decision.json

donnees/decision.json reprend le choix fait par l'utilisateur à la revue des options : option, by, ses mots dans why, date, refs. Interfaces et spécifications partent de cette option ; pas encore tranché, demander le choix ici. Après une avant-vente ou une architecture dans la même mission, le choix est déjà dans ../donnees/decision.json : le reprendre et le faire confirmer, sans reposer la question.

### 13. Schémas de l'option retenue

- **Entrées** : `donnees/options.json`, `donnees/decision.json`
- **Livrables** : `schemas/architectures.drawio`, `schemas/*.png`
- **Livrables possibles** : `schemas/architectures.json`, `schemas/option-*.drawio`, `schemas/option-*.conventions.md`, `schemas/pos-option-*.drawio`
- **Contrôle** : drawio-diagram : drawio_build.py schemas/architectures.json --export png
- **Contrôle** : cloud-architecture : cloud_build.py schemas/option-<id>.cloud.json --export png (option cloud retenue), puis well-architected-review : wa_check.py --scope conventions --out schemas/option-<id>.conventions.md sur ce fichier (option-<id>.wa.md, validé à l'étape architectures, ne change pas)
- **Contrôle** : urbanization-map : pos_build.py schemas/pos-option-<id>.json (POS cible de chaque option, si POS)
- **Contrôle** : diagram-export : export.py en PNG des schémas construits sans --export (POS), puis relire chaque image une fois
- **En mode hypothèses** : faite (un cadrage se présente avec un schéma de la solution retenue)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Seule l'option de donnees/decision.json est dessinée. Les constructions sont mécaniques et restent à l'agent du workflow ; un schéma C4 ou cloud détaillé demandé par l'utilisateur passe à schema-designer.

### 14. Interfaces et séquences

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/modele.json`, `donnees/decision.json`
- **Livrables** : `donnees/api.json`, `donnees/api.openapi.yaml`, `api.api.md`, `api.sequences.md`
- **Livrables possibles** : `donnees/api.asyncapi.yaml`, `donnees/api.seq-*.mmd`
- **Contrôle** : api-contract : api_build.py donnees/api.json --draft --requirements donnees/exigences.json --options donnees/options.json --option <retenue>, puis api_build.py donnees/api.json et api_sequences.py donnees/api.json

Ébauche tirée du glossaire et des exigences, ressources alignées sur les entités du modèle de données, puis relue : opérations fusionnées ou ajoutées, événements, sécurité. Une exigence fonctionnelle indispensable sans interface se justifie au journal. À la revue, montrer les séquences des exigences indispensables.

### 15. Matrice des droits

- **Entrées** : `donnees/exigences.json`, `donnees/api.json`, `donnees/modele.json`
- **Livrables** : `donnees/droits.json`, `droits.md`, `donnees/droits.recette.json`
- **Livrables possibles** : `donnees/droits.csv`
- **Contrôle** : access-matrix : access_build.py donnees/droits.json --draft --api donnees/api.json --model donnees/modele.json, puis access_build.py donnees/droits.json --requirements donnees/exigences.json : zéro erreur
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si plusieurs profils d'utilisateurs accèdent à des données ou des actions différentes)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Rôles tirés des exigences, périmètre le plus étroit ; un droit non tranché reste étroit et se note au journal. Présenter à la revue les accès larges à des données sensibles et les cumuls interdits. Les cas d'accès de donnees/droits.recette.json s'ajoutent au plan de recette, renumérotés à la suite ; recette déjà validée : proposer de la reprendre.

### 16. Plan de recette

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/recette.json`, `recette.md`, `donnees/recette.csv`
- **Livrables possibles** : `donnees/recette.lots.json`
- **Contrôle** : test-plan : test_build.py donnees/recette.json --draft --requirements donnees/exigences.json, puis test_build.py donnees/recette.json (toute exigence indispensable couverte, lots de recette au format de solution-estimate)

Un cas par exigence au départ, étapes et données décrites ensuite ; une exigence importante non couverte se note au journal avec sa raison. donnees/recette.lots.json passe au chiffrage (estimate_build.py --draft --lots donnees/recette.lots.json).

### 17. Chiffrage de l'option retenue

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`, `donnees/dimensionnement.json`, `donnees/recette.lots.json`, `donnees/ia.json`, `donnees/progiciels.json`
- **Livrables** : `donnees/chiffrage.json`, `chiffrage.md`
- **Livrables possibles** : `donnees/chiffrage.csv`, `donnees/couts.json`, `couts.md`, `donnees/couts.csv`, `donnees/dimensionnement-option.json`, `dimensionnement-option.md`, `donnees/dimensionnement-option.result.json`, `donnees/dimensionnement-option.couts.json`, `donnees/chiffrage.totaux.json`, `donnees/chiffrage.parcours.json`
- **Contrôle** : capacity-sizing : size_build.py donnees/dimensionnement-option.json (--provider <fournisseur> --option <option> pour une option cloud), puis cloud-cost : cost_build.py donnees/dimensionnement-option.couts.json --infra <option> (ou donnees/couts.json s'il complète le dimensionnement) pour une option cloud (coût de run calculé sur la grille locale ; ses lignes vont dans infra de donnees/chiffrage.json)
- **Contrôle** : solution-estimate : estimate_build.py donnees/chiffrage.json, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; hébergeur et qualifications exigées vérifiés)
- **En mode hypothèses** : faite (un cadrage sert à décider : il lui faut un ordre de grandeur)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Grille de chiffrage : avant toute estimation, estimate_build.py donnees/chiffrage.json --grid (sans chiffrer) ; rappeler sa phrase summary à l'utilisateur (abaques lus ou valeurs par défaut non étalonnées, postes attendus, taux, horizon, budget) et lui demander, dans la même et unique question que les taux journaliers, l'horizon et le budget, s'il garde cette grille ou en donne une autre (abaques : references.abaques de mission.json, ~/.myskills/abaques.json ou --abaques) ; sa réponse se note au journal, sans réponse la grille rappelée est une hypothèse notée au journal. Sans réponse sur les taux, l'horizon ou le budget, chaque valeur prise est une hypothèse notée au journal. Le découpage en lots et les estimations à trois points passent à solution-estimator ; totaux, fourchette et coût total sont calculés par le script. solution-estimator est lancé au niveau de l'étape (moyen) sur le brouillon estimate_build.py donnees/chiffrage.json --draft (lots tirés des composants de l'option retenue), qu'il complète et arbitre ; il ne remonte au niveau complexe que s'il bute. Les volumes viennent de l'étape dimensionnement : avant de passer la main, donnees/dimensionnement-option.json reprend donnees/dimensionnement.json avec les components de l'option retenue, puis size_build.py donnees/dimensionnement-option.json (--provider et --option pour une option cloud) dimensionne les instances et écrit donnees/dimensionnement-option.couts.json ; cost_build.py sur ce fichier --infra <option> donne les lignes d'infrastructure. Aucune question de volumétrie n'est reposée, une valeur manquante est une hypothèse notée au journal. Si l'étape solution-ia est faite, le coût de run du modèle est celui du déploiement retenu dans donnees/ia.json, sans le recalculer. Les lots de recette viennent de donnees/recette.lots.json (--lots), sans les refaire.

### 18. Dossier de cadrage

- **Entrées** : `comptes-rendus/*.md`, `processus/*.md`, `exigences.md`, `dimensionnement.md`, `domaines.md`, `secteur.md`, `modele.md`, `progiciels.md`, `ia.md`, `options.md`, `adr-architecture.md`, `schemas/*.png`, `api.api.md`, `api.sequences.md`, `droits.md`, `recette.md`, `chiffrage.md`, `journal.md`
- **Livrables** : `synthese.md`, `dossier-cadrage.md`
- **Contrôle** : architecture-dossier : dossier_build.py . --template cadrage --out dossier-cadrage.md --strict
- **Contrôle** : si l'utilisateur veut un Word ou un PDF : passer dossier-cadrage.md à document-publisher
- **En mode hypothèses** : faite (un seul document à relire et à faire valider en comité)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Écrire synthese.md (une page : besoin, périmètre et hors périmètre, option retenue et pourquoi, coût s'il est chiffré, questions ouvertes, décisions attendues) à partir des rapports des étapes, sans relire les livrables ; le reste est assemblé par le script.

### 19. Passage au développement (spécifications)

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/modele.json`, `donnees/api.json`, `donnees/recette.json`, `donnees/decision.json`, `donnees/ia.json`
- **Livrables** : `specs/README.md`, `specs/fonctionnel.md`, `specs/tests.md`, `specs/livraison.md`
- **Livrables possibles** : `donnees/specs.json`, `specs/ux.md`, `specs/architecture.md`
- **Contrôle** : spec-pack : spec_pack.py . (zéro erreur ; missing, counts.without_criteria et tout document gardé dits à l'utilisateur)

Étape facultative, à faire si l'équipe passe au développement (sinon skip, avec les mots de l'utilisateur). Le script écrit un dossier de spécifications autonome (fonctionnel, UX, architecture, tests, livraison, index de traçabilité) depuis les livrables validés, utilisable par n'importe quel outil de développement IA ; n'écrire donnees/specs.json (vision, utilisateurs, parcours, indicateurs, versions) que si l'utilisateur veut des spécifications complètes et que les sources le disent. Pour le transmettre ailleurs, --out vers le dossier voulu puis --check sur la copie. Si l'étape solution-ia est faite, joindre ia.md au dossier transmis : garde-fous et seuils d'évaluation font partie de ce qui est à construire.

## Mémoire partagée

Fichiers que le moteur reporte dans le vault Obsidian, quand le workflow en a un :

- requirements : `donnees/exigences.json`
- options : `donnees/options.json`
- decision : `donnees/decision.json`
- adr : `adr-architecture.md`
