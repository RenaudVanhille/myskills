# Agents et skills

Pour qui veut savoir qui fait quoi. L'agent `orientation` choisit pour vous :
vous n'avez pas besoin de connaître ces noms pour commencer. La fiche
complète de chaque agent et de chaque skill (entrées, sorties, scripts,
options, exemples) est dans [la référence](../reference/README.md).

Comment ils se passent le travail, en schéma :
[Comment ils travaillent ensemble](fonctionnement.md).

## Agents

| Agent | Rôle |
| --- | --- |
| `orientation` | Point d'entrée : lit la demande, ouvre la mission, choisit et lance l'agent, le workflow ou le skill seul ; dit où en est une mission |
| `architecture-workflow` | Moteur de workflow : suit une définition JSON étape par étape, avec une revue humaine à chaque porte |
| `stage-expert` | Mène une étape complexe d'un workflow sans agent spécialisé, ou un seul de ces skills (options d'architecture, domaines, progiciel, solution IA...) |
| `document-extractor` | Import : PDF, Office, images, vidéos et audio vers Markdown ou Obsidian |
| `document-publisher` | Export : Markdown vers Word, PowerPoint, HTML ou XWiki, rendu relu |
| `schema-designer` | Choisit le bon format de schéma selon le public et la destination, puis valide le rendu |
| `architecture-reviewer` | Revues : ATAM, menaces STRIDE, Well-Architected, RGPD, DORA et NIS2, RGESN ; constats triés et avis |
| `solution-estimator` | Chiffrage de la solution retenue, en confiant frontend et backend à deux experts, et registre des risques |
| `backend-estimator` | Expert du chiffrage backend : lots par ressource, opération, événement, intégration |
| `ui-designer` | UX/UI : maquettes en image reproduites en HTML/CSS, design system, revue UX, lots frontend, audit RGAA |
| `tender-evaluator` | Jury blanc d'une offre : note pondérée des critères du règlement, forces prouvées, points à gagner |
| `product-scout` | Recherche web de logiciels du marché, sans accès aux documents ; lancé par `software-selection` |

## Skills

### Missions et workflows

| Skill | Rôle |
| --- | --- |
| `mission-workspace` | Une mission = un répertoire et un vault ; ouverture, mise à niveau, rangement |
| `decision-log` | État d'un workflow à portes de revue et journal des décisions |
| `agent-handoff` | Contrôle des messages entre agents ; agents et workflows classés pour une demande |
| `check-prerequisites` | Outils locaux manquants et comment les installer ; préparation hors ligne |

### Documents

| Skill | Rôle |
| --- | --- |
| `doc-to-markdown` | PDF, Office, images, vidéo et audio vers Markdown, en local |
| `markdown-to-obsidian` | Markdown vers Obsidian ; contrôle et requête du vault de la mission |
| `meeting-notes` | Compte rendu de réunion : décisions, actions, questions, exigences entendues |

### Schémas

| Skill | Rôle |
| --- | --- |
| `diagram-brief` | Choix du format de schéma selon le public et la destination |
| `drawio-diagram` | Schémas draw.io depuis une description courte, et leurs exports |
| `excalidraw-diagram` | Schémas Excalidraw au style dessiné à la main, pour un public non technique |
| `mermaid-diagram` | Schémas Mermaid dans le Markdown |
| `c4-architecture` | Modèle C4 (contexte, conteneurs, composants) avec LikeC4 |
| `process-diagram` | Processus métier en couloirs par acteur (BPMN) |
| `urbanization-map` | Plan d'occupation des sols du SI (POS) |
| `cloud-architecture` | Architectures AWS, Azure, GCP, Kubernetes aux icônes officielles |
| `diagram-export` | Exports PNG, SVG ou PDF pour Office et Confluence |

### Exigences et conception

