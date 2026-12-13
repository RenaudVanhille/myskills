<!-- Fichier généré par scripts/build.py depuis skills/test-plan/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `test-plan`

[Tous les agents et skills](../README.md)

Plan de recette tiré du catalogue d'exigences : un cas de test par exigence (ébauche par script), types fonctionnel, intégration, bout en bout, performance, sécurité, accessibilité, reprise, exploitation, résultats attendus qui reprennent les mesures des exigences non fonctionnelles, matrice de couverture contrôlée par script, CSV importable dans Xray, TestRail ou Azure Test Plans, et lots de recette chiffrés sur abaques pour solution-estimate. À utiliser pour une stratégie ou un plan de recette, une matrice de couverture des exigences ou le chiffrage de la recette.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Le catalogue d'exigences (exigences.json de requirements-catalog), avec mesures des exigences non fonctionnelles
- Description JSON du plan de recette (test_build.py --schema) : cas de test, exigences couvertes, type, priorité, étapes, résultat attendu ; ou son ébauche (--draft)
- Facultatif : abaques de recette propres (rules du plan)

## Sorties

- &lt;plan&gt;.md : cas de test, matrice de couverture exigences × cas, exigences non couvertes, charge de recette
- &lt;plan&gt;.csv : un cas par ligne (séparateur ;), importable dans Xray, TestRail ou Azure Test Plans
- &lt;plan&gt;.lots.json : lots de recette à trois points (conception, exécution par campagne, automatisation) au format de solution-estimate

## Scripts

### `test_build.py`

Écrit l'ébauche du plan depuis les exigences (--draft : un cas par exigence retenue, type tiré de la catégorie, résultat attendu tiré du texte et de la mesure) ; contrôle identifiants, exigences citées, couverture (exigence indispensable sans cas : erreur), mesure reprise dans le résultat attendu des exigences mesurées ; calcule la charge de recette sur abaques ; écrit le plan, le CSV relu et les lots contrôlés contre le schéma du chiffrage.

```text
uv run scripts/test_build.py PLAN.json [--out-dir DOSSIER] [--draft --requirements exigences.json] | --schema
```

| Option | Effet |
| --- | --- |
| `PLAN.json` | description du plan de recette |
| `--out-dir` | dossier des fichiers produits (défaut : celui du plan) |
| `--draft` | écrit seulement l'ébauche du plan (jamais par-dessus un fichier existant) |
| `--requirements` | exigences.json, pour --draft |
| `--schema` | affiche le schéma du plan sur une ligne |

Codes de sortie : 0 plan, CSV et lots écrits (avertissements possibles : exigence importante non couverte, mesure non reprise, étapes à décrire, abaques par défaut) ; avec --draft, ébauche écrite ; 1 description invalide, identifiant en double, exigence absente, exigence indispensable non couverte, lots hors du schéma du chiffrage ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`solution-estimate`](solution-estimate.md) (`estimate_build.py`, facultatif) : contrôler les lots de recette contre le schéma des lots du chiffrage.
- Passe la main à [`solution-estimate`](solution-estimate.md) : chiffrer la recette : estimate_build.py --draft --lots &lt;plan&gt;.lots.json.
- Passe la main à [`requirements-catalog`](requirements-catalog.md) : une exigence n'est pas testable telle qu'écrite (pas de mesure, ambiguë) : la reformuler dans le catalogue.
- Passe la main à `utilisateur` : le nombre de campagnes, les données de test ou l'outil de recette ne sont pas connus : la question à poser.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **plan-recette** : Plan de recette : ébauche d'un cas par exigence (type tiré de la catégorie, mesure reprise), construit en plan, CSV et lots de recette repris par le brouillon du chiffrage ; exigence indispensable non couverte, exigence absente, identifiant en double et type mal orthographié refusés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/test-plan/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/test-plan/contract.json)
