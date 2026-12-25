<!-- Fichier généré par scripts/build.py depuis skills/urbanization-map/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `urbanization-map`

[Tous les agents et skills](../README.md)

Dessine le plan d'occupation des sols (POS) d'un système d'information, ou carte d'urbanisation : zones, quartiers, îlots et applications rangées dedans, colorées par statut, en draw.io et PNG. Fait aussi la carte des capacités TOGAF (Business Capability Map) avec les applications posées dessus. À utiliser pour une cartographie fonctionnelle du SI, technique ou pour la direction, à partir d'une liste ou d'un inventaire CSV.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief : public et destination
- Description JSON du plan : title, audience, detail, vocabulary, zones (quartiers, ilots, apps) ; ou inventaire CSV, ou note Markdown avec son tableau (zone, quartier, ilot, application, statut)
- Pour pos_impact.py : le POS existant et des options d'architecture avec leur placement (options.json d'architecture-options)

## Sorties

- &lt;sujet&gt;.drawio en XML clair, à côté de sa description &lt;sujet&gt;.json ou de l'inventaire .csv
- Après export : &lt;sujet&gt;.drawio.png (une image par page), .svg ou .pdf
- Avec pos_impact.py : schemas/pos-option-&lt;id&gt;.json, le POS cible de chaque option, à construire avec pos_build.py

## Scripts

### `pos_build.py`

Construit le plan d'occupation des sols en draw.io (mise en page, styles de la charte, titre, légende, pages de zoom), puis le vérifie avec check_drawio.py du skill drawio-diagram s'il est installé.

```text
uv run scripts/pos_build.py SUJET.json|SUJET.csv|SUJET.md [--out SUJET.drawio] [--title TITRE] [--audience technique|"non technique"] [--detail zone|quartier|ilot|application] [--zoom] [--vocabulary pos|togaf] | --schema
```

| Option | Effet |
| --- | --- |
| `SUJET.json|SUJET.csv|SUJET.md` | description du plan ou inventaire des applications |
| `--out` | fichier .drawio (défaut : même nom) |
| `--title` | titre, prioritaire sur celui de la description |
| `--audience` | technique (défaut) ou non technique |
| `--detail` | niveau le plus fin affiché (défaut : application en technique, quartier en non technique) |
| `--zoom` | ajoute une page par zone, au niveau des applications |
| `--vocabulary` | pos (défaut) ou togaf : légende en capacités de niveau 1 à 3, zones empilées dans l'ordre donné |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 plan produit sans erreur ; 1 description illisible ou erreur.

### `pos_impact.py`

Situe des options d'architecture dans le POS existant : vérifie le placement de chaque option (noms connus du POS, zone et quartier d'une nouvelle application), compte créations, évolutions, remplacements, réutilisations, redondances et flux entre zones, puis écrit le POS cible de chaque option pour pos_build.py. Lit le POS en JSON, CSV ou note Markdown, ou dans le vault du workflow (vault:&lt;chemin&gt;). Sert aussi de module à options_build.py.

```text
uv run scripts/pos_impact.py OPTIONS.json [--out-dir DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `OPTIONS.json` | description avec pos et options (id, name, components, flows, placement) : options.json d'architecture-options convient tel quel |
| `--out-dir` | dossier des POS cibles pos-option-&lt;id&gt;.json (défaut : schemas/ à côté du .json) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 impacts calculés et POS cibles écrits (avertissements possibles : redondance, option sans placement) ; 1 description invalide, POS illisible ou vide, application ou quartier inconnu du POS ; aucun fichier écrit.

## Liens avec les autres skills et agents

- Utilise [`drawio-diagram`](drawio-diagram.md) (`check_drawio.py`, facultatif) : vérifier le .drawio produit.
- Passe la main à [`diagram-export`](diagram-export.md) : exporter et relire l'image.
- Passe la main à [`drawio-diagram`](drawio-diagram.md) : retoucher le .drawio à la main, ou dessiner les flux entre applications (cartographie applicative).
- Passe la main à [`landscape-diagnosis`](landscape-diagnosis.md) : chercher les doublons, l'obsolescence, les données sans source de vérité et le couplage du SI, ou préparer sa cible.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **pos-impact** : Options situées dans le POS existant : impacts comptés, redondance signalée, POS cibles écrits et constructibles ; placements faux refusés sans fichier ; POS du vault trouvé depuis donnees/options.json, journal à la racine.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/urbanization-map/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/urbanization-map/contract.json)