| Skill | Rôle |
| --- | --- |
| `sector-reference` | Référentiel d'un secteur (transport de voyageurs fourni) : vocabulaire, questions oubliées, textes, pointes de charge |
| `requirements-catalog` | Catalogue des exigences, chaque exigence citée dans sa source |
| `capacity-sizing` | Dimensionnement : débits, instances, stockage, réseau |
| `domain-design` | Domaines et contextes bornés (DDD), monolithe modulaire ou microservices |
| `architecture-options` | 2 ou 3 options notées et comparées, ADR de la décision |
| `ai-solution` | Solution à base d'IA générative : approche, évaluation, garde-fous, déploiement du modèle, coût de run avec grille d'hypothèses |
| `software-selection` | Choix de progiciel : présélection sourcée, adéquation prouvée, coût complet, dépendance à l'éditeur, acheter ou développer |
| `data-model` | Modèle de données, dictionnaire et DDL PostgreSQL |
| `data-migration` | Reprise des données : correspondance champ à champ, contrôles, répétitions, bascule et retour arrière |
| `api-contract` | Contrats d'interface OpenAPI et AsyncAPI |
| `access-matrix` | Matrice des droits : rôles, périmètres, séparation des tâches, tests d'accès |
| `landscape-diagnosis` | Urbanisation du SI entier : doublons, fonctions non couvertes, obsolescence, données de référence, couplage ; cible comparée palier par palier |
| `migration-assessment` | Évaluation 6R d'un portefeuille d'applications pour une migration |
| `transition-roadmap` | Feuille de route de transition, chemin critique, Gantt ; conduite du changement |

### Revues

| Skill | Rôle |
| --- | --- |
| `architecture-review` | Revue d'architecture à la manière d'ATAM, code comparé à l'architecture |
| `threat-model` | Modèle de menaces STRIDE d'une architecture cloud |
| `well-architected-review` | Revue Well-Architected AWS, Azure, Google Cloud |
| `data-protection` | RGPD : registre des traitements et analyse d'impact (AIPD) |
| `ecodesign-review` | Écoconception RGESN 2024 : déclaration, plan d'actions, empreinte carbone des options |
| `component-lifecycle` | Obsolescence, vulnérabilités connues et SBOM des composants, sans envoyer leur liste |
| `regulatory-compliance` | Conformité DORA, NIS2, Data Act, Cyber Resilience Act, accessibilité, PCI DSS : obligations, preuves, couverture, plan d'actions |

### Chiffrage

| Skill | Rôle |
| --- | --- |
| `solution-estimate` | Charge, planning de charge, coût IA du développement, fourchettes, scénarios de solution comparés |
| `cloud-cost` | Coût de fonctionnement cloud mensuel des options |
| `risk-register` | Registre des risques chiffrés, matrice et provision pour risques du chiffrage |

### Avant-vente et livrables

| Skill | Rôle |
| --- | --- |
| `tender-response` | Appel d'offres : dépouillement, conformité, mémoire technique, contrôle de l'offre avant envoi |
| `architecture-dossier` | Dossier d'architecture technique (DAT) assemblé depuis les livrables validés |
| `architecture-deck` | Présentation du dossier d'architecture, rendue en PowerPoint |
| `operations-dossier` | Dossier d'exploitation (DEX) : engagements, supervision, sauvegardes ; plan de réversibilité |
| `test-plan` | Plan de recette tiré des exigences, couverture contrôlée |
| `spec-pack` | Spécifications autonomes pour le développement assisté par IA |
| `markdown-publish` | Markdown vers Word, HTML, XWiki ou PowerPoint |

### Maquettes

| Skill | Rôle |
| --- | --- |
| `mockup-to-html` | Maquettes d'écrans en image reproduites en HTML/CSS et comparées |
| `design-system` | Design system : tokens, contrastes WCAG, styleguide |
| `accessibility-audit` | Audit RGAA 4.1.2 de pages existantes : contrôles automatiques locaux, grille des 106 critères, taux, déclaration d'accessibilité et plan d'actions |

## Skills et agents externes

Voir [les skills et agents installés à part](skills-externes.md).
