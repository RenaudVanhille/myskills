---
name: agent-handoff
description: "Valide un message de passage entre agents ou le rapport final d'un agent (JSON Schema, fichiers cités présents) et le note au journal d'un workflow ; donne la liste compacte des agents et workflows classés pour une demande. À utiliser par tout agent avant de passer la main à un autre ou de rendre son rapport final, et pour choisir par où commencer."
---

# agent-handoff

Tout agent de myskills termine par un **rapport final** et passe la main
par un **message de passage**, en JSON sur une ligne. Avant de les envoyer,
validez-les (chemin `scripts/` relatif au dossier de ce skill) :

```bash
uv run scripts/check_message.py handoff DOSSIER --json '{"agent": "schema-designer", ...}'
uv run scripts/check_message.py report DOSSIER --json '{"agent": "document-extractor", ...}'
```

`DOSSIER` est le dossier de travail : les fichiers cités dans `files` y sont
cherchés. Corrigez jusqu'à zéro erreur (`errors` donne le chemin du champ
fautif, la valeur reçue et les valeurs possibles). Dans le dossier d'un
workflow (`workflow.json`), le message est noté au journal à l'étape
courante (`entry`), sans autre commande.

Les champs des deux messages sont dans la section « Contrat » de chaque
agent ; les schémas qui font foi sont `shared/schemas/handoff.schema.json`
et `shared/schemas/agent-report.schema.json`. Un nouvel agent n'a rien à
changer ici : `scripts/build.py` met à jour la liste des agents permis.

## Choisir l'agent ou le workflow

Quand on ne sait pas qui doit traiter une demande (agent `orientation`) :

```bash
uv run scripts/route.py --query "la demande telle quelle" --files cahier.pdf
```

Le rapport liste les agents et les workflows, une phrase chacun, classés
par les mots qu'ils partagent avec la demande. Le score n'est qu'un indice :
choisissez en lisant les descriptions, sans ouvrir `catalog.json`. Un
workflow (`kind: workflow`) se lance par son agent (`architecture-workflow`)
en donnant son nom dans `constraints` du message de passage
(`"workflow : <nom>"`) ; sa `nature` est celle de la mission à ouvrir. `skills`
donne à part les skills les plus proches : pour une demande qui tient en un
livrable, lancez l'`agent` du skill avec `"skill : <nom>"` dans `constraints`.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : simple (modèle léger).
- **Entrées** : Dossier de travail, ou dossier d'un workflow (workflow.json) ; Un message de passage (shared/schemas/handoff.schema.json) ou un rapport final d'agent (shared/schemas/agent-report.schema.json), en JSON ; Pour le routage : la demande de l'utilisateur et les fichiers fournis (route.py).
- **Sorties** : Aucun fichier ; dans un dossier de workflow, une entrée « passage » ou « rapport » au journal (workflow.json, journal.md).
- **`check_message.py`** : Valide un message de passage ou un rapport final d'agent contre son schéma, vérifie que chaque fichier cité existe et, dans un dossier de workflow, le note au journal (skill decision-log). Rapport JSON (0 succès, 1 erreur).
- **`route.py`** : Donne la liste compacte des agents et workflows depuis le catalogue de routage généré par build.py, classée par les mots partagés avec la demande et les extensions des fichiers fournis, avec à part les skills les plus proches et l'agent qui mène chacun seul ; le score est un indice, le choix revient à l'agent orientation ; chaque workflow porte la nature de mission qui l'ouvre ; dans une mission (mission.json), donne sa nature, ses workflows et son vault, et met ses workflows devant. Rapport JSON (0 succès, 1 erreur).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `decision-log` (`journal.py`, facultatif : sans lui, avertissement) : noter le message au journal d'un workflow.
- **Dépend de** `mission-workspace` (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- **Dépend de** `mission-workspace` (`mission.py`, facultatif : sans lui, avertissement) : savoir si la mission est dans un ancien format (upgrade à blanc), pour la mettre à niveau.
- **Passe la main** à l'utilisateur : l'outil ne permet pas d'appeler l'agent visé : lui donner le message et l'agent à lancer.

