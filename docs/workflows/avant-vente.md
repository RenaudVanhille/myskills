<!-- Fichier généré par scripts/build.py depuis skills/decision-log/workflows/avant-vente.json : ne pas le modifier à la main. -->

# Réponse à un appel d'offres, des documents reçus à l'offre

Workflow `avant-vente` : 30 étapes, dont 23 facultatives. Point de départ : documents du projet. [Tous les workflows](README.md).

## À quoi il sert

Workflow d'avant-vente de l'agent architecture-workflow : documents du dossier de consultation en Markdown, dépouillement (dates limites, critères pondérés, pièces, clauses à risque) et qualification go / no-go menés en parallèle du catalogue d'exigences, questions au client avant leur date limite, référentiel du secteur, découpage en domaines et phases de livraison facultatifs, choix de progiciel facultatif, 2 ou 3 options de solution, leur chiffrage comparé en scénarios sur demande et la décision, puis reprise de données et partie IA facultatives, matrice de conformité, chiffrage de la solution et revue en parallèle, registre des risques et provision facultatifs, planning de réalisation facultatif (Gantt), registre des hypothèses et questions au client, écoconception facultative, mémoire technique dans l'ordre des critères, jury blanc facultatif, contrôle de l'offre avant envoi, puis support de soutenance ; une porte de revue par étape.

## Ce que le moteur demande au départ

- Le vault Obsidian qui sert de mémoire partagée (sans réponse : workflow sans vault)
- Le POS du SI (plan d'occupation des sols : JSON ou CSV d'urbanization-map, ou note avec son tableau), s'il n'est ni dans documents/ ni dans le vault ; sans POS, l'hypothèse se note au journal à l'étape architectures

## Déroulé

```mermaid
---
title: "Réponse à un appel d'offres, des documents reçus à l'offre"
---
flowchart TD
  subgraph z_lecture["Lecture du dossier"]
    s_documents["1. Documents en Markdown<br/><small>document-extractor</small>"]
    s_depouillement["2. Dépouillement de l'appel d'offres<br/><small>architecture-workflow</small>"]
    s_qualification["3. Qualification go / no-go<br/><small>stage-expert</small>"]
  end
  style z_lecture fill:#f8fafc,stroke:#94a3b8,color:#0f172a
  subgraph z_cadrage["Cadrage"]
    s_exigences["4. Catalogue des exigences<br/><small>architecture-workflow</small>"]
    s_questions["5. Questions au client<br/><small>architecture-workflow</small>"]
    s_dimensionnement["6. Dimensionnement<br/><small>architecture-workflow</small>"]
    s_domaines["7. Domaines et style d'architecture<br/><small>stage-expert</small>"]
    s_secteur["8. Référentiel du secteur<br/><small>architecture-workflow</small>"]
    s_phases["9. Phases de livraison<br/><small>architecture-workflow</small>"]
  end
  style z_cadrage fill:#f0f9ff,stroke:#94a3b8,color:#0f172a
  subgraph z_solutioning["Solutioning"]
    s_progiciel["10. Choix de progiciel<br/><small>stage-expert</small>"]
    s_solution_ia["11. Partie IA de la solution<br/><small>stage-expert</small>"]
    s_architectures["12. Options d'architecture<br/><small>stage-expert</small>"]
    s_scenarios["13. Scénarios chiffrés<br/><small>solution-estimator</small>"]
    s_schemas["14. Décision et schémas<br/><small>schema-designer</small>"]
    s_reprise["15. Reprise des données<br/><small>stage-expert</small>"]
    s_maquettes["16. Maquettes d'écrans, revue UX et lots frontend<br/><small>ui-designer</small>"]
    s_revue["17. Revue d'architecture<br/><small>architecture-reviewer</small>"]
    s_exploitation["18. Exploitation et réversibilité<br/><small>architecture-workflow</small>"]
  end
  style z_solutioning fill:#f5f3ff,stroke:#94a3b8,color:#0f172a
  subgraph z_chiffrage["Chiffrage"]
    s_backend["19. Découpage et lots backend<br/><small>backend-estimator</small>"]
    s_chiffrage["20. Chiffrage de l'option retenue<br/><small>solution-estimator</small>"]
    s_risques["21. Registre des risques et provision<br/><small>solution-estimator</small>"]
  end
  style z_chiffrage fill:#fefce8,stroke:#94a3b8,color:#0f172a
  subgraph z_restitution["Restitution"]
    s_conformite["22. Matrice de conformité<br/><small>architecture-workflow</small>"]
    s_planning["23. Planning et conduite du changement<br/><small>architecture-workflow</small>"]
    s_ecoconception["24. Écoconception et empreinte carbone<br/><small>architecture-reviewer</small>"]
    s_registre["25. Hypothèses, exclusions et questions<br/><small>architecture-workflow</small>"]
    s_note_offre["26. Note de synthèse de l'offre<br/><small>architecture-workflow</small>"]
    s_memoire["27. Mémoire technique<br/><small>architecture-workflow</small>"]
    s_jury["28. Jury blanc<br/><small>tender-evaluator</small>"]
    s_controle_offre["29. Contrôle de l'offre avant envoi<br/><small>architecture-workflow</small>"]
    s_soutenance["30. Support de soutenance<br/><small>architecture-workflow</small>"]
  end
  style z_restitution fill:#f0fdf4,stroke:#94a3b8,color:#0f172a
  s_documents --> s_depouillement
  s_depouillement --> s_qualification
  s_documents --> s_exigences
  s_exigences --> s_questions
  s_depouillement --> s_questions
  s_exigences --> s_dimensionnement
  s_exigences --> s_domaines
  s_exigences --> s_secteur
  s_exigences --> s_phases
  s_exigences --> s_progiciel
  s_depouillement --> s_progiciel
  s_exigences --> s_solution_ia
  s_depouillement --> s_solution_ia
  s_dimensionnement --> s_solution_ia
  s_exigences --> s_architectures
  s_qualification --> s_architectures
  s_domaines --> s_architectures
  s_dimensionnement --> s_architectures
  s_progiciel --> s_architectures
  s_solution_ia --> s_architectures
  s_secteur --> s_architectures
  s_architectures --> s_scenarios
  s_phases --> s_scenarios
  s_architectures --> s_schemas
  s_scenarios --> s_schemas
  s_schemas --> s_reprise
  s_documents --> s_maquettes
  s_schemas --> s_revue
  s_schemas --> s_exploitation
  s_schemas --> s_backend
  s_schemas --> s_chiffrage
  s_maquettes --> s_chiffrage
  s_backend --> s_chiffrage
  s_phases --> s_chiffrage
  s_progiciel --> s_chiffrage
  s_reprise --> s_chiffrage
  s_solution_ia --> s_chiffrage
  s_exploitation --> s_chiffrage
  s_chiffrage --> s_risques
  s_schemas --> s_conformite
  s_chiffrage --> s_planning
  s_revue --> s_ecoconception
  s_chiffrage --> s_ecoconception
  s_questions --> s_registre
  s_conformite --> s_registre
  s_chiffrage --> s_registre
  s_risques --> s_registre
  s_revue --> s_registre
  s_registre --> s_note_offre
  s_planning --> s_note_offre
  s_registre --> s_memoire
  s_exploitation --> s_memoire
  s_planning --> s_memoire
  s_ecoconception --> s_memoire
  s_reprise --> s_memoire
  s_solution_ia --> s_memoire
  s_memoire --> s_jury
  s_registre --> s_controle_offre
  s_note_offre --> s_controle_offre
  s_memoire --> s_controle_offre
  s_jury --> s_controle_offre
  s_memoire --> s_soutenance
  s_note_offre --> s_soutenance
  s_controle_offre --> s_soutenance
  s_qualification ~~~ s_exigences
  s_phases ~~~ s_progiciel
  s_exploitation ~~~ s_backend
  s_risques ~~~ s_conformite
  classDef moteur fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  classDef agent fill:#ffedd5,stroke:#c2410c,color:#1f2937
  classDef facultative stroke-dasharray:5 5
  class s_depouillement,s_exigences,s_questions,s_dimensionnement,s_secteur,s_phases,s_exploitation,s_conformite,s_planning,s_registre,s_note_offre,s_memoire,s_controle_offre,s_soutenance moteur
  class s_documents,s_qualification,s_domaines,s_progiciel,s_solution_ia,s_architectures,s_scenarios,s_schemas,s_reprise,s_maquettes,s_revue,s_backend,s_chiffrage,s_risques,s_ecoconception,s_jury agent
  class s_depouillement,s_qualification,s_questions,s_domaines,s_secteur,s_phases,s_progiciel,s_solution_ia,s_scenarios,s_reprise,s_maquettes,s_revue,s_exploitation,s_backend,s_chiffrage,s_risques,s_conformite,s_planning,s_ecoconception,s_note_offre,s_memoire,s_jury,s_soutenance facultative
```

