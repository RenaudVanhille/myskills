# Modèles, coûts et outils autorisés

Pour qui veut savoir quel modèle travaille, combien cela coûte et ce que les
agents ont le droit de faire. Mesurer le coût d'un changement relève de
[la contribution](../contribuer/mesurer-les-couts.md).

## Un niveau, un modèle

Chaque skill, agent et étape de workflow déclare un niveau : **simple**
(commandes, conversions et constructions par script), **moyen** (rédiger une
description JSON, corriger une erreur, intégrer un retour) ou **complexe**
(concevoir et noter des architectures, analyser des menaces, relire un
rendu). [`shared/models.json`](../../shared/models.json) donne le modèle de
chaque niveau par outil :

| Niveau | Classe | Claude Code | Copilot (repli dans l'ordre) | OpenCode, Kiro | Hermes |
| --- | --- | --- | --- | --- | --- |
| simple | léger | `haiku` | Claude Haiku 5.5, GPT-6 Luna | `install.py --models` | session |
| moyen | standard | `sonnet` | Claude Sonnet 5.5, GPT-6.1 Sol | `install.py --models` | session |
| complexe | puissant | `claude-opus-5-5` | Claude Opus 5.5, GPT-6.1 Sol | `install.py --models` | session |

`scripts/build.py` en tire le `model` des agents Claude Code et Copilot et
leur consigne : chaque agent travaille à son niveau, monte d'un niveau si une
action échoue, et ne confie à un sous-agent qu'un lot ou une étape d'un
autre niveau, avec le modèle de ce niveau : dans Claude Code, un agent myskills
se lance sans paramètre `model`, qui remplacerait celui de son fichier. Changer de modèle : modifier
`shared/models.json`, puis `uv run scripts/build.py`. Les identifiants
d'OpenCode (`fournisseur/modèle`) et de Kiro dépendent de l'abonnement : ils
se donnent à l'installation, `uv run scripts/install.py --models
mes-modeles.json` (`{"opencode": {"simple": "anthropic/claude-haiku-4-5",
...}}`) ; sans eux, l'outil garde le modèle de la session.

**Opus 5.5 est fixé exprès.** Dans Claude Code, `opus` désigne Opus 5.6, qui
[exige par défaut la conservation des données](https://code.claude.com/docs/en/zero-data-retention).
Nos agents complexes demandent donc `claude-opus-5-5`. La session elle-même et
les sous-agents sans fichier suivent votre réglage : sans rétention, ajoutez
dans `~/.claude/settings.json` (ou les réglages gérés de l'organisation)

```json
{"model": "claude-opus-5-5", "env": {"ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-5-5"}}
```

Dans Copilot, Opus 5.6 n'est pas demandé non plus.

Les étapes indépendantes d'un workflow (`after` dans sa définition : revue
et chiffrage après les schémas, par exemple) et les analyses d'une même
revue (menaces, Well-Architected, ATAM, AIPD) se mènent en parallèle, chacune
dans un sous-agent du niveau de son travail, avec un contexte court.

**VS Code : un réglage écrit pour vous.** Avec les agents locaux de VS Code, un
sous-agent n'en lance pas d'autre [par défaut](https://code.visualstudio.com/docs/copilot/reference/copilot-settings).
Lancé par `orientation`, `architecture-workflow` ne pourrait donc pas confier
ses étapes complexes à `stage-expert` : il les ferait au modèle standard.
L'ouverture d'une mission, sa mise à niveau et une installation dans un
projet (`--project`) écrivent donc ce réglage dans `.vscode/settings.json`, en
gardant les vôtres ; un `false` déjà posé est respecté. Ouvrez dans VS Code le
dossier de la mission lui-même. Une installation globale ne touche pas à vos
réglages personnels : pour travailler hors mission, ajoutez-y

```json
{"chat.subagents.allowInvocationsFromSubagents": true}
```

## Outils autorisés aux agents

Chaque agent n'a que le strict nécessaire : lecture et écriture de fichiers,
le shell pour les commandes de conversion et d'export, et le lancement d'un
sous-agent (pour les niveaux, plus haut). Aucun accès web : la
conversion reste locale.

Une exception, l'agent `product-scout`, qui cherche des logiciels du marché :
il n'a que le web, ni fichiers ni commandes, et ne reçoit qu'une fiche
générique que vous relisez et où un script a refusé les noms du client. Ses
recherches passent par le moteur de votre outil : celui de Claude dans Claude
Code ; dans OpenCode, un service tiers choisi à la première recherche (Exa,
Firecrawl, Parallel, Tavily, TinyFish...). L'agent cloud de GitHub Copilot n'a
pas l'outil web. Claude Code ajoute aussi à tout sous-agent le dossier courant
et l'état git : l'agent a pour consigne de ne pas s'en servir, et le réglage
`includeGitInstructions` retire l'état git. Il n'est pas installé dans Hermes, qui ne sait pas
l'isoler, ni dans les missions à distance ; `install.py --no-web` l'écarte
ailleurs. Sans lui, la fiche se donne à une personne.

| Outil | Outils de l'agent | Commandes shell |
| --- | --- | --- |
| Claude Code | `Read, Write, Edit, Bash, Skill, Agent` | Toutes (Claude Code ne filtre pas les commandes au niveau de l'agent) |
| GitHub Copilot | `read, edit, execute, agent` | Toutes |
| OpenCode | `read, glob, edit, skill, subagent` + `shell` filtré | Seulement la liste `commands` de l'agent |
| Kiro | `read, write, shell, subagent`, `web` exclu | Liste `commands` approuvée d'office, les autres sur confirmation |
| Hermes | Outils de la session (pas d'agents) | Toutes |

La liste des commandes autorisées se trouve dans le champ `commands` de
chaque agent source (`src/agents/`).
