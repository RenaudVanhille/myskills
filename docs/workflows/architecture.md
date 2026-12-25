<!-- Fichier généré par scripts/build.py depuis skills/decision-log/workflows/architecture.json : ne pas le modifier à la main. -->

# Des documents du projet aux schémas d'architecture

Workflow `architecture` : 12 étapes, dont 7 facultatives. Point de départ : documents du projet. [Tous les workflows](README.md).

## À quoi il sert

Workflow de l'agent architecture-workflow : documents en Markdown, catalogue d'exigences, 2 ou 3 options comparées et situées dans le SI, scénarios chiffrés sur demande, choix de l'utilisateur et schémas ; puis, au choix de l'utilisateur, revue d'architecture et chiffrage de l'option retenue, puis le dossier d'architecture technique (DAT) qui rassemble le tout.

## Ce que le moteur demande au départ

- Le vault Obsidian qui sert de mémoire partagée (sans réponse : workflow sans vault)
- Le POS du SI (plan d'occupation des sols : JSON ou CSV d'urbanization-map, ou note avec son tableau), s'il n'est ni dans documents/ ni dans le vault ; sans POS, l'hypothèse se note au journal à l'étape architectures

## Déroulé

```mermaid
---
title: "Des documents du projet aux schémas d'architecture"
---
flowchart TD
  subgraph z_lecture["Lecture du dossier"]
    s_documents["1. Documents en Markdown<br/><small>document-extractor</small>"]
  end
  style z_lecture fill:#f8fafc,stroke:#94a3b8,color:#0f172a
  subgraph z_cadrage["Cadrage"]
    s_exigences["2. Catalogue des exigences<br/><small>architecture-workflow</small>"]
    s_dimensionnement["3. Dimensionnement<br/><small>architecture-workflow</small>"]
    s_domaines["4. Domaines et style d'architecture<br/><small>architecture-workflow</small>"]
  end
  style z_cadrage fill:#f0f9ff,stroke:#94a3b8,color:#0f172a
  subgraph z_solutioning["Solutioning"]
    s_progiciel["5. Choix de progiciel<br/><small>architecture-workflow</small>"]
    s_solution_ia["6. Partie IA de la solution<br/><small>architecture-workflow</small>"]
    s_architectures["7. Options d'architecture<br/><small>architecture-workflow</small>"]
    s_scenarios["8. Scénarios chiffrés<br/><small>solution-estimator</small>"]
    s_schemas["9. Décision et schémas<br/><small>schema-designer</small>"]
    s_revue["10. Revue d'architecture<br/><small>architecture-reviewer</small>"]
  end
  style z_solutioning fill:#f5f3ff,stroke:#94a3b8,color:#0f172a
  subgraph z_chiffrage["Chiffrage"]
    s_chiffrage["11. Chiffrage de l'option retenue<br/><small>solution-estimator</small>"]
  end
  style z_chiffrage fill:#fefce8,stroke:#94a3b8,color:#0f172a
  subgraph z_restitution["Restitution"]
    s_dossier["12. Dossier d'architecture technique<br/><small>architecture-workflow</small>"]
  end
  style z_restitution fill:#f0fdf4,stroke:#94a3b8,color:#0f172a
  s_documents --> s_exigences
  s_exigences --> s_dimensionnement
  s_exigences --> s_domaines
  s_exigences --> s_progiciel
  s_exigences --> s_solution_ia
  s_dimensionnement --> s_solution_ia
  s_exigences --> s_architectures
  s_domaines --> s_architectures
  s_dimensionnement --> s_architectures
  s_progiciel --> s_architectures
  s_solution_ia --> s_architectures
  s_architectures --> s_scenarios
  s_solution_ia --> s_scenarios
  s_architectures --> s_schemas
  s_scenarios --> s_schemas
  s_schemas --> s_revue
  s_schemas --> s_chiffrage
  s_solution_ia --> s_chiffrage
  s_revue --> s_dossier
  s_chiffrage --> s_dossier
  s_documents ~~~ s_exigences
  s_domaines ~~~ s_progiciel
  s_revue ~~~ s_chiffrage
  s_chiffrage ~~~ s_dossier
  classDef moteur fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  classDef agent fill:#ffedd5,stroke:#c2410c,color:#1f2937
  classDef facultative stroke-dasharray:5 5
  class s_exigences,s_dimensionnement,s_domaines,s_progiciel,s_solution_ia,s_architectures,s_dossier moteur
  class s_documents,s_scenarios,s_schemas,s_revue,s_chiffrage agent
  class s_domaines,s_progiciel,s_solution_ia,s_scenarios,s_revue,s_chiffrage,s_dossier facultative
```