En bleu, les étapes menées par le moteur `architecture-workflow` ; en orange, celles qu'il confie à un agent spécialisé ; en tirets, les étapes facultatives (l'utilisateur peut les passer ; une étape sur demande est sautée s'il n'en parle pas). Les étapes sont rangées par zone : lecture du dossier, cadrage, solutioning, chiffrage, restitution. Chaque étape s'arrête pour la revue de l'utilisateur avant la suite.

Étapes prêtes en même temps, menées en parallèle :
- 2. Dépouillement de l'appel d'offres, 4. Catalogue des exigences, 16. Maquettes d'écrans, revue UX et lots frontend
- 3. Qualification go / no-go, 5. Questions au client, 6. Dimensionnement, 7. Domaines et style d'architecture, 8. Référentiel du secteur, 9. Phases de livraison, 10. Choix de progiciel
- 15. Reprise des données, 17. Revue d'architecture, 18. Exploitation et réversibilité, 19. Découpage et lots backend, 22. Matrice de conformité
- 21. Registre des risques et provision, 23. Planning et conduite du changement, 24. Écoconception et empreinte carbone
- 26. Note de synthèse de l'offre, 27. Mémoire technique

## Étapes

| Étape | Zone | Niveau | Menée par | Skills | Livrables | Après |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Documents en Markdown | Lecture du dossier | simple | `document-extractor` | `doc-to-markdown` | `sources/*.md` | début |
| 2. Dépouillement de l'appel d'offres (facultative) | Lecture du dossier | moyen | `architecture-workflow` | `tender-response` | `donnees/ao.json`, `ao.md` | 1 |
| 3. Qualification go / no-go (facultative) | Lecture du dossier | complexe | `stage-expert` | `tender-response`, `decision-log` | `donnees/qualification.json`, `qualification.md` | 2 |
| 4. Catalogue des exigences | Cadrage | moyen | `architecture-workflow` | `requirements-catalog` | `donnees/exigences.json`, `exigences.md`, `donnees/exigences.csv` | 1 |
| 5. Questions au client (facultative) | Cadrage | moyen | `architecture-workflow` | `tender-response` | `donnees/questions.json`, `questions-a-envoyer.md` | 4, 2 |
| 6. Dimensionnement | Cadrage | moyen | `architecture-workflow` | `capacity-sizing`, `cloud-cost` | `donnees/dimensionnement.json`, `dimensionnement.md`, `donnees/dimensionnement.result.json` | 4 |
| 7. Domaines et style d'architecture (facultative) | Cadrage | complexe | `stage-expert` | `domain-design`, `data-model` | `donnees/domaines.json`, `domaines.md`, `donnees/domaines.styles.json`, `domaines.carte.drawio` | 4 |
| 8. Référentiel du secteur (facultative) | Cadrage | moyen | `architecture-workflow` | `sector-reference` | `secteur.md`, `donnees/secteur.termes.json` | 4 |
| 9. Phases de livraison (sur demande) | Cadrage | moyen | `architecture-workflow` | `requirements-catalog` | `donnees/phases.json`, `phases.md` | 4 |
| 10. Choix de progiciel (facultative) | Solutioning | complexe | `stage-expert` | `software-selection` | `donnees/progiciels.json`, `progiciels.md` | 4, 2 |
| 11. Partie IA de la solution (facultative) | Solutioning | complexe | `stage-expert` | `ai-solution` | `donnees/ia.json`, `ia.md` | 4, 2, 6 |
| 12. Options d'architecture | Solutioning | complexe | `stage-expert` | `architecture-options`, `urbanization-map`, `well-architected-review` | `donnees/options.json`, `options.md` | 4, 3, 7, 6, 10, 11, 8 |
| 13. Scénarios chiffrés (sur demande) | Solutioning | moyen | `solution-estimator` | `solution-estimate`, `cloud-cost`, `architecture-options` | `donnees/scenario-*.json`, `scenarios.md` | 12, 9 |
| 14. Décision et schémas | Solutioning | moyen | `schema-designer` | `architecture-options`, `drawio-diagram`, `cloud-architecture`, `well-architected-review`, `urbanization-map`, `diagram-export`, `api-contract` | `donnees/decision.json`, `adr-architecture.md`, `tracabilite.md`, `schemas/architectures.drawio`, `schemas/*.png` | 12, 13 |
| 15. Reprise des données (facultative) | Solutioning | complexe | `stage-expert` | `data-migration` | `donnees/reprise.json`, `reprise.md` | 14 |
| 16. Maquettes d'écrans, revue UX et lots frontend (facultative) | Solutioning | moyen | `ui-designer` | `mockup-to-html`, `design-system` | `design-system.json`, `pages/*.json`, `donnees/revue-ux.json`, `decoupage.md`, `donnees/decoupage.lots.json` | 1 |
| 17. Revue d'architecture (facultative) | Solutioning | moyen | `architecture-reviewer` | `architecture-review`, `threat-model`, `well-architected-review` | `donnees/revue.json`, `revue.md` | 14 |
| 18. Exploitation et réversibilité (facultative) | Solutioning | moyen | `architecture-workflow` | `operations-dossier` | `donnees/exploitation.json`, `exploitation.md` | 14 |
| 19. Découpage et lots backend (facultative) | Chiffrage | moyen | `backend-estimator` | `api-contract` | `donnees/decoupage-back.lots.json`, `decoupage-back.md` | 14 |
| 20. Chiffrage de l'option retenue (facultative) | Chiffrage | moyen | `solution-estimator` | `solution-estimate`, `capacity-sizing`, `cloud-cost` | `donnees/chiffrage.json`, `chiffrage.md` | 14, 16, 19, 9, 10, 15, 11, 18 |
| 21. Registre des risques et provision (facultative) | Chiffrage | moyen | `solution-estimator` | `risk-register` | `donnees/risques.json`, `risques.md`, `donnees/risques.provision.json` | 20 |
| 22. Matrice de conformité (facultative) | Restitution | moyen | `architecture-workflow` | `tender-response` | `donnees/conformite.json`, `conformite.md`, `conformite.xlsx` | 14 |
| 23. Planning et conduite du changement (facultative) | Restitution | moyen | `architecture-workflow` | `transition-roadmap`, `diagram-export` | `donnees/planning.json`, `planning.md` | 20 |
| 24. Écoconception et empreinte carbone (facultative) | Restitution | moyen | `architecture-reviewer` | `ecodesign-review` | `donnees/ecoconception.json`, `ecoconception.md` | 17, 20 |
| 25. Hypothèses, exclusions et questions | Restitution | moyen | `architecture-workflow` | `tender-response`, `decision-log` | `donnees/registre.json`, `registre.md`, `questions-client.md` | 5, 22, 20, 21, 17 |
| 26. Note de synthèse de l'offre (facultative) | Restitution | moyen | `architecture-workflow` | `architecture-dossier` | `donnees/synthese-offre.json`, `note-offre.md` | 25, 23 |
| 27. Mémoire technique (facultative) | Restitution | moyen | `architecture-workflow` | `architecture-dossier`, `tender-response` | `memoire/comprehension.md`, `memoire/solution.md`, `memoire-technique.md` | 25, 18, 23, 24, 15, 11 |
| 28. Jury blanc (facultative) | Restitution | complexe | `tender-evaluator` | `tender-response` | `donnees/jury.json`, `jury-blanc.md` | 27 |
| 29. Contrôle de l'offre avant envoi | Restitution | simple | `architecture-workflow` | `tender-response` | `controle-offre.md` | 25, 26, 27, 28 |
| 30. Support de soutenance (facultative) | Restitution | simple | `architecture-workflow` | `architecture-deck`, `tender-response` | `presentation.md` | 27, 26, 29 |

