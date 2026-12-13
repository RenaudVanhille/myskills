<!-- Fichier généré par scripts/build.py depuis skills/capacity-sizing/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `capacity-sizing`

[Tous les agents et skills](../README.md)

Dimensionnement d'une solution à partir des volumes et des exigences non fonctionnelles : débit moyen et de pointe, vCPU, mémoire et instances par composant avec la redondance qu'impose la disponibilité, stockage des données et des fichiers à l'horizon avec croissance et rétention, sauvegardes, trafic sortant, journaux, chaque calcul avec sa formule. Écrit aussi les consommations au format de cloud-cost pour chiffrer le run. À utiliser pour une volumétrie, un capacity planning, un dimensionnement d'infrastructure ou avant un coût de fonctionnement.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Les exigences de volumétrie, de performance et de disponibilité (exigences.json) et l'option d'architecture retenue (options.json)
- Description JSON des hypothèses (size_build.py --schema) : utilisateurs, requêtes, pic, données, fichiers, croissance, disponibilité, composants

## Sorties

- &lt;nom&gt;.md : hypothèses et chaque calcul avec sa formule (débits, instances, vCPU, mémoire, stockage, réseau, sauvegardes)
- &lt;nom&gt;.result.json : résultats chiffrés par composant
- Avec --provider et --option : &lt;nom&gt;.couts.json, consommations au format de cloud-cost (cost_build.py)

## Scripts

### `size_build.py`

Calcule débits moyen et de pointe, vCPU, mémoire et instances par composant avec la redondance qu'impose la disponibilité, stockage des données et fichiers à l'horizon, sauvegardes, trafic sortant et journaux ; signale capacités par défaut, pic faible, zone unique pour une haute disponibilité ; écrit les calculs et, avec --provider, la description cloud-cost contrôlée contre son schéma.

```text
uv run scripts/size_build.py DIMENSIONNEMENT.json [--out-dir DOSSIER] [--provider ID --option ID [--costs couts.json]] | --schema
```

| Option | Effet |
| --- | --- |
| `DIMENSIONNEMENT.json` | hypothèses de dimensionnement |
| `--out-dir` | dossier des fichiers produits (défaut : celui de la description) |
| `--provider` | hébergeur de cloud-cost, pour écrire couts.json |
| `--option` | option d'architecture, avec --provider |
| `--costs` | chemin de couts.json (défaut : &lt;nom&gt;.couts.json) |
| `--schema` | affiche le schéma de la description sur une ligne |

Codes de sortie : 0 calculs écrits (avertissements possibles : capacité par défaut, pic faible, zone unique, sans volume de données) ; 1 description invalide, composant en double, --provider sans --option, couts.json hors du schéma de cloud-cost ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`cloud-cost`](cloud-cost.md) (`cost_build.py`, facultatif) : contrôler la description des consommations écrite pour cloud-cost.
- Passe la main à [`cloud-cost`](cloud-cost.md) : chiffrer le coût de fonctionnement : cost_build.py &lt;nom&gt;.couts.json.
- Passe la main à [`well-architected-review`](well-architected-review.md) : vérifier la fiabilité et la performance de l'option au regard du dimensionnement.
- Passe la main à `utilisateur` : les volumes ou le facteur de pic ne sont pas connus : la question à poser, ou l'hypothèse à faire valider.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **dimensionnement** : Dimensionnement : pointe, instances avec redondance pour 99,9 % (N+1, primaire et réplique), stockage à l'horizon, couts.json au format de cloud-cost repris tel quel par cost_build.py ; clé inconnue, valeur hors bornes et type de composant inconnu refusés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/capacity-sizing/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/capacity-sizing/contract.json)