En bleu, les étapes menées par le moteur `architecture-workflow` ; en orange, celles qu'il confie à un agent spécialisé ; en tirets, les étapes facultatives (l'utilisateur peut les passer ; une étape sur demande est sautée s'il n'en parle pas). Les étapes sont rangées par zone : lecture du dossier, cadrage, solutioning, chiffrage, restitution. Chaque étape s'arrête pour la revue de l'utilisateur avant la suite.

Étapes prêtes en même temps, menées en parallèle :
- 3. Dimensionnement, 4. Domaines et style d'architecture, 5. Choix de progiciel
- 10. Revue d'architecture, 11. Chiffrage de l'option retenue

## Étapes

| Étape | Zone | Niveau | Menée par | Skills | Livrables | Après |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Documents en Markdown | Lecture du dossier | simple | `document-extractor` | `doc-to-markdown` | `sources/*.md` | début |
| 2. Catalogue des exigences | Cadrage | moyen | `architecture-workflow` | `requirements-catalog` | `donnees/exigences.json`, `exigences.md`, `donnees/exigences.csv` | 1 |
| 3. Dimensionnement | Cadrage | moyen | `architecture-workflow` | `capacity-sizing`, `cloud-cost` | `donnees/dimensionnement.json`, `dimensionnement.md`, `donnees/dimensionnement.result.json` | 2 |
| 4. Domaines et style d'architecture (facultative) | Cadrage | complexe | `architecture-workflow` | `domain-design`, `data-model` | `donnees/domaines.json`, `domaines.md`, `donnees/domaines.styles.json`, `domaines.carte.drawio` | 2 |
| 5. Choix de progiciel (sur demande) | Solutioning | complexe | `architecture-workflow` | `software-selection` | `donnees/progiciels.json`, `progiciels.md` | 2 |
| 6. Partie IA de la solution (sur demande) | Solutioning | complexe | `architecture-workflow` | `ai-solution` | `donnees/ia.json`, `ia.md` | 2, 3 |
| 7. Options d'architecture | Solutioning | complexe | `architecture-workflow` | `architecture-options`, `urbanization-map`, `well-architected-review` | `donnees/options.json`, `options.md` | 2, 4, 3, 5, 6 |
| 8. Scénarios chiffrés (sur demande) | Solutioning | moyen | `solution-estimator` | `solution-estimate`, `cloud-cost`, `architecture-options` | `donnees/scenario-*.json`, `scenarios.md` | 7, 6 |
| 9. Décision et schémas | Solutioning | moyen | `schema-designer` | `architecture-options`, `drawio-diagram`, `cloud-architecture`, `well-architected-review`, `urbanization-map`, `diagram-export`, `architecture-deck`, `api-contract` | `donnees/decision.json`, `adr-architecture.md`, `tracabilite.md`, `schemas/architectures.drawio`, `schemas/*.png` | 7, 8 |
| 10. Revue d'architecture (facultative) | Solutioning | moyen | `architecture-reviewer` | `architecture-review`, `threat-model`, `well-architected-review` | `donnees/revue.json`, `revue.md` | 9 |
| 11. Chiffrage de l'option retenue (facultative) | Chiffrage | moyen | `solution-estimator` | `solution-estimate`, `capacity-sizing`, `cloud-cost` | `donnees/chiffrage.json`, `chiffrage.md` | 9, 6 |
| 12. Dossier d'architecture technique (facultative) | Restitution | simple | `architecture-workflow` | `architecture-dossier` | `synthese.md`, `dossier-architecture.md` | 10, 11 |

### 1. Documents en Markdown

