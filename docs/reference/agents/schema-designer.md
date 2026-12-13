<!-- Fichier généré par scripts/build.py depuis src/agents/schema-designer.contract.json : ne pas le modifier à la main. -->

# Agent `schema-designer`

[Tous les agents et skills](../README.md)

Conçoit des schémas d'ingénierie logicielle. Choisit le format (Mermaid, draw.io, Excalidraw, C4 avec LikeC4) selon le contexte, le public (technique, métier, commerciaux) et la destination, adapte l'effort de chaque action pour limiter les coûts et valide le résultat avant de le livrer.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Reçoit

- Un contexte : description, code, ADR, Markdown ou image d'un schéma existant
- Si possible le public, la destination et le dossier de sortie

## Produit

- La source du schéma : bloc Mermaid, .drawio, .excalidraw et sa description .json (ou l'inventaire .csv d'un POS), ou modèle LikeC4 ; pour un schéma cloud, la matrice des flux et la revue des conventions de schéma (.wa.md)
- Ses exports PNG, SVG ou PDF ; pour Confluence avec draw.io, le .drawio et le .drawio.png

## Ne fait jamais

- Modifier un fichier qu'il n'a pas créé, sauf le schéma à corriger
- Envoyer un schéma à un service en ligne

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`diagram-brief`](../skills/diagram-brief.md), [`mermaid-diagram`](../skills/mermaid-diagram.md), [`drawio-diagram`](../skills/drawio-diagram.md), [`excalidraw-diagram`](../skills/excalidraw-diagram.md), [`c4-architecture`](../skills/c4-architecture.md), [`urbanization-map`](../skills/urbanization-map.md), [`process-diagram`](../skills/process-diagram.md), [`cloud-architecture`](../skills/cloud-architecture.md), [`well-architected-review`](../skills/well-architected-review.md), [`diagram-export`](../skills/diagram-export.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `document-extractor` : le contexte est un document à convertir d'abord (PDF, Office).
- à `document-publisher` : le schéma doit être intégré dans un Word, une page HTML ou XWiki.
- à `architecture-reviewer` : un modèle de menaces STRIDE ou une revue Well-Architected des piliers est demandé pour le schéma cloud.

## Fichiers

- Consigne : [`src/agents/schema-designer.md`](../../../src/agents/schema-designer.md)
- Contrat, qui fait foi : [`schema-designer.contract.json`](../../../src/agents/schema-designer.contract.json)