### 1. Documents en Markdown

- **Entrées** : `documents/*`
- **Livrables** : `sources/*.md`
- **Contrôle** : doc-to-markdown : convert.py <documents> --out sources (--triage TRI.json si l'utilisateur veut le tri, voir classify.py --candidates), puis validate.py sources

Documents nommés par l'utilisateur, sinon ceux de documents/, convertis en une commande ; un document déjà en Markdown est copié tel quel dans sources/. Les pages de vision_pages sont transcrites par la vision ; à partir de 5 documents à transcrire, passer la main à document-extractor. Un document écarté se note au journal avec sa raison.

### 2. Dépouillement de l'appel d'offres

- **Entrées** : `sources/*.md`
- **Livrables** : `donnees/ao.json`, `ao.md`
- **Contrôle** : tender-response : tender_build.py donnees/ao.json --draft, relu et noté, puis tender_build.py donnees/ao.json : zéro erreur et zéro élément du dossier non repris (uncovered)
- **En mode hypothèses** : faite (le dossier de consultation donne dates limites, critères pondérés et clauses à risque, utiles à toute la suite)

Étape facultative, à faire dès qu'un règlement de consultation est fourni (sinon skip, avec les mots de l'utilisateur). tender_build.py --draft écrit dates, critères pondérés, pièces, format et clauses à risque avec leurs citations ; corriger le thème de chaque critère (il range le mémoire), noter chaque clause (pourquoi, que faire) et ajuster son niveau. À la revue, donner d'abord les jours restants avant la date limite des questions et la remise (deadlines du rapport). Une clause acceptée en l'état se note au journal.

### 3. Qualification go / no-go

- **Entrées** : `donnees/ao.json`, `ao.md`
- **Livrables** : `donnees/qualification.json`, `qualification.md`
- **Contrôle** : tender-response : qualify.py donnees/qualification.json --draft, notes et raisons, puis qualify.py donnees/qualification.json --log qualification une fois la décision de l'utilisateur écrite (note et recommandation calculées, décision tracée au journal)
- **En mode hypothèses** : faite (la note, la recommandation et les critères faibles ouvrent la revue ; un go proposé seul est provisoire, un no-go attend toujours l'utilisateur)

Étape facultative, juste après le dépouillement : décider s'il faut répondre avant d'engager le travail. Le brouillon reprend la grille et les indices du dépouillement (jours avant la remise, clauses à risque, pièces, critères) ; noter chaque critère de 0 à 5 avec sa raison. À la revue, présenter la note, la recommandation et les critères faibles ; la décision est celle de l'utilisateur (decision : choice, by, why avec ses mots, conditions). Un no-go validé arrête le workflow : rien ne démarre plus, un retour sur cette étape le reprend. En mode hypothèses, écrire la décision proposée (by : agent) qui suit la recommandation ; un no-go attend l'utilisateur.

### 4. Catalogue des exigences

- **Entrées** : `sources/*.md`
- **Livrables** : `donnees/exigences.json`, `exigences.md`, `donnees/exigences.csv`
- **Livrables possibles** : `donnees/exigences.candidats.json`, `donnees/exigences.tri.json`
- **Contrôle** : requirements-catalog : req_build.py donnees/exigences.json --candidates, tri des phrases par un sous-agent de niveau simple (donnees/exigences.tri.json), puis req_build.py donnees/exigences.json : zéro erreur et zéro phrase d'exigence non reprise

req_build.py donnees/exigences.json --draft écrit d'abord une exigence par phrase normative (citation exacte, numérotation des documents, catégorie, priorité et mesure déduites) ; lire chaque sources/*.md une seule fois pour trier ce brouillon (retirer, fusionner, corriger, passer en ignored avec sa raison), ajouter les exigences sans verbe normatif et le glossaire des termes métier et sigles employés. Chaque exigence déduite, priorité non explicite ou phrase écartée se note au journal. Une dimension de volumétrie absente (volumetry_missing du rapport : utilisateurs, pic, débit, données, croissance, conservation) devient une question dans l'exigence la plus proche, présentée à cette revue ; une dimension sans objet se déclare dans volumetry avec sa raison.

### 5. Questions au client

- **Entrées** : `donnees/exigences.json`, `donnees/ao.json`
- **Livrables** : `donnees/questions.json`, `questions-a-envoyer.md`
- **Contrôle** : tender-response : assumptions.py donnees/questions.json --questions --draft, puis assumptions.py donnees/questions.json --questions : zéro erreur ; jours restants (deadline) lus dans le rapport
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si la date limite des questions n'est pas passée (dépouillement) et qu'une réponse changerait la solution ou le prix)

Étape facultative, dès les exigences validées pour tenir la date limite des questions : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots) ; date passée, sauter. Le brouillon reprend les questions des exigences, du journal et les clauses à risque haut ; reformuler chacune pour l'acheteur, garder celles dont la réponse change la solution, le prix ou un engagement, sans dévoiler la stratégie de l'offre (les questions et leurs réponses sont souvent publiées à tous les candidats). À la revue, donner d'abord les jours restants : l'utilisateur envoie questions-a-envoyer.md lui-même. Le travail continue sans attendre, sur des hypothèses notées au journal. Les réponses de l'acheteur se déposent dans documents/ : retour sur l'étape documents, puis reprise des seules étapes touchées ; dans donnees/questions.json, la question passe à repondue avec sa réponse. Le registre reprend ce fichier.

### 6. Dimensionnement

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/dimensionnement.json`, `dimensionnement.md`, `donnees/dimensionnement.result.json`
- **Contrôle** : capacity-sizing : size_build.py donnees/dimensionnement.json : pointe, stockage, sauvegardes et trafic calculés, zéro erreur ; chaque avertissement (pic faible, capacité par défaut) justifié ou noté au journal

Juste après les exigences, avant toute option : utilisateurs, charge et pointe, débits, données et fichiers, croissance, conservation et disponibilité repris des exigences (section Volumétrie d'exigences.md, mesures citées) et des réponses notées au journal ; pas encore de composants. Le rapport donne la pointe, le stockage à l'horizon, les sauvegardes et le trafic, que les options d'architecture doivent tenir. Un volume sans source est une hypothèse notée au journal, ou une question pour l'utilisateur si elle change le résultat.

### 7. Domaines et style d'architecture

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/domaines.json`, `domaines.md`, `donnees/domaines.styles.json`, `domaines.carte.drawio`
- **Livrables possibles** : `donnees/domaines.carte.json`, `domaines.carte.drawio.png`, `donnees/modele.json`, `modele.md`, `donnees/modele.mmd`, `donnees/modele.sql`
- **Contrôle** : data-model : model_build.py donnees/modele.json (seulement sur un existant : modèle de données actuel, preuve du couplage réel)
- **Contrôle** : domain-design : domain_build.py donnees/domaines.json --export png, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; style recommandé, contextes à extraire et confiance)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si les exigences couvrent plusieurs domaines fonctionnels ou si le dossier de consultation impose un style (microservices, monolithe modulaire))