- **Entrées** : `documents/*`
- **Livrables** : `sources/*.md`
- **Contrôle** : doc-to-markdown : convert.py <documents> --out sources (--triage TRI.json si l'utilisateur veut le tri, voir classify.py --candidates), puis validate.py sources

Documents nommés par l'utilisateur, sinon ceux de documents/, convertis en une commande ; un document déjà en Markdown est copié tel quel dans sources/. Les pages de vision_pages sont transcrites par la vision ; à partir de 5 documents à transcrire, passer la main à document-extractor. Un document écarté se note au journal avec sa raison.

### 2. Catalogue des exigences

- **Entrées** : `sources/*.md`
- **Livrables** : `donnees/exigences.json`, `exigences.md`, `donnees/exigences.csv`
- **Livrables possibles** : `donnees/exigences.candidats.json`, `donnees/exigences.tri.json`
- **Contrôle** : requirements-catalog : req_build.py donnees/exigences.json --candidates, tri des phrases par un sous-agent de niveau simple (donnees/exigences.tri.json), puis req_build.py donnees/exigences.json : zéro erreur et zéro phrase d'exigence non reprise

req_build.py donnees/exigences.json --draft écrit d'abord une exigence par phrase normative (citation exacte, numérotation des documents, catégorie, priorité et mesure déduites) ; lire chaque sources/*.md une seule fois pour trier ce brouillon (retirer, fusionner, corriger, passer en ignored avec sa raison), ajouter les exigences sans verbe normatif et le glossaire des termes métier et sigles employés. Chaque exigence déduite, priorité non explicite ou phrase écartée se note au journal. Une dimension de volumétrie absente (volumetry_missing du rapport : utilisateurs, pic, débit, données, croissance, conservation) devient une question dans l'exigence la plus proche, présentée à cette revue ; une dimension sans objet se déclare dans volumetry avec sa raison.

### 3. Dimensionnement

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/dimensionnement.json`, `dimensionnement.md`, `donnees/dimensionnement.result.json`
- **Contrôle** : capacity-sizing : size_build.py donnees/dimensionnement.json : pointe, stockage, sauvegardes et trafic calculés, zéro erreur ; chaque avertissement (pic faible, capacité par défaut) justifié ou noté au journal

Juste après les exigences, avant toute option : utilisateurs, charge et pointe, débits, données et fichiers, croissance, conservation et disponibilité repris des exigences (section Volumétrie d'exigences.md, mesures citées) et des réponses notées au journal ; pas encore de composants. Le rapport donne la pointe, le stockage à l'horizon, les sauvegardes et le trafic, que les options d'architecture doivent tenir. Un volume sans source est une hypothèse notée au journal, ou une question pour l'utilisateur si elle change le résultat.

### 4. Domaines et style d'architecture

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/domaines.json`, `domaines.md`, `donnees/domaines.styles.json`, `domaines.carte.drawio`
- **Livrables possibles** : `donnees/domaines.carte.json`, `domaines.carte.drawio.png`, `donnees/modele.json`, `modele.md`, `donnees/modele.mmd`, `donnees/modele.sql`
- **Contrôle** : data-model : model_build.py donnees/modele.json (seulement sur un existant : modèle de données actuel, preuve du couplage réel)
- **Contrôle** : domain-design : domain_build.py donnees/domaines.json --export png, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; style recommandé, contextes à extraire et confiance)

Étape facultative, proposée après les exigences quand la solution couvre plusieurs domaines fonctionnels : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Sous-domaines, contextes bornés, langage et carte des contextes tirés des exigences, du glossaire et des processus métier, pas des données : sur un projet neuf, le modèle de données de chaque contexte vient après (data-model, champ context) ; sur un existant, le modèle actuel (model) mesure le couplage réel ; un facteur de la grille inconnu (équipes, maturité DevOps, cohérence exigée) se demande une seule fois, sans réponse il reste absent et la confiance baisse. À la revue, présenter le style recommandé (monolithe modulaire, mixte ou microservices), les contextes à extraire et la carte ; le style retenu par l'utilisateur va dans decision de donnees/domaines.json et se note au journal.

