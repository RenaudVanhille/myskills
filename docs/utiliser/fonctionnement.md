# Comment les agents et les skills travaillent ensemble

Pour qui veut comprendre le trajet d'une demande. Le rôle de chacun est dans
[Agents et skills](agents-et-skills.md).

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
    expert["stage-expert (étapes complexes)"]
    jury["tender-evaluator (jury blanc)"]
    scout["product-scout (web seulement)"]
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
  engine -->|"délègue"| expert
  expert -->|"appelle"| s_archi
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
  s_archi -->|"fiche générique"| scout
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
  class orientation,mission,engine,extractor,designer,reviewer,estimator,publisher,ui,expert,s_import,s_archi,s_schemas,s_revue,s_chiffrage,s_publi,s_ui,jury,backend,scout system
```
