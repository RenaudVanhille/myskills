<!-- Fichier généré par scripts/build.py depuis skills/c4-architecture/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `c4-architecture`

[Tous les agents et skills](../README.md)

Modélise une architecture logicielle selon le modèle C4 (contexte, conteneurs, composants) avec LikeC4, valide le modèle et exporte une image par vue. À utiliser pour les schémas d'architecture.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief
- Code, configuration ou description de l'architecture ; pour un existant, le graphe du code de graphify (graph.json)
- Description JSON du modèle (c4_build.py --schema), ou options.json d'architecture-options et l'option retenue

## Sorties

- Dossier LikeC4 : specification.c4 et model.c4
- Un PNG par vue (après export)

## Scripts

### `c4_build.py`

Écrit le modèle LikeC4 (model.c4, specification.c4 de la charte) à partir d'une description JSON courte ou d'une option d'architecture-options, puis le vérifie : identifiants uniques, relations vers des éléments connus (avec la valeur proche), imbrication C4, vues de 20 éléments au plus, likec4 validate s'il est installé ; avec --draft graph.json, le brouillon de la description d'un existant tiré du graphe du code (graphify).

```text
uv run scripts/c4_build.py MODELE.json [--out-dir DOSSIER] [--export png|svg] | --from-options options.json --option ID [--out-dir DOSSIER] [--export png|svg] | MODELE.json --draft graph.json [--title TITRE] | --schema
```

| Option | Effet |
| --- | --- |
| `MODELE.json` | description du modèle : title, elements (imbriqués), relations, views |
| `--from-options` | options.json d'architecture-options, au lieu de MODELE.json |
| `--option` | identifiant de l'option, avec --from-options |
| `--out-dir` | dossier LikeC4 (défaut : &lt;nom&gt;-c4 ou option-&lt;id&gt;-c4 à côté de l'entrée) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--export` | exporte aussi l'image (diagram-export) dans le même appel : rapport export, une erreur si l'export échoue |
| `--draft` | graphe du code produit par graphify (graph.json, analyse locale) : écrit le brouillon de MODELE.json d'un existant (un conteneur par dossier de premier niveau, dépendances extraites entre dossiers), puis s'arrête ; refuse de réécrire une description |
| `--title` | avec --draft : nom du système (défaut : nom du dossier analysé) |

Codes de sortie : 0 modèle écrit et vérifié (avertissements possibles) ; 1 description invalide, référence inconnue, imbrication interdite ou erreur de likec4 validate ; aucun fichier sauf dans ce dernier cas.

## Liens avec les autres skills et agents

- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : --from-options : valider options.json contre son schéma et reprendre une option.
- Utilise [`diagram-export`](diagram-export.md) (`export.py`, facultatif) : --export : rendre l'image dans le même appel que la construction.
- Passe la main à [`diagram-export`](diagram-export.md) : valider le modèle et exporter les vues.
- Passe la main à [`excalidraw-diagram`](excalidraw-diagram.md) : une vue est destinée à un public non technique.
- Passe la main à `graphify` : C4 d'un existant sans graphe du code : graphify extract &lt;dossier&gt; --code-only (analyse locale) produit graphify-out/graph.json, que --draft lit.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **c4-modele** : Modèle LikeC4 écrit par script à partir d'une description courte : imbrication, chemins pointés des relations, relation asynchrone et technologie, vues contexte, conteneurs et composants ; puis depuis une option d'architecture-options (--from-options).
- **c4-erreurs** : Description refusée avec le chemin et la valeur proche ; imbrication C4 interdite et relation vers un élément inconnu ; aucun fichier produit.
- **c4-existant** : Brouillon C4 d'un existant tiré du graphe graphify : un conteneur par dossier sous src/, technologie par extension, dépendances extraites entre dossiers ; construit ensuite sans --draft ; description existante et graphe illisible refusés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/c4-architecture/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/c4-architecture/contract.json)