Étape facultative, proposée après les exigences quand la solution couvre plusieurs domaines fonctionnels ou que le dossier de consultation demande un style (microservices, monolithe modulaire) : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Sous-domaines, contextes bornés, langage et carte des contextes tirés des exigences, du glossaire et des processus métier, pas des données : sur un projet neuf, le modèle de données de chaque contexte vient après (data-model, champ context) ; sur un existant, le modèle actuel (model) mesure le couplage réel ; un facteur de la grille inconnu (équipes, maturité DevOps, cohérence exigée) se demande une seule fois, sans réponse il reste absent et la confiance baisse. À la revue, présenter le style recommandé (monolithe modulaire, mixte ou microservices), les contextes à extraire et la carte ; le style retenu par l'utilisateur va dans decision de donnees/domaines.json et se note au journal.

### 8. Référentiel du secteur

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `secteur.md`, `donnees/secteur.termes.json`
- **Livrables possibles** : `donnees/secteur.pos.json`
- **Contrôle** : sector-reference : sector_build.py <secteur> --requirements donnees/exigences.json --out-dir donnees --name secteur : zéro erreur ; to_ask et covered lus dans le rapport
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si un secteur fourni (sector_build.py --list) correspond au client)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). À proposer seulement si sector_build.py --list donne le secteur du client, sinon skip. Écarter les questions sans objet pour la mission, présenter les autres en une fois à la revue. Une question du référentiel n'est pas une exigence : elle n'entre au catalogue (requirements-catalog) qu'avec la réponse du client et sa source ; sans réponse, elle va aux questions au client ou aux hypothèses. Les pointes de charge se comparent à donnees/dimensionnement.json.

### 9. Phases de livraison

- **Entrées** : `donnees/exigences.json`
- **Livrables** : `donnees/phases.json`, `phases.md`
- **Contrôle** : requirements-catalog : phases_build.py donnees/phases.json --draft, puis phases_build.py donnees/phases.json : zéro erreur (exigence inconnue, en double ou du périmètre sans phase)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire seulement si le dossier de consultation demande une livraison en phases, lots ou tranches)

Étape facultative, faite seulement si l'utilisateur demande de livrer en phases ou en lots (Phase 1, Phase 2, MVP puis compléments, tranches) ; sinon la sauter (skip, avec ses mots : la demande qui n'en parle pas) sans poser la question. Le brouillon fait une phase par priorité (indispensable, importante, souhaitable) ; le reprendre avec l'utilisateur : nom et objectif de chaque phase, date cible (target) si elle est connue : la mise en service attendue de la phase (dépouillement : délais d'exécution), jamais la date de démarrage ni celle de remise de l'offre ; sans échéance connue, pas de date, exigences déplacées. Une exigence indispensable repoussée se note au journal avec sa raison. Les phases sont reprises par le chiffrage (réalisation par phase) et par la mémoire du vault (une note phase par phase).

### 10. Choix de progiciel

- **Entrées** : `donnees/exigences.json`, `donnees/ao.json`
- **Livrables** : `donnees/progiciels.json`, `progiciels.md`
- **Livrables possibles** : `donnees/candidats.json`, `candidats.md`, `donnees/progiciels.csv`
- **Contrôle** : software-selection : shortlist_build.py donnees/candidats.json --draft --requirements donnees/exigences.json, fiche écrite puis relue par l'utilisateur, recherche (agent product-scout avec le seul champ brief, ou l'utilisateur), puis shortlist_build.py donnees/candidats.json --answer .myskills-tmp/reponse.json : zéro erreur
- **Contrôle** : software-selection : selection_build.py donnees/progiciels.json --draft --requirements donnees/exigences.json --products <retenus>, puis selection_build.py donnees/progiciels.json : zéro erreur, chaque couverture prouvée ou inconnue
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le client demande un progiciel ou un SaaS, ou si le besoin est couvert par des produits du marché)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). La recherche web passe seulement par l'agent product-scout, lancé par l'agent du workflow lui-même et jamais par le sous-agent de l'étape (Claude Code limite les niveaux de sous-agents) : un sous-agent écrit la fiche et la rend, l'utilisateur la relit et l'accepte, product-scout ne reçoit que le champ brief, puis l'étape reprend avec --answer. Jamais un document, un chemin ni un nom du client ; sans cet agent ou sans accord, la fiche va à l'utilisateur. En mode hypothèses, aucune recherche web : la fiche attend la revue, noter au journal que les candidats restent à confirmer. Ce que le modèle croit savoir d'un produit reste inconnu tant que rien ne le prouve. À la revue, présenter le classement, les inconnus et le critère qui le renverserait. Le produit retenu devient une option de donnees/options.json, à côté d'au moins une autre ; ses inconnus vont aux questions ou au registre des hypothèses.

### 11. Partie IA de la solution

- **Entrées** : `donnees/exigences.json`, `donnees/ao.json`, `donnees/dimensionnement.result.json`
- **Livrables** : `donnees/ia.json`, `ia.md`
- **Livrables possibles** : `donnees/ia.couts.csv`
- **Contrôle** : ai-solution : ai_build.py donnees/ia.json --draft (--profile et --users si volumes ou tarifs manquent, --cloud, --sources, --actions, --memory selon la solution), puis ai_build.py donnees/ia.json --requirements donnees/exigences.json : zéro erreur, chaque constat de gravité haute traité ou présenté
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le besoin appelle un modèle d'IA générative (assistant, recherche documentaire, agent))

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Seulement si la solution du client contient un modèle d'IA générative. Avant les options d'architecture, comme le progiciel : approche, sources et déploiement du modèle changent les composants. Comparer les trois déploiements (deployments) : modèle auto-hébergé, service du cloud de la solution, partenaire (éditeur ou hébergeur spécialisé) ; hébergement, qualifications et droit applicable viennent des exigences. Fournisseur cloud pas encore choisi : une ligne par fournisseur envisagé. À la revue, présenter le déploiement conseillé, le coût mensuel des autres et ce qui renverserait le choix. Volumes, jetons, tarifs et serveurs GPU non fournis : --profile les prend dans la grille de run IA, chacun marqué comme hypothèse ; présenter les principales à la revue et les noter au journal. Un tarif absent de la grille se relève sur la page du fournisseur ou se demande. Les seuils d'évaluation sont des engagements : ne promettre que ce qui sera mesuré.

### 12. Options d'architecture

- **Entrées** : `donnees/exigences.json`, `documents/pos*`, `donnees/domaines.json`, `donnees/domaines.styles.json`, `donnees/dimensionnement.result.json`, `donnees/progiciels.json`, `donnees/ia.json`
- **Livrables** : `donnees/options.json`, `options.md`
- **Livrables possibles** : `tracabilite.md`, `donnees/tracabilite.csv`, `schemas/option-*.cloud.json`, `schemas/option-*.wa.md`, `schemas/pos-option-*.json`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --draft d'abord (critères, qualifications exigées, hébergeurs qualifiés), puis options_build.py donnees/options.json (placement dans le POS et revue Well-Architected des piliers de chaque option cloud inclus)

