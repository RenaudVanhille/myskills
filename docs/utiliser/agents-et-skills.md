# Agents et skills

Pour qui veut savoir qui fait quoi. L'agent `orientation` choisit pour vous :
vous n'avez pas besoin de connaître ces noms pour commencer. La fiche
complète de chaque agent et de chaque skill (entrées, sorties, scripts,
options, exemples) est dans [la référence](../reference/README.md).

## Comment ils travaillent ensemble

L'agent `orientation` reçoit la demande, ouvre la mission et passe la main.
Le moteur `architecture-workflow` suit une définition JSON de workflow et
délègue chaque étape à l'agent spécialisé. Les agents orchestrent et
valident ; les skills font le travail par leurs scripts. Le vault Obsidian
de la mission sert de mémoire partagée.

```mermaid
---
title: "Architecture de myskills"
---
flowchart TD
  subgraph g1["Mission"]
    mission["mission-workspace : une mission = un répertoire"]
    docs[("Documents reçus, dépôts de code")]
    vault[("Vault Obsidian de la mission (ontologie, journal des décisions)")]
  end
  subgraph g2["Agents"]
    engine["architecture-workflow : moteur de workflow"]
    extractor["document-extractor (import)"]
    designer["schema-designer"]
    reviewer["architecture-reviewer"]
    estimator["solution-estimator"]
    backend["backend-estimator"]
    publisher["document-publisher (export)"]
    ui["ui-designer"]
    jury["tender-evaluator (jury blanc)"]
  end
  subgraph g3["Skills"]
    s_import["Import : doc-to-markdown, markdown-to-obsidian"]
    s_archi["Exigences, options, POS, appel d'offres, migration, cadrage"]
    s_schemas["Schémas : draw.io, Mermaid, Excalidraw, C4, cloud, export"]
    s_revue["Revue : ATAM, STRIDE, Well-Architected, RGPD, RGESN, DORA, NIS2"]
    s_chiffrage["Chiffrage : solution-estimate, cloud-cost, risk-register"]
    s_publi["Publication : Word, HTML, XWiki, dossier, deck"]
    s_ui["Maquettes : mockup-to-html, design-system, accessibility-audit"]
  end
  user(["Utilisateur"])
  orientation["orientation : choisit l'agent ou le workflow"]
  workflows[("Définitions de workflows (JSON)")]
  ext["Externes : agent concepteur-deck, skill graphify"]
  user -->|"demande"| orientation
  orientation -->|"ouvre"| mission
  orientation -->|"passe la main"| engine
  orientation -->|"passe la main"| reviewer
  workflows -->|"étapes, contrôles"| engine
  engine -->|"délègue"| extractor
  engine -->|"délègue"| designer
  engine -->|"délègue"| reviewer
  engine -->|"délègue"| estimator
  engine -->|"délègue"| publisher
  orientation -->|"passe la main"| ui
  ui -->|"appelle"| s_ui
  engine -->|"appelle"| s_archi
  extractor -->|"appelle"| s_import
  designer -->|"appelle"| s_schemas
  reviewer -->|"appelle"| s_revue
  estimator -->|"appelle"| s_chiffrage
  estimator -->|"confie le backend"| backend
  estimator -->|"confie le frontend"| ui
  backend -->|"appelle"| s_archi
  publisher -->|"appelle"| s_publi
  orientation -->|"passe la main"| jury
  jury -->|"appelle"| s_archi
  s_import -->|"lit"| docs
  s_archi -->|"écrit"| vault
  s_revue -->|"écrit"| vault
  s_chiffrage -->|"écrit"| vault
  s_import -->|"écrit"| vault
  s_publi -->|"PowerPoint"| ext
  s_revue -->|"analyse du code"| ext
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef person fill:#fef3c7,stroke:#b45309,color:#1f2937
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class docs,workflows,vault db
  class ext external
  class user person
  class orientation,mission,engine,extractor,designer,reviewer,estimator,publisher,ui,s_import,s_archi,s_schemas,s_revue,s_chiffrage,s_publi,s_ui system
```

