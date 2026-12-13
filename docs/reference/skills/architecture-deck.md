<!-- Fichier généré par scripts/build.py depuis skills/architecture-deck/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `architecture-deck`

[Tous les agents et skills](../README.md)

Assemble la présentation d'un dossier d'architecture (besoin, exigences, options notées, schémas, décision, couverture) depuis les étapes déjà validées d'un workflow, sans rien rédiger, au format que l'agent externe concepteur-deck convertit en PowerPoint. À utiliser pour présenter un choix d'architecture en PowerPoint à un comité.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Dossier d'un workflow d'architecture aux étapes validées : options.json, exigences.json (et son glossaire), decision.json, PNG des schémas déjà exportés

## Sorties

- presentation.md : présentation du dossier (besoin, options, décision) au format Markdown que l'agent externe concepteur-deck convertit tel quel, schémas exportés compris ; chaque donnée n'y figure qu'une fois

## Scripts

### `deck_build.py`

Assemble la présentation du dossier à partir des étapes validées, sans rien demander au modèle : options.json (validé contre le schéma d'options_build.py), le catalogue d'exigences et son glossaire, decision.json, les PNG des schémas déjà exportés. Mêmes scores et contrôles qu'options_build.py ; une diapositive par information (chiffres clés, exigences indispensables, glossaire, notes par critère en graphique, scores, écarts, comparaison, un schéma par option, décision, couverture par l'option retenue, questions ouvertes), le détail dans les notes de l'orateur.

```text
uv run scripts/deck_build.py DOSSIER [--out presentation.md]
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow : options.json, son catalogue d'exigences, decision.json s'il existe, schemas/*.png |
| `--out` | Markdown à écrire (défaut : DOSSIER/presentation.md) |

Codes de sortie : 0 presentation.md écrit ; 1 options.json, decision.json ou catalogue illisible ou invalide (erreurs avec leur chemin) ; aucun fichier écrit.

## Liens avec les autres skills et agents

- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, obligatoire) : mêmes scores, contrôles et schéma d'options.json que la comparaison validée.
- Passe la main à [`markdown-publish`](markdown-publish.md) : faire produire le .pptx de presentation.md par l'agent externe concepteur-deck (pptx_publish.py prépare la demande, puis --check vérifie).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **presentation** : Présentation assemblée depuis les fichiers validés du workflow, puis demande préparée pour l'agent externe concepteur-deck (doublure).

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/architecture-deck/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/architecture-deck/contract.json)
