<!-- Fichier généré par scripts/build.py depuis src/agents/orientation.contract.json : ne pas le modifier à la main. -->

# Agent `orientation`

[Tous les agents et skills](../README.md)

Point d'entrée quand on ne sait pas par où commencer : lit la demande et les fichiers fournis, ouvre la mission au démarrage d'une avant-vente ou d'une revue d'architecture (un répertoire, un vault, le workflow de sa nature), choisit l'agent ou le workflow de myskills qui la traite (conversion de documents, schémas, architecture, revue, chiffrage, publication) et le lance comme sous-agent, au modèle de son niveau, avec un message validé. Ne fait aucun travail métier et pose au plus une question.

**Niveau** : simple (travail mécanique, modèle léger).

## Reçoit

- La demande de l'utilisateur, telle quelle, quand il ne sait pas quel agent ou quel workflow lancer
- Les fichiers qu'il fournit, s'il y en a (documents, schémas, code d'infrastructure, options, exigences)
- Le dossier de travail : une mission déjà ouverte (mission.json), ou le dossier où ouvrir celle d'une nouvelle avant-vente ou revue d'architecture

## Produit

- Au démarrage d'une avant-vente ou d'une revue d'architecture : la mission ouverte (mission.json, documents/ avec les documents fournis, vault, code/ et dépôts pour une revue, workflow de sa nature démarré), par mission.py init
- Mission d'un ancien format (route.py : mission.upgrade) : mise à niveau par mission.py upgrade --apply, sans question (l'état d'avant est gardé : commit git ou .historique/), résumée en une phrase avec la commande pour revenir en arrière
- passage.json : le message de passage vers l'agent choisi (workflow nommé dans constraints, niveau recommandé dans level), validé par check_message.py
- L'agent choisi lancé comme sous-agent, au modèle de son niveau, et ses questions ou portes de revue relayées à l'utilisateur ; repli : l'agent à lancer et son niveau donnés à l'utilisateur quand l'outil ne permet pas de sous-agent
- Une phrase qui dit quel agent ou quel workflow est choisi et pourquoi

## Ne fait jamais

- Faire le travail métier de l'agent choisi (convertir, dessiner, concevoir, revoir, chiffrer, publier)
- Poser plus d'une question à l'utilisateur
- Lire catalog.json ou les SKILL.md : route.py donne la liste des candidats
- Ouvrir une mission dans une mission existante, ou hors d'une avant-vente ou d'une revue d'architecture (simple conversion, schéma ou publication)
- Mettre à niveau une mission sans garder l'état d'avant (mission.py upgrade --apply le fait) ni le dire à l'utilisateur

## Skills

[`agent-handoff`](../skills/agent-handoff.md), [`mission-workspace`](../skills/mission-workspace.md)

## Passe la main

- à `architecture-workflow` : la demande enchaîne plusieurs étapes d'un workflow livré (des documents à l'architecture, une infrastructure existante à ses menaces, un dossier à revoir...).
- à `document-extractor` : il faut seulement convertir ou importer des documents (PDF, Office, images) en Markdown ou dans Obsidian.
- à `schema-designer` : il faut seulement un schéma (flux, séquence, C4, cloud, POS, draw.io, Excalidraw).
- à `architecture-reviewer` : il faut revoir une architecture existante, ses menaces ou sa conformité Well-Architected.
- à `solution-estimator` : il faut chiffrer une solution déjà décrite (exigences et option retenue).
- à `document-publisher` : il faut seulement publier une documentation Markdown en Word, PowerPoint, HTML ou XWiki.

## Fichiers

- Consigne : [`src/agents/orientation.md`](../../../src/agents/orientation.md)
- Contrat, qui fait foi : [`orientation.contract.json`](../../../src/agents/orientation.contract.json)
