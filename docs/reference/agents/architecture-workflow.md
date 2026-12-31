<!-- Fichier généré par scripts/build.py depuis src/agents/architecture-workflow.contract.json : ne pas le modifier à la main. -->

# Agent `architecture-workflow`

[Tous les agents et skills](../README.md)

Déroule un workflow prédictible décrit en JSON, par défaut des documents d'un projet jusqu'à l'architecture : conversion des documents, catalogue des exigences avec sources, 2 ou 3 options comparées, schémas, puis au choix revue, chiffrage et dossier d'architecture technique. Suit aussi les autres workflows livrés (avant-vente, cadrage, migration, rétro-documentation, évolution, restitution...). S'arrête après chaque étape pour la revue de l'utilisateur et trace chaque choix et décision dans un journal.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Reçoit

- Un dossier de projet : documents/ (cahiers des charges, comptes rendus, spécifications en PDF, Office, Markdown ou images), ou le dossier d'une mission (mission.json, skill mission-workspace) avec son vault, ses documents et ses dépôts
- Le workflow à suivre (architecture par défaut, ou une définition de skills/decision-log/workflows/) et ce que son champ ask demande (vault Obsidian, POS du SI...)
- À chaque porte de revue, la réponse de l'utilisateur : validation ou retour
- Ou un skill seul, hors workflow (skill : &lt;nom&gt; dans constraints)

## Produit

- Les livrables de chaque étape de la définition, contrôlés par ses checks (par défaut : sources/*.md, catalogue d'exigences, 2 ou 3 options et la décision, schémas, puis au choix revue, chiffrage et dossier d'architecture technique)
- workflow.json et journal.md : état des étapes, choix, questions, retours et validations
- Dans le vault Obsidian, mémoire partagée : les notes de chaque étape et une note d'index, reliées par des wikilinks

## Ne fait jamais

- Démarrer une étape avant la validation explicite, par l'utilisateur, de celles dont elle dépend (ou son renoncement à une étape facultative), sauf en mode hypothèses choisi par lui (validation provisoire)
- Valider une étape à la place de l'utilisateur (une validation provisoire du mode hypothèses n'est pas une validation : elle attend sa revue des hypothèses)
- Modifier les documents d'origine de documents/
- Écrire workflow.json, journal.md, les catalogues Markdown ou le XML draw.io à la main

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`mission-workspace`](../skills/mission-workspace.md), [`decision-log`](../skills/decision-log.md), [`agent-handoff`](../skills/agent-handoff.md), [`doc-to-markdown`](../skills/doc-to-markdown.md), [`markdown-to-obsidian`](../skills/markdown-to-obsidian.md), [`requirements-catalog`](../skills/requirements-catalog.md), [`architecture-options`](../skills/architecture-options.md), [`urbanization-map`](../skills/urbanization-map.md), [`well-architected-review`](../skills/well-architected-review.md), [`drawio-diagram`](../skills/drawio-diagram.md), [`cloud-architecture`](../skills/cloud-architecture.md), [`diagram-export`](../skills/diagram-export.md), [`architecture-deck`](../skills/architecture-deck.md), [`threat-model`](../skills/threat-model.md), [`architecture-review`](../skills/architecture-review.md), [`solution-estimate`](../skills/solution-estimate.md), [`cloud-cost`](../skills/cloud-cost.md), [`architecture-dossier`](../skills/architecture-dossier.md), [`tender-response`](../skills/tender-response.md), [`data-protection`](../skills/data-protection.md), [`migration-assessment`](../skills/migration-assessment.md), [`transition-roadmap`](../skills/transition-roadmap.md), [`api-contract`](../skills/api-contract.md), [`mockup-to-html`](../skills/mockup-to-html.md), [`design-system`](../skills/design-system.md), [`meeting-notes`](../skills/meeting-notes.md), [`data-model`](../skills/data-model.md), [`domain-design`](../skills/domain-design.md), [`capacity-sizing`](../skills/capacity-sizing.md), [`test-plan`](../skills/test-plan.md), [`mermaid-diagram`](../skills/mermaid-diagram.md), [`diagram-brief`](../skills/diagram-brief.md), [`excalidraw-diagram`](../skills/excalidraw-diagram.md), [`c4-architecture`](../skills/c4-architecture.md), [`process-diagram`](../skills/process-diagram.md), [`operations-dossier`](../skills/operations-dossier.md), [`spec-pack`](../skills/spec-pack.md), [`risk-register`](../skills/risk-register.md), [`ecodesign-review`](../skills/ecodesign-review.md), [`regulatory-compliance`](../skills/regulatory-compliance.md), [`sector-reference`](../skills/sector-reference.md), [`software-selection`](../skills/software-selection.md), [`data-migration`](../skills/data-migration.md), [`ai-solution`](../skills/ai-solution.md), [`access-matrix`](../skills/access-matrix.md), [`component-lifecycle`](../skills/component-lifecycle.md), [`landscape-diagnosis`](../skills/landscape-diagnosis.md)

## Passe la main

- à `document-extractor` : des documents demandent une transcription par vision page à page (scans, schémas en image) en lot.
- à `schema-designer` : l'utilisateur veut pour l'option retenue un schéma C4, cloud aux icônes officielles ou réseau.
- à `document-publisher` : le dossier d'architecture doit être livré en Word, HTML, XWiki ou présenté en PowerPoint.
- à `architecture-reviewer` : une revue d'architecture, un modèle de menaces, une revue Well-Architected, RGESN ou réglementaire est demandé, à une étape ou pour l'option retenue.
- à `solution-estimator` : l'utilisateur veut le chiffrage de l'option retenue, le registre des risques et sa provision, ou plusieurs scénarios chiffrés.
- à `stage-expert` : le rapport de start nomme cet agent dans delegate (étape complexe sans agent spécialisé).
- à `tender-evaluator` : le mémoire technique doit être noté comme par l'acheteur (étape jury).

## Fichiers

- Consigne : [`src/agents/architecture-workflow.md`](../../../src/agents/architecture-workflow.md)
- Contrat, qui fait foi : [`architecture-workflow.contract.json`](../../../src/agents/architecture-workflow.contract.json)