### 5. Choix de progiciel

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/progiciels.json`, `progiciels.md`
- **Livrables possibles** : `donnees/candidats.json`, `candidats.md`, `donnees/progiciels.csv`
- **Contrôle** : software-selection : shortlist_build.py donnees/candidats.json --draft --requirements donnees/exigences.json, fiche écrite puis relue par l'utilisateur, recherche (agent product-scout avec le seul champ brief, ou l'utilisateur), puis shortlist_build.py donnees/candidats.json --answer .myskills-tmp/reponse.json : zéro erreur
- **Contrôle** : software-selection : selection_build.py donnees/progiciels.json --draft --requirements donnees/exigences.json --products <retenus>, puis selection_build.py donnees/progiciels.json : zéro erreur, chaque couverture prouvée ou inconnue
- **En mode hypothèses** : faite ou sautée par l'agent (à faire seulement si l'utilisateur ou les documents demandent un progiciel ou un SaaS)

Étape sur demande : faite seulement si l'utilisateur ou les documents parlent d'un progiciel, d'un SaaS ou d'acheter plutôt que développer ; sinon la sauter sans poser la question. La recherche web passe seulement par l'agent product-scout, lancé par l'agent du workflow lui-même et jamais par le sous-agent de l'étape (Claude Code limite les niveaux de sous-agents) : un sous-agent écrit la fiche et la rend, l'utilisateur la relit et l'accepte, product-scout ne reçoit que le champ brief, puis l'étape reprend avec --answer. Jamais un document, un chemin ni un nom du client ; sans cet agent ou sans accord, la fiche va à l'utilisateur. En mode hypothèses, aucune recherche web : la fiche attend la revue, noter au journal que les candidats restent à confirmer. Ce que le modèle croit savoir d'un produit reste inconnu tant que rien ne le prouve. À la revue, présenter le classement, les inconnus et le critère qui le renverserait. Le produit retenu devient une option de donnees/options.json, à côté d'au moins une autre ; ses inconnus vont aux questions ou au registre des hypothèses.

### 6. Partie IA de la solution

- **Entrées** : `donnees/exigences.json`, `donnees/dimensionnement.result.json`
- **Livrables** : `donnees/ia.json`, `ia.md`
- **Livrables possibles** : `donnees/ia.couts.csv`
- **Contrôle** : ai-solution : ai_build.py donnees/ia.json --draft (--profile et --users si volumes ou tarifs manquent, --cloud, --sources, --actions, --memory selon la solution), puis ai_build.py donnees/ia.json --requirements donnees/exigences.json : zéro erreur, chaque constat de gravité haute traité ou présenté
- **En mode hypothèses** : faite ou sautée par l'agent (à faire seulement si l'utilisateur ou les documents demandent un modèle d'IA générative (assistant, recherche documentaire, agent))

Étape sur demande : faite seulement si l'utilisateur ou les documents demandent un modèle d'IA générative (assistant, recherche documentaire, agent) ; sinon la sauter sans poser la question. Avant les options d'architecture, comme le progiciel : approche, sources et déploiement du modèle changent les composants. Comparer les trois déploiements (deployments) : modèle auto-hébergé, service du cloud de la solution, partenaire (éditeur ou hébergeur spécialisé) ; hébergement, qualifications et droit applicable viennent des exigences. Fournisseur cloud pas encore choisi : une ligne par fournisseur envisagé. À la revue, présenter le déploiement conseillé, le coût mensuel des autres et ce qui renverserait le choix. Volumes, jetons, tarifs et serveurs GPU non fournis : --profile les prend dans la grille de run IA, chacun marqué comme hypothèse ; présenter les principales à la revue et les noter au journal. Un tarif absent de la grille se relève sur la page du fournisseur ou se demande. Les seuils d'évaluation se fixent avec l'utilisateur ; ce qui n'est pas encore mesuré le dit.

### 7. Options d'architecture

- **Entrées** : `donnees/exigences.json`, `documents/pos*`, `donnees/domaines.json`, `donnees/domaines.styles.json`, `donnees/dimensionnement.result.json`, `donnees/progiciels.json`, `donnees/ia.json`
- **Livrables** : `donnees/options.json`, `options.md`
- **Livrables possibles** : `tracabilite.md`, `donnees/tracabilite.csv`, `schemas/option-*.cloud.json`, `schemas/option-*.wa.md`, `schemas/pos-option-*.json`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --draft d'abord (critères, qualifications exigées, hébergeurs qualifiés), puis options_build.py donnees/options.json (placement dans le POS et revue Well-Architected des piliers de chaque option cloud inclus)

2 ou 3 options notées et justifiées, refs des composants ; provider et type pour une option cloud ; avec le POS du SI (pos, ou vault:<chemin>), le placement de chaque option et la note du critère urbanisation. Une redondance signalée se corrige (remplacer l'existant) ou se justifie (coexists), et ce choix se note au journal. Un constat Well-Architected d'une option cloud nourrit ses notes : composant ajouté, ou écart accepté avec sa raison dans wa_accept ; une gravité haute ne reste jamais sans réponse. Après l'étape domaines, une option reprend les components et flows du style retenu ou recommandé (donnees/domaines.styles.json), une autre l'alternative la plus proche ; leurs composants gardent contexts. À la revue, présenter l'option recommandée et le choix à faire. Les options tiennent le dimensionnement (donnees/dimensionnement.result.json : pointe, stockage, disponibilité) : les notes de performance et de coût le citent, une option qui ne le tient pas le dit. Si l'étape solution-ia est faite, chaque option contenant le modèle montre ses composants (modèle, index, filtre des droits, repli) et nomme le déploiement pris dans donnees/ia.json ; si le déploiement du modèle est un vrai choix, deux options le portent. Une option qui demande un déploiement absent de donnees/ia.json l'y fait ajouter par un retour sur l'étape solution-ia.

### 8. Scénarios chiffrés

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/dimensionnement.json`, `donnees/ia.json`
- **Livrables** : `donnees/scenario-*.json`, `scenarios.md`
- **Livrables possibles** : `scenarios/*.md`
- **Contrôle** : solution-estimate : solutions_compare.py donnees : zéro erreur (devise, horizon et taux communs) ; chaque avertissement corrigé, ou justifié dans assumptions du scénario