2 ou 3 options notées et justifiées, refs des composants ; provider et type pour une option cloud ; avec le POS du SI (pos, ou vault:<chemin>), le placement de chaque option et la note du critère urbanisation. Une redondance signalée se corrige (remplacer l'existant) ou se justifie (coexists), et ce choix se note au journal. Un constat Well-Architected d'une option cloud nourrit ses notes : composant ajouté, ou écart accepté avec sa raison dans wa_accept ; une gravité haute ne reste jamais sans réponse. Après l'étape domaines, une option reprend les components et flows du style retenu ou recommandé (donnees/domaines.styles.json), une autre l'alternative la plus proche ; leurs composants gardent contexts. À la revue, présenter l'option recommandée et le choix à faire. Les options tiennent le dimensionnement (donnees/dimensionnement.result.json : pointe, stockage, disponibilité) : les notes de performance et de coût le citent, une option qui ne le tient pas le dit. Si l'étape solution-ia est faite, chaque option contenant le modèle montre ses composants (modèle, index, filtre des droits, repli) et nomme le déploiement pris dans donnees/ia.json ; si le déploiement du modèle est un vrai choix, deux options le portent. Une option qui demande un déploiement absent de donnees/ia.json l'y fait ajouter par un retour sur l'étape solution-ia.

### 13. Scénarios chiffrés

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/dimensionnement.json`, `donnees/phases.json`, `donnees/ia.json`
- **Livrables** : `donnees/scenario-*.json`, `scenarios.md`
- **Livrables possibles** : `scenarios/*.md`
- **Contrôle** : solution-estimate : solutions_compare.py donnees : zéro erreur (devise, horizon et taux communs) ; chaque avertissement corrigé, ou justifié dans assumptions du scénario
- **En mode hypothèses** : faite ou sautée par l'agent (à faire seulement si l'utilisateur a demandé plusieurs scénarios chiffrés, ou si le règlement exige une variante chiffrée)

Étape sur demande : faite seulement si l'utilisateur veut plusieurs scénarios de solution chiffrés ; sinon la sauter sans poser la question, le chiffrage de l'option retenue suffit. Si le règlement exige une variante chiffrée, le dire à l'utilisateur et lui demander. Un scénario est une option de donnees/options.json (de 2 à 5, celles que l'utilisateur nomme, sinon toutes) ; une solution qui n'y est pas s'y ajoute d'abord par un retour sur l'étape architectures. Grille de chiffrage, taux, horizon et budget se demandent ici, en une seule question (estimate_build.py donnees/scenario-a.json --grid, phrase summary), et valent pour tous les scénarios et pour le chiffrage final. solution-estimator, au niveau de l'étape, écrit le premier par estimate_build.py donnees/scenario-a.json --draft --option A, puis chaque autre par --draft --option B --like donnees/scenario-a.json, qui reprend les valeurs communes et les lots des composants identiques : il n'estime que ce qui diffère, au composant, sans découpage par les experts. Partie IA : coût du déploiement que nomme l'option (tableau d'ia.md). Infrastructure : hypothèses avec leur base, ou cost_build.py --infra. solutions_compare.py chiffre et compare, n'écrivez aucun montant. À la revue, présenter la réalisation, le coût total et l'année de bascule de chaque scénario, puis demander lequel retenir : ce choix va dans donnees/decision.json à l'étape suivante.

### 14. Décision et schémas

- **Entrées** : `donnees/options.json`, `donnees/exigences.json`
- **Livrables** : `donnees/decision.json`, `adr-architecture.md`, `tracabilite.md`, `schemas/architectures.drawio`, `schemas/*.png`
- **Livrables possibles** : `donnees/tracabilite.csv`, `schemas/option-*.drawio`, `schemas/option-*.conventions.md`, `schemas/pos-option-*.drawio`, `api/*`
- **Contrôle** : architecture-options : options_build.py donnees/options.json --decision donnees/decision.json
- **Contrôle** : drawio-diagram : drawio_build.py schemas/architectures.json --export png
- **Contrôle** : cloud-architecture : cloud_build.py schemas/option-<id>.cloud.json --export png (option cloud retenue), puis well-architected-review : wa_check.py --scope conventions --out schemas/option-<id>.conventions.md sur ce fichier (option-<id>.wa.md, validé à l'étape architectures, ne change pas)
- **Contrôle** : urbanization-map : pos_build.py schemas/pos-option-<id>.json (POS cible de chaque option, si POS)
- **Contrôle** : diagram-export : export.py en PNG des schémas construits sans --export (POS), puis relire chaque image une fois
- **Contrôle** : si l'utilisateur veut les contrats d'interface de l'option retenue : api-contract : api_build.py api/api.json (requirements ../donnees/exigences.json, source ../donnees/options.json et l'option)

donnees/decision.json reprend le choix fait par l'utilisateur à la revue précédente : option, by, ses mots dans why, date, refs. options_build.py --decision n'écrit que l'ADR et la traçabilité de l'option retenue : donnees/options.json et options.md validés ne changent pas. Les constructions sont mécaniques et restent à l'agent du workflow ; un schéma C4 ou cloud détaillé demandé par l'utilisateur passe à schema-designer, un modèle de menaces à architecture-reviewer.

### 15. Reprise des données

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`, `documents/**/*`
- **Livrables** : `donnees/reprise.json`, `reprise.md`
- **Livrables possibles** : `donnees/reprise.csv`
- **Contrôle** : data-migration : migration_build.py donnees/reprise.json --draft --source <id>=donnees/modele-<id>.json --target donnees/modele.json (sans modèle de données : décrire depuis --schema), puis migration_build.py donnees/reprise.json : zéro erreur, aucun champ oublié
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si la solution remplace une application dont il faut garder les données)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Correspondance des champs, règles, qualité, répétitions, bascule et retour arrière. Un volume, une fenêtre d'arrêt ou une règle absents des documents se demandent, sinon ce sont des hypothèses notées au journal. La charge de reprise va au chiffrage, le décommissionnement au planning.

### 16. Maquettes d'écrans, revue UX et lots frontend

- **Entrées** : `maquettes/*`, `sources/attachments/*`
- **Livrables** : `design-system.json`, `pages/*.json`, `donnees/revue-ux.json`, `decoupage.md`, `donnees/decoupage.lots.json`
- **Livrables possibles** : `analyses/*.analysis.json`, `pages/*.html`, `pages/*.ux.md`, `donnees/decoupage.json`, `donnees/decoupage.csv`
- **Contrôle** : design-system : ds_extract.py <maquettes> --draft design-system.json (ou ds_import.py des tokens du client), puis ds_build.py design-system.json
- **Contrôle** : mockup-to-html : ui_analyze.py <maquettes> --tokens design-system.json --draft --out-dir analyses, page_build.py pages/<écran>.json pour chaque écran, ux_review.py donnees/revue-ux.json, puis ui_breakdown.py pages/*.json --out donnees/decoupage --ux donnees/revue-ux.json
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le dossier de consultation contient des maquettes d'écrans)

Étape facultative, proposée quand le dossier de consultation contient des maquettes d'écrans (images de documents/ ou extraites dans sources/attachments/) : l'utilisateur dit s'il la veut. Mêmes règles que le workflow maquettes : descriptions dans pages/, jamais de HTML à la main ; constats UX retenus avec l'utilisateur ; donnees/decoupage.lots.json repris par le chiffrage (--lots).

### 17. Revue d'architecture

- **Entrées** : `donnees/options.json`, `donnees/exigences.json`, `donnees/decision.json`, `adr-architecture.md`, `schemas/option-*.cloud.json`, `donnees/domaines.json`
- **Livrables** : `donnees/revue.json`, `revue.md`
- **Livrables possibles** : `schemas/option-*.threats.md`
- **Contrôle** : architecture-review : arch_review.py donnees/revue.json --vault <vault> --folder <dossier> si le workflow a un vault (avis calculé ; constat de gravité haute traité ou accepté avec la raison de l'utilisateur ; avec donnees/domaines.json, donnees/revue.json porte domains et les règles DOM- contrôlent le découpage)
- **Contrôle** : si l'option retenue est cloud et que l'utilisateur veut les menaces : threat-model : stride.py schemas/option-<id>.cloud.json, avec --vault <vault> --folder <dossier> --option <id> si le workflow a un vault
- **En mode hypothèses** : faite (l'option retenue sans l'utilisateur gagne à être relue (risques, compromis) avant l'offre)

Étape facultative, proposée après la décision : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). donnees/revue.json reprend l'option retenue (source vers donnees/options.json et son id), les exigences et l'ADR ; les scénarios de qualité, risques et compromis demandent du jugement et passent à architecture-reviewer, lancé au niveau de l'étape (moyen) sur le brouillon arch_review.py donnees/revue.json --draft (scénarios tirés des exigences de qualité), qui rend donnees/revue.json ; il ne remonte au niveau complexe que s'il bute. Un écart n'est accepté qu'avec la raison donnée par l'utilisateur, notée au journal. La revue Well-Architected de l'option est celle de l'étape architectures (schemas/option-<id>.wa.md, validé) : la lire telle quelle, sans relancer wa_check.py sur la description (il réécrirait ce livrable validé et bloquerait les étapes suivantes).

### 18. Exploitation et réversibilité

- **Entrées** : `donnees/options.json`, `donnees/decision.json`, `donnees/ao.json`, `donnees/exigences.json`
- **Livrables** : `donnees/exploitation.json`, `exploitation.md`
- **Livrables possibles** : `donnees/reversibilite.json`, `reversibilite.md`, `donnees/reversibilite.csv`
- **Contrôle** : operations-dossier : ops_build.py donnees/exploitation.json (zéro erreur ; indisponibilité permise calculée, sauvegardes confrontées au RPO, trous de couverture OPS-01 à OPS-10)
- **Contrôle** : si l'appel d'offres demande une réversibilité : operations-dossier : exit_build.py donnees/reversibilite.json (zéro erreur ; durée comparée au contrat, trous REV-01 à REV-10)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si l'appel d'offres demande des engagements de service, une infogérance ou une maintenance, ou une clause de réversibilité)

Étape facultative, proposée dans la même question que la revue, quand l'appel d'offres demande des engagements de service, une infogérance ou une maintenance : sinon skip. Un service par composant de l'option retenue ; disponibilité, RPO, RTO et astreinte repris de l'appel d'offres et des exigences (requirements : donnees/exigences.json), jamais inventés : un engagement sans source se note au journal comme hypothèse et va au registre. Le mémoire reprend ses engagements dans memoire/maintenance.md. Si le cahier des charges demande une réversibilité, écrire aussi donnees/reversibilite.json avec le préavis et la période de transition du contrat.

### 19. Découpage et lots backend

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`
- **Livrables** : `donnees/decoupage-back.lots.json`, `decoupage-back.md`
- **Livrables possibles** : `api/api.json`, `api/*`, `donnees/decoupage-back.json`, `donnees/decoupage-back.csv`
- **Contrôle** : api-contract : api_build.py api/api.json (s'il manque : --draft --requirements donnees/exigences.json --options donnees/options.json --option <retenue>, puis complété), puis api_breakdown.py api/api.json --out donnees/decoupage-back (--abaques si fournis) ; ajustements dans donnees/decoupage-back.lots.json avec leur raison (note)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire avec le chiffrage quand l'option retenue a un back-end ou des API à découper)

Étape facultative, proposée dans la même question que le chiffrage : faite si l'utilisateur veut le chiffrage, sautée avec lui. Elle passe à backend-estimator (niveau moyen), lancé en parallèle des autres étapes prêtes, avec le dossier, l'option retenue et les chemins de api_build.py et api_breakdown.py ; api/api.json de l'étape schémas est repris s'il existe, jamais réécrit. Le chiffrage reprend ses lots (--lots donnees/decoupage-back.lots.json) sans refaire le découpage. Avant le découpage, la grille de chiffrage est rappelée et confirmée comme à l'étape chiffrage (estimate_build.py donnees/chiffrage.json --grid, même question que les taux, l'horizon et le budget) : elle n'est pas redemandée au chiffrage.

### 20. Chiffrage de l'option retenue

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`, `donnees/dimensionnement.json`, `donnees/phases.json`, `donnees/progiciels.json`, `donnees/reprise.json`, `donnees/ia.json`, `ia.md`, `donnees/exploitation.json`, `donnees/reversibilite.json`, `donnees/scenario-*.json`, `donnees/decoupage.lots.json`, `donnees/decoupage-back.lots.json`
- **Livrables** : `donnees/chiffrage.json`, `chiffrage.md`
- **Livrables possibles** : `donnees/chiffrage.csv`, `donnees/couts.json`, `couts.md`, `donnees/couts.csv`, `donnees/dimensionnement-option.json`, `dimensionnement-option.md`, `donnees/dimensionnement-option.result.json`, `donnees/dimensionnement-option.couts.json`, `donnees/chiffrage.phases.json`, `variantes.md`, `donnees/chiffrage.totaux.json`, `donnees/chiffrage.parcours.json`, `donnees/chiffrage.charges.csv`
- **Contrôle** : capacity-sizing : size_build.py donnees/dimensionnement-option.json (--provider <fournisseur> --option <option> pour une option cloud), puis cloud-cost : cost_build.py donnees/dimensionnement-option.couts.json --infra <option> (ou donnees/couts.json s'il complète le dimensionnement) pour une option cloud (coût de run calculé sur la grille locale ; ses lignes vont dans infra de donnees/chiffrage.json)
- **Contrôle** : solution-estimate : estimate_build.py donnees/chiffrage.json, avec --vault <vault> --folder <dossier> si le workflow a un vault (zéro erreur ; hébergeur et qualifications exigées vérifiés)
- **Contrôle** : si l'étape scenarios est faite : solution-estimate : solutions_compare.py donnees --final donnees/chiffrage.json : variantes.md, même comparaison avec le chiffrage final
- **En mode hypothèses** : faite (une offre se chiffre ; taux, horizon, budget et grille non donnés deviennent des hypothèses)

Étape facultative : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). Grille de chiffrage : avant toute estimation, estimate_build.py donnees/chiffrage.json --grid (sans chiffrer) ; rappeler sa phrase summary à l'utilisateur (abaques lus ou valeurs par défaut non étalonnées, postes attendus, taux, horizon, budget) et lui demander, dans la même et unique question que les taux journaliers, l'horizon et le budget, s'il garde cette grille ou en donne une autre (abaques : references.abaques de mission.json, ~/.myskills/abaques.json ou --abaques) ; sa réponse se note au journal, sans réponse la grille rappelée est une hypothèse notée au journal. Sans réponse sur les taux, l'horizon ou le budget, chaque valeur prise est une hypothèse notée au journal. Si l'étape phases est faite, le brouillon reprend donnees/phases.json (releases) : chaque tâche va à la phase de ses exigences, release la fixe quand une tâche livre une seule phase ; le chiffrage donne alors la réalisation par phase (donnees/chiffrage.phases.json). Le découpage en lots et les estimations à trois points passent à solution-estimator ; totaux, fourchette et coût total sont calculés par le script. En avant-vente, solution-estimator est lancé au niveau de l'étape (moyen) : le brouillon et les lots des experts font le découpage, il complète et arbitre ; il ne remonte au niveau complexe que s'il bute. Le brouillon reprend les lots des étapes backend et maquettes faites : estimate_build.py donnees/chiffrage.json --draft --lots donnees/decoupage-back.lots.json [--lots donnees/decoupage.lots.json] ; le backend n'est redécoupé que si l'étape backend est sautée. Les volumes viennent de l'étape dimensionnement : avant de passer la main, donnees/dimensionnement-option.json reprend donnees/dimensionnement.json avec les components de l'option retenue, puis size_build.py donnees/dimensionnement-option.json (--provider et --option pour une option cloud) dimensionne les instances et écrit donnees/dimensionnement-option.couts.json ; cost_build.py sur ce fichier --infra <option> donne les lignes d'infrastructure. Aucune question de volumétrie n'est reposée, une valeur manquante est une hypothèse notée au journal. Si l'étape scenarios est faite, le brouillon part du scénario retenu (--draft --option <option> --like donnees/scenario-<id>.json, avec les --lots des experts s'il y en a), sans redemander grille, taux, horizon ni budget ; le contrôle réécrit la comparaison avec le chiffrage final dans variantes.md, où les autres scénarios restent chiffrés. variantes.md est interne : une variante n'entre dans l'offre que si l'utilisateur la propose au client. Progiciel retenu, reprise de données, partie IA et exploitation, si ces étapes sont faites, ont chacun leurs postes (licences, charge de reprise, coût mensuel du déploiement du modèle que porte l'option retenue, lu dans ia.md, serveurs GPU compris s'il est auto-hébergé, et ses autres postes de run en jours, astreinte, support et réversibilité), sans les compter deux fois ; estimate_build.py avertit d'une astreinte ou d'une réversibilité promise sans ligne.

### 21. Registre des risques et provision

- **Entrées** : `donnees/ao.json`, `donnees/exigences.json`, `donnees/chiffrage.json`, `donnees/chiffrage.totaux.json`, `donnees/revue.json`
- **Livrables** : `donnees/risques.json`, `risques.md`, `donnees/risques.provision.json`
- **Livrables possibles** : `donnees/risques.csv`
- **Contrôle** : risk-register : risk_build.py donnees/risques.json --requirements donnees/exigences.json --totals donnees/chiffrage.totaux.json : zéro erreur ; provision (P80) et percent lus dans le rapport
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le dépouillement relève des clauses à risque (pénalités, engagements) ou si la revue garde des risques ouverts)

Étape facultative, proposée après le chiffrage : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots). donnees/risques.json tient un risque par cause, tiré des clauses à risque du dépouillement, des hypothèses et points à challenger du chiffrage et, si elle est déjà validée, de la revue d'architecture ; rate est le taux moyen du chiffrage, scenario l'hypothèse de production retenue. À la revue, présenter la provision calculée et la comparer à celle du chiffrage (contingency) : si elles diffèrent, proposer de la reporter. Si l'utilisateur l'accepte, retour sur chiffrage (review --decision retour), contingency reprend percent, puis risques est repassé au contrôle ; un seul aller-retour. En mode hypothèses, ne pas reprendre le chiffrage : noter l'écart comme hypothèse à valider. Le registre et la provision restent internes : ni le mémoire, ni la note, ni la soutenance ne les citent ; un risque à faire porter par une question, une réserve ou une hypothèse de l'offre va au registre des hypothèses.

### 22. Matrice de conformité

- **Entrées** : `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`
- **Livrables** : `donnees/conformite.json`, `conformite.md`, `conformite.xlsx`
- **Livrables possibles** : `donnees/conformite.csv`
- **Contrôle** : tender-response : compliance_build.py donnees/conformite.json --draft, puis compliance_build.py donnees/conformite.json : une réponse par exigence retenue, chaque réponse partielle ou non conforme justifiée
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si l'acheteur demande une matrice de conformité ou un cadre de réponse)

Étape facultative : à faire quand l'acheteur demande une matrice de conformité ou un cadre de réponse. Le brouillon tire chaque réponse des écarts de l'option retenue ; n'écrire que la justification des réponses partielles et non conformes, pour l'acheteur. Une réponse qui contredit l'option se tranche avec l'utilisateur et se note au journal.

### 23. Planning et conduite du changement

- **Entrées** : `donnees/chiffrage.json`, `donnees/chiffrage.phases.json`, `donnees/chiffrage.charges.csv`
- **Livrables** : `donnees/planning.json`, `planning.md`
- **Livrables possibles** : `donnees/planning.csv`, `planning.png`, `donnees/changement.json`, `changement.md`, `donnees/changement.csv`
- **Contrôle** : transition-roadmap : roadmap_build.py donnees/planning.json --draft --estimate donnees/chiffrage.json --team <ETP> [--scenario <hypothèse retenue>] --start <date>, puis roadmap_build.py donnees/planning.json : zéro erreur ; chemin critique, échéances des phases (late_items) et échéance du programme (late_weeks) lus dans le rapport
- **Contrôle** : si l'utilisateur veut une image du Gantt : diagram-export, export.py planning.md
- **Contrôle** : si l'appel d'offres demande des formations ou un accompagnement : transition-roadmap : change_build.py donnees/changement.json (zéro erreur ; trous CHG-01 à CHG-08)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le règlement demande un planning prévisionnel ou que des phases de livraison existent, ou s'il demande des formations)

Étape facultative, juste après le chiffrage : l'utilisateur dit s'il veut un planning (start) ou non (skip, avec ses mots) ; à proposer quand le règlement demande un planning prévisionnel ou que des phases de livraison existent. Demander en une seule question la taille de l'équipe (ETP), l'hypothèse de production retenue et la date de démarrage (dépouillement : date de démarrage ou de notification, sinon hypothèse notée au journal). Le brouillon fait un chantier par phase de livraison suivi de son jalon de mise en service, la date cible de la phase en échéance (due), sinon un chantier par activité du chiffrage ; relire durées et dépendances (deux activités en parallèle se partagent l'équipe : allonger leurs durées, chevaucher deux phases si l'équipe le permet), ajouter la date de fin imposée (deadline, dépouillement). Le script calcule dates, marges, chemin critique et diagramme de Gantt Mermaid (planning.md, lu par Obsidian ; image locale par diagram-export) ; une échéance dépassée se présente à la revue avec le chemin critique à raccourcir. planning.md est repris par le mémoire technique (section Méthodologie et planning). Si le client demande des formations ou un accompagnement, écrire aussi donnees/changement.json (publics et effectifs donnés par le client) ; ses jours de formateur se comparent au chiffrage.

### 24. Écoconception et empreinte carbone

- **Entrées** : `donnees/ao.json`, `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`, `donnees/dimensionnement-option.result.json`
- **Livrables** : `donnees/ecoconception.json`, `ecoconception.md`
- **Livrables possibles** : `donnees/ecoconception.csv`, `donnees/empreinte.json`, `empreinte.md`
- **Contrôle** : ecodesign-review : rgesn_review.py donnees/ecoconception.json --draft --service <solution> (--no-ml sans algorithme d'apprentissage), critères évalués, puis rgesn_review.py donnees/ecoconception.json --requirements donnees/exigences.json : zéro erreur, chaque critère évalué
- **Contrôle** : si l'option retenue est dimensionnée : ecodesign-review : footprint.py donnees/empreinte.json (sizing : dimensionnement-option.result.json, avec ses serveurs ; jamais dimensionnement.result.json, qui ne décrit que le trafic et les volumes ; sans lui, pas d'empreinte)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si l'acheteur note un critère environnemental ou demande une démarche d'écoconception)

Étape facultative, à proposer quand le dépouillement a un critère environnemental (thème environnement). Évaluer les critères du RGESN sur ce que l'offre s'engage à faire, pas sur une intention : un critère que la solution chiffrée ne tient pas est non-conforme ou en-cours, avec son action. L'empreinte est une estimation de l'usage seul : l'écrire telle quelle. Le mémoire reprend le taux, les engagements et l'empreinte dans memoire/environnement.md ; la déclaration et l'empreinte vont en annexe.

### 25. Hypothèses, exclusions et questions

- **Entrées** : `donnees/exigences.json`, `donnees/questions.json`, `donnees/chiffrage.json`, `donnees/ao.json`, `donnees/risques.json`, `workflow.json`
- **Livrables** : `donnees/registre.json`, `registre.md`, `questions-client.md`
- **Livrables possibles** : `donnees/registre.csv`
- **Contrôle** : tender-response : assumptions.py donnees/registre.json --draft, puis assumptions.py donnees/registre.json : zéro erreur, chaque référence connue

Le brouillon reprend les questions déjà préparées (donnees/questions.json, avec statuts et réponses), celles apparues depuis dans les exigences et le journal, les hypothèses et exclusions du chiffrage et du journal ; les notes internes en sont écartées (internal), en retirer ce qui resterait interne : le registre va à l'acheteur. Reformuler chaque question nouvelle pour le client, ajouter les prérequis et les questions sur les clauses à risque du dépouillement. Les questions partent avant la date limite des questions (rapport : deadline) ; après elle, une question sans réponse devient une hypothèse de l'offre. Un risque du registre des risques (donnees/risques.json) qui se traite par une question, une réserve ou une hypothèse y est repris, sans son montant ni la provision. Un engagement que l'acheteur n'a pas chiffré (délai de reprise, perte de données, délai d'intervention) est une hypothèse du registre ; deux hypothèses qui se contredisent se ramènent à une seule.

### 26. Note de synthèse de l'offre

- **Entrées** : `donnees/ao.json`, `donnees/exigences.json`, `donnees/options.json`, `donnees/decision.json`, `chiffrage.md`, `donnees/*.totaux.json`, `donnees/*.parcours.json`, `planning.md`, `registre.md`
- **Livrables** : `donnees/synthese-offre.json`, `note-offre.md`
- **Contrôle** : architecture-dossier : readout.py donnees/synthese-offre.json --out note-offre.md --requirements donnees/exigences.json --journeys donnees/*.parcours.json --totals donnees/*.totaux.json (une page pour l'acheteur : proposition de valeur, bénéfices reliés aux exigences, coût complet repris du chiffrage, retour sur investissement calculé si des gains sont sourcés)
- **Contrôle** : architecture-dossier : readability.py note-offre.md --spec donnees/synthese-offre.json --terms donnees/exigences.json (phrases longues, sigles sans définition, jargon)
- **En mode hypothèses** : faite ou sautée par l'agent (à faire quand l'offre s'accompagne d'une note de synthèse, d'une lettre de candidature ou d'une soutenance)

Étape facultative : la note d'une page qui ouvre l'offre et la soutenance. Écrire donnees/synthese-offre.json (--schema de readout.py) pour l'acheteur, audience commercial : summary (ce que vous proposez et pourquoi vous), value (la proposition de valeur dans ses mots, tirée du dépouillement et des exigences), differentiators (au plus quatre, chacun vérifiable dans un livrable validé), need, solution, benefits reliés aux exigences, delay (planning validé), les trois risques majeurs avec leur parade, decisions (ce que l'acheteur doit trancher, sinon la validation de l'offre) et next_steps. gains seulement si l'acheteur chiffre ses gains ou si une hypothèse est notée au journal, chacun avec sa source. Les montants viennent du chiffrage validé (donnees/*.totaux.json, repris par le script) : n'en écrivez aucun. Ni provision pour risques, ni marge, ni jury blanc : la note va à l'acheteur. readout.py met en page note-offre.md, ne l'écrivez pas.

### 27. Mémoire technique

- **Entrées** : `donnees/ao.json`, `options.md`, `adr-architecture.md`, `schemas/*.png`, `conformite.md`, `registre.md`, `chiffrage.md`, `revue.md`, `exploitation.md`, `planning.md`, `ecoconception.md`, `empreinte.md`, `progiciels.md`, `reprise.md`, `ia.md`, `reversibilite.md`, `changement.md`
- **Livrables** : `memoire/comprehension.md`, `memoire/solution.md`, `memoire-technique.md`
- **Livrables possibles** : `memoire/*.md`
- **Contrôle** : architecture-dossier : dossier_build.py . --template memoire --tender donnees/ao.json --out memoire-technique.md --strict (chaque critère noté a sa section, budget de pages du règlement tenu)
- **Contrôle** : si l'utilisateur veut un Word ou un PDF : passer memoire-technique.md à document-publisher
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si l'appel d'offres demande un mémoire technique)

Étape facultative, quand l'appel d'offres demande un mémoire technique. Écrire dans memoire/ une section par thème des critères (comprehension, solution, securite, methodologie, maintenance, equipe, environnement), pour l'acheteur, en reprenant les rapports des étapes validées sans relire les livrables ; progiciels.md, ia.md et leurs notes sont des analyses internes : en tirer les arguments, sans les joindre, et ne citer ni provision pour risques, ni marge ; le script range les sections dans l'ordre des critères, rappelle chaque critère et son poids, et contrôle la couverture et le budget de pages.

### 28. Jury blanc

- **Entrées** : `donnees/ao.json`, `memoire-technique.md`
- **Livrables** : `donnees/jury.json`, `jury-blanc.md`
- **Contrôle** : tender-response : jury_review.py donnees/jury.json --draft --tender donnees/ao.json --memoire memoire-technique.md, notation par tender-evaluator, puis jury_review.py donnees/jury.json : zéro erreur, chaque critère noté
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si un mémoire technique est rédigé et que le règlement donne des critères notés)

Étape facultative, après le mémoire : l'utilisateur dit s'il la veut (start) ou non (skip, avec ses mots) ; sans mémoire ni dépouillement, la sauter. La notation passe à tender-evaluator, dans un contexte neuf : seulement ao.json et le mémoire, sans dire comment l'offre a été écrite. Il ne modifie rien. À la revue, présenter la note estimée, la note atteignable et les trois améliorations qui rapportent le plus. Celles que l'utilisateur retient font l'objet d'un retour sur memoire (review --decision retour), puis le jury est repris une seule fois. En mode hypothèses, ne pas reprendre le mémoire : noter les améliorations proposées. Le jury blanc reste interne.

### 29. Contrôle de l'offre avant envoi

- **Entrées** : `donnees/ao.json`, `donnees/*.totaux.json`, `memoire-technique.md`, `note-offre.md`
- **Livrables** : `controle-offre.md`
- **Livrables possibles** : `donnees/remise.json`
- **Contrôle** : tender-response : offer_check.py . (donnees/remise.json, s'il existe, est lu seul) : zéro erreur, ou chaque erreur restante acceptée par l'utilisateur avec sa raison

Dernière étape avant tout export ou envoi (le support de soutenance vient après, avec son propre contrôle) : le script relit mémoire et note contre le dépouillement et le chiffrage. Si l'utilisateur a préparé les fichiers des pièces à fournir, écrire d'abord donnees/remise.json (offer_check.py --schema : fichiers de chaque pièce, scenario offert) ; sinon les pièces hors mémoire sont signalées, à vérifier par lui. Une erreur dans un livrable validé se corrige par un retour sur son étape, jamais en le modifiant ici. Une erreur qui ne se corrige pas (date limite passée, par exemple) se présente à l'utilisateur ; s'il l'accepte, noter sa raison au journal (en mode hypothèses, l'hypothèse) puis journal.py submit : controle-offre.md garde le constat.

### 30. Support de soutenance

- **Entrées** : `donnees/ao.json`, `memoire/*.md`, `donnees/synthese-offre.json`, `donnees/*.totaux.json`, `donnees/*.parcours.json`, `options.md`, `adr-architecture.md`, `schemas/*.png`
- **Livrables** : `presentation.md`
- **Livrables possibles** : `controle-soutenance.md`
- **Contrôle** : architecture-deck : deck_build.py . --tender donnees/ao.json --readout donnees/synthese-offre*.json --journeys donnees/*.parcours.json --totals donnees/*.totaux.json (note de l'offre en tête si elle existe, critères de notation et leur poids, une diapositive par critère noté tirée de memoire/, solution en annexe ; le .pptx passe ensuite par document-publisher, qui le délègue à l'agent externe concepteur-deck et vérifie le rendu)
- **Contrôle** : tender-response : offer_check.py . --soutenance (critères, montants, liens et restes de brouillon du support) : zéro erreur
- **En mode hypothèses** : faite ou sautée par l'agent (à faire si le règlement prévoit une soutenance)

Étape facultative, quand le règlement prévoit une soutenance (date de nature soutenance dans donnees/ao.json) ; elle vient après le contrôle de l'offre, la soutenance suivant en général la remise. Le support se construit par le script à partir des seuls fichiers validés et ne se réécrit pas : la note de l'offre en tête si elle existe, les critères de notation dans l'ordre du règlement avec leur poids, une diapositive par critère tirée de sa section du mémoire, la solution en annexe. Un critère sans section du mémoire est signalé. Rien à écrire : démarrer, contrôler et soumettre en un appel (journal.py start DOSSIER soutenance --submit).

## Mémoire partagée

Fichiers que le moteur reporte dans le vault Obsidian, quand le workflow en a un :

- requirements : `donnees/exigences.json`
- options : `donnees/options.json`
- decision : `donnees/decision.json`
- adr : `adr-architecture.md`
- phases : `donnees/phases.json`
