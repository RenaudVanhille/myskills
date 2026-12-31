<!-- Fichier généré par scripts/build.py depuis skills/agent-handoff/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `agent-handoff`

[Tous les agents et skills](../README.md)

Valide un message de passage entre agents ou le rapport final d'un agent (JSON Schema, fichiers cités présents) et le note au journal d'un workflow ; donne la liste compacte des agents et workflows classés pour une demande. À utiliser par tout agent avant de passer la main à un autre ou de rendre son rapport final, et pour choisir par où commencer.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Dossier de travail, ou dossier d'un workflow (workflow.json)
- Un message de passage (shared/schemas/handoff.schema.json) ou un rapport final d'agent (shared/schemas/agent-report.schema.json), en JSON
- Pour le routage : la demande de l'utilisateur et les fichiers fournis (route.py)

## Sorties

- Aucun fichier ; dans un dossier de workflow, une entrée « passage » ou « rapport » au journal (workflow.json, journal.md)

## Scripts

### `check_message.py`

Valide un message de passage ou un rapport final d'agent contre son schéma, vérifie que chaque fichier cité existe et, dans un dossier de workflow, le note au journal (skill decision-log).

```text
uv run scripts/check_message.py handoff|report DOSSIER --json '{...}' | --file MESSAGE.json
```

| Option | Effet |
| --- | --- |
| `handoff|report` | message de passage ou rapport final |
| `DOSSIER` | dossier de travail ; les fichiers cités y sont cherchés s'ils ne sont pas absolus |
| `--json` | message en JSON sur une ligne |
| `--file` | message dans un fichier JSON |

Codes de sortie : 0 message conforme, fichiers présents (et tracé au journal s'il y a un workflow) ; 1 message illisible, non conforme à son schéma ou fichier cité introuvable.

### `route.py`

Donne la liste compacte des agents et workflows depuis le catalogue de routage généré par build.py, classée par les mots partagés avec la demande et les extensions des fichiers fournis, avec à part les skills les plus proches et l'agent qui mène chacun seul ; le score est un indice, le choix revient à l'agent orientation ; chaque workflow porte la nature de mission qui l'ouvre ; dans une mission (mission.json), donne sa nature, ses workflows et son vault, et met ses workflows devant.

```text
uv run scripts/route.py --query "TEXTE" [--files F1 F2...] [--kind agents|workflows|skills|all] [--top N] | --list [--kind ...]
```

| Option | Effet |
| --- | --- |
| `--query` | la demande de l'utilisateur, telle quelle |
| `--files` | fichiers fournis avec la demande (leurs extensions orientent le classement) |
| `--kind` | candidats : agents et workflows par défaut, avec les skills les plus proches à part ; skills, ou all |
| `--top` | nombre de candidats rendus (défaut : tous) |
| `--list` | tous les candidats, sans classement |

Codes de sortie : 0 liste rendue (avertissement si aucun mot commun ou égalité en tête) ; 1 ni --query ni --list, ou catalogue de routage illisible.

## Liens avec les autres skills et agents

- Utilise [`decision-log`](decision-log.md) (`journal.py`, facultatif) : noter le message au journal d'un workflow.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Utilise [`mission-workspace`](mission-workspace.md) (`mission.py`, facultatif) : savoir si la mission est dans un ancien format (upgrade à blanc), pour la mettre à niveau.
- Passe la main à `utilisateur` : l'outil ne permet pas d'appeler l'agent visé : lui donner le message et l'agent à lancer.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **routage** : Catalogue de routage généré par build.py : candidats classés pour une demande (schéma, code d'infrastructure), liste complète, demande absente refusée.
- **passage-agents** : Message de passage et rapport final validés hors workflow, puis notés au journal dans un dossier de workflow ; champ faux refusé avec les valeurs permises.
- **routage-skills** : Demandes qui tiennent en un livrable : le bon skill en tête de skills, avec l'agent qui le mène seul ; nature de mission donnée avec chaque workflow. Toute demande mal routée vers un skill s'ajoute ici.
- **routage-reference** : Jeu de demandes de référence : chaque demande courante (une à trois par agent et par workflow) place le bon candidat en tête du classement par mots ; deux réponses admises quand l'agent seul et le workflow conviennent tous deux, ou à égalité. Toute demande mal routée s'ajoute ici.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/agent-handoff/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/agent-handoff/contract.json)
