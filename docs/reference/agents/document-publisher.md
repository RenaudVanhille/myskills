<!-- Fichier généré par scripts/build.py depuis src/agents/document-publisher.contract.json : ne pas le modifier à la main. -->

# Agent `document-publisher`

[Tous les agents et skills](../README.md)

Transforme une documentation Markdown ou Obsidian en fichiers à publier : Word prêt à l'emploi, présentation PowerPoint, page HTML autonome ou page XWiki, schémas compris, pour SharePoint, Confluence ou XWiki. Ne publie rien en ligne. Adapte l'effort de chaque action pour limiter les coûts et relit le rendu avant de livrer.

**Niveau** : simple (travail mécanique, modèle léger).

## Reçoit

- Des fichiers Markdown ou des notes Obsidian (et le vault)
- L'outil cible : Word, PowerPoint, SharePoint, Confluence ou XWiki
- Un modèle Word ou un gabarit PowerPoint (.potx), s'il existe

## Produit

- Des fichiers .docx, .html, .xwiki et ses images
- Un .pptx délégué à l'agent externe concepteur-deck, puis vérifié
- En option un PDF

## Ne fait jamais

- Publier en ligne : l'utilisateur importe lui-même les fichiers

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`markdown-publish`](../skills/markdown-publish.md), [`diagram-export`](../skills/diagram-export.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `schema-designer` : un schéma ne s'exporte pas ou doit être corrigé.
- à `document-extractor` : la source n'est pas encore en Markdown (PDF, Office).
- à `concepteur-deck` : une présentation PowerPoint est demandée (agent externe, installé à part).

## Fichiers

- Consigne : [`src/agents/document-publisher.md`](../../../src/agents/document-publisher.md)
- Contrat, qui fait foi : [`document-publisher.contract.json`](../../../src/agents/document-publisher.contract.json)
