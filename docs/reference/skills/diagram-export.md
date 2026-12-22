<!-- Fichier généré par scripts/build.py depuis skills/diagram-export/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `diagram-export`

[Tous les agents et skills](../README.md)

Exporte un schéma (draw.io, Mermaid, Excalidraw, LikeC4) en PNG, SVG ou PDF pour Word, PowerPoint, Confluence ou un Markdown, ou vérifie seulement qu'il se rend. À utiliser pour intégrer un schéma dans un document ou valider sa syntaxe, pas pour convertir un document Markdown entier.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Fichiers .drawio, .mmd, .mermaid, .md (blocs mermaid), .excalidraw, .c4 ou dossier LikeC4

## Sorties

- Images à côté de la source ou dans --out : &lt;nom&gt;.drawio.png, &lt;nom&gt;-1.png, &lt;nom&gt;.excalidraw.svg, un PNG par vue LikeC4
- Rien avec --check

## Scripts

### `export.py`

Exporte les schémas en PNG, SVG ou PDF, ou vérifie leur rendu. Mermaid et Excalidraw sont rendus dans un navigateur local avec des bibliothèques à version fixée, vérifiées par leur empreinte ; avec MYSKILLS_OFFLINE=1, rien n'est téléchargé.

```text
uv run scripts/export.py SCHEMA [...] [--format png|svg|pdf] [--scale 2] [--out DOSSIER] [--transparent] [--check]
```

| Option | Effet |
| --- | --- |
| `SCHEMA` | sources à exporter |
| `--format` | png (défaut), svg ou pdf |
| `--scale` | zoom des PNG (défaut 2) |
| `--out` | dossier de sortie |
| `--transparent` | fond transparent |
| `--check` | vérifier sans rien écrire |

Codes de sortie : 0 toutes les sources sont rendues ; 1 au moins une source échoue.

## Liens avec les autres skills et agents

- Passe la main à [`check-prerequisites`](check-prerequisites.md) : un outil de rendu manque (groupe schemas).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **export-drawio-bloque** : draw.io bloqué après un échec de capture (UnknownVizError) : arrêté et relancé aussitôt, abandon avec un message clair après six essais.
- **export-drawio** : Export réel par draw.io Desktop d'un schéma à plusieurs pages : une image par page, toutes différentes, quelle que soit la version de draw.io (numérotation des pages de 0 ou de 1).
- **hors-ligne** : MYSKILLS_OFFLINE=1 et cache vide : aucun téléchargement, erreur qui dit comment préparer la machine.
- **export-rendus** : Navigateur local (MYSKILLS_BROWSER ou Playwright) et téléchargement de Mermaid et Excalidraw au premier lancement.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/diagram-export/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/diagram-export/contract.json)
