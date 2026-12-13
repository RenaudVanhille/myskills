<!-- Fichier généré par scripts/build.py depuis skills/mermaid-diagram/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `mermaid-diagram`

[Tous les agents et skills](../README.md)

Écrit des schémas Mermaid (flux, séquence, états, classes, modèle de données) dans un Markdown ou un fichier .mmd et vérifie qu'ils se rendent. À utiliser pour la documentation dans un dépôt (README, docs/) ou Obsidian.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief
- Contenu à représenter
- Description JSON d'un flowchart ou d'une séquence (mermaid_build.py --schema), ou options.json d'architecture-options et l'option retenue

## Sorties

- Bloc ```mermaid dans un Markdown, ou fichier .mmd

## Scripts

### `mermaid_build.py`

Écrit un diagramme Mermaid (flowchart ou séquence) à partir d'une description JSON courte ou d'une option d'architecture-options : identifiants sûrs, libellés protégés, formes et classDef de la charte, sous-graphes, flèches synchrones ou asynchrones, blocs alt/opt/loop ; vérifie les références (avec la valeur proche) et le nombre de nœuds.

```text
uv run scripts/mermaid_build.py SCHEMA.json [--out SCHEMA.md|.mmd] | --from-options options.json --option ID [--out F] | --schema
```

| Option | Effet |
| --- | --- |
| `SCHEMA.json` | description : title, type (flowchart : nodes, groups, edges ; sequence : participants, messages) |
| `--from-options` | options.json d'architecture-options, au lieu de SCHEMA.json (flowchart de l'option) |
| `--option` | identifiant de l'option, avec --from-options |
| `--out` | fichier .md (bloc mermaid avec titre) ou .mmd (défaut : &lt;nom&gt;.md à côté de l'entrée) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 diagramme écrit (rendu à vérifier avec diagram-export --check) ; 1 description invalide ou référence inconnue ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : --from-options : valider options.json contre son schéma et reprendre une option.
- Passe la main à [`diagram-export`](diagram-export.md) : vérifier le rendu (--check) ou exporter en PNG ou SVG.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **mermaid-script** : Mermaid écrit par script : séquence (boîtes, réponses, asynchrone, bloc alt, note, identifiant réservé end renommé), flowchart (formes et classDef de la charte, sous-graphe, lien sans verbe signalé), flowchart d'une option (--from-options) ; description invalide refusée sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/mermaid-diagram/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/mermaid-diagram/contract.json)
