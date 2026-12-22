<!-- Fichier généré par scripts/build.py depuis skills/operations-dossier/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `operations-dossier`

[Tous les agents et skills](../README.md)

Écrit et contrôle le dossier d'exploitation d'une solution (DEX, runbook) : services et engagements (disponibilité, RPO, RTO, indisponibilité permise calculée), alertes, sauvegardes, astreinte, fiches réflexes, avec les trous de couverture relevés par des règles. Écrit aussi le plan de réversibilité ou de sortie de contrat : ce qui est rendu et sous quel format, effacement, transfert de connaissances, durée calculée face au contrat. À utiliser pour préparer la mise en production, répondre aux volets exploitabilité et réversibilité d'un appel d'offres, ou revoir l'exploitabilité d'une architecture.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- L'architecture retenue (options.json, description cloud ou dossier d'architecture) et le catalogue d'exigences (exigences.json), pour les services et leurs engagements
- Description JSON de l'exploitation (ops_build.py --schema) : services et engagements (disponibilité, RPO, RTO), alertes, sauvegardes, astreinte, fiches réflexes, opérations récurrentes
- Pour la réversibilité : description JSON de la sortie (exit_build.py --schema) : cadre du contrat, éléments rendus, étapes, transfert de connaissances

## Sorties

- &lt;nom&gt;.md : dossier d'exploitation (services et engagements avec indisponibilité permise, supervision et alertes, sauvegardes et restauration, astreinte et escalade, fiches réflexes, opérations récurrentes, points ouverts)
- &lt;réversibilité&gt;.md : plan de réversibilité (éléments rendus, étapes et chemin critique, transfert, charge, points à régler) ; &lt;réversibilité&gt;.csv : inventaire de ce qui est rendu, relu

## Scripts

### `ops_build.py`

Contrôle la description de l'exploitation (références, sauvegardes confrontées au RPO), calcule l'indisponibilité permise par la disponibilité cible de chaque service, relève les trous de couverture (règles OPS-01 à OPS-10 : service critique sans engagement, sans alerte ou sans fiche, restauration jamais testée, astreinte insuffisante, exigence portée par aucun service) et écrit le dossier d'exploitation en Markdown.

```text
uv run scripts/ops_build.py EXPLOITATION.json [--out-dir DOSSIER] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `EXPLOITATION.json` | description de l'exploitation |
| `--out-dir` | dossier du fichier produit (défaut : celui de la description) |
| `--strict` | code 1 dès un constat de gravité haute (le dossier est écrit quand même) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 dossier écrit (constats éventuels dans findings) ; 1 description invalide ou incohérente (rien n'est écrit), ou constat de gravité haute avec --strict.

### `exit_build.py`

Contrôle la description de la sortie, calcule durée, chemin critique et charge par partie, compare la durée au contrat (et au Data Act pour un service cloud), relève les trous (règles REV-01 à REV-10 : nature oubliée, format propriétaire, donnée sans contrôle ni effacement, connaissance non transférée, sortie jamais répétée) et écrit le plan de réversibilité.

```text
uv run scripts/exit_build.py reversibilite.json [--out-dir DOSSIER] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `reversibilite.json` | description de la sortie |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--strict` | code 1 dès un constat de gravité haute (le plan est écrit quand même) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 plan écrit, trous rendus dans findings ; 1 description invalide, étape inconnue ou en cycle : aucun fichier produit ; ou constat de gravité haute avec --strict.

## Liens avec les autres skills et agents

- Passe la main à [`requirements-catalog`](requirements-catalog.md) : une exigence de disponibilité ou d'exploitation manque ou n'a pas de mesure : la compléter dans le catalogue.
- Passe la main à [`capacity-sizing`](capacity-sizing.md) : les seuils d'alerte dépendent de la charge attendue : la dimensionner d'abord.
- Passe la main à [`architecture-dossier`](architecture-dossier.md) : joindre le dossier d'exploitation au dossier d'architecture technique.
- Passe la main à [`software-selection`](software-selection.md) : le verrouillage d'un progiciel rend la sortie trop longue ou trop chère : le peser avant de choisir.
- Passe la main à `utilisateur` : un engagement (disponibilité, RPO, RTO, astreinte) n'est ni dans les exigences ni dans les documents : la question à poser, jamais une valeur inventée.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **exploitation** : Dossier d'exploitation : engagements calculés, trous de couverture par règle, --strict refuse un constat haut ; entrée incohérente refusée sans rien écrire.
- **exit-plan** : Plan de réversibilité : durée et chemin critique, charge par partie, trous relevés (format propriétaire, effacement, transfert, durées du Data Act), --strict ; cycle et description invalide refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/operations-dossier/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/operations-dossier/contract.json)