Étape sur demande : faite seulement si l'utilisateur veut plusieurs scénarios de solution chiffrés ; sinon la sauter sans poser la question, le chiffrage de l'option retenue suffit. Un scénario est une option de donnees/options.json (de 2 à 5, celles que l'utilisateur nomme, sinon toutes) ; une solution qui n'y est pas s'y ajoute d'abord par un retour sur l'étape architectures. Grille de chiffrage, taux, horizon et budget se demandent ici, en une seule question (estimate_build.py donnees/scenario-a.json --grid, phrase summary), et valent pour tous les scénarios et pour le chiffrage final. solution-estimator, au niveau de l'étape, écrit le premier par estimate_build.py donnees/scenario-a.json --draft --option A, puis chaque autre par --draft --option B --like donnees/scenario-a.json, qui reprend les valeurs communes et les lots des composants identiques : il n'estime que ce qui diffère, au composant, sans découpage par les experts. Infrastructure : hypothèses avec leur base, ou cost_build.py --infra. solutions_compare.py chiffre et compare, n'écrivez aucun montant. À la revue, présenter la réalisation, le coût total et l'année de bascule de chaque scénario, puis demander lequel retenir : ce choix va dans donnees/decision.json à l'étape suivante. Si l'étape solution-ia est faite, le coût de run du modèle vient du déploiement de donnees/ia.json que l'option prend.

### 9. Décision et schémas

- **Entrées** : `donnees/options.json`, `donnees/exigences.json`
- **Livrables** : `donnees/decision.json`, `adr-architecture.md`, `tracabilite.md`, `schemas/architectures.drawio`, `schemas/*.png`
- **Livrables possibles** : `donnees/tracabilite.csv`, `schemas/option-*.drawio`, `schemas/option-*.conventions.md`, `schemas/pos-option-*.drawio`, `presentation.md`, `api/*`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --decision donnees/decision.json
- **Contrôle** : drawio-diagram : drawio_build.py schemas/architectures.json --export png
- **Contrôle** : cloud-architecture : cloud_build.py schemas/option-<id>.cloud.json --export png (option cloud retenue), puis well-architected-review : wa_check.py --scope conventions --out schemas/option-<id>.conventions.md sur ce fichier (option-<id>.wa.md, validé à l'étape architectures, ne change pas)
- **Contrôle** : urbanization-map : pos_build.py schemas/pos-option-<id>.json (POS cible de chaque option, si POS)
- **Contrôle** : diagram-export : export.py en PNG des schémas construits sans --export (POS), puis relire chaque image une fois
- **Contrôle** : si l'utilisateur veut les contrats d'interface de l'option retenue : api-contract : api_build.py api/api.json (requirements ../donnees/exigences.json, source ../donnees/options.json et l'option)
- **Contrôle** : si l'utilisateur veut une présentation : architecture-deck : deck_build.py . (le .pptx passe ensuite par document-publisher, qui le délègue à l'agent externe concepteur-deck et vérifie le rendu)