## Agents

| Agent | Rôle |
| --- | --- |
| `orientation` | Point d'entrée : lit la demande, ouvre la mission, choisit et lance l'agent ou le workflow |
| `architecture-workflow` | Moteur de workflow : suit une définition JSON étape par étape, avec une revue humaine à chaque porte |
| `document-extractor` | Import : PDF, Office, images, vidéos et audio vers Markdown ou Obsidian |
| `document-publisher` | Export : Markdown vers Word, PowerPoint, HTML ou XWiki, rendu relu |
| `schema-designer` | Choisit le bon format de schéma selon le public et la destination, puis valide le rendu |
| `architecture-reviewer` | Revues : ATAM, menaces STRIDE, Well-Architected, RGPD, DORA et NIS2, RGESN ; constats triés et avis |
| `solution-estimator` | Chiffrage de la solution retenue, en confiant frontend et backend à deux experts, et registre des risques |
| `backend-estimator` | Expert du chiffrage backend : lots par ressource, opération, événement, intégration |
| `ui-designer` | UX/UI : maquettes en image reproduites en HTML/CSS, design system, revue UX, lots frontend |
| `tender-evaluator` | Jury blanc d'une offre : note pondérée des critères du règlement, forces prouvées, points à gagner |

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
| `requirements-catalog` | Catalogue des exigences, chaque exigence citée dans sa source |
| `capacity-sizing` | Dimensionnement : débits, instances, stockage, réseau |
| `domain-design` | Domaines et contextes bornés (DDD), monolithe modulaire ou microservices |
| `architecture-options` | 2 ou 3 options notées et comparées, ADR de la décision |
| `data-model` | Modèle de données, dictionnaire et DDL PostgreSQL |
| `api-contract` | Contrats d'interface OpenAPI et AsyncAPI |
| `migration-assessment` | Évaluation 6R d'un portefeuille d'applications pour une migration |
| `transition-roadmap` | Feuille de route de transition, chemin critique, Gantt |

### Revues

| Skill | Rôle |
| --- | --- |
| `architecture-review` | Revue d'architecture à la manière d'ATAM, code comparé à l'architecture |
| `threat-model` | Modèle de menaces STRIDE d'une architecture cloud |
| `well-architected-review` | Revue Well-Architected AWS, Azure, Google Cloud |
| `data-protection` | RGPD : registre des traitements et analyse d'impact (AIPD) |
| `ecodesign-review` | Écoconception RGESN 2024 : déclaration, plan d'actions, empreinte carbone des options |
| `regulatory-compliance` | Conformité DORA et NIS2 : obligations, preuves, couverture, plan d'actions |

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
| `operations-dossier` | Dossier d'exploitation (DEX) : engagements, supervision, sauvegardes |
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

Installés à part et appelés par leur seul contrat d'interface
(`shared/external/<nom>.contract.json`) ; myskills n'en copie pas le code.

| Skill ou agent | Utilisé par | Installation |
| --- | --- | --- |
| agent `concepteur-deck` (powerpoint-skill, Reno), qui rend avec le skill `markdown-to-pptx` | `document-publisher` : `pptx_publish.py` (`markdown-publish`) prépare la demande (mode `convertir` ou `concevoir`), le lui passe, puis `--check` vérifie le `.pptx` et l'état de relecture | `install.sh` / `install.ps1` du projet powerpoint-skill (sans `--no-agents`), ou fichier de l'agent dans `CONCEPTEUR_DECK_AGENT` ; `check-prerequisites` (groupe `publication`) le cherche |
| `graphify` (Graphify Labs, Apache-2.0) | `architecture-review` (`arch_review.py`) : graphe du code, `--code-only` par défaut (analyse locale) ; documents lus, sur demande, par le modèle du harness ou Ollama | `uv tool install graphifyy`, ou chemin de la commande dans `GRAPHIFY_BIN` ; `check-prerequisites` (groupe `revue`) le cherche |

