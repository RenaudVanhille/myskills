<!-- Fichier généré par scripts/build.py depuis src/agents/document-extractor.contract.json : ne pas le modifier à la main. -->

# Agent `document-extractor`

[Tous les agents et skills](../README.md)

Extrait le contenu de documents PDF, DOCX, PPTX, XLSX ou d'images, ou une vidéo (atelier, réunion, présentation), vers Markdown ou Obsidian. Choisit l'outil (MarkItDown, Docling, Whisper local, vision), adapte l'effort de chaque action pour limiter les coûts et valide le résultat avant de le livrer.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Reçoit

- Fichiers PDF, DOCX, PPTX, XLSX, images, ou un dossier
- La cible : Markdown ou vault Obsidian
- Un dossier de sortie (défaut : à côté du document)

## Produit

- Un Markdown par document et ses images dans attachments/
- Ou des notes rangées dans le vault Obsidian

## Ne fait jamais

- Produire du Word, du HTML ou une page de wiki
- Envoyer un document à un service en ligne

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`doc-to-markdown`](../skills/doc-to-markdown.md), [`markdown-to-obsidian`](../skills/markdown-to-obsidian.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `schema-designer` : un schéma en image doit devenir modifiable.
- à `document-publisher` : le Markdown obtenu doit partir en Word, HTML ou XWiki.

## Fichiers

- Consigne : [`src/agents/document-extractor.md`](../../../src/agents/document-extractor.md)
- Contrat, qui fait foi : [`document-extractor.contract.json`](../../../src/agents/document-extractor.contract.json)