donnees/decision.json reprend le choix fait par l'utilisateur à la revue précédente : option, by, ses mots dans why, date, refs. options_build.py --decision n'écrit que l'ADR et la traçabilité de l'option retenue : donnees/options.json et options.md validés ne changent pas. Les constructions sont mécaniques et restent à l'agent du workflow ; un schéma C4 ou cloud détaillé demandé par l'utilisateur passe à schema-designer, un modèle de menaces à architecture-reviewer. La présentation, facultative, se construit après les PNG, à partir des seuls fichiers validés, et ne se réécrit pas.

### 10. Revue d'architecture

- **Entrées** : `donnees/options.json`, `donnees/exigences.json`, `donnees/decision.json`, `adr-architecture.md`, `schemas/option-*.cloud.json`, `donnees/domaines.json`
- **Livrables** : `donnees/revue.json`, `revue.md`
- **Livrables possibles** : `schemas/option-*.threats.md`
- **Contrôle** : architecture-review : arch_review.py donnees/revue.json --vault <vault> --folder <dossier> si le workflow a un vault (avis calculé ; constat de gravité haute traité ou accepté avec la raison de l'utilisateur ; avec donnees/domaines.json, donnees/revue.json porte domains et les règles DOM- contrôlent le découpage)
- **Contrôle** : si l'option retenue est cloud et que l'utilisateur veut les menaces : threat-model : stride.py schemas/option-<id>.cloud.json, avec --vault <vault> --folder <dossier> --option <id> si le workflow a un vault

Étape facultative, proposée après la décision : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). donnees/revue.json reprend l'option retenue (source vers donnees/options.json et son id), les exigences et l'ADR ; les scénarios de qualité, risques et compromis demandent du jugement et passent à architecture-reviewer, lancé au niveau de l'étape (moyen) sur le brouillon arch_review.py donnees/revue.json --draft (scénarios tirés des exigences de qualité), qui rend donnees/revue.json ; il ne remonte au niveau complexe que s'il bute. Un écart n'est accepté qu'avec la raison donnée par l'utilisateur, notée au journal. La revue Well-Architected de l'option est celle de l'étape architectures (schemas/option-<id>.wa.md, validé) : la lire telle quelle, sans relancer wa_check.py sur la description (il réécrirait ce livrable validé et bloquerait les étapes suivantes).

