<!-- Fichier généré par scripts/build.py depuis skills/operations-dossier/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `operations-dossier`

[Tous les agents et skills](../README.md)

Écrit et contrôle le dossier d'exploitation d'une solution (DEX, runbook) : services et engagements (disponibilité cible, RPO, RTO, indisponibilité permise calculée), supervision et alertes, sauvegardes et tests de restauration, astreinte et escalade, fiches réflexes d'incident, opérations récurrentes, avec les trous de couverture relevés par des règles (service critique sans alerte ni fiche, sauvegarde incompatible avec le RPO, exigence de disponibilité non tenue). À utiliser pour préparer la mise en production ou le passage en exploitation, répondre au volet exploitabilité d'un appel d'offres, ou revoir l'exploitabilité d'une architecture.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- L'architecture retenue (options.json, description cloud ou dossier d'architecture) et le catalogue d'exigences (exigences.json), pour les services et leurs engagements
- Description JSON de l'exploitation (ops_build.py --schema) : services et engagements (disponibilité, RPO, RTO), alertes, sauvegardes, astreinte, fiches réflexes, opérations récurrentes

## Sorties

- &lt;nom&gt;.md : dossier d'exploitation (services et engagements avec indisponibilité permise, supervision et alertes, sauvegardes et restauration, astreinte et escalade, fiches réflexes, opérations récurrentes, points ouverts)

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

## Liens avec les autres skills et agents

- Passe la main à [`requirements-catalog`](requirements-catalog.md) : une exigence de disponibilité ou d'exploitation manque ou n'a pas de mesure : la compléter dans le catalogue.
- Passe la main à [`capacity-sizing`](capacity-sizing.md) : les seuils d'alerte dépendent de la charge attendue : la dimensionner d'abord.
- Passe la main à [`architecture-dossier`](architecture-dossier.md) : joindre le dossier d'exploitation au dossier d'architecture technique.
- Passe la main à `utilisateur` : un engagement (disponibilité, RPO, RTO, astreinte) n'est ni dans les exigences ni dans les documents : la question à poser, jamais une valeur inventée.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **exploitation** : Dossier d'exploitation : engagements calculés, trous de couverture par règle, --strict refuse un constat haut ; entrée incohérente refusée sans rien écrire.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/operations-dossier/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/operations-dossier/contract.json)
