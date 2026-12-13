# myskills

Plugin de skills et d'agents pour l'ingénierie logicielle, utilisable dans
**GitHub Copilot**, **Claude Code**, **Kiro**, **OpenCode** et **Hermes** :

- **Extraction documentaire** : PDF, DOCX, PPTX, XLSX, images vers Markdown ou
  Obsidian.
- **Schémas** : draw.io, Excalidraw, C4, Mermaid, plan d'occupation des sols du SI, adaptés à un public
  technique ou non, pour Markdown, Office et Confluence.
- **Publication** : Markdown vers Word, HTML ou XWiki, schémas compris.
- **Des documents à l'architecture** : exigences fonctionnelles et non
  fonctionnelles tracées jusqu'aux sources, 2 ou 3 architectures comparées,
  schémas, avec une revue humaine à chaque étape, un journal des décisions et
  une mémoire partagée dans le vault Obsidian.
- **Avant-vente** : une mission par répertoire, dépouillement de l'appel
  d'offres, matrice de conformité, chiffrage, registre des hypothèses et
  questions au client, mémoire technique dans l'ordre des critères de
  notation.
- **Maquettes et design system** : maquettes d'écrans en image reproduites
  en HTML/CSS accessible (ou Bootstrap, React MUI ou Ant Design, Vue Vuetify, Angular Material), rendues en
  local et comparées à la maquette ; design system tiré des maquettes
  (tokens, contrastes WCAG, styleguide) ; découpage en composants et
  chiffrage frontend.


Tout se passe en local : aucun document ne part ailleurs que vers le modèle
de votre outil. Les scripts font le travail mécanique (conversion, mise en
page, rendu, contrôles) ; le modèle ne décide que ce qui demande du jugement.

## Installer

| Outil | Commande |
| --- | --- |
| GitHub Copilot CLI | `copilot plugin marketplace add RenaudVanhille/myskills` puis `copilot plugin install myskills@myskills` |
| Claude Code | `/plugin marketplace add RenaudVanhille/myskills` puis `/plugin install myskills@myskills` |
| Kiro | Panneau Powers > Add Custom Power > Import power from GitHub > `https://github.com/RenaudVanhille/myskills` (skills uniquement) |
| OpenCode | Pas d'installation native : `uv run scripts/install.py --tools opencode [--global]` |
| Agents Kiro | Les powers ne transportent pas d'agents : `uv run scripts/install.py --tools kiro [--global]` |
| Hermes | Skills : `hermes skills tap add RenaudVanhille/myskills` puis `hermes skills install RenaudVanhille/myskills/skills/<skill>`. Tout, agents compris : `uv run scripts/install.py --tools hermes [--global]` |

Le dépôt est privé : pour installer ou mettre à jour les cinq outils d'un
coup (`install.py sync`), avec une archive ZIP, un jeton, un clone ou gh,
voir [Installer](docs/demarrer/installer.md). Ce qu'il faut sur le poste
selon l'usage : [Prérequis](docs/demarrer/prerequis.md).

## Par où commencer

| Vous… | Commencez par |
| --- | --- |
| découvrez myskills | [Votre première mission](docs/demarrer/premiere-mission.md), une avant-vente pas à pas |
| menez une mission | [Mener une mission](docs/utiliser/missions.md) et [les workflows](docs/workflows/README.md) |
| travaillez depuis le hub, sans rien installer | [Guide de l'utilisateur du hub](deploy/remote-mission/docs/utilisation/README.md) |
| contribuez | [CONTRIBUTING.md](CONTRIBUTING.md) |

Toute la documentation, rangée par besoin : [docs/](docs/README.md).

## En bref

- Un **agent d'orientation** lit votre demande, ouvre la mission et lance
  l'agent ou le workflow qui convient.
- Un **workflow** est une suite d'étapes avec une revue humaine à chaque
  porte et un journal des décisions, livré pour l'avant-vente, la revue, le
  cadrage, la migration cloud et d'autres.
- Le **vault Obsidian** de la mission sert de mémoire partagée entre les
  étapes, les agents et vous.
- Chaque skill et chaque agent a un **contrat JSON** qui fait foi ; chaque
  entrée et chaque sortie est validée.
- Un **niveau** (simple, moyen, complexe) choisit le modèle de chaque action,
  pour limiter le coût.

Les règles que suit tout skill et tout agent sont dans
[AGENTS.md](AGENTS.md).

## Licence

[MIT](LICENSE)
