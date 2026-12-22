# Votre première mission

Pour qui découvre myskills : une avant-vente fictive, du dossier vide à la
première étape validée, en dix minutes. Il faut myskills
[installé](installer.md) dans votre outil (Claude Code, Copilot, OpenCode,
Kiro ou Hermes) et uv.

## 1. Vérifier le poste

Demandez à votre outil « vérifie les prérequis de myskills pour lire des
documents », ou lancez le script vous-même (ici, skills installés pour
Claude Code ; pour Copilot, `~/.copilot/skills/`) :

```bash
uv run ~/.claude/skills/check-prerequisites/scripts/doctor.py extraction
```

Le script dit ce qui manque pour lire des documents et donne la commande pour
l'installer ; rien ne s'installe sans vous. Pour les PDF, lancez une fois
`doctor.py extraction --prefetch` (modèles Docling). Le détail par usage est
dans [Prérequis](prerequis.md).

## 2. Préparer un dossier

Créez un dossier vide pour la mission, par exemple `portail-sinistres/`, et
ouvrez-le dans votre outil. Gardez vos documents (cahier des charges,
règlement de consultation, annexes) à portée : vous les déposerez à l'étape
suivante.

## 3. Demander à l'agent `orientation`

Dans la conversation, adressez-vous à l'agent `orientation`, par exemple :

> Utilise l'agent orientation : nouvelle avant-vente « Portail sinistres »
> pour la Mutuelle exemple, réponse attendue le 15 janvier.

L'agent ouvre la mission (`mission.py init`), puis passe la main au moteur de
workflow. Le dossier contient alors :

```text
portail-sinistres/
├── documents/      vos documents, à déposer ici
├── donnees/        fichiers machine des scripts
├── vault/          vault Obsidian de la mission
├── journal.md      où en est le workflow, à lire en premier
├── mission.json
└── workflow.json
```

Déposez vos documents dans `documents/` et dites-le à l'agent.

## 4. Lire `journal.md`

`journal.md` s'ouvre sur « À faire maintenant », puis liste les étapes. Pour
une avant-vente : 30 étapes, dont 23 facultatives que l'agent vous propose
en une seule question, avec son avis, après le go / no-go et les exigences. Extrait au démarrage :

```text
## À faire maintenant

- **Agent** : démarrer « Documents en Markdown »

| N° | Étape                  | Statut  |
| 1  | Documents en Markdown  | à faire |
| 4  | Catalogue des exigences | à faire |
| 10 | Options d'architecture | à faire |
...
```

Un schéma d'avancement suit, par zone : lecture, cadrage, solutioning,
chiffrage, restitution. Le déroulé complet est sur la page
[avant-vente](../workflows/avant-vente.md).

## 5. Relire et valider la première étape

L'agent convertit les documents en Markdown dans `sources/`, les contrôle,
puis s'arrête : l'étape est **en revue**. Relisez les fichiers, puis
répondez dans la conversation :

- « je valide » : l'étape suivante démarre ;
- un retour (« le tableau des tarifs page 12 manque ») : l'étape est reprise,
  puis soumise à nouveau.

Vous pouvez aussi relire et valider dans Obsidian : ouvrez le dossier de la
mission comme vault, voir [Le vault Obsidian](../utiliser/vault-obsidian.md).

## Et ensuite

- [Mener une mission](../utiliser/missions.md) : rangement, reprise dans une
  nouvelle session, mise à niveau après une mise à jour.
- [Les workflows](../workflows/README.md) : lequel choisir selon ce que vous
  avez au départ.
- [Agents et skills](../utiliser/agents-et-skills.md) : qui fait quoi.
