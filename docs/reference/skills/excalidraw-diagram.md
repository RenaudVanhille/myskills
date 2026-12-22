<!-- Fichier généré par scripts/build.py depuis skills/excalidraw-diagram/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `excalidraw-diagram`

[Tous les agents et skills](../README.md)

Crée un schéma Excalidraw au style dessiné à la main à partir d'une description simple, le rend en PNG ou SVG et le relit. À utiliser pour les publics non techniques, les ateliers (façon tableau blanc) et les vues d'ensemble.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief
- Description JSON du schéma : title, audience, elements

## Sorties

- &lt;sujet&gt;.excalidraw, à côté de sa description &lt;sujet&gt;.json
- Après export : &lt;sujet&gt;.excalidraw.png ou .svg

## Scripts

### `excalidraw_build.py`

Construit la scène Excalidraw à partir de la description JSON, sans position à donner (même mise en page que drawio_build.py).

```text
uv run scripts/excalidraw_build.py SCHEMA.json [--out SCHEMA.excalidraw] [--export png|svg] | --schema
```

| Option | Effet |
| --- | --- |
| `SCHEMA.json` | description du schéma |
| `--out` | fichier produit (défaut : même nom) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--export` | exporte aussi l'image (diagram-export) dans le même appel : rapport export, une erreur si l'export échoue |

Codes de sortie : 0 scène produite sans erreur ; 1 description illisible ou erreur.

## Liens avec les autres skills et agents

- Utilise [`diagram-export`](diagram-export.md) (`export.py`, facultatif) : --export : rendre l'image dans le même appel que la construction.
- Passe la main à [`diagram-export`](diagram-export.md) : rendre et relire l'image.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/excalidraw-diagram/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/excalidraw-diagram/contract.json)
