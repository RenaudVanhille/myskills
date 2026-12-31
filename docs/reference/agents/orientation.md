<!-- Fichier généré par scripts/build.py depuis src/agents/orientation.contract.json : ne pas le modifier à la main. -->

# Agent `orientation`

[Tous les agents et skills](../README.md)

Point d'entrée quand on ne sait pas par où commencer : lit la demande et les fichiers fournis, ouvre la mission quand un workflow démarre (un répertoire, un vault, le workflow de sa nature), choisit l'agent, le workflow ou le skill seul de myskills qui la traite (conversion de documents, schémas, architecture, revue, chiffrage, maquettes, publication), dit où en est une mission et le lance comme sous-agent, au modèle de son niveau, avec un message validé. Ne fait aucun travail métier et pose au plus une question.

**Niveau** : simple (travail mécanique, modèle léger).

## Reçoit

- La demande de l'utilisateur, telle quelle, quand il ne sait pas quel agent, workflow ou skill lancer, ou qu'il demande où en est sa mission
- Les fichiers qu'il fournit, s'il y en a (documents, schémas, code d'infrastructure, options, exigences)
- Le dossier de travail : une mission déjà ouverte (mission.json), ou le dossier où ouvrir celle du workflow choisi

## Produit

- Au démarrage d'un workflow qui a sa nature de mission (route.py : nature) : la mission ouverte (mission.json, documents/ avec les documents fournis, vault, dépôts de code, workflow démarré), par mission.py init
- Mission d'un ancien format (route.py : mission.upgrade) : mise à niveau par mission.py upgrade --apply, sans question (l'état d'avant est gardé : commit git ou .historique/), résumée en une phrase avec la commande pour revenir en arrière
- passage.json : le message de passage vers l'agent choisi (workflow ou skill seul et mode hypothèses dans constraints, niveau recommandé dans level), validé par check_message.py
- L'agent choisi lancé comme sous-agent, au modèle de son niveau, et ses questions ou portes de revue relayées à l'utilisateur ; repli : l'agent à lancer et son niveau donnés à l'utilisateur quand l'outil ne permet pas de sous-agent
- Une phrase qui dit quel agent, workflow ou skill est choisi et pourquoi ; à « où en est-on ? », l'état de la mission (mission.py status, journal.md), sans lancer d'agent

## Ne fait jamais

- Faire le travail métier de l'agent choisi (convertir, dessiner, concevoir, revoir, chiffrer, publier)
- Poser plus d'une question à l'utilisateur
- Lire catalog.json ou les SKILL.md : route.py donne la liste des candidats
- Ouvrir une mission dans une mission existante, ou pour un livrable seul (conversion, schéma, publication, skill seul)
- Mettre à niveau une mission sans garder l'état d'avant (mission.py upgrade --apply le fait) ni le dire à l'utilisateur

## Skills

[`agent-handoff`](../skills/agent-handoff.md), [`mission-workspace`](../skills/mission-workspace.md)

## Passe la main

- à `architecture-workflow` : la demande enchaîne plusieurs étapes d'un workflow livré, ou tient en un skill dont route.py le donne pour agent.
- à `document-extractor` : il faut seulement convertir ou importer des documents (PDF, Office, images) en Markdown ou dans Obsidian.
- à `schema-designer` : il faut seulement un schéma (flux, séquence, C4, cloud, POS, draw.io, Excalidraw).
- à `architecture-reviewer` : il faut revoir une architecture existante, ses menaces ou sa conformité Well-Architected.
- à `solution-estimator` : il faut chiffrer une solution déjà décrite (exigences et option retenue).
- à `ui-designer` : il faut des pages HTML, un design system ou une revue UX depuis des maquettes, ou un audit RGAA de pages existantes.
- à `backend-estimator` : il faut seulement chiffrer un backend déjà décrit par ses interfaces.
- à `tender-evaluator` : une offre rédigée est à noter comme le ferait l'acheteur (jury blanc).
- à `stage-expert` : la demande tient en un skill complexe dont route.py le donne pour agent (progiciel, solution IA, domaines, reprise de données...).
- à `document-publisher` : il faut seulement publier une documentation Markdown en Word, PowerPoint, HTML ou XWiki.

## Fichiers

- Consigne : [`src/agents/orientation.md`](../../../src/agents/orientation.md)
- Contrat, qui fait foi : [`orientation.contract.json`](../../../src/agents/orientation.contract.json)
