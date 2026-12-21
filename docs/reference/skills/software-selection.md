<!-- Fichier généré par scripts/build.py depuis skills/software-selection/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `software-selection`

[Tous les agents et skills](../README.md)

Compare des progiciels ou services SaaS du marché, et au besoin un développement spécifique, aux exigences : adéquation exigence par exigence (standard, paramétrage, spécifique, absent) avec sa preuve, exigences éliminatoires, coût complet sur plusieurs années, dépendance à l'éditeur, classement calculé et questions aux éditeurs. À utiliser pour choisir un progiciel, une analyse d'écarts ou un arbitrage acheter ou développer, pas pour comparer des architectures (architecture-options).

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Catalogue d'exigences validé (exigences.json de requirements-catalog)
- Description JSON de la comparaison (progiciels.json), écrite d'abord par selection_build.py --draft : évaluation par exigence et par produit avec sa preuve, coûts tirés des devis, dépendance

## Sorties

- &lt;nom&gt;.md : comparaison, adéquation par exigence, dépendance à l'éditeur, questions aux éditeurs
- &lt;nom&gt;.csv : une ligne par exigence et par produit, séparateur point-virgule, relue par le script

## Scripts

### `selection_build.py`

Avec --draft, écrit la grille à évaluer depuis le catalogue d'exigences ; sinon contrôle que chaque exigence est évaluée pour chaque produit, avec preuve ou charge ; calcule l'adéquation pondérée par priorité, écarte un produit à qui manque une exigence indispensable, le coût complet sur l'horizon, le risque de dépendance, le classement et les critères qui le renversent ; écrit &lt;nom&gt;.md et &lt;nom&gt;.csv.

```text
uv run scripts/selection_build.py progiciels.json --draft --requirements exigences.json --products "A,B" [--title TITRE] | progiciels.json [--out-dir DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `progiciels.json` | comparaison des produits ; ses chemins sont relatifs à ce fichier |
| `--draft` | écrit la grille à évaluer, jamais par-dessus un fichier existant |
| `--requirements` | avec --draft : catalogue d'exigences |
| `--products` | avec --draft : noms des produits, séparés par des virgules (au moins deux) |
| `--title` | avec --draft : titre de la comparaison |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--schema` | affiche le schéma JSON de la comparaison sur une ligne, puis s'arrête |

Codes de sortie : 0 grille ou comparaison écrite ; inconnus et absence de candidat en avertissement ; 1 description invalide, exigence ou produit non évalué ou inconnu, couverture sans preuve, spécifique sans charge ou sans taux ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider le catalogue d'exigences contre son schéma.
- Passe la main à [`requirements-catalog`](requirements-catalog.md) : aucun catalogue d'exigences : l'établir avant de comparer.
- Passe la main à [`architecture-options`](architecture-options.md) : le produit retenu entre dans une option d'architecture à comparer aux autres.
- Passe la main à [`solution-estimate`](solution-estimate.md) : l'intégration du produit retenu se chiffre en détail.
- Passe la main à [`risk-register`](risk-register.md) : une dépendance forte ou une couverture non prouvée devient un risque suivi.
- Passe la main à `utilisateur` : un prix manque ou les poids des critères ne sont pas donnés.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **software-selection** : Choix de progiciel : grille tirée du catalogue, une couverture affirmée sans preuve, un couple exigence-produit oublié, un spécifique sans charge ou une exigence inconnue refusés ; produit écarté pour une indispensable absente, coût complet indexé, dépendance, classement et questions aux éditeurs calculés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/software-selection/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/software-selection/contract.json)