### 11. Chiffrage de l'option retenue

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`, `donnees/dimensionnement.json`, `donnees/scenario-*.json`, `donnees/ia.json`
- **Livrables** : `donnees/chiffrage.json`, `chiffrage.md`
- **Livrables possibles** : `donnees/chiffrage.csv`, `donnees/couts.json`, `couts.md`, `donnees/couts.csv`, `donnees/dimensionnement-option.json`, `dimensionnement-option.md`, `donnees/dimensionnement-option.result.json`, `donnees/dimensionnement-option.couts.json`, `variantes.md`, `donnees/chiffrage.totaux.json`, `donnees/chiffrage.parcours.json`
- **Contrôle** : capacity-sizing : size_build.py donnees/dimensionnement-option.json (--provider <fournisseur> --option <option> pour une option cloud), puis cloud-cost : cost_build.py donnees/dimensionnement-option.couts.json --infra <option> (ou donnees/couts.json s'il complète le dimensionnement) pour une option cloud (coût de run calculé sur la grille locale ; ses lignes vont dans infra de donnees/chiffrage.json)
- **Contrôle** : solution-estimate : estimate_build.py donnees/chiffrage.json, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; hébergeur et qualifications exigées vérifiés)
- **Contrôle** : si l'étape scenarios est faite : solution-estimate : solutions_compare.py donnees --final donnees/chiffrage.json : variantes.md, même comparaison avec le chiffrage final

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Grille de chiffrage : avant toute estimation, estimate_build.py donnees/chiffrage.json --grid (sans chiffrer) ; rappeler sa phrase summary à l'utilisateur (abaques lus ou valeurs par défaut non étalonnées, postes attendus, taux, horizon, budget) et lui demander, dans la même et unique question que les taux journaliers, l'horizon et le budget, s'il garde cette grille ou en donne une autre (abaques : references.abaques de mission.json, ~/.myskills/abaques.json ou --abaques) ; sa réponse se note au journal, sans réponse la grille rappelée est une hypothèse notée au journal. Sans réponse sur les taux, l'horizon ou le budget, chaque valeur prise est une hypothèse notée au journal. Le découpage en lots et les estimations à trois points passent à solution-estimator ; totaux, fourchette et coût total sont calculés par le script. solution-estimator est lancé au niveau de l'étape (moyen) sur le brouillon estimate_build.py donnees/chiffrage.json --draft (lots tirés des composants de l'option retenue), qu'il complète et arbitre ; il ne remonte au niveau complexe que s'il bute. Les volumes viennent de l'étape dimensionnement : avant de passer la main, donnees/dimensionnement-option.json reprend donnees/dimensionnement.json avec les components de l'option retenue, puis size_build.py donnees/dimensionnement-option.json (--provider et --option pour une option cloud) dimensionne les instances et écrit donnees/dimensionnement-option.couts.json ; cost_build.py sur ce fichier --infra <option> donne les lignes d'infrastructure. Aucune question de volumétrie n'est reposée, une valeur manquante est une hypothèse notée au journal. Si l'étape scenarios est faite, le brouillon part du scénario retenu (--draft --option <option> --like donnees/scenario-<id>.json, avec les --lots des experts s'il y en a), sans redemander grille, taux, horizon ni budget ; le contrôle réécrit la comparaison avec le chiffrage final dans variantes.md, où les autres scénarios restent chiffrés. variantes.md est interne : le dossier ne la reprend que si l'utilisateur le demande. Si l'étape solution-ia est faite, le coût de run du modèle est celui du déploiement retenu dans donnees/ia.json, sans le recalculer.

### 12. Dossier d'architecture technique

- **Entrées** : `exigences.md`, `options.md`, `adr-architecture.md`, `schemas/*.png`, `revue.md`, `chiffrage.md`, `journal.md`, `ia.md`, `dimensionnement.md`, `domaines.md`, `progiciels.md`
- **Livrables** : `synthese.md`, `dossier-architecture.md`
- **Livrables possibles** : `plan-actions.md`, `donnees/plan-actions.csv`
- **Contrôle** : architecture-dossier : actions.py . si une revue, des menaces ou une AIPD ont été faites (plan d'actions repris par le dossier)
- **Contrôle** : architecture-dossier : dossier_build.py . --strict (sections obligatoires présentes, liens et images vérifiés)
- **Contrôle** : si l'utilisateur veut un Word ou un PDF : passer dossier-architecture.md à document-publisher

Étape facultative, proposée en dernier : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Écrire synthese.md (une page : objet, option retenue et pourquoi, avis de la revue, coût, points ouverts) à partir des rapports des étapes précédentes, sans relire les livrables ; le reste est assemblé par le script.

## Mémoire partagée

Fichiers que le moteur reporte dans le vault Obsidian, quand le workflow en a un :

- requirements : `donnees/exigences.json`
- options : `donnees/options.json`
- decision : `donnees/decision.json`
- adr : `adr-architecture.md`
