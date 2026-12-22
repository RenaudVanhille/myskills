<!-- Fichier généré par scripts/build.py depuis skills/drawio-diagram/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `drawio-diagram`

[Tous les agents et skills](../README.md)

Crée (à partir d'une description courte) ou modifie un schéma draw.io (.drawio), le vérifie et l'exporte en PNG, SVG ou PDF modifiables. À utiliser pour les schémas destinés à Word, PowerPoint ou Confluence, ou qui demandent une mise en page précise.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief et description JSON du schéma : title, audience, elements (ou pages)
- Ou un .drawio existant à modifier

## Sorties

- &lt;sujet&gt;.drawio en XML clair, à côté de sa description &lt;sujet&gt;.json
- Après export : &lt;sujet&gt;.drawio.png, .svg ou .pdf
- Depuis un .drawio existant : sa description courte &lt;sujet&gt;.json (drawio_read.py), à éditer puis reconstruire

## Scripts

### `drawio_build.py`

Construit le .drawio aux styles de la charte à partir de la description JSON, sans position à donner (formes placées dans le sens des flèches, sur plusieurs rangées si besoin), puis le vérifie comme check_drawio.py.

```text
uv run scripts/drawio_build.py SUJET.json [--out SUJET.drawio] [--export png|svg] | --schema
```

| Option | Effet |
| --- | --- |
| `SUJET.json` | description du schéma (même format que excalidraw_build.py, plus pages) |
| `--out` | fichier .drawio (défaut : même nom) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--export` | exporte aussi l'image (diagram-export) dans le même appel : rapport export, une erreur si l'export échoue |

Codes de sortie : 0 schéma produit sans erreur ; 1 description illisible ou erreur.

### `check_drawio.py`

Vérifie un fichier draw.io avant export : structure, charte, chevauchements, et lisibilité estimée sans rendu (libellé trop long pour sa forme, flèches qui se croisent, flèche sous une forme, schéma étalé sur une ligne) ; dit s'il faut relire l'image exportée (review_image). Signale un fichier compressé ou écrit sur une seule ligne ; avec --pretty, le réécrit en XML clair et indenté, seulement s'il change.

```text
uv run scripts/check_drawio.py [--pretty] SCHEMA.drawio [...]
```

| Option | Effet |
| --- | --- |
| `--pretty` | réécrit chaque fichier en XML clair et indenté (pages compressées décompressées), comme drawio_build.py, seulement s'il change : un même schéma donne toujours le même fichier |

Codes de sortie : 0 aucune erreur ; 1 au moins un fichier a une erreur.

### `drawio_read.py`

Tire d'un .drawio existant (XML clair ou compressé) la description JSON courte de drawio_build.py : rôle de chaque forme déduit de son style, identifiants, libellés sans HTML et positions (ou grille approchée), flèches avec libellé et style ; vérifie la description contre le schéma de drawio_build.py avant de l'écrire. Le modèle édite cette description au lieu du XML.

```text
uv run scripts/drawio_read.py SCHEMA.drawio [--out SCHEMA.json] [--grid] [--force]
```

| Option | Effet |
| --- | --- |
| `SCHEMA.drawio` | schéma draw.io à reprendre |
| `--out` | description JSON (défaut : SCHEMA.json à côté du .drawio) |
| `--grid` | grille approchée (row, col) au lieu des coordonnées : drawio_build.py refait la mise en page |
| `--force` | remplacer une description existante |

Codes de sortie : 0 description écrite ; 1 fichier illisible, schéma vide, description existante sans --force ou non conforme.

## Liens avec les autres skills et agents

- Utilise [`diagram-export`](diagram-export.md) (`export.py`, facultatif) : --export : rendre l'image dans le même appel que la construction.
- Passe la main à [`diagram-export`](diagram-export.md) : exporter et relire l'image.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **drawio-pretty** : Un .drawio compressé est signalé ; --pretty le réécrit en XML indenté, puis ne le touche plus (même fichier à chaque passage).
- **entrees-invalides** : Chaque script refuse une description non conforme au schéma d'entrée de son contrat, avec le chemin de l'erreur.
- **drawio-reprise** : Reprise d'un .drawio existant : description courte tirée du XML clair ou compressé, rôles déduits des styles, positions ou grille, reconstruction à l'identique ; flèches sans extrémité et icônes de fournisseur signalées, description existante protégée.
- **schemas-sur-une-ligne** : Un schéma ne s'étale pas sur une ligne : grille donnée sur une rangée refaite, éléments sans position placés dans leur zone, groupes cloud sans disposition repliés ; un .drawio étalé est signalé, puis repris par drawio_read.py --grid ; zone inconnue refusée.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/drawio-diagram/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/drawio-diagram/contract.json)
