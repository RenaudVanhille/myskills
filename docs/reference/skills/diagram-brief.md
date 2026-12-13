<!-- Fichier généré par scripts/build.py depuis skills/diagram-brief/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `diagram-brief`

[Tous les agents et skills](../README.md)

Choix du format de schéma (Mermaid, draw.io, Excalidraw, C4, POS, cloud) selon le public, la destination (Markdown, Obsidian, Word, PowerPoint, Confluence) et le type de schéma : décision courte en JSON validée par script, qui rend le format, le skill et la livraison. À utiliser avant de produire un schéma.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Contexte du schéma : description, code, ADR, Markdown ou image
- La décision courte en JSON : public, destination, type, message principal, 3 à 7 éléments

## Sorties

- La décision complète (format, skill, vue cloud, livraison, raison) dans le rapport, et en JSON avec --out pour le skill de dessin ou un autre agent

## Scripts

### `brief.py`

Valide la décision courte et applique la grille de choix (public avant destination, format modifiable là où le schéma vivra) : format, skill, vue cloud, livraison selon la destination et raison du choix.

```text
uv run scripts/brief.py BRIEF.json [--out DECISION.json] | --json '{...}' | --schema
```

| Option | Effet |
| --- | --- |
| `BRIEF.json` | décision courte (public, destination, type, message, éléments) |
| `--json` | la décision courte en JSON sur une ligne, au lieu d'un fichier |
| `--out` | écrit la décision complète dans ce fichier JSON |
| `--schema` | affiche le schéma JSON de la décision courte sur une ligne, puis s'arrête |

Codes de sortie : 0 décision rendue (avertissement si le nombre d'éléments sort de 3 à 7) ; 1 décision courte invalide ou illisible ; aucun fichier écrit.

## Liens avec les autres skills et agents

- Passe la main à [`mermaid-diagram`](mermaid-diagram.md) : séquence, états, classes, données, ou flux simple dans un dépôt ou Obsidian.
- Passe la main à [`drawio-diagram`](drawio-diagram.md) : public technique, Word, PowerPoint ou Confluence, mise en page précise.
- Passe la main à [`excalidraw-diagram`](excalidraw-diagram.md) : public non technique, atelier, vue d'ensemble.
- Passe la main à [`c4-architecture`](c4-architecture.md) : architecture logicielle à plusieurs vues ou niveaux.
- Passe la main à [`urbanization-map`](urbanization-map.md) : cartographie fonctionnelle du SI, plan d'occupation des sols (urbanisation).
- Passe la main à [`process-diagram`](process-diagram.md) : processus métier : qui fait quoi, décisions, passages de main (kind processus).
- Passe la main à [`cloud-architecture`](cloud-architecture.md) : architecture cloud (AWS, Azure, GCP, Kubernetes), réseau, PRA ou pipeline.
- Passe la main à [`threat-model`](threat-model.md) : modèle de menaces STRIDE d'un schéma cloud (type menaces).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **brief** : Décision courte validée puis grille appliquée : séquence en Mermaid, public non technique en Excalidraw malgré la destination, vue cloud ; décision invalide refusée sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/diagram-brief/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/diagram-brief/contract.json)
